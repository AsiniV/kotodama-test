"""Pre-inference audit of raster reuse. Complements, never replaces, source-family review."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r04.evaluate import LABELS
from tests.live.r041.score import read
from tests.live.r042.separation import signatures
from tests.live.r043.inputs import FIXED, HERE, prior, references


def screen(known, new):
    # All originals and all known experiments including secondary artwork.
    old = [c for c in read(LABELS) if c["split"] == "pilot"]
    old.extend(c for split in FIXED for c in prior(split)[0])
    old.extend(read(HERE / "development.jsonl"))
    if len({c["png"] for c in old}) != 242:
        raise ValueError("incomplete exclusion list")
    cases = references("fresh")
    sources = [known / r["png"] for r in old] + [new / r["png"] for r in cases]
    direct, mirror, cropped = zip(*(signatures(path) for path in sources), strict=True)
    matrix = np.maximum(np.inner(direct, direct), np.inner(direct, mirror))
    for i, case in enumerate(cases, start=len(old)):
        if cropped[i] != (case["category"] == "fragment"):
            raise ValueError("unexpected clipping: " + case["png"])
        matrix[i, i] = -1
        neighbor = int(matrix[i].argmax())
        outside = int(matrix[i, : len(old)].argmax())
        yield {
            "png": case["png"],
            "nearest_prior": sources[outside].name,
            "prior_similarity": round(float(matrix[i, outside]), 6),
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
    previous, fresh = sys.argv[1:]
    records = lettering(Path(fresh)) if previous == "ink" else screen(Path(previous), Path(fresh))
    for record in records:
        print(json.dumps(record, separators=(",", ":")))
