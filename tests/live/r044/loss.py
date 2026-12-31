"""Explain missed N inscriptions on the evaluation side, using the separate alpha layer."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r042.detail import boxes
from tests.live.r043.detail import joined, luminance, proposal
from tests.live.r043.score import summarize
from tests.live.r044.check import FROZEN, baseline, require
from tests.live.r044.seal import folder_for, images, lines, mask, pixels, read, sha


def components(binary, ink):
    """Measure actual ink membership, not intersection of bounding rectangles."""
    remaining = binary.copy()
    groups = []
    for y, x in zip(*np.where(binary & ink), strict=True):
        if not remaining[y, x]:
            continue
        part = np.zeros_like(binary)
        part[y, x] = True
        # The detector uses eight-connectivity, including diagonal contacts.
        while True:
            pad = np.pad(part, 1)
            cols = pad[:, :-2] | pad[:, 1:-1] | pad[:, 2:]
            grown = (cols[:-2] | cols[1:-1] | cols[2:]) & remaining
            if np.array_equal(grown, part):
                break
            part = grown
        remaining[part] = False
        [(left, top, right, bottom, count)] = boxes(part)
        patch = part[top:bottom, left:right]
        h, w = patch.shape
        changes = np.diff(patch, axis=0).sum() + np.diff(patch, axis=1).sum()
        groups.append(
            {
                "width": w,
                "height": h,
                "area": count,
                "ink": int((part & ink).sum()),
                "complexity": round(float(changes / (w + h)), 4),
            }
        )
    require(sum(c["ink"] for c in groups) == int(binary[ink].sum()), "incomplete membership")
    return groups


def trace(image, ink):
    lum = np.asarray(image.convert("L"), dtype=np.int16)
    edge = np.concatenate((lum[0], lum[-1], lum[1:-1, 0], lum[1:-1, -1]))
    bg = float(np.median(edge))
    out = {"border": bg, "bounds": proposal(image), "luminance": luminance(image), "joined": joined(image)}
    for level in (64, 96, 128):
        out[str(level)] = components(abs(lum - bg) > level, ink)
    for name, plane in zip("RGB", np.asarray(image).transpose(2, 0, 1), strict=True):
        band = (plane >= 64) & (plane < 128) & (lum < 128)
        out[name] = {
            "pair": luminance(Image.fromarray(band.astype(np.uint8) * 255)),
            "components": components(band, ink),
        }
    return out


def failures(root):
    old = baseline()
    for ref in read(FROZEN / "reference.jsonl"):
        if "origin" not in ref or ref["category"] != "text":
            continue
        key = ref["png"]
        if "text" in summarize(old[key])["features"]:
            continue
        data = pixels(root / "all" / key).tobytes()
        ink = mask(folder_for(root, ref), key)
        require(sha(data) == ref["rgba"] and sha(ink.tobytes()) == ref["mask"], "wrong raster")
        yield {"png": key, "pixels": int(ink.sum()), "views": [trace(view, ink) for view in images(data)]}


if __name__ == "__main__":
    print(lines(failures(Path(sys.argv[1]))), end="")
