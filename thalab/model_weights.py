"""Locate the bundled RBC checkpoint on full and lightweight Git checkouts."""
import hashlib
import os
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen


# Same object as the Git LFS pointer in model_weight/best.pt.
EXPECTED_SIZE = 141716421
EXPECTED_SHA256 = "17ab672075cc8247fd5cc89bdd55480f3b665f5edac7fe2902081d1a64e03075"
CHECKPOINT_URL = (
    "https://media.githubusercontent.com/media/Pongphan/thal_labconsult/"
    "87c5823c42540f9d16760673c25b8167248a0a85/model_weight/best.pt"
)


def _matches_checkpoint(path: Path) -> bool:
    try:
        if path.stat().st_size != EXPECTED_SIZE:
            return False
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == EXPECTED_SHA256
    except FileNotFoundError:
        return False


def resolve_checkpoint(local_path: Path, cache_dir: Path) -> Path:
    if _matches_checkpoint(local_path):
        return local_path
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{EXPECTED_SHA256}.pt"
    if _matches_checkpoint(cached):
        return cached

    download = tempfile.NamedTemporaryFile(dir=cache_dir, delete=False)
    temporary = Path(download.name)
    try:
        digest = hashlib.sha256()
        size = 0
        with download, urlopen(CHECKPOINT_URL, timeout=45) as response:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > EXPECTED_SIZE:
                    raise OSError("ไฟล์โมเดลมีขนาดเกินขนาดต้นฉบับ")
                download.write(chunk)
                digest.update(chunk)
        if size != EXPECTED_SIZE or digest.hexdigest() != EXPECTED_SHA256:
            raise OSError("ไฟล์โมเดลที่ได้รับไม่ตรงกับต้นฉบับ")
        os.replace(temporary, cached)
        return cached
    except (OSError, HTTPException) as exc:
        raise OSError("ดาวน์โหลดโมเดล RBC จาก GitHub ไม่สำเร็จ กรุณากดวิเคราะห์อีกครั้ง") from exc
    finally:
        temporary.unlink(missing_ok=True)
