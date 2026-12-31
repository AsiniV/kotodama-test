"""Evaluation side only. Pin the original partitions, N observations and all input plans."""

import json
import sys
from pathlib import Path

from PIL import Image

from tests.live.r042.score import baseline
from tests.live.r043.inputs import HERE as OLD
from tests.live.r043.inputs import prior, read, references
from tests.live.r044.check import FROZEN, OUT, N, require
from tests.live.r044.seal import lines
from tests.live.r044.v5.inspect_png import HERE, isolated, sha
from tests.live.r044.v5.profile import LOCK, identity, stamp

MAIN = ("first", "second", "third", "fourth")
AUX = ("stress", "contrasts", "development", "historical", "design", "transfer")
SIZES = dict(zip(MAIN + AUX, [66] * 4 + [12, 12, 14, 20, 24, 24], strict=True))


def data(split):
    if split in ("design", "transfer", "historical"):
        cases = [c for c in read(FROZEN / "reference.jsonl") if c["split"] == split]
        info, *obs = read(OUT / "observations" / f"{split}.jsonl")
        header, rows = info["base"], [x["base"] for x in obs]
    else:
        former = "fresh" if split == "fourth" else split
        cases = read(OLD / "development.jsonl") if split == "development" else references(former)
        header, *rows = read(OLD / ("fresh.jsonl" if split == "fourth" else f"n-{split}.jsonl"))
    order = "".join(c["png"] + "\n" for c in cases)
    require(header["profile"] == N and len(cases) == SIZES[split], "wrong N or size")
    require(len({c["png"] for c in cases}) == len(cases), "duplicate")
    if "inputs" in header:
        require(header["inputs"] == sha(order.encode()), "wrong baseline order")
    history = {"second": lambda: baseline("second")[1], "third": lambda: prior("third")[1]}
    previous = history[split]() if split in history else rows
    for case, base, old in zip(cases, rows, previous, strict=True):
        require(case["png"] == base["png"] == old["png"] and base["cached"] is False, "N mismatch")
        if split == "development":
            case.update(rgba=base["rgba"], rgb=[v["rgb"] for v in base["views"]])
        require(case["rgba"] == base["rgba"] and case["rgb"] == [v["rgb"] for v in base["views"]], "view drift")
        case["required"] = (
            case["category"] if (split in history and case["expected"] == "hold" and old["result"] != "hold") else None
        )
    return cases, rows, order


def descriptor():
    evaluation = [
        HERE / "known.py",
        HERE / "score.py",
        HERE.parents[1] / "r041/score.py",
        HERE.parents[1] / "r042/score.py",
        HERE.parents[1] / "r043/inputs.py",
    ]
    profiles = {}
    for split in SIZES:
        cases, rows, order = data(split)
        profiles[split] = {
            "cases": sha(lines(cases).encode()),
            "N": sha(lines(rows).encode()),
            "order": sha(order.encode()),
        }
    return {
        "profile": identity(),
        "stamp": stamp(),
        "evaluation": {str(p.relative_to(HERE.parents[1])): sha(p.read_bytes()) for p in evaluation},
        "data": profiles,
    }


def freeze(folder, target):
    target.mkdir()
    lock = descriptor()
    strokes = {}
    seen = set()
    for split in SIZES:
        cases, rows, order = data(split)
        (target / f"{split}.sha256").write_text(order)
        for c, r in zip(cases, rows, strict=True):
            key = c["png"]
            if split in MAIN:
                require(key not in seen, "overlap")
                seen.add(key)
            path = folder / key
            require(sha(path.read_bytes()) == key, "wrong PNG")
            with Image.open(path, formats=["PNG"]) as source:
                image = source.convert("RGBA")
            require(sha(image.tobytes()) == c["rgba"], "wrong RGBA")
            if r["side"] == 512 and (choice := isolated(image)):
                meta, extra = choice
                strokes[key] = dict(meta, rgb=sha(extra.tobytes()))
    require(len(seen) == 264, "wrong total")
    lock["strokes"] = strokes
    (target / "lock.json").write_text(json.dumps(lock, sort_keys=True, indent=2) + "\n")


def validate():
    locked = json.loads((LOCK / "lock.json").read_text())
    strokes = locked.pop("strokes")
    require(locked == descriptor(), "changed candidate, inputs or evaluator")
    for split, metadata in locked["data"].items():
        require(sha((LOCK / f"{split}.sha256").read_bytes()) == metadata["order"], "order changed")
    return strokes


if __name__ == "__main__":
    freeze(*map(Path, sys.argv[1:]))
