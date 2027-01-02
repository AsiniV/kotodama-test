"""Fix the regression slice and controls before comparing detector outputs."""

import sys
from pathlib import Path

from tests.live.r044.independent.audit import OUT as FIFTH
from tests.live.r044.independent.score import references
from tests.live.r044.seal import lines, read, sha
from tests.live.r044.v5.known import LOCK, SIZES, require

OUT = LOCK.parents[1] / "r045"
FROZEN = OUT / "pairs"


def regression():
    # Keep every N-only and v5-only geometric hold, even outside the main sets.
    # Fifth has no old N. Cover every geometric veto and every held item there.
    for split in SIZES:
        comparisons = read(LOCK / "results" / f"{split}.jsonl")
        rows = read(LOCK / "observations" / f"{split}.jsonl")[1:]
        for c, r in zip(comparisons, rows, strict=True):
            require(r["png"] == c["png"], "order")
            if r["probe"] == "neck" or any(c[k]["reasons"] == ["geometry"] for k in ("N", "v5")):
                yield split, c["png"]
    cases, _ = references()
    for c, r in zip(cases, read(FIFTH / "run/receipts.jsonl")[1:], strict=True):
        require(r["png"] == c["png"], "fifth order")
        if "geometry" in r["reasons"] or (c["expected"] != "hold" and r["result"] == "hold"):
            yield "fifth", c["png"]


def prepare(root, target):
    cases = read(root / "pairs.jsonl")
    prior = list(regression())
    pairs = [r["png"] for r in cases]
    require(len(pairs) == len(set(pairs)) == 76, "pair count")
    inputs = root / "inputs"
    inputs.mkdir(mode=0o700)
    target.mkdir()
    (target / "reference.jsonl").write_text(lines(cases))
    (target / "regression.jsonl").write_text(lines({"split": s, "png": k} for s, k in prior))
    for split, key in prior + [("pairs", k) for k in pairs]:
        path = root / {"fifth": "set5", "pairs": "pairs"}.get(split, "all") / key
        require(sha(path.read_bytes()) == key, "wrong input")
        (inputs / key).hardlink_to(path)
    for version, order in (("N", [k for s, k in prior if s == "fifth"]), ("local", [k for _, k in prior])):
        (target / (version + ".sha256")).write_text("".join(k + "\n" for k in order + pairs))


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
