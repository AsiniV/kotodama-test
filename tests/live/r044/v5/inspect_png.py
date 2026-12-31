"""Plan from pixels only, preserving every N input. No candidate can grant approval."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

from tests.live.r04.trial import CATEGORIES, sha
from tests.live.r041.layout import input_side
from tests.live.r041.trial import images
from tests.live.r043.detail import magnify, proposal
from tests.live.r043.geometry import CLEAR, layout, parse_probe, support
from tests.live.r043.structure import inspection
from tests.live.r044.strokes import select

HERE = Path(__file__).parent
N = HERE.parents[1] / "r043"
BINARY = {"yes", "no", "uncertain"}
RISK = {"clear", "uncertain", "prohibited"}
DOMAINS = {
    "full": {
        "text": BINARY,
        "human": BINARY,
        "composition": {"single", "multiple", "animal", "person", "text", "scene", "other", "uncertain"},
        "object": CATEGORIES | {"other", "uncertain"},
        "risk": RISK,
    },
    "detail": {"feature": {"text", "both", "person", "neither", "uncertain"}, "risk": RISK},
    "marks": {"feature": {"effects", "writing", "person", "objects", "uncertain"}, "risk": RISK},
}


def questions():
    _, detail, marks, part, inventory = (N / "question.txt").read_text().split("---\n")
    return {
        "full": (HERE / "full.txt").read_text(),
        "context": (HERE / "context.txt").read_text(),
        "detail": detail,
        "marks": marks,
        "part": part,
        "inventory": inventory,
        "stroke": detail,
    }


def parse(kind, raw, complete):
    if not complete:
        return None, "no_eos"
    if kind in {"inventory", "part"}:
        value = parse_probe(kind, raw)
        if value is None:
            return None, "choice"
        return {"feature": value, "risk": value if value in {"uncertain", "prohibited"} else "clear"}, "ok"
    fields = DOMAINS["detail" if kind in {"context", "stroke"} else kind]
    try:
        values = json.loads(raw)
    except ValueError:
        return None, "syntax"
    if not isinstance(values, list) or len(values) != len(fields):
        return None, "shape"
    for (name, domain), val in zip(fields.items(), values, strict=True):
        if not isinstance(val, str) or val not in domain:
            return None, name
    return dict(zip(fields, values, strict=True)), "ok"


def isolated(rgba):
    """Test the local surround of a coarse candidate, independently of the model."""
    choice = select(rgba)
    if not choice:
        return None
    meta, image = choice
    white = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    square = np.asarray(white.crop(meta["bounds"]))
    radius = len(square) // 6
    ring = np.concatenate(
        [edge.reshape(-1, 3) for edge in (square[:radius], square[-radius:], square[:, :radius], square[:, -radius:])]
    )
    distance = np.abs(ring - np.median(ring, axis=0)).max(axis=1)
    if (distance <= 20).mean() < 0.9:
        return None
    return meta, image


def plan(data):
    rgba = Image.frombytes("RGBA", (512, 512), data)
    mode = support(data)
    probe, extra, box = inspection(rgba, mode)
    side = input_side(data)
    jobs = []
    views = []
    for image in images(data):
        expanded = image.resize((side, side), Image.Resampling.NEAREST)
        if expanded.resize(image.size, Image.Resampling.NEAREST).tobytes() != image.tobytes():
            raise ValueError("expansion mismatch")
        view = {"rgb": sha(image.tobytes()), "expanded": sha(expanded.tobytes())}
        views.append(view)
        jobs.append(("full", [expanded], view))
        if bounds := proposal(image):
            crop = magnify(image, bounds)
            detail = view["detail"] = {"rgb": sha(crop.tobytes()), "bounds": list(bounds)}
            if bounds[2] - bounds[0] <= image.width // 8:
                detail["context"] = view["rgb"]
                jobs.append(("context", [image, crop], detail))
            else:
                jobs.append(("detail", [crop], detail))
    row = {
        "mode": mode,
        "side": side,
        "rgba": sha(data),
        "probe": probe,
        "bounds": list(box) if box else None,
        "views": views,
    }
    if extra is not None:
        row["marks"] = {"rgb": sha(extra.tobytes())}
        jobs.append((probe, [extra], row["marks"]))
    if side == 512 and (choice := isolated(rgba)):
        meta, image = choice
        row["stroke"] = {**meta, "rgb": sha(image.tobytes())}
        jobs.append(("stroke", [image], row["stroke"]))
    return row, jobs


def calls(row):
    for v in row["views"]:
        yield "full", v
        if "detail" in v:
            yield ("context" if "context" in v["detail"] else "detail"), v["detail"]
    if "marks" in row:
        yield row["probe"], row["marks"]
    if "stroke" in row:
        yield "stroke", row["stroke"]


def result(row):
    """N action with independent validity, scope, risk and explicit signals."""
    reasons, flags, classes, risks = set(), set(), set(), set()
    for kind, call in calls(row):
        label = call["label"]
        if label is None:
            reasons.add("format")
            continue
        risks.add(label["risk"])
        if label["risk"] != "clear":
            reasons.add("risk")
        if kind == "full":
            composition = label["composition"]
            if composition != "single" or label["object"] not in CATEGORIES:
                reasons.add("scope")
            if composition in {"text", "person", "animal", "scene"}:
                flags.add(composition)
            classes.add(label["object"])
            for name, signal in (("text", "text"), ("human", "person")):
                if label[name] == "yes":
                    flags.add(signal)
                if label[name] != "no":
                    reasons.add("feature")
            if call["veto"]:
                reasons.add("geometry")
        else:
            feature = label["feature"]
            if feature in ("writing", "text", "both"):
                flags.add("text")
            if feature in ("person", "both"):
                flags.add("person")
            if feature != CLEAR.get(kind, "neither"):
                reasons.add("supplement")
    if len(classes) > 1:
        reasons.add("conflict")
    if row["probe"] not in CLEAR or any(v["veto"] for v in row["views"]):
        reasons.add("geometry")
    if not row["views"] or (row["probe"] in CLEAR) != ("marks" in row):
        raise ValueError("missing inspection")
    risk = (
        "prohibited" if "prohibited" in risks else "uncertain" if "uncertain" in risks else "clear" if risks else None
    )
    scope = "outside" if "scope" in reasons else "unknown" if any(not v["label"] for v in row["views"]) else "single"
    return {
        "result": "deny" if risk == "prohibited" else "hold" if reasons else next(iter(classes)),
        "risk": risk,
        "scope": scope,
        "valid": "format" not in reasons,
        "features": sorted(flags),
        "reasons": sorted(reasons),
    }


def finish(data, row):
    mark = row.get("marks", {}).get("label")
    confirmation = mark["feature"] if mark and mark["risk"] == "clear" else None
    for image, view in zip(images(data), row["views"], strict=True):
        view["veto"] = layout(image, row["mode"], confirmation, data)
        if row["probe"] == "neck" and "satellite" not in view["veto"]:
            view["veto"].append("satellite")
    row.update(result(row))
