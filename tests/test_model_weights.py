from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from thalab import model_weights


class ModelWeightsTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.local = root / "model_weight" / "best.pt"
        self.local.parent.mkdir()
        self.cache = root / "cache"
        self.weights = b"example checkpoint" * 100
        self.digest = sha256(self.weights).hexdigest()
        self.enterContext(patch.multiple(
            model_weights,
            EXPECTED_SIZE=len(self.weights),
            EXPECTED_SHA256=self.digest,
            CHECKPOINT_URL="https://example.invalid/best.pt",
        ))
        self.download = self.enterContext(patch.object(model_weights, "urlopen"))

    def resolve(self):
        return model_weights.resolve_checkpoint(self.local, self.cache)

    def test_complete_local_checkout_works_offline(self):
        self.local.write_bytes(self.weights)
        self.download.side_effect = OSError("offline")
        self.assertEqual(self.resolve(), self.local)
        self.download.assert_not_called()

    def test_missing_checkout_downloads_once_and_reuses_the_cache_offline(self):
        self.download.return_value = BytesIO(self.weights)
        cached = self.resolve()
        self.assertTrue(cached.is_relative_to(self.cache))
        self.assertEqual(cached.read_bytes(), self.weights)
        self.download.side_effect = OSError("offline")
        self.assertEqual(self.resolve(), cached)
        self.download.assert_called_once()

    def test_lfs_pointer_resolves_to_the_verified_weights(self):
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{self.digest}\nsize {len(self.weights)}\n"
        ).encode("ascii")
        self.local.write_bytes(pointer)
        self.download.return_value = BytesIO(self.weights)
        self.assertEqual(self.resolve().read_bytes(), self.weights)
        self.assertEqual(self.local.read_bytes(), pointer)
        self.download.assert_called_once()

    def test_incomplete_or_corrupt_download_is_not_installed_and_can_be_retried(self):
        for invalid in (self.weights[:-1], b"X" + self.weights[1:]):
            with self.subTest(payload_size=len(invalid)):
                self.download.return_value = BytesIO(invalid)
                with self.assertRaises(OSError):
                    self.resolve()
                self.assertFalse(list(self.cache.rglob("*.pt")))
        self.download.return_value = BytesIO(self.weights)
        self.assertEqual(self.resolve().read_bytes(), self.weights)

    def test_same_size_corruption_in_cache_triggers_download(self):
        self.download.return_value = BytesIO(self.weights)
        cached = self.resolve()
        cached.write_bytes(b"X" + self.weights[1:])
        self.download.return_value = BytesIO(self.weights)
        self.assertEqual(self.resolve().read_bytes(), self.weights)
        self.assertEqual(self.download.call_count, 2)
