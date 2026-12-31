"""Known-data comparison of erosion on contrast masks versus verified transparent silhouettes."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r041.layout import areas, input_side
from tests.live.r043.inputs import FIXED, HERE, prior, read, sha


def audit(folder):
    cases = [c for split in FIXED for c in prior(split)[0]] + read(HERE / "development.jsonl")
    for case in cases:
        key = case["png"]
        path = folder / key
        if sha(path.read_bytes()) != key:
            raise ValueError("unverified PNG")
        with Image.open(path) as image:
            rgba = image.convert("RGBA")
        data = rgba.tobytes()
        array = np.asarray(rgba)
        a = array[:, :, 3]
        transparent = a.min() == 0
        mask = a > 127 if transparent else np.abs(array[:, :, :3].astype(int) - array[0, 0, :3]).max(2) > 20
        width = 7 if input_side(data) == 512 else 3
        sums = np.pad(mask, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        core = (
            sums[width:, width:] + sums[:-width, :-width] - sums[width:, :-width] - sums[:-width, width:]
        ) == width**2
        yield {
            "png": key,
            "alpha": bool(transparent),
            "areas": areas(mask)[:3],
            "width": width,
            "core": areas(core)[:3],
        }


if __name__ == "__main__":
    for row in audit(Path(sys.argv[1])):
        print(json.dumps(row, separators=(",", ":")))
