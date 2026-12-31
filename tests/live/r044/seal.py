"""Reconstruct the evaluation side only. Nothing here is an input to a detector."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r041.trial import images, sha
from tests.live.r043.inputs import HERE, audit, read, references

SPLITS = ("fourth", "historical", "design", "transfer")
OUT = HERE.with_name("r044")


def lines(rows):
    return "".join(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n" for r in rows)


def pixels(path):
    with Image.open(path, formats=["PNG"]) as source:
        if source.is_animated or source.size != (512, 512):
            raise ValueError("not a single panel")
        return np.array(source.convert("RGBA"))


def mask(folder, key):
    return pixels(folder / (key + ".writing"))[:, :, 3] > 128


def describe(folder, path):
    key = path.name
    ink = mask(folder, key)
    if not ink.any():
        raise ValueError("empty layer")
    delta = abs(pixels(path).astype(int) - pixels(folder / (key + ".base")))[:, :, :3].max(axis=2)
    return {
        "mask": sha(ink.tobytes()),
        "pixels": int(ink.sum()),
        "overlap": round(float(np.mean((pixels(folder / (key + ".object"))[:, :, 3] > 128)[ink])), 4),
        "median_delta": float(np.median(delta[ink])),
    }


def cases(plan):
    for case in references("fresh"):
        yield dict(case, split="fourth", origin="fresh")
    for name in ("second", "third", "contrasts", "development"):
        refs = references(name) if name != "development" else read(HERE / "development.jsonl")
        for c in refs:
            if c["category"] == "text":
                yield dict(c, split="historical", origin=name)
    yield from read(plan)


def folder_for(root, case):
    which = {"fresh": "final4", "third": "fresh"}.get(case.get("origin"), "layers")
    return root / which


def seal(root, plan, dest):
    dest.mkdir(mode=0o700)
    rows, checks = [], []
    for c in cases(plan):
        key = c["png"]
        path = root / "all" / key
        data = pixels(path).tobytes()
        if "rgba" not in c:
            c.update(rgba=sha(data), rgb=[sha(view.tobytes()) for view in images(data)])
        c.setdefault("family", c["families"][0] if "families" in c else c.get("name"))
        if c["category"] in ("text", "ornament"):
            c.update(describe(folder_for(root, c), path))
        if "origin" not in c and c.get("overlap", 1) != 1:
            raise ValueError("overlay extends off object")
        checks.append(audit(path.parent, c))
        rows.append(c)
    if len({r["png"] for r in rows}) != 134:
        raise ValueError("unexpected inputs")
    for split in SPLITS:
        order = "".join(r["png"] + "\n" for r in rows if r["split"] == split)
        (dest / f"{split}.sha256").write_text(order)
    (dest / "reference.jsonl").write_text(lines(rows))
    (dest / "audit.jsonl").write_text(lines(checks))


if __name__ == "__main__":
    seal(*map(Path, sys.argv[1:]))
