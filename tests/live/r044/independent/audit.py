"""Rebuild exclusion list and freeze independent references, pixels and call plans on CPU."""

import sys
from pathlib import Path

import numpy as np

from tests.live.r04.evaluate import LABELS
from tests.live.r041.score import OLD
from tests.live.r042.separation import signatures
from tests.live.r043.inputs import audit, separate
from tests.live.r044.render import FAMILIES
from tests.live.r044.seal import describe, lines, read
from tests.live.r044.v5.inspect_png import plan, sha
from tests.live.r044.v5.known import SIZES, data, require, validate
from tests.live.r044.v5.live import decode
from tests.live.r044.v5.profile import LOCK, identity

OUT = LOCK.parent / "independent"
PROFILE = "d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee"
MANIFEST = "733075ad4191f571026c435da3b0fb11db62d12a8a845dd1337f78d90e10ae07"


def candidate():
    require(sha((LOCK / "lock.json").read_bytes()) == MANIFEST and identity() == PROFILE, "different v5")
    validate()


def exclude(cases):
    separate(cases)
    old = {}
    families = {"lettering " + mark for *_, marks in FAMILIES for mark in marks}
    # V1, stress and contrasts reuse named sources covered by separate(), including secondary layers.
    for ref, row in zip(read(LABELS), read(OLD)[1:], strict=True):
        if ref["split"] == "pilot":
            require(row["png"] == ref["png"], "pilot order")
            old[ref["png"]] = dict(ref, rgba=row["rgba"], rgb=[v["rgb"] for v in row["views"]])
    for split in SIZES:
        for case in data(split)[0]:
            old[case["png"]] = case
            families.update(case.get("families", ()))
            families.add(case.get("name", case.get("family")))
    require(len(old) == 356, "incomplete exclusion list")
    digests = {h for r in old.values() for h in (r["png"], r["rgba"], *r["rgb"])}
    for c in cases:
        require(not families.intersection(c["families"]), "reused layer")
        require(not digests.intersection([c["png"], c["rgba"], *c["rgb"]]), "reused pixels")
        require(len(c["rgb"]) == (3 if c["alpha"] else 1), "view count")
    return sorted(old)


def screen(known, folder, keys, cases):
    sources = [known / k for k in keys] + [folder / c["png"] for c in cases]
    direct, mirror, cropped = zip(*(signatures(path) for path in sources), strict=True)
    plain = np.inner(direct, direct)
    flipped = np.inner(direct, mirror)
    matrix = np.maximum(plain, flipped)
    for i, c in enumerate(cases, start=len(keys)):
        require(cropped[i] == (c["category"] == "fragment"), "unplanned clipping")
        matrix[i, i] = -1
        row = {"png": c["png"], "edge": cropped[i]}
        for name, section in (("prior", slice(0, len(keys))), ("within", slice(len(keys), None))):
            j = section.start + int(matrix[i, section].argmax())
            row[name] = {
                "png": sources[j].name,
                "similarity": round(float(matrix[i, j]), 6),
                "mirror": bool(flipped[i, j] > plain[i, j]),
            }
        yield row


def freeze(known, folder, reference, dest):
    candidate()
    cases = read(reference)
    keys = exclude(cases)
    plans = []
    ink = []
    nearby = list(screen(known, folder, keys, cases))
    for c in cases:
        k = c["png"]
        raw = decode(folder, k)
        inspected, _ = plan(raw)
        require(c["rgba"] == inspected["rgba"] and c["rgb"] == [v["rgb"] for v in inspected["views"]], "view mismatch")
        require(c["low"] == (inspected["side"] == 512), "resolution mismatch")
        geometry = audit(folder, c)
        require(geometry["mode"] != "scattered", "needs both effects branches")
        for view, check in zip(inspected["views"], geometry["views"], strict=True):
            view["veto"] = check["veto"]
        plans.append(dict(png=k, **inspected))
        if c["category"] == "text":
            details = describe(folder, folder / k)
            require(details["overlap"] == 1 and details["median_delta"] > 0, "missing or displaced ink")
            ink.append(dict(png=k, **details))
    dest.mkdir()
    for name, rows in (("reference", cases), ("plans", plans), ("ink", ink), ("nearest", nearby)):
        (dest / f"{name}.jsonl").write_text(lines(rows))
    (dest / "inputs.sha256").write_text("".join(c["png"] + "\n" for c in cases))
    (dest / "excluded.sha256").write_text("".join(k + "\n" for k in keys))


if __name__ == "__main__":
    freeze(*map(Path, sys.argv[1:]))
