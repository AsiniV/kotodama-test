"""Recompute all historical plans, attribute components to masks only after pixel planning."""

import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r041.layout import areas, inspect_layout
from tests.live.r041.trial import images
from tests.live.r043.inputs import audit
from tests.live.r044.seal import lines, read, sha
from tests.live.r044.v5.inspect_png import finish, plan
from tests.live.r044.v5.live import decode, verify_plan
from tests.live.r045.geometry import components, erode, inspect, inventory
from tests.live.r045.pairs import masks
from tests.live.r045.selection import FIFTH, FROZEN, LOCK, SIZES, require


def known(split):
    path = FIFTH / "run/receipts.jsonl" if split == "fifth" else LOCK / "observations" / f"{split}.jsonl"
    return read(path)[1:]


def screen(root, keys):
    """Check all rows, even those excluded from live measurement (including repeated historical cases)."""
    for split in (*SIZES, "fifth"):
        folder = root / ("set5" if split == "fifth" else "all")
        for r in known(split):
            key = r["png"]
            raw = decode(folder, key)
            expected, _ = plan(raw)
            verify_plan(expected, r)
            check = deepcopy(r)
            finish(raw, check)
            require(check == r, "original veto or decision drift")
            trace = inspect(raw, r["probe"])
            require("proof" not in trace or key in keys, "missing live coverage")
            yield {"split": split, "png": key, "probe": r["probe"], "proof": trace.get("proof")}


def isolated(mask, floor):
    labels, order = components(mask)
    sizes = areas(mask)
    require([int((labels == k).sum()) for k in order] == sizes, "component disagreement")
    return np.isin(labels, [k for k, n in zip(order[1:], sizes[1:], strict=True) if n >= floor])


def attribution(raw, row, primary, secondary):
    """A neck veto refers to eroded centres. Contrast vetoes refer to original foreground."""

    def measure(region):
        return {
            "area": int(region.sum()),
            "overlay": int((region & secondary).sum()),
            "primary_only": int((region & primary & ~secondary).sum()),
        }

    rgb_checks = []
    for image in [*images(raw), inventory(raw)]:
        rgb = np.asarray(image, dtype=np.int16)
        border = np.concatenate([rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]])
        d = abs(rgb - np.median(border, axis=0)).max(axis=2)
        veto = inspect_layout(image)
        entry = {"areas": [areas(d > t) for t in (10, 20, 40)], "raw": veto}
        if "satellite" in veto or "cluster" in veto:
            entry["isolated"] = measure(isolated(d > 20, 64 if "cluster" in veto else 768))
        rgb_checks.append(entry)
    item = {"full": rgb_checks[:-1], "grey": rgb_checks[-1]}
    if row["probe"] == "neck":
        alpha = np.asarray(Image.frombytes("RGBA", (512, 512), raw))[:, :, 3]
        for width in (3, 7):
            separated = isolated(erode(alpha > 127, width), 768)
            if separated.any():
                item["neck"] = {"width": width, **measure(separated)}
                break
        require("neck" in item, "lost neck")
    return item


def measure(root, paired):
    for key in (FROZEN / "local.sha256").read_text().splitlines():
        raw = decode(root / "inputs", key)
        expected, _ = plan(raw)
        trace = inspect(raw, expected["probe"])
        rgbs = [v["rgb"] for v in expected["views"]]
        old = audit(root / "inputs", {"png": key, "rgba": expected["rgba"], "rgb": rgbs})
        item = {"png": key, "plan": expected, "N": old, "geometry": trace}
        if "proof" in trace:
            item["review"] = sha(inventory(raw).tobytes())
        if key in paired:
            primary, secondary = masks(root / "pairs", key)
            require([sha(m.tobytes()) for m in (primary, secondary)] == paired[key]["masks"], "mask drift")
            item["coverage"] = attribution(raw, expected, primary, secondary)
        yield item


def report(root, dest):
    dest.mkdir()
    paired = {r["png"]: r for r in read(FROZEN / "reference.jsonl")}
    checks = list(measure(root, paired))
    (dest / "plans.jsonl").write_text(lines(checks))
    (dest / "screen.jsonl").write_text(lines(screen(root, {c["png"] for c in checks})))


if __name__ == "__main__":
    report(*map(Path, sys.argv[1:]))
