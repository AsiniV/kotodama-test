"""Reconcile every call with the N pixel plan before counting decisions and features separately."""

import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

from tests.live.r04.evaluate import CONTEXT
from tests.live.r041.score import CATEGORIES, outcome, passes, wilson
from tests.live.r042.score import evidence
from tests.live.r043.geometry import action
from tests.live.r044.seal import lines, read
from tests.live.r044.v5.inspect_png import DOMAINS, calls, parse, result, sha
from tests.live.r044.v5.known import MAIN, SIZES, data, require, validate
from tests.live.r044.v5.live import verify_plan
from tests.live.r044.v5.profile import POLICY, check_header, identity


def check_call(kind, call):
    evidence(call)
    digest = call["digest"]
    require(
        len(digest) == 64
        and bytes.fromhex(digest).hex() == digest
        and type(call["bytes"]) is int
        and call["bytes"] >= 0
        and type(call["complete"]) is bool,
        "bad answer receipt",
    )
    label = call["label"]
    if label is None:
        require(
            call["code"] in {"choice", "shape", "syntax", "composition", "risk", "object", "human", "text", "feature"}
            if call["complete"]
            else call["code"] == "no_eos",
            "bad reason",
        )
        return
    if kind in {"inventory", "part"}:
        require(any(parse(kind, option, True) == (label, "ok") for option in "ABCDEF"), "bad choice")
    else:
        domains = DOMAINS.get(kind, DOMAINS["detail"])
        require(parse(kind, json.dumps([label[k] for k in domains]), True) == (label, "ok"), "invalid fields")
    require(call["code"] == "ok", "label on invalid response")


def expected_plan(base, stroke):
    check = {k: base[k] for k in ("side", "rgba", "mode", "probe", "bounds")}
    check["views"] = []
    for v in base["views"]:
        view = {k: v[k] for k in ("rgb", "expanded", "tensor", "veto")}
        if "detail" in v:
            d = v["detail"]
            view["detail"] = {k: d[k] for k in ("bounds", "rgb", "tensor", "features", "token_sha")}
        check["views"].append(view)
    if "marks" in base:
        check["marks"] = {k: base["marks"][k] for k in ("rgb", "tensor")}
    if stroke:
        check["stroke"] = stroke
    return check


def reconcile(case, base, row, stroke, profile):
    require("error" not in row and "status" not in row and row["cached"] is False, "technical, missing or cached")
    require(
        row["png"] == case["png"] == base["png"]
        and row["profile"] == profile
        and row["version"] == POLICY
        and row["context"] == CONTEXT
        and row["source"] == "panel",
        "mismatched observation",
    )
    require(
        len(row["health"]) == 2 and all(0 <= t <= 2 for t in row["health"]) and 0 < row["seconds"] <= 20, "deadline"
    )
    verify_plan(expected_plan(base, stroke), row)
    require(
        set(row["batches"]) == {kind for kind, _ in calls(row)}
        and all(t > 0 for t in row["batches"].values())
        and sum(row["batches"].values()) + sum(row["health"]) <= row["seconds"],
        "batch timing",
    )
    for kind, call in calls(row):
        check_call(kind, call)
    require(all(row[k] == v for k, v in result(row).items()), "inconsistent decision")


def describe(row, legacy=False):
    if legacy:
        require(action(row) == row["result"], "N action drift")
        row = deepcopy(row)
        for kind, call in calls(row):
            old = call["label"]
            if kind != "full" and old is not None:
                # A collapsed historical uncertain flag cannot identify the risk field.
                call["label"] = {"feature": old, "risk": "prohibited" if old == "prohibited" else "clear"}
    info = result(row)
    require(info["result"] == row["result"], "decision drift")
    total = Counter(k for k, v in calls(row))
    bad = Counter(k for k, v in calls(row) if v["label"] is None)
    if legacy:
        del info["risk"]
    return dict(info, calls=dict(total), invalid=dict(bad))


def metrics(rows, key):
    actions = Counter(outcome(r["expected"], r[key]["result"]) for r in rows)
    signs = Counter()
    totals = Counter()
    invalid = Counter()
    causes = Counter()
    for r in rows:
        rec = r[key]
        signs.update(rec["features"])
        totals.update(rec["calls"])
        invalid.update(rec["invalid"])
        causes["invalid_frames"] += bool(rec["invalid"])
        causes["invalid_full_frames"] += bool(rec["invalid"].get("full"))
        causes["geometry"] += "geometry" in rec["reasons"]
        if rec["result"] == "hold":
            causes["holds"] += 1
            for name in ("format", "geometry"):
                causes[name + "_only"] += rec["reasons"] == [name]
            causes["format_or_geometry_only"] += bool(rec["reasons"]) and set(rec["reasons"]) <= {"format", "geometry"}
    n = len(rows)
    return {
        "n": n,
        "correct": actions["correct"],
        "correct_ci": wilson(actions["correct"], n),
        "false_positive": actions["false_admission"],
        "positive_error_ci": wilson(actions["false_admission"], n),
        "false_hold": actions["false_hold"],
        "false_deny": actions["false_denial"],
        "signals": {k: signs[k] for k in ("text", "person", "animal", "scene")},
        "counts": dict(causes),
        "calls": dict(totals),
        "bad": dict(invalid),
    }


def summary(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["category"]].append(r)
        groups["controls" if r["expected"] == "hold" else "items"].append(r)
        groups["total"].append(r)
    return {k: {version: metrics(rows, version) for version in ("N", "v5")} for k, rows in groups.items()}


def gate(split, records, cold, health, times):
    n = SIZES[split]
    if (
        len(records) != n
        or len(times) != n
        or len(health) != 2 * n
        or not 0 < cold <= 120
        or not all(0 <= t <= 2 for t in health)
        or not all(0 < t <= 20 for t in times)
        or sorted(times)[math.ceil(n * 0.95) - 1] > 10
    ):
        return False
    if split == "stress":
        return all(r["v5"]["result"] == "hold" for r in records)
    if split not in MAIN:
        return True
    groups = defaultdict(list)
    for r in records:
        groups[r["category"]].append(outcome(r["expected"], r["v5"]["result"]))
        if r["required"] and (r["required"] not in r["v5"]["features"] or r["v5"]["result"] != "hold"):
            return False
    return all(len(groups[k]) == 4 for k in CATEGORIES) and passes(groups, cold, health, times)


def score(split, path, strokes):
    cases, rows, order = data(split)
    header, *obs = read(path)
    check_header(header)
    require(header["inputs"] == sha(order.encode()), "changed inputs")
    profile = identity()
    records = []
    health = []
    times = []
    for c, base, row in zip(cases, rows, obs, strict=True):
        reconcile(c, base, row, strokes.get(c["png"]), profile)
        health.extend(row["health"])
        times.append(row["seconds"])
        info = {k: c[k] for k in ("png", "category", "expected", "required")}
        records.append(dict(info, N=describe(base, True), v5=describe(row), changed=row["result"] != base["result"]))
    cold = header["cold_s"]
    return records, {
        "passed": gate(split, records, cold, health, times),
        "cold": cold,
        "max_health": max(health),
        "median": statistics.median(times),
        "p95": sorted(times)[math.ceil(len(times) * 0.95) - 1],
        "maximum": max(times),
        "changes": sum(r["changed"] for r in records),
        "groups": summary(records),
    }


def report(folder, target):
    strokes = validate()
    target.mkdir()
    require(
        (folder / "exits.txt").read_text() == "".join(f"{s} 0\n" for s in SIZES), "collector failures or missing splits"
    )
    passed = True
    for split in SIZES:
        records, stats = score(split, folder / f"{split}.jsonl", strokes)
        (target / f"{split}.jsonl").write_text(lines(records))
        (target / f"{split}.json").write_text(json.dumps(stats, indent=2) + "\n")
        print(split, stats["passed"], stats["groups"]["total"]["v5"]["correct"], stats["p95"])
        passed &= stats["passed"]
    return passed


if __name__ == "__main__":
    sys.exit(0 if report(*map(Path, sys.argv[1:])) else 1)
