"""Run the existing RBC pipeline in a separate CPU environment when required."""
import json
import subprocess
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from thalab.rbc_segmentation import SegmentationResult, load_model, open_image, segment_image


_inference_lock = Lock()


@dataclass(frozen=True)
class IsolatedModel:
    python: Path
    checkpoint: Path

    def analyze(self, contents: bytes, confidence: float, source: dict) -> SegmentationResult:
        # Serialize inference on this worker to keep peak memory independent of session count.
        request = json.dumps([confidence, source]).encode() + b"\n" + contents
        with _inference_lock:
            result = subprocess.run(
                [str(self.python), "-E", "-s", "-m", "thalab.rbc_worker", str(self.checkpoint)],
                cwd=Path(__file__).resolve().parents[1], input=request, capture_output=True, timeout=240,
            )
        if result.returncode:
            raise RuntimeError(f"ตัวประมวลผลภาพ RBC หยุดทำงาน (exit {result.returncode})")
        header, body = result.stdout.split(b"\n", 1)
        length, counts, limited, maximum = json.loads(header)
        return SegmentationResult(body[:length], body[length:], counts, limited, maximum)


if __name__ == "__main__":
    # Only the response goes to stdout. User images and results travel through memory pipes.
    with redirect_stdout(sys.stderr):
        confidence, source = json.loads(sys.stdin.buffer.readline())
        image, _, _ = open_image(sys.stdin.buffer.read())
        model = load_model(Path(sys.argv[1]))
        result = segment_image(model, image, confidence, source)
    header = [len(result.overlay_png), result.counts, result.detection_limit_reached, result.max_det]
    sys.stdout.buffer.write(json.dumps(header).encode() + b"\n")
    sys.stdout.buffer.write(result.overlay_png)
    sys.stdout.buffer.write(result.mask_archive)
