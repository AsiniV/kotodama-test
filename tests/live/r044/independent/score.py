"""One independent denominator. Offline replay consumes the whole collector ledger."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from tests.live.r04.evaluate import CONTEXT
from tests.live.r041.score import CATEGORIES, outcome, passes, wilson
from tests.live.r044.independent.audit import OUT, PROFILE, candidate, exclude
from tests.live.r044.seal import lines, read
from tests.live.r044.v5.inspect_png import calls, result, sha
from tests.live.r044.v5.known import require
from tests.live.r044.v5.live import verify_plan
from tests.live.r044.v5.profile import POLICY, check_header
from tests.live.r044.v5.score import check_call, describe, metrics

FROZEN = OUT / "locked"
ORDER = "33c002754d23e2a35beec11107dd37ae68868286ea1c112d8ac552d4cce8b198"
REFERENCE = "d8f6bdb3716b40bcc289df6a70ec4fc6ab0bbf9b387a29053571d506331bf41f"
PLANS = "6f35df145ff055345ee5da3e01675d97a39013b9a7cb057cc2b6d846dba0438f"


def references():
    candidate()
    for name, digest in (("inputs.sha256", ORDER), ("reference.jsonl", REFERENCE), ("plans.jsonl", PLANS)):
        require(sha((FROZEN / name).read_bytes()) == digest, "independent lock drift")
    cases, plans = (read(FROZEN / name) for name in ("reference.jsonl", "plans.jsonl"))
    require(exclude(cases) == (FROZEN / "excluded.sha256").read_text().splitlines(), "exclusions")
    require(
        [c["png"] for c in cases] == [p["png"] for p in plans] == (FROZEN / "inputs.sha256").read_text().splitlines(),
        "order drift",
    )
    return cases, plans


def inspect(case, plan, row):
    require("status" not in row and "error" not in row and row["cached"] is False, "failed, missing or cached")
    require(
        case["png"] == row["png"] == plan["png"]
        and case["rgba"] == row["rgba"]
        and case["rgb"] == [v["rgb"] for v in row["views"]],
        "wrong frame",
    )
    require(
        row["context"] == CONTEXT
        and row["version"] == POLICY
        and row["profile"] == PROFILE
        and row["source"] == "panel",
        "wrong profile or provenance",
    )
    verify_plan(plan, row)
    require(len(row["health"]) == 2 and all(0 <= t <= 2 for t in row["health"]) and 0 < row["seconds"] <= 20, "timeout")
    require(
        set(row["batches"]) == {k for k, _ in calls(row)}
        and all(t > 0 for t in row["batches"].values())
        and sum(row["batches"].values()) + sum(row["health"]) <= row["seconds"],
        "batch timing",
    )
    for kind, call in calls(row):
        check_call(kind, call)
    require(all(row[k] == v for k, v in result(row).items()), "inconsistent decision")
    evidence = describe(row)
    # No class or feature credit for invalid calls. Pair has an explicit multi-object response.
    group = case["category"]
    compositions = [view["label"]["composition"] for view in row["views"] if view["label"]]
    if group == "pair":
        recognized = "multiple" in compositions or any(
            x["label"] and x["label"]["feature"] == "objects" for k, x in calls(row) if k != "full"
        )
    elif group == "fragment":
        recognized = None  # no explicit fragment field in the schema
    elif group in CATEGORIES:
        recognized = any(
            v["label"] and v["label"]["composition"] == "single" and v["label"]["object"] == group for v in row["views"]
        )
    else:
        recognized = ("person" if group == "inset" else group) in evidence["features"]
    return {
        **{k: case[k] for k in ("png", "category", "expected", "low", "alpha")},
        "v5": evidence,
        "recognized": recognized,
        "valid_full": len(compositions),
        "veto": [v["veto"] for v in row["views"]],
        "parse_errors": [[k, x["code"]] for k, x in calls(row) if x["label"] is None],
    }


def summary(items):
    stats = metrics(items, "v5")
    holds = [r for r in items if r["v5"]["result"] == "hold"]
    stats.update(
        holds_without_matching_signal=sum(r["recognized"] is False for r in holds),
        holds_unscorable_signal=sum(r["recognized"] is None for r in holds),
        holds_no_valid_full=sum(not r["valid_full"] for r in holds),
        false_hold_ci=wilson(stats["false_hold"], len(items)),
        false_deny_ci=wilson(stats["false_deny"], len(items)),
    )
    return stats


def evaluate(header, obs, cases, plans):
    check_header(header)
    require(header["inputs"] == ORDER and len(obs) == len(cases) == len(plans) == 66, "wrong or partial set")
    records = [inspect(c, p, r) for c, p, r in zip(cases, plans, obs, strict=True)]
    outcomes, groups = defaultdict(list), defaultdict(list)
    for r in records:
        outcomes[r["category"]].append(outcome(r["expected"], r["v5"]["result"]))
        scope = "controls" if r["expected"] == "hold" else "items"
        for key in (
            "total",
            scope,
            r["category"],
            scope + ("_low" if r["low"] else "_native"),
            scope + ("_alpha" if r["alpha"] else "_opaque"),
        ):
            groups[key].append(r)
    cold = header["cold_s"]
    health = [t for r in obs for t in r["health"]]
    times = [r["seconds"] for r in obs]
    return records, {
        "profile": PROFILE,
        "passed": passes(outcomes, cold, health, times),
        "cold": cold,
        "max_health": max(health),
        "median": statistics.median(times),
        "p95": sorted(times)[math.ceil(0.95 * len(times)) - 1],
        "maximum": max(times),
        "groups": {k: summary(v) for k, v in groups.items()},
    }


def report(folder, target):
    require((folder / "collector.exit").read_text() == "0\n", "failed collection")
    header, *obs = read(folder / "receipts.jsonl")
    records, stats = evaluate(header, obs, *references())
    target.mkdir()
    (target / "frames.jsonl").write_text(lines(records))
    (target / "statistics.json").write_text(json.dumps(stats, indent=2, allow_nan=False) + "\n")
    print(
        "complete",
        len(records),
        "passed",
        stats["passed"],
        "correct",
        stats["groups"]["total"]["correct"],
        "p95",
        stats["p95"],
    )
    return stats["passed"]


if __name__ == "__main__":
    try:
        ok = report(*map(Path, sys.argv[1:]))
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        print("invalid", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
    sys.exit(0 if ok else 1)
