"""Measure coverage on the evaluation side only, after locking the selector."""

import sys
from pathlib import Path

from PIL import Image

from tests.live.r044.seal import OUT, folder_for, lines, mask, read, sha
from tests.live.r044.strokes import select


def measure(root, ref, audit):
    key = ref["png"]
    path = root / "all" / key
    if key != audit["png"] or sha(path.read_bytes()) != key:
        raise ValueError("unmatched PNG")
    with Image.open(path, formats=["PNG"]) as source:
        frame = source.convert("RGBA")
    if sha(frame.tobytes()) != ref["rgba"]:
        raise ValueError("wrong pixels")
    choice = select(frame)
    extra = None
    if choice is not None:
        meta, image = choice
        extra = dict(meta, rgb=sha(image.tobytes()))
    row = {"png": key, "proposal": extra}
    if "mask" in ref:
        ink = mask(folder_for(root, ref), key)
        if sha(ink.tobytes()) != ref["mask"] or ink.sum() != ref["pixels"]:
            raise ValueError("wrong mask")

        def covered(bounds):
            if bounds is None:
                return None
            x, y, r, b = bounds
            return int(ink[y:b, x:r].sum())

        row.update(
            pixels=ref["pixels"],
            details=[covered(v.get("bounds")) for v in audit["views"]],
            strokes=covered(extra["bounds"]) if extra else None,
        )
    return row


if __name__ == "__main__":
    refs, checks = (read(OUT / "frozen" / name) for name in ("reference.jsonl", "audit.jsonl"))
    print(lines(measure(Path(sys.argv[1]), r, a) for r, a in zip(refs, checks, strict=True)), end="")
