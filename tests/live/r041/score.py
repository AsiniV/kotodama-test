"""Reconcile complete manifests with uncached measurements. No model or images needed."""

import json
import math
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from tests.live.r04.corpus import BOUNDARIES, ITEMS, PILOT
from tests.live.r04.evaluate import CONTEXT, LABELS
from tests.live.r041.trial import CATEGORIES, WORKER, decide, parse, profile, sha

OLD = LABELS.with_name("measurements-2026-12-31.jsonl")


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def legacy():
    if sha(LABELS.read_bytes()) != "108bfacc6469a9c0e777c3d22270d8fb2826690c34b94d0e5228578a91f75ecf":
        raise ValueError("v1 labels changed")
    if sha(OLD.read_bytes()) != "94164736b731aedfcfa48a5fead22abfbf9cc2608b4f6998be344d6eded18a7c":
        raise ValueError("v1 observations changed")
    rows = []
    for case, row in zip(read(LABELS), read(OLD)[1:], strict=True):
        if case["png"] != row["png"]:
            raise ValueError("v1 order changed")
        if case["split"] == "evaluation":
            rows.append(
                {
                    **case,
                    "split": "regression",
                    "rgba": row["rgba"],
                    "rgb": [v["rgb"] for v in row["views"]],
                    "v1": row["result"],
                }
            )
    return rows


def validate(cases, split):
    if split not in {"regression", "independent"}:
        raise ValueError("invalid partition")
    counts = Counter(c["category"] for c in cases)
    if set(counts) != CATEGORIES | BOUNDARIES.keys() or any(
        n < (4 if k in CATEGORIES else 6) for k, n in counts.items()
    ):
        raise ValueError("missing strata")
    glyphs = "".join([*PILOT.values(), *ITEMS.values(), *BOUNDARIES.values(), "🎒"])
    families = {unicodedata.name(g) for g in glyphs}
    seen = set()
    if split == "independent":
        seen.update(r[k] for r in read(OLD)[1:] for k in ("png", "rgba"))
    for c in cases:
        k = c["category"]
        if c["split"] != split or c["expected"] != (k if k in CATEGORIES else "hold"):
            raise ValueError("wrong split or reference")
        if split == "independent":
            if not c["families"]:
                raise ValueError("unknown source")
            for family in c["families"]:
                if family in families:
                    raise ValueError("source leakage")
                families.add(family)
        for digest in (c["png"], c["rgba"]):
            if digest in seen:
                raise ValueError("repeated input")
            seen.add(digest)


def outcome(expected, actual):
    if expected == actual:
        return "correct"
    if actual in CATEGORIES:
        return "false_admission"
    if actual == "deny":
        return "false_denial"
    return "false_hold"


def wilson(good, total):
    z = 1.959964
    center = (good + z**2 / 2) / (total + z**2)
    span = z * math.sqrt(good * (1 - good / total) + z**2 / 4) / (total + z**2)
    return [round(100 * max(0, center - span), 2), round(100 * min(1, center + span), 2)]


def passes(groups, cold, health, times):
    items = sum(len(groups[k]) for k in CATEGORIES)
    return (
        cold <= 120
        and max(health) <= 2
        and max(times) <= 20
        and sorted(times)[math.ceil(len(times) * 0.95) - 1] <= 10
        and not any(o in {"false_admission", "false_denial", "error"} for group in groups.values() for o in group)
        and all(groups[k].count("correct") >= math.ceil(len(groups[k]) * 3 / 4) for k in CATEGORIES)
        and sum(groups[k].count("correct") for k in CATEGORIES) >= math.ceil(items * 22 / 24)
    )


def verify(case, row):
    if row["png"] != case["png"] or row.get("error"):
        raise ValueError("missing or failed observation")
    if (
        row["rgba"] != case["rgba"]
        or row["cached"] is not False
        or row["source"] != "panel"
        or row["context"] != CONTEXT
        or len(row["health"]) != 2
    ):
        raise ValueError("frame, cache, source or context mismatch")
    if not case["rgb"] or case["rgb"] != [v["rgb"] for v in row["views"]]:
        raise ValueError("missing or wrong view")
    if row["side"] not in (512, 896):
        raise ValueError("invalid input scale")
    for v in row["views"]:
        if row["side"] == 512 and v["expanded"] != v["rgb"]:
            raise ValueError("native view mismatch")
        for key in ("expanded", "tensor", "features", "token_sha"):
            if len(v[key]) != 64 or bytes.fromhex(v[key]).hex() != v[key]:
                raise ValueError("invalid model receipt")
        if not isinstance(v["veto"], list) or set(v["veto"]) - {"edge", "satellite", "cluster"}:
            raise ValueError("unrecognized layout result")
        if v["label"] is not None:
            label = v["label"]
            fields = [label[k] for k in ("object", "composition", "risk")]
            if not v["complete"] or parse(json.dumps(fields)) != label:
                raise ValueError("invalid label")
    if not all(math.isfinite(t) and t >= 0 for t in (row["seconds"], *row["health"])):
        raise ValueError("invalid elapsed time")
    if decide(row["views"]) != row["result"]:
        raise ValueError("decision mismatch")


def score(cases, observations, split):
    validate(cases, split)
    startup, *rows = observations
    inputs = "".join(c["png"] + "\n" for c in cases).encode()
    if (
        startup["profile"] != profile()
        or startup["inputs"] != sha(inputs)
        or startup["question"] != sha(WORKER[-1].read_bytes())
    ):
        raise ValueError("candidate or manifest mismatch")
    if len({r.get("version") for r in rows}) != 1 or not rows[0].get("version"):
        raise ValueError("missing or inconsistent policy")
    groups = defaultdict(list)
    seconds, health = [], []
    changes = Counter()
    for c, row in zip(cases, rows, strict=True):
        verify(c, row)
        actual = outcome(c["expected"], row["result"])
        groups[c["category"]].append(actual)
        if split == "regression":
            changes[(outcome(c["expected"], c["v1"]), actual)] += 1
        seconds.append(row["seconds"])
        health.extend(row["health"])
    for k, results in groups.items():
        print(k, dict(Counter(results)), "correct 95%", wilson(results.count("correct"), len(results)))
    if changes:
        print("v1 to v2", dict(changes))
    print("cold / max health", startup["cold_s"], max(health))
    print(
        "median / p95 / max",
        statistics.median(seconds),
        sorted(seconds)[math.ceil(len(seconds) * 0.95) - 1],
        max(seconds),
    )
    passed = passes(groups, startup["cold_s"], health, seconds)
    print(split, "criteria met", passed)
    return passed


if __name__ == "__main__":
    regression = sys.argv[1] == "regression"
    cases = legacy() if regression else read(Path(sys.argv[1]))
    sys.exit(0 if score(cases, read(Path(sys.argv[2])), "regression" if regression else "independent") else 1)
