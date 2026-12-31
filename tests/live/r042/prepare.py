"""Reconcile local pixels with prior receipts and prepare anonymous evaluator inputs."""

import json
import sys
from pathlib import Path

from PIL import Image

from tests.live.r04.evaluate import LABELS
from tests.live.r041.layout import input_side, inspect_layout
from tests.live.r041.score import OLD, read
from tests.live.r042.detail import magnify, proposal
from tests.live.r042.score import references
from tests.live.r042.trial import images, sha


def audit(folder, case):
    path = folder / case["png"]
    if sha(path.read_bytes()) != case["png"]:
        raise ValueError("wrong PNG")
    with Image.open(path, formats=["PNG"]) as source:
        if source.size != (512, 512) or source.is_animated:
            raise ValueError("invalid panel")
        rgba = source.convert("RGBA").tobytes()
    views = list(images(rgba))
    if sha(rgba) != case["rgba"] or [sha(x.tobytes()) for x in views] != case["rgb"]:
        raise ValueError("wrong full view")
    side = input_side(rgba)
    checks = []
    for image in views:
        zoomed = image.resize((side, side), Image.Resampling.NEAREST)
        check = {"expanded": sha(zoomed.tobytes()), "veto": inspect_layout(image)}
        box = proposal(image)
        if box:
            check.update(bounds=box, detail=sha(magnify(image, box).tobytes()))
        checks.append(check)
    return {"png": case["png"], "side": side, "views": checks}


def prepare(split, folder):
    if split == "pilot":
        cases = []
        for ref, row in zip(read(LABELS), read(OLD)[1:], strict=True):
            if ref["split"] == "pilot":
                if ref["png"] != row["png"]:
                    raise ValueError("pilot mismatch")
                cases.append(dict(ref, rgba=row["rgba"], rgb=[v["rgb"] for v in row["views"]]))
    else:
        cases = references(split)
    for case in cases:
        row = audit(folder, case)
        print(json.dumps(row, separators=(",", ":")))


if __name__ == "__main__":
    prepare(sys.argv[1], Path(sys.argv[2]))
