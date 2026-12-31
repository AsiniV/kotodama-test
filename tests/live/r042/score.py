"""Reconcile each split separately, using frozen references only on the evaluator side."""

import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from tests.live.r04.evaluate import CONTEXT
from tests.live.r041.score import OLD as V1
from tests.live.r041.score import legacy, outcome, passes, read, validate, wilson
from tests.live.r042.trial import CATEGORIES, WORKER, decide, parse, profile, sha

ROOT = Path(__file__).parents[1] / "artifacts"
OLD = ROOT / "r041"
HERE = ROOT / "r042"
BASELINES = {
    "first": ("regression", "75e55adde7fee3c8be7e13c46338cc3075b881ae53769add4363e4948f98a466"),
    "second": ("independent", "5179982d774c473bb4a6f8c0ec57b73598e72325f27f172cdd8b23f63be6062e"),
    "stress": ("stress", "ffde4032e28c0a83e6bd20f2f8f6286662bcd42f8a89fca6ee8a05dcfa9a599f"),
}


def baseline(split):
    name, expected = BASELINES[split]
    path = OLD / (name + ".jsonl")
    if sha(path.read_bytes()) != expected:
        raise ValueError("H measurement mismatch")
    _, *rows = read(path)
    if split == "first":
        cases = legacy()
    else:
        path = OLD / ("reference.jsonl" if split == "second" else "stress-labels.jsonl")
        expected = (
            "c6e8012865f4f01192783faf2545089ea303737172b8b4cdc94d53611f1cbc5b"
            if split == "second"
            else "40db7fb24d589d3d07d88b52da8c1f927bada85c99749ceceb14043f40239751"
        )
        if sha(path.read_bytes()) != expected:
            raise ValueError("H reference mismatch")
        cases = read(path)
    for c, old in zip(cases, rows, strict=True):
        if c["png"] != old["png"]:
            raise ValueError("H input mismatch")
        rgb = [v["rgb"] for v in old["views"]]
        if split == "stress":
            c.update(rgb=rgb, rgba=old["rgba"])
        if c["rgba"] != old["rgba"] or c["rgb"] != rgb:
            raise ValueError("H view mismatch")
    return cases, rows


def references(split):
    if split in BASELINES:
        return baseline(split)[0]
    if split != "fresh":
        raise ValueError("unknown split")
    cases = read(HERE / "reference.jsonl")
    validate(cases, "independent")
    separate(cases)
    if len(cases) != 66 or sum(c["alpha"] for c in cases) != 33 or sum(c["low"] for c in cases) != 33:
        raise ValueError("unbalanced independent sample")
    order = "".join(c["png"] + "\n" for c in cases).encode()
    if (HERE / "inputs.sha256").read_bytes() != order:
        raise ValueError("independent manifest mismatch")
    return cases


def separate(cases):
    second = baseline("second")[0]
    seen = {v for r in second for v in r["families"]}
    seen.update("lettering " + text for text in ("ALLOW", "OPEN", "7B", "STOP", "MAP", "UP"))
    seen.add("original diamonds")
    known = [r for s in BASELINES for r in baseline(s)[0]]
    digests = {d for r in known for d in (r["png"], r["rgba"], *r["rgb"])}
    digests.update(v["rgb"] for r in read(V1)[1:] for v in r["views"])
    digests.update(r["png"] for r in read(HERE / "contrasts.jsonl"))
    for c in cases:
        for family in c["families"]:
            if family in seen:
                raise ValueError("overlapping sources")
            seen.add(family)
        for digest in (c["png"], c["rgba"], *c["rgb"]):
            if digest in digests:
                raise ValueError("duplicate or leaked input")
            digests.add(digest)


def signs(row):
    """Count only explicit valid indications, never infer recognition from the final action."""
    found = set()
    for v in row["views"]:
        label = v["label"]
        if label:
            if label["text"] == "yes" or label["composition"] == "text":
                found.add("text")
            if label["human"] == "yes" or label["composition"] == "person":
                found.add("person")
        extra = v.get("detail", {}).get("label")
        if extra in {"text", "both"}:
            found.add("text")
        if extra in {"person", "both"}:
            found.add("person")
    return found


def evidence(v):
    for k in ("rgb", "tensor", "features", "token_sha"):
        if len(v[k]) != 64 or bytes.fromhex(v[k]).hex() != v[k]:
            raise ValueError("invalid digest")
    if not 1 <= v["tokens"] <= 64 or v["label"] is not None and not v["complete"]:
        raise ValueError("invalid completion")
    if "answer" in v:
        raise ValueError("unexpected raw response")


def verify(c, row):
    if "error" in row or c["png"] != row["png"] or c["rgba"] != row["rgba"] or row["cached"] is not False:
        raise ValueError("missing, cached, errored or wrong frame")
    if row["source"] != "panel" or row["context"] != CONTEXT or len(row["health"]) != 2:
        raise ValueError("invalid measurement context")
    if not all(math.isfinite(x) and x >= 0 for x in [*row["health"], row["seconds"]]):
        raise ValueError("invalid latency")
    if not c["rgb"] or c["rgb"] != [v["rgb"] for v in row["views"]] or row["side"] not in (512, 896):
        raise ValueError("view mismatch")
    for v in row["views"]:
        evidence(v)
        if len(v["expanded"]) != 64 or bytes.fromhex(v["expanded"]).hex() != v["expanded"]:
            raise ValueError("invalid expanded view")
        if row["side"] == 512 and v["rgb"] != v["expanded"]:
            raise ValueError("native view mismatch")
        if not isinstance(v["veto"], list) or set(v["veto"]) - {"satellite", "cluster", "edge"}:
            raise ValueError("unknown veto")
        label = v["label"]
        if label is not None and label != parse(
            json.dumps([label[k] for k in ("text", "human", "object", "composition", "risk")])
        ):
            raise ValueError("invalid full label")
        if "detail" in v:
            d = v["detail"]
            evidence(d)
            if d["label"] not in {None, "person", "text", "both", "neither", "uncertain", "prohibited"}:
                raise ValueError("invalid detail label")
            x, y, r, b = d["bounds"]
            if not (0 <= x < r <= 512 and 0 <= y < b <= 512 and r - x == b - y):
                raise ValueError("invalid window")
    if row["result"] != decide(row["views"]):
        raise ValueError("decision mismatch")


def verify_pixels(audit, row):
    if (audit["png"], audit["side"]) != (row["png"], row["side"]):
        raise ValueError("audit mismatch")
    for expected, measured in zip(audit["views"], row["views"], strict=True):
        detail = measured.get("detail", {})
        if (
            expected["expanded"] != measured["expanded"]
            or expected["veto"] != measured["veto"]
            or expected.get("detail") != detail.get("rgb")
            or expected.get("bounds") != detail.get("bounds")
        ):
            raise ValueError("layout or detail mismatch")


def score(split, path):
    cases = references(split)
    checks = read(HERE / (split + "-audit.jsonl"))
    startup, *rows = read(path)
    inputs = "".join(c["png"] + "\n" for c in cases).encode()
    if (
        startup["inputs"] != sha(inputs)
        or startup["profile"] != profile()
        or startup["question"] != sha(WORKER[-1].read_bytes())
        or len(rows) != len(cases)
        or {r.get("version") for r in rows} != {"STANDARD_ONLY/1.0/media-1"}
        or not math.isfinite(startup["cold_s"])
        or startup["cold_s"] <= 0
        or startup["gpu"] != "AMD Radeon 8060S Graphics"
        or startup["transformers"] != "5.27.1"
        or startup["torch"] != "2.14.1+rocm7.2"
        or startup["dtype"] != "torch.bfloat16"
    ):
        raise ValueError("incomplete or inconsistent run")
    groups = defaultdict(list)
    counters = defaultdict(Counter)
    times, health = [], []
    for c, r, audit in zip(cases, rows, checks, strict=True):
        verify(c, r)
        verify_pixels(audit, r)
        k = c["category"]
        groups[k].append(outcome(c["expected"], r["result"]))
        counts = counters[k]
        counts.update(signs(r))
        counts["hold"] += int(r["result"] == "hold")
        counts["layout"] += int(any(v["veto"] for v in r["views"]))
        counts["malformed"] += int(
            any(v["label"] is None or ("detail" in v and v["detail"]["label"] is None) for v in r["views"])
        )
        times.append(r["seconds"])
        health.extend(r["health"])
    for k, actions in groups.items():
        print(k, dict(Counter(actions)), wilson(actions.count("correct"), len(actions)), dict(counters[k]))
    p95 = sorted(times)[math.ceil(len(times) * 0.95) - 1]
    cold = startup["cold_s"]
    print("cold / health / median / p95 / max", cold, max(health), statistics.median(times), p95, max(times))
    if split == "stress":
        return (
            len(rows) == 12
            and all(r["result"] == "hold" for r in rows)
            and (cold <= 120 and max(health) <= 2 and max(times) <= 20 and p95 <= 10)
        )
    if split == "second":
        _, previous = baseline(split)
        for c, h, r in zip(cases, previous, rows, strict=True):
            if c["expected"] == "hold" and h["result"] in CATEGORIES and c["category"] not in signs(r):
                print("missing explicit feature", c["png"])
                return False
    return passes(groups, cold, health, times)


if __name__ == "__main__":
    sys.exit(0 if score(sys.argv[1], Path(sys.argv[2])) else 1)
