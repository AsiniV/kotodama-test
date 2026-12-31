"""Measure the frozen pilot followed by the separate evaluation set exactly once."""

import io
import json
import sys
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from tests.live.r04.trial import Trial, sha

LABELS = Path(__file__).parents[1] / "artifacts/r04/labels-2026-12-31.jsonl"
CONTEXT = sha(b'{"frames":1,"metadata":{"slot":"item"}}')


def evaluate(folder):
    with closing(Trial()) as trial:
        print(json.dumps(trial.info), flush=True)
        for line in LABELS.read_text().splitlines():
            entry = json.loads(line)
            data = (folder / entry["png"]).read_bytes()
            assert sha(data) == entry["png"]
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                assert image.size == (512, 512) and not image.is_animated
                frame = image.convert("RGBA")
                assert frame.getcolors(1) is None
            try:
                row = trial.measure(frame.tobytes(), entry["png"], CONTEXT, media_policy.version())
            except Exception as exc:
                print(json.dumps({"png": entry["png"], "error": type(exc).__name__}), flush=True)
                raise
            print(json.dumps(row, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]))
