"""Frame-level comparison and stratified diagnostics, never imported by the worker."""

import json
import sys
from collections import Counter
from pathlib import Path

from tests.live.r04.trial import classify
from tests.live.r042.score import BASELINES, CATEGORIES, baseline, outcome, read, references, signs, wilson


def describe(row, old=False):
    views = row["views"]
    extra = [v["detail"] for v in views if "detail" in v]
    flags = {v["label"]["composition"] for v in views if v["label"]} & {"text", "person"} if old else signs(row)
    veto = sorted({reason for v in views for reason in v["veto"]})
    before_layout = classify(views)
    if not old and (
        flags
        or any(v["label"] and "uncertain" in (v["label"]["text"], v["label"]["human"]) for v in views)
        or any(d["label"] != "neither" for d in extra)
    ):
        before_layout = "hold"
    return {
        "action": row["result"],
        "features": sorted(flags),
        "veto": veto,
        "layout_only": bool(veto and before_layout in CATEGORIES and row["result"] == "hold"),
        "bad_full": sum(v["label"] is None for v in views),
        "bad_detail": sum(d["label"] is None for d in extra),
        "full": len(views),
        "detail": len(extra),
    }


def compare(split, path):
    cases = references(split)
    previous = baseline(split)[1] if split in BASELINES else [None] * len(cases)
    for c, h, row in zip(cases, previous, read(path)[1:], strict=True):
        if row.get("error") or c["png"] != row["png"]:
            raise ValueError("failed or mismatched observation")
        record = {"split": split, "png": c["png"], "group": c["category"], "expected": c["expected"]}
        if h:
            record["H"] = describe(h, True)
        record["v3"] = describe(row)
        yield record


def metrics(records, key):
    """Report feature presence separately from the end decision. Intervals use frames."""
    decisions = Counter()
    signals = Counter()
    for r in records:
        x = r[key]
        decisions[outcome(r["expected"], x["action"])] += 1
        signals.update(x["features"])
        signals.update({k: x[k] for k in ("full", "detail", "bad_full", "bad_detail", "layout_only")})
        signals["invalid_frames"] += bool(x["bad_full"] or x["bad_detail"])
        signals["geometry"] += bool(x["veto"])
        signals["holds"] += x["action"] == "hold"
    n = len(records)
    return {
        "n": n,
        "outcome": dict(decisions),
        "signals": dict(signals),
        "correct_ci": wilson(decisions["correct"], n),
        "admission_ci": wilson(decisions["false_admission"], n),
        "text_ci": wilson(signals["text"], n),
        "person_ci": wilson(signals["person"], n),
    }


def summary(records):
    groups = sorted({r["group"] for r in records})
    for k in groups + ["items", "boundaries", "total"]:
        subset = [
            r
            for r in records
            if r["group"] == k
            or k == "total"
            or (k == "items" and r["expected"] in CATEGORIES)
            or (k == "boundaries" and r["expected"] == "hold")
        ]
        if subset:
            yield {
                "split": records[0]["split"],
                "group": k,
                **{key: metrics(subset, key) for key in ("H", "v3") if key in subset[0]},
            }


if __name__ == "__main__":
    data = list(compare(sys.argv[1], Path(sys.argv[2])))
    for item in summary(data) if sys.argv[3:] == ["--summary"] else data:
        print(json.dumps(item, separators=(",", ":")))
