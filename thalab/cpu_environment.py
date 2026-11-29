"""Prepare an isolated Linux CPU inference environment when the serving worker needs it."""
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path


_REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements-rbc-cpu.txt"
_CHECK = ("import cv2, torch, torchvision; from ultralytics.models.yolo.segment import SegmentationPredictor; "
          "from ultralytics.nn.modules.head import Segment26; from torch.serialization import safe_globals")


def cpu_python() -> Path:
    """Return a working inference interpreter without changing the live application's environment."""
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise RuntimeError("The isolated CPU runtime requires Linux x86_64.")
    import fcntl

    root = Path(tempfile.gettempdir()) / f"thalink-rbc-{os.getuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(f"Expected a private CPU runtime directory at {root}")
    env = dict(os.environ, YOLO_OFFLINE="true", YOLO_CONFIG_DIR=str(root))
    for key in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    if find_spec("torch") and find_spec("ultralytics"):
        probe = subprocess.run([sys.executable, "-I", "-c", _CHECK], env=env, capture_output=True)
        if probe.returncode == 0:
            return Path(sys.executable)
    fingerprint = hashlib.sha256(f"{sys.version}\0{sys.executable}\0".encode() + _REQUIREMENTS.read_bytes()).hexdigest()
    target = root / fingerprint
    python = target / "bin" / "python"
    ready = target / ".ready"
    with (root / f"{fingerprint}.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # An installer outliving its parent must retain the lock until it exits.
        child = {"env": env, "check": True, "pass_fds": (lock.fileno(),)}
        if ready.is_file() and python.is_file():
            return python
        if target.exists():
            shutil.rmtree(target)
        flags = ["--index-url", "https://pypi.org/simple", "--only-binary", ":all:", "-r", str(_REQUIREMENTS)]
        uv = shutil.which("uv")
        if uv:
            subprocess.run([uv, "--no-config", "--no-cache", "venv", "--python", sys.executable, str(target)],
                           **child)
            installer = [uv, "--no-config", "--no-cache", "pip", "install", "--python", str(python)]
        else:
            subprocess.run([sys.executable, "-I", "-m", "venv", str(target)], **child)
            installer = [str(python), "-I", "-m", "pip", "--isolated", "install", "--no-cache-dir"]
        subprocess.run([*installer, *flags], **child)
        subprocess.run([str(python), "-I", "-c", _CHECK], **child)
        ready.touch()
        return python
