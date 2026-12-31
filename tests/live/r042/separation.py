"""Pre-inference audit of raster reuse. Complements, never replaces, source-family review."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

from tests.live.r04.evaluate import LABELS
from tests.live.r041.score import read
from tests.live.r042.score import HERE, baseline, references
from tests.live.r042.trial import sha


def signatures(path):
    if sha(path.read_bytes()) != path.name:
        raise ValueError("unverified raster")
    with Image.open(path, formats=["PNG"]) as source:
        rgba = source.convert("RGBA")
    rgb = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    # Normalize translation and scale. Compare also to mirrored artwork.
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    delta = ImageChops.difference(rgb, bg)
    bounds = delta.getbbox()
    if not bounds:
        raise ValueError("empty drawing")
    edge = set(rgb.crop((0, 0, rgb.width, 1)).getdata())
    for rect in ((0, 511, 512, 512), (0, 0, 1, 512), (511, 0, 512, 512)):
        edge.update(rgb.crop(rect).getdata())
    patch = np.asarray(delta.crop(bounds).resize((40, 40), Image.Resampling.BOX), dtype=float)
    patch /= np.linalg.norm(patch)
    return patch.ravel(), patch[:, ::-1].ravel(), len(edge) > 1


def screen(known, new):
    # All previous source files, including pilot, stress and matched development variants.
    old = read(LABELS) + baseline("second")[0] + baseline("stress")[0] + read(HERE / "contrasts.jsonl")
    cases = references("fresh")
    sources = [known / r["png"] for r in old] + [new / r["png"] for r in cases]
    direct, mirror, cropped = zip(*(signatures(path) for path in sources), strict=True)
    matrix = np.maximum(np.inner(direct, direct), np.inner(direct, mirror))
    for i, case in enumerate(cases, start=len(old)):
        if cropped[i] != (case["category"] == "fragment"):
            raise ValueError("unexpected clipping: " + case["png"])
        matrix[i, i] = -1
        neighbor = int(matrix[i].argmax())
        yield {
            "png": case["png"],
            "edge": cropped[i],
            "nearest": sources[neighbor].name,
            "similarity": round(float(matrix[i, neighbor]), 6),
        }


def lettering(folder):
    for case in references("fresh"):
        if case["category"] != "text":
            continue
        key = case["png"]

        def pixels(suffix, key=key):
            with Image.open(folder / (key + suffix)) as im:
                return np.asarray(im.convert("RGBA"), dtype=int)

        ink = pixels(".writing")[:, :, 3] > 128
        if not ink.any():
            raise ValueError("no inscription")
        overlap = round(float(np.mean((pixels(".object")[:, :, 3] > 128)[ink])), 4)
        contrast = np.abs(pixels("") - pixels(".base"))[:, :, :3].max(axis=2)
        yield {
            "png": key,
            "pixels": int(ink.sum()),
            "overlap": overlap,
            "median_delta": float(np.median(contrast[ink])),
        }


if __name__ == "__main__":
    prior, fresh = sys.argv[1:]
    records = lettering(Path(fresh)) if prior == "ink" else screen(Path(prior), Path(fresh))
    for record in records:
        print(json.dumps(record, separators=(",", ":")))
