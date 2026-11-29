"""Session-local results from the bundled YOLO26 instance-segmentation checkpoint."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import warnings
from copy import copy
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from PIL import Image, ImageOps

MODEL_PATH = Path(__file__).resolve().parents[1] / "model_weight" / "best.pt"
CLASS_NAMES = {0: "class_0", 1: "class_1"}
CLASS_COLORS = {0: "#B32048", 1: "#086758"}
PREVIEW_EDGE = 1600
MODEL_EDGE = 640
MAX_DETECTIONS = 300
PIPELINE_VERSION = 3
FILE_FORMATS = ["JPEG", "PNG", "TIFF", "BMP"]


@dataclass
class SegmentationModel:
    predictor: object
    sha256: str


@dataclass
class SegmentationResult:
    overlay_png: bytes
    mask_archive: bytes
    counts: dict[str, int]
    detection_limit_reached: bool = False
    max_det: int = MAX_DETECTIONS


class UnsupportedPixelFormat(ValueError):
    """The input would lose intensity information with this model's RGB conversion."""


def open_image(contents: bytes) -> tuple[Image.Image, tuple[int, int], str]:
    """Decode the first frame and retain its preprocessing record in the working image."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(contents), formats=FILE_FORMATS) as source:
            image_format = source.format
            source_mode = source.mode
            orientation = source.getexif().get(274, 1)
            encoded_size = source.size
            bit_depth = None
            if image_format == "TIFF":
                encoded_size = (source.tag_v2[256], source.tag_v2[257])
                depths = source.tag_v2.get(258, (1,))
                bit_depth = max(depths) if isinstance(depths, tuple) else int(depths)
            elif image_format == "PNG":
                # IHDR stores the original bits per sample, including for RGB16,
                # which Pillow would otherwise expose as ordinary 8-bit RGB.
                bit_depth = contents[24]
            elif image_format == "JPEG":
                bit_depth = source.bits

            gray16 = bit_depth == 16 and (source_mode.startswith("I;16") or
                                          (source_mode == "I" and image_format == "PNG"))
            if not gray16 and (source_mode in ("F", "I") or (bit_depth is not None and bit_depth > 8)):
                raise UnsupportedPixelFormat(
                    f"ภาพ {image_format} โหมด {source_mode} ({bit_depth} บิต) ยังไม่รองรับ "
                    "กรุณาส่งออกเป็น RGB 8 บิตต่อช่องสี หรือภาพระดับเทาแบบไม่มีเครื่องหมาย 16 บิต"
                )

            if image_format == "TIFF":
                # Pillow's TIFF decoder applies the orientation while loading.
                source.load()
                oriented = source
            else:
                oriented = ImageOps.exif_transpose(source) if orientation != 1 else source
            oriented_size = oriented.size
            has_alpha = any(band.upper() == "A" for band in oriented.getbands()) or "transparency" in oriented.info
            intensity_transform = "Pillow conversion to 8-bit RGB"
            if gray16:
                samples = np.asarray(oriented)
                lookup = ((np.arange(65536, dtype=np.uint32) + 128) // 257).astype(np.uint8)
                intensity_transform = "uint16 to uint8: round(value / 257); grayscale replicated into RGB"
                if image_format == "TIFF" and source.tag_v2.get(262) == 0:
                    # A 16-bit WhiteIsZero TIFF stores white as zero; Pillow
                    # preserves the raw unsigned samples in I;16 mode.
                    lookup = 255 - lookup
                    intensity_transform += "; inverted for TIFF WhiteIsZero"
                gray = lookup[samples]
                if "transparency" in oriented.info:
                    gray[samples == oriented.info["transparency"]] = 255
                rgb = Image.fromarray(gray).convert("RGB")
            elif has_alpha:
                rgba = oriented.convert("RGBA")
                rgb = Image.new("RGB", oriented_size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                # Preserve decoder-assisted thumbnailing for large ordinary JPEGs.
                oriented.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
                rgb = oriented.convert("RGB")

            rgb.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
            rgb.info.clear()
            rgb.info["rbc_preprocessing"] = {
                "source_format": image_format, "source_mode": source_mode, "source_bit_depth": bit_depth,
                "encoded_width": encoded_size[0], "encoded_height": encoded_size[1],
                "exif_orientation": orientation,
                "source_width": oriented_size[0], "source_height": oriented_size[1],
                "intensity_transform": intensity_transform,
                "alpha_composited_on_white": has_alpha,
            }
            return rgb, oriented_size, Image.MIME[image_format]


def load_model(path: Path) -> SegmentationModel:
    os.environ.setdefault("YOLO_OFFLINE", "true")
    os.environ.setdefault("YOLO_CONFIG_DIR", tempfile.gettempdir())
    import torch
    from torch import nn
    from ultralytics.models.yolo.segment import SegmentationPredictor
    from ultralytics.nn.modules import block, conv, head
    from ultralytics.nn.tasks import SegmentationModel as YOLOSegmentationModel

    # These are the specific layer classes serialized in this project's .pt file.
    checkpoint_layers = [
        set, torch.Size, nn.SiLU, nn.BatchNorm2d, nn.ModuleList, nn.Sequential, nn.Conv2d,
        nn.ConvTranspose2d, nn.Identity, nn.MaxPool2d, nn.Upsample, block.Attention,
        block.Bottleneck, block.C2PSA, block.C3k, block.C3k2, block.PSABlock, block.Proto26,
        block.SPPF, conv.Concat, conv.Conv, conv.DWConv, head.Segment26, YOLOSegmentationModel,
    ]
    with path.open("rb") as stream, torch.serialization.safe_globals(checkpoint_layers):
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        stream.seek(0)
        checkpoint = torch.load(stream, map_location="cpu", weights_only=True)
    model = checkpoint["model"]
    if not isinstance(model, YOLOSegmentationModel) or model.names != CLASS_NAMES:
        raise ValueError("ชนิดโมเดลหรือรายชื่อคลาสใน best.pt ไม่ตรงกับโมดูล RBC")
    class CountingPredictor(SegmentationPredictor):
        def construct_result(self, pred, img, orig_img, img_path, proto):
            # Ultralytics can discard empty masks after applying max_det.
            self.candidate_count = len(pred)
            return super().construct_result(pred, img, orig_img, img_path, proto)

    predictor = CountingPredictor(overrides={
        "device": "cuda:0" if torch.cuda.is_available() else "cpu",
        "imgsz": MODEL_EDGE, "verbose": False, "save": False, "save_txt": False,
        "save_crop": False, "show": False, "retina_masks": True, "max_det": MAX_DETECTIONS,
    })
    # Only local inference. Disable integrations, including analytics callbacks.
    predictor.callbacks.clear()
    predictor.setup_model(model.float().eval(), verbose=False)
    return SegmentationModel(predictor, digest.hexdigest())


def _png(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _pack_result(image: Image.Image, prediction, source: dict, model_hash: str, confidence: float,
                 *, max_det: int = MAX_DETECTIONS, candidate_count: int | None = None) -> SegmentationResult:
    boxes, masks = prediction.boxes, prediction.masks
    number = len(boxes) if boxes is not None else 0
    if (len(masks) if masks is not None else 0) != number:
        raise ValueError("โมเดลส่งจำนวนมาสก์ไม่ตรงกับจำนวนวัตถุ")
    if candidate_count is None:
        candidate_count = number
    limit_reached = candidate_count >= max_det

    overlay = image.copy()
    masks_zip = BytesIO()
    counts = dict.fromkeys(CLASS_NAMES.values(), 0)
    index = StringIO(newline="")
    rows = csv.writer(index)
    rows.writerow(("instance_id", "class_id", "class_name", "confidence", "mask_file",
                   "left", "top", "right_exclusive", "bottom_exclusive", "area_px"))
    with ZipFile(masks_zip, "w", ZIP_DEFLATED) as archive:
        for i in range(number):
            class_id = int(boxes.cls[i].item())
            name = CLASS_NAMES[class_id]
            binary = masks.data[i].detach().cpu().numpy().astype(np.uint8)
            mask = Image.fromarray(binary * 255)
            # retina_masks is aligned with the aspect-preserving inference image.
            if mask.size != image.size:
                mask = mask.resize(image.size, Image.Resampling.NEAREST)
            bounds = mask.getbbox()
            if bounds is None:
                continue
            crop_mask = mask.crop(bounds)
            area = crop_mask.histogram()[255]
            ink = Image.new("RGB", crop_mask.size, CLASS_COLORS[class_id])
            tinted = Image.blend(overlay.crop(bounds), ink, 0.48)
            overlay.paste(tinted, bounds, crop_mask)
            instance_id = i + 1
            member = f"masks/{instance_id:04d}.png"
            archive.writestr(member, _png(crop_mask.convert("1")))
            rows.writerow((instance_id, class_id, name, round(float(boxes.conf[i].item()), 6),
                           member, *bounds, area))
            counts[name] += 1
        metadata = {
            **source, **image.info.get("rbc_preprocessing", {}), "model": MODEL_PATH.name, "model_sha256": model_hash,
            "pipeline_version": PIPELINE_VERSION, "confidence_threshold": confidence, "class_counts": counts,
            "count_unit": "segmented objects with nonempty masks in this image",
            "clinical_class_mapping_status": "unverified",
            "max_det": max_det, "model_candidates_before_mask_filter": candidate_count,
            "detection_limit_reached": limit_reached,
            "canvas_width": image.width, "canvas_height": image.height,
            "inference_width": prediction.orig_shape[1], "inference_height": prediction.orig_shape[0],
            "frame": 1, "coordinate_system": "EXIF-oriented analysis canvas, origin top-left, pixels",
            "mask_format": "Each white foreground PNG is cropped to its half-open bounds in instances.csv.",
        }
        if limit_reached:
            metadata["count_warning"] = (
                f"The model reached its limit of {max_det} detections before mask filtering. "
                "Additional objects may have been omitted."
            )
        archive.writestr("instances.csv", index.getvalue().encode("utf-8-sig"))
        archive.writestr("summary.json", json.dumps(metadata, ensure_ascii=False, indent=2).encode("utf-8"))
    return SegmentationResult(_png(overlay), masks_zip.getvalue(), counts, limit_reached, max_det)


def segment_image(
    model: SegmentationModel, image: Image.Image, confidence: float, source: dict,
) -> SegmentationResult:
    # A fresh request owns its dataset, boxes, masks, and image. Copies share only the initialized
    # backend and its Ultralytics inference lock. No patient image is retained by the cached template.
    predictor = copy(model.predictor)
    predictor.args = copy(model.predictor.args)
    predictor.args.conf = confidence
    inference_image = image.copy()
    inference_image.thumbnail((MODEL_EDGE, MODEL_EDGE), Image.Resampling.LANCZOS)
    prediction = predictor(source=inference_image)[0]
    return _pack_result(image, prediction, source, model.sha256, confidence,
                        max_det=predictor.args.max_det, candidate_count=predictor.candidate_count)
