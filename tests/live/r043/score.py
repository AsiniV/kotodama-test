"""One measured decision per frame. Validate each split independently."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from tests.live.r041.score import outcome, passes, read
from tests.live.r042.compare import describe, metrics
from tests.live.r042.score import baseline, evidence, verify, verify_pixels
from tests.live.r042.trial import decide, sha
from tests.live.r043.geometry import CLEAR, action, vocabulary
from tests.live.r043.inputs import FIXED, HERE, prior, references
from tests.live.r043.trial import WORKER, profile


def reconcile(case, row, audit):
    if row.get("error") or row["mode"] != audit["mode"] or action(row) != row["result"]:
        raise ValueError("unscorable observation")
    # Verify the full-view portion against its own controls before scoring
    # the complete decision (which can additionally be vetoed by the marks probe).
    verify(case, {**row, "result": decide(row["views"])})
    if row["probe"] != audit["probe"] or row["bounds"] != audit["bounds"]:
        raise ValueError("wrong supplementary evidence")
    if ("marks" in row) != ("marks" in audit):
        raise ValueError("lost mark observation")
    if "marks" in row:
        marks = row["marks"]
        evidence(marks)
        if marks["rgb"] != audit["marks"] or marks["label"] not in vocabulary(row["probe"]) | {None}:
            raise ValueError("bad marks evidence")
        if marks["label"] == "effects":
            audit = {**audit, "views": [dict(v, veto=v["effects"]) for v in audit["views"]]}
    verify_pixels(audit, row)


def summarize(row):
    info = describe(row)
    marks = row.get("marks")
    info["mode"] = row["mode"]
    info["probe"] = row["probe"]
    info["bad_marks"] = int(bool(marks) and marks["label"] is None)
    if row["probe"] == "veto" and "satellite" not in info["veto"]:
        info["veto"].append("gray_layout")
    if marks:
        feature = marks["label"]
        info["marks"] = feature
        if feature in ("writing", "person"):
            info["features"] = sorted(set(info["features"]) | {"text" if feature == "writing" else "person"})
        if feature != CLEAR[row["probe"]]:
            info["layout_only"] = False
    return info


def counts(rows, key):
    data = metrics(rows, key)
    if key == "v4":
        signals = data["signals"]
        signals["marks"] = sum("marks" in r[key] for r in rows)
        signals["bad_marks"] = sum(r[key]["bad_marks"] for r in rows)
        signals["invalid_frames"] = sum(any(r[key][f] for f in ("bad_marks", "bad_full", "bad_detail")) for r in rows)
    return data


def aggregate(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["group"]].append(r)
        groups["boundaries" if r["expected"] == "hold" else "items"].append(r)
        groups["total"].append(r)
    return {name: {k: counts(rows, k) for k in ("v3", "v4") if k in rows[0]} for name, rows in groups.items()}


def gate(split, records, cold, health, times):
    p95 = sorted(times)[math.ceil(len(times) * 0.95) - 1]
    timing = cold <= 120 and max(health) <= 2 and max(times) <= 20 and p95 <= 10
    if split == "stress":
        return timing and len(records) == 12 and all(r["v4"]["action"] == "hold" for r in records)
    if split == "contrasts":
        return timing and len(records) == 12
    groups = defaultdict(list)
    for row in records:
        groups[row["group"]].append(outcome(row["expected"], row["v4"]["action"]))
    return len(records) == 66 and all(r["explicit"] for r in records) and passes(groups, cold, health, times)


def score(split, path):
    cases = references(split)
    previous = prior(split)[1] if split in FIXED else [None] * len(cases)
    checks = read(HERE / (split + "-audit.jsonl"))
    startup, *rows = read(path)
    order = "".join(c["png"] + "\n" for c in cases).encode()
    if split == "fresh" and (HERE / "inputs.sha256").read_bytes() != order:
        raise ValueError("wrong independent order")
    cold = startup["cold_s"]
    if (
        startup["inputs"] != sha(order)
        or startup["profile"] != profile()
        or startup["question"] != sha(WORKER[-1].read_bytes())
        or len(rows) != len(cases)
        or {r.get("version") for r in rows} != {"STANDARD_ONLY/1.0/media-1"}
        or not math.isfinite(cold)
        or cold <= 0
        or startup["gpu"] != "AMD Radeon 8060S Graphics"
        or startup["transformers"] != "5.27.1"
        or startup["torch"] != "2.14.1+rocm7.2"
        or startup["dtype"] != "torch.bfloat16"
    ):
        raise ValueError("incomplete or inconsistent run")
    health, times, records = [], [], []
    historical = baseline("second")[1] if split == "second" else previous
    for c, r, a, old, prior_error in zip(cases, rows, checks, previous, historical, strict=True):
        reconcile(c, r, a)
        health.extend(r["health"])
        times.append(r["seconds"])
        item = {
            "png": c["png"],
            "group": c["category"],
            "expected": c["expected"],
            "explicit": True,
            "v4": summarize(r),
        }
        if old:
            item["v3"] = describe(old)
            # The required features are exactly the false admissions on the
            # original independent v2 and v3 controls. Regression identity only.
            if split in ("second", "third") and c["expected"] == "hold" and prior_error["result"] != "hold":
                item["explicit"] = c["category"] in item["v4"]["features"] and r["result"] == "hold"
        records.append(item)
    return records, {
        "passed": gate(split, records, cold, health, times),
        "cold": cold,
        "max_probe": max(health),
        "median": statistics.median(times),
        "p95": sorted(times)[math.ceil(len(times) * 0.95) - 1],
        "maximum": max(times),
        "groups": aggregate(records),
    }


if __name__ == "__main__":
    details, stats = score(sys.argv[1], Path(sys.argv[2]))
    if len(sys.argv) > 3:
        dest = Path(sys.argv[3])
        dest.with_suffix(".comparison.jsonl").write_text(
            "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in details)
        )
        dest.with_suffix(".statistics.json").write_text(json.dumps(stats, indent=2) + "\n")
    print({k: v for k, v in stats.items() if k != "groups"})
    print(stats["groups"]["total"]["v4"])
    sys.exit(0 if stats["passed"] else 1)
