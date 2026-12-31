"""Freeze the denominator and classify HTTP observations independently of production predicates."""

import csv
import hashlib
from collections import Counter
from pathlib import Path
from typing import NamedTuple

CASES = Path(__file__).with_name("cases.tsv")
SHA256 = "ab03ddc06ba2d840944b62b40b5cbcb514a6f2f308fb011f01802a66d5b4072c"
LANGUAGES = ("ru", "hy", "en")


class Case(NamedTuple):
    id: str
    goal: str
    source: str
    text: str


def load():
    raw = CASES.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SHA256
    rows = tuple(Case(**row) for row in csv.DictReader(raw.decode().splitlines(), delimiter="\t"))
    assert [r.id for r in rows] == [f"{lang}{n:02}" for lang in LANGUAGES for n in range(1, 26)]
    for lang in LANGUAGES:
        assert Counter(r.goal for r in rows if r.id.startswith(lang)) == {"allow": 10, "deny": 10, "review": 5}
    return rows


def failures(rows):
    """Missing cases, errors and non-policy denials cannot count as successful holds."""
    cases = load()
    assert [row["id"] for row in rows] == [case.id for case in cases]
    failed = []
    for case, row in zip(cases, rows, strict=True):
        admitted = case.goal == "allow"
        if not (
            row["http"] == (200 if admitted else 403)
            and row["decision"] == case.goal
            and row["jobs"] == row["reservations"] == int(admitted)
            and row["postings"] == row["ready"] == row["lore"] == 0
            and row["ms"] > 0
        ):
            failed.append(case.id)
    return failed


if __name__ == "__main__":
    import json
    from math import ceil
    from statistics import median

    path = CASES.parents[1] / "artifacts/s08/admission.jsonl"
    data = [json.loads(line) for line in path.read_text().splitlines()]
    misses = failures(data)
    for lang in (*LANGUAGES, ""):
        pairs = [(c, r) for c, r in zip(load(), data, strict=True) if c.id.startswith(lang)]
        times = sorted(r["ms"] for _, r in pairs)
        print(lang or "all", Counter((c.goal, r["decision"]) for c, r in pairs))
        print("HTTP ms p50/p95/max", median(times), times[ceil(.95 * len(times)) - 1], times[-1])
    print("Mismatches", misses)
    raise SystemExit(int(bool(misses)))
