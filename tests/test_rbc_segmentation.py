from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from io import BytesIO, StringIO
from zipfile import ZipFile

import numpy as np
from PIL import Image, TiffImagePlugin

from thalab.rbc_segmentation import (
    CLASS_NAMES, MODEL_PATH, UnsupportedPixelFormat, _pack_result, load_model, open_image, segment_image,
)


class RBCMaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("YOLO_OFFLINE", "true")
        os.environ.setdefault("YOLO_CONFIG_DIR", tempfile.gettempdir())
        import torch
        from ultralytics.engine.results import Results

        cls.torch = torch
        cls.Results = Results

    def test_exif_orientation_matches_pixels_and_exported_dimensions(self):
        raw = np.zeros((24, 40, 3), dtype=np.uint8)
        raw[:10, :6] = (250, 30, 40)
        raw[-8:, -15:] = (40, 190, 60)
        source = Image.fromarray(raw)
        transforms = [None, Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.ROTATE_180,
                      Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.TRANSPOSE,
                      Image.Transpose.ROTATE_270, Image.Transpose.TRANSVERSE, Image.Transpose.ROTATE_90]
        for fmt in ("TIFF", "JPEG"):
            clean = BytesIO()
            source.save(clean, fmt)
            with Image.open(BytesIO(clean.getvalue())) as decoded:
                reference = decoded.convert("RGB")
            for orientation, transform in enumerate(transforms, 1):
                with self.subTest(fmt=fmt, orientation=orientation):
                    exif = Image.Exif()
                    exif[274] = orientation
                    buffer = BytesIO()
                    source.save(buffer, fmt, exif=exif)
                    image, source_size, mime = open_image(buffer.getvalue())
                    expected = reference if transform is None else reference.transpose(transform)
                    np.testing.assert_array_equal(np.asarray(image), np.asarray(expected))
                    self.assertEqual(source_size, expected.size)
                    self.assertEqual(mime, Image.MIME[fmt])
                    empty = self.Results(np.asarray(image), "fixture", CLASS_NAMES, self.torch.empty((0, 6)))
                    output = _pack_result(image, empty, {}, "abc", .25)
                    with ZipFile(BytesIO(output.mask_archive)) as archive:
                        manifest = json.loads(archive.read("summary.json"))
                    self.assertEqual((manifest["encoded_width"], manifest["encoded_height"]), source.size)
                    self.assertEqual((manifest["source_width"], manifest["source_height"]), expected.size)
                    self.assertEqual(manifest["exif_orientation"], orientation)

    def test_uint16_png_and_tiff_preserve_equivalent_grayscale_levels(self):
        levels = np.arange(256, dtype=np.uint8)[None, :]
        for fmt in ("PNG", "TIFF"):
            images = []
            for depth, samples in ((8, levels), (16, levels.astype(np.uint16) * 257)):
                with self.subTest(fmt=fmt, depth=depth):
                    buffer = BytesIO()
                    Image.fromarray(samples).save(buffer, fmt)
                    image, _, _ = open_image(buffer.getvalue())
                    images.append(image)
                    self.assertEqual(image.info["rbc_preprocessing"]["source_bit_depth"], depth)
                    np.testing.assert_array_equal(np.asarray(image)[:, :, 0], levels)
            np.testing.assert_array_equal(np.asarray(images[0]), np.asarray(images[1]))

        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[262] = 0  # WhiteIsZero
        buffer = BytesIO()
        Image.fromarray(65535 - levels.astype(np.uint16) * 257).save(buffer, "TIFF", tiffinfo=tags)
        image, _, _ = open_image(buffer.getvalue())
        np.testing.assert_array_equal(np.asarray(image)[:, :, 0], levels)

    def test_transparency_is_composited_and_float_tiff_is_rejected(self):
        rgba = Image.new("RGBA", (2, 1), (255, 0, 0, 0))
        rgba.putpixel((1, 0), (255, 0, 0, 128))
        buffer = BytesIO()
        rgba.save(buffer, "PNG")
        image, _, _ = open_image(buffer.getvalue())
        self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(image.getpixel((1, 0)), (255, 127, 127))
        self.assertTrue(image.info["rbc_preprocessing"]["alpha_composited_on_white"])

        buffer = BytesIO()
        Image.fromarray(np.array([[0.25, 0.50]], dtype=np.float32)).save(buffer, "TIFF")
        with self.assertRaisesRegex(UnsupportedPixelFormat, "32"):
            open_image(buffer.getvalue())

    def test_bundled_checkpoint_segments_the_sample_smear(self):
        sample_path = MODEL_PATH.parent.parent / "static" / "rbc-smear-sample.png"
        image, _, _ = open_image(sample_path.read_bytes())
        model = load_model(MODEL_PATH)
        output = segment_image(model, image, 0.25, {"filename": sample_path.name})
        self.assertEqual(set(output.counts), {"class_0", "class_1"})
        self.assertGreater(sum(output.counts.values()), 0)
        with ZipFile(BytesIO(output.mask_archive)) as archive:
            metadata = json.loads(archive.read("summary.json"))
            masks = [name for name in archive.namelist() if name.startswith("masks/")]
            self.assertEqual(metadata["model_sha256"], model.sha256)
            self.assertEqual(metadata["class_counts"], output.counts)
            self.assertEqual(metadata["count_unit"], "segmented objects with nonempty masks in this image")
            self.assertEqual(metadata["clinical_class_mapping_status"], "unverified")
            self.assertEqual(metadata["confidence_threshold"], 0.25)
            self.assertEqual(len(masks), sum(output.counts.values()))
            self.assertFalse(metadata["detection_limit_reached"])
            self.assertEqual(metadata["max_det"], model.predictor.args.max_det)
            self.assertEqual(metadata["source_format"], "PNG")

    def test_cap_is_reported_even_when_some_candidates_have_no_mask(self):
        image = Image.new("RGB", (40, 24), "white")
        boxes = self.torch.tensor([[0, 0, 15, 15, .8, 1]])
        masks = self.torch.ones((1, 24, 40), dtype=self.torch.uint8)
        prediction = self.Results(np.asarray(image), "fixture", CLASS_NAMES, boxes, masks)
        output = _pack_result(image, prediction, {}, "abc", .25, max_det=2, candidate_count=2)
        self.assertEqual(output.counts, {"class_0": 0, "class_1": 1})
        self.assertTrue(output.detection_limit_reached)
        with ZipFile(BytesIO(output.mask_archive)) as archive:
            manifest = json.loads(archive.read("summary.json"))
        self.assertTrue(manifest["detection_limit_reached"])
        self.assertEqual(manifest["max_det"], 2)
        self.assertEqual(manifest["model_candidates_before_mask_filter"], 2)
        self.assertIn("2 detections", manifest["count_warning"])

    def test_exported_instances_match_raster_masks_including_holes(self):
        image = Image.new("RGB", (120, 80), "white")
        boxes = self.torch.tensor([[1, 2, 11, 8, .91, 1], [8, 3, 16, 11, .87, 0]])
        masks = self.torch.zeros((2, 12, 18), dtype=self.torch.uint8)
        masks[0, 2:8, 1:11] = 1
        masks[0, 3:5, 4:7] = 0
        masks[1, 3:11, 8:16] = 1
        result = self.Results(np.zeros((12, 18, 3), dtype=np.uint8), "fixture", CLASS_NAMES, boxes, masks)
        output = _pack_result(image, result, {"filename": "fixture"}, "abc", .25)
        self.assertEqual(output.counts, {"class_0": 1, "class_1": 1})
        overlay = np.array(Image.open(BytesIO(output.overlay_png)))
        reconstructed = np.zeros((80, 120), dtype=bool)
        with ZipFile(BytesIO(output.mask_archive)) as archive:
            manifest = json.loads(archive.read("summary.json"))
            self.assertEqual(manifest["class_counts"], output.counts)
            records = list(csv.DictReader(StringIO(archive.read("instances.csv").decode("utf-8-sig"))))
            self.assertEqual([r["class_name"] for r in records], ["class_1", "class_0"])
            for row, original in zip(records, masks):
                raster = Image.new("1", image.size)
                crop = Image.open(BytesIO(archive.read(row["mask_file"])))
                raster.paste(crop, (int(row["left"]), int(row["top"])))
                expected = Image.fromarray(original.numpy()).resize(image.size, Image.Resampling.NEAREST)
                np.testing.assert_array_equal(np.asarray(raster), np.asarray(expected))
                self.assertEqual(int(row["area_px"]), np.count_nonzero(raster))
                reconstructed |= np.asarray(raster)
        np.testing.assert_array_equal(np.any(overlay != 255, axis=2), reconstructed)

    def test_empty_model_output_and_missing_masks_are_distinct(self):
        image = Image.new("RGB", (18, 12), "white")
        boxes = self.torch.empty((0, 6))
        empty = self.Results(np.array(image), "fixture", CLASS_NAMES, boxes)
        output = _pack_result(image, empty, {}, "abc", .25)
        self.assertEqual(output.counts, {"class_0": 0, "class_1": 0})
        np.testing.assert_array_equal(np.asarray(image), np.asarray(Image.open(BytesIO(output.overlay_png))))
        missing = self.Results(np.array(image), "fixture", CLASS_NAMES, self.torch.zeros((1, 6)))
        with self.assertRaises(ValueError):
            _pack_result(image, missing, {}, "abc", .25)
