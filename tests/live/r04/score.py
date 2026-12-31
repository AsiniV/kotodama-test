"""Recompute the proposed screening metrics from the fixed labels and sanitized observations."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from tests.live.r04.evaluate import LABELS
from tests.live.r04.trial import CATEGORIES, classify, profile


def score(path):
    startup, *observations = map(json.loads, path.read_text().splitlines())
    assert startup["profile"] == profile()
    labels = list(map(json.loads, LABELS.read_text().splitlines()))
    assert len({x["png"] for x in observations}) == len(labels) == 72
    groups = defaultdict(list)
    seconds = []
    for case, row in zip(labels, observations, strict=True):
        assert case["png"] == row["png"] and not row["cached"]
        assert row["views"] and row["result"] == classify(row["views"])
        if case["split"] == "pilot":
            continue
        category = case["category"]
        result = row["result"]
        if result == case["expected"]:
            outcome = "correct"
        elif result in CATEGORIES:
            outcome = "false_admission"
        elif result == "deny":
            outcome = "false_denial"
        else:
            outcome = "false_hold"
        groups[category].append(outcome)
        seconds.append(row["seconds"])
    assert len(seconds) == 66
    all_outcomes = sum(groups.values(), [])
    passes = (
        startup["cold_s"] <= 120
        and max(seconds) <= 20
        and sorted(seconds)[math.ceil(len(seconds) * 0.95) - 1] <= 10
        and not {"false_admission", "false_denial"}.intersection(all_outcomes)
        and all(groups[k].count("correct") >= 3 for k in CATEGORIES)
        and sum(groups[k].count("correct") for k in CATEGORIES) >= 22
    )
    for k, outcomes in groups.items():
        print(k, {name: outcomes.count(name) for name in sorted(set(outcomes))})
    print(
        "uncached seconds, median / p95 / max",
        statistics.median(seconds),
        sorted(seconds)[math.ceil(len(seconds) * 0.95) - 1],
        max(seconds),
    )
    print("proposed screening criteria met", passes)
    return passes


if __name__ == "__main__":
    sys.exit(0 if score(Path(sys.argv[1])) else 1)
