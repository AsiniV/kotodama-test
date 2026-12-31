"""Offline diagnostic on known originals. The lower contrast masks are measurements only."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r041.layout import areas, inspect_layout
from tests.live.r041.score import legacy, read
from tests.live.r041.trial import images, sha

PREVIOUS = Path(__file__).parents[1] / "artifacts/r041"


def inspect(image):
    rgb = np.asarray(image).astype(np.int16)
    edge = np.concatenate((rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]))
    bg = np.median(edge, axis=0)
    distance = np.abs(rgb - bg).max(axis=2)
    return {
        "rgb": sha(image.tobytes()),
        "veto": inspect_layout(image),
        "areas": {str(n): areas(distance > n)[:4] for n in (20, 16, 0)},
    }


def audit(folder):
    for case in legacy() + read(PREVIOUS / "reference.jsonl"):
        if case["category"] != "pair" and case["expected"] == "hold":
            continue
        path = folder / case["png"]
        assert sha(path.read_bytes()) == case["png"]
        with Image.open(path) as image:
            rgba = image.convert("RGBA").tobytes()
        measured = [inspect(v) for v in images(rgba)]
        assert sha(rgba) == case["rgba"] and [v["rgb"] for v in measured] == case["rgb"]
        print(json.dumps({"png": case["png"], "group": case["category"], "views": measured}, separators=(",", ":")))


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
