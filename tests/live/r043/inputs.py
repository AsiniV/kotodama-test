"""Immutable reference side of the experiment. No worker imports this module."""

import json
import sys
from pathlib import Path

from PIL import Image

from tests.live.r041.layout import input_side, inspect_layout
from tests.live.r042 import score as previous
from tests.live.r042.score import read, sha
from tests.live.r042.trial import images
from tests.live.r043.detail import magnify, proposal
from tests.live.r043.geometry import layout, support
from tests.live.r043.structure import inspection

HERE = previous.HERE.with_name("r043")
FIXED = {
    "first": ("g-first", "dff028aada0bab085d3fdd1634243f51615e1de4c81120a23700662a582a9796"),
    "second": ("g-second", "f87944e0290e0f32b6400848a328f32c280a44620a5664c2e237891dc602d323"),
    "third": ("fresh", "4c96e07da20bbb810e65f43667bbf9d929dcf7bb9fbf4c4b70e711bdba5cb0b7"),
    "stress": ("g-stress", "6f9b2df0320a3f62c536af001ea7a632579bcc96146434d0240c75fec5abfdfe"),
    "contrasts": ("dev-g", "5e08e4aff0d45a0dd29c63ebaed19e690159b5829f0da32beb8b99427f3640d6"),
}


def prior(split):
    name, digest = FIXED[split]
    path = previous.HERE / (name + ".jsonl")
    if sha(path.read_bytes()) != digest:
        raise ValueError("v3 observations changed")
    _, *old = read(path)
    if split == "contrasts":
        source = previous.HERE / "contrasts.jsonl"
        if sha(source.read_bytes()) != "17dace84e95a8f35eac6b877f174fa8f82c89da4af9243b574fcb84acfec0366":
            raise ValueError("contrast references changed")
        cases = read(source)
        by_digest = {r["png"]: r for r in old}
        old = [by_digest[c["png"]] for c in cases]
        for c, r in zip(cases, old, strict=True):
            c.update(rgba=r["rgba"], rgb=[v["rgb"] for v in r["views"]])
    else:
        if (
            split == "third"
            and sha((previous.HERE / "reference.jsonl").read_bytes())
            != "52ae8d050cee79383006040cf0f7a8a6a1555cc368d9d5e3add02860da05c24a"
        ):
            raise ValueError("v3 references changed")
        cases = previous.references("fresh" if split == "third" else split)
    for c, r in zip(cases, old, strict=True):
        previous.verify(c, r)
    return cases, old


def references(split):
    if split in FIXED:
        return prior(split)[0]
    if split != "fresh":
        raise ValueError("unknown split")
    cases = read(HERE / "reference.jsonl")
    separate(cases)
    return cases


def separate(cases):
    previous.validate(cases, "independent")
    previous.separate(cases)
    known = prior("third")[0] + prior("contrasts")[0] + read(HERE / "development.jsonl")
    families = {f for r in known for f in r.get("families", ())}
    hashes = {h for r in known for h in (r["png"], r.get("rgba"), *r.get("rgb", ()))}
    if len(cases) != 66:
        raise ValueError("incorrect independent size")
    for item in cases:
        if families.intersection(item["families"]) or hashes.intersection((item["png"], item["rgba"], *item["rgb"])):
            raise ValueError("development overlap")
    for group in {r["category"] for r in cases}:
        part = [c for c in cases if c["category"] == group]
        if any(2 * sum(c[k] for c in part) != len(part) for k in ("low", "alpha")):
            raise ValueError("unbalanced styles")


def audit(folder, c):
    path = folder / c["png"]
    if sha(path.read_bytes()) != c["png"]:
        raise ValueError("PNG mismatch")
    with Image.open(path, formats=["PNG"]) as source:
        if source.size != (512, 512) or source.is_animated:
            raise ValueError("unexpected source")
        im = source.convert("RGBA")
    data = im.tobytes()
    views = list(images(data))
    if sha(data) != c["rgba"] or [sha(v.tobytes()) for v in views] != c["rgb"]:
        raise ValueError("reference mismatch")
    mode = support(data)
    side = input_side(data)
    row = {"png": c["png"], "mode": mode, "side": side, "views": []}
    probe, extra, box = inspection(im, mode)
    row.update(probe=probe, bounds=box)
    if extra is not None:
        row["marks"] = sha(extra.tobytes())
    for image in views:
        zoom = image.resize((side, side), Image.Resampling.NEAREST)
        check = {
            "expanded": sha(zoom.tobytes()),
            "original": inspect_layout(image),
            "veto": layout(image, mode, None, data),
        }
        if probe == "neck" and "satellite" not in check["veto"]:
            check["veto"].append("satellite")
        if mode == "scattered":
            check["effects"] = layout(image, mode, "effects", data)
        if bounds := proposal(image):
            check.update(bounds=bounds, detail=sha(magnify(image, bounds).tobytes()))
        row["views"].append(check)
    return row


if __name__ == "__main__":
    for case in references(sys.argv[1]):
        print(json.dumps(audit(Path(sys.argv[2]), case), separators=(",", ":")))
