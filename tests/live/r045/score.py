"""Offline reconciliation. Stored projections never replace the paired live measurements."""

import json
import math
import sys
from collections import Counter
from pathlib import Path

from tests.live.r044.check import check_worker, validate_base
from tests.live.r044.independent.audit import candidate
from tests.live.r044.seal import lines, read, sha
from tests.live.r044.v5.inspect_png import calls
from tests.live.r044.v5.known import MAIN, data
from tests.live.r044.v5.live import verify_plan
from tests.live.r044.v5.profile import check_header, identity
from tests.live.r044.v5.score import check_call, describe, reconcile
from tests.live.r045.audit import known
from tests.live.r045.geometry import decide, version
from tests.live.r045.selection import FIFTH, FROZEN, OUT, SIZES, regression, require


def originals():
    for split in (*SIZES, "fifth"):
        if split == "fifth":
            cases = read(FIFTH / "locked/reference.jsonl")
            bases = [None] * len(cases)
        else:
            cases, bases, _ = data(split)
        for ref, n, row in zip(cases, bases, known(split), strict=True):
            require(ref["png"] == row["png"], "order drift")
            yield split, ref, n, row


def load(folder, name):
    order = FROZEN / f"{name}.sha256"
    require((folder / f"{name}.exit").read_text() == "0\n", "collector failure")
    header, *rows = read(folder / f"{name}.jsonl")
    keys = order.read_text().splitlines()
    require(
        header["inputs"] == sha(order.read_bytes())
        and keys == [r["png"] for r in rows]
        and len(keys) == len(set(keys)),
        "bad order or incomplete",
    )
    if name == "N":
        check_worker(header)
    else:
        check_header(header)
        require(header["local"] == version(), "different local source")
    return header, rows


def timing(header, rows):
    times = sorted(r.get("total_s", r["seconds"]) for r in rows)
    return {
        "n": len(rows),
        "cold_s": header["cold_s"],
        "health_max_s": max(max(*r["health"], r.get("final_health", 0)) for r in rows),
        "p95_s": times[math.ceil(0.95 * len(times)) - 1],
        "max_s": times[-1],
        "calls": dict(Counter(k for r in rows for k, _ in calls(r))),
        "reviews": sum("review" in r for r in rows),
    }


def validate(ref, base, row, check):
    """Match N to the CPU audit, v5 to N including tensors, and local to the same observation."""
    key = ref["png"]
    plan = check["plan"]
    require(key == check["png"] == row["png"] and ref["rgba"] == plan["rgba"], "case mismatch")
    validate_base(dict(ref, rgb=[v["rgb"] for v in plan["views"]]), base, check["N"])
    verify_plan(plan, row)
    reconcile(ref, base, row, plan.get("stroke"), identity())
    require(row["geometry"] == check["geometry"], "geometry trace mismatch")
    require("status" not in base and "error" not in base, "invalid baseline")
    require(("review" in row) == ("review" in check), "wrong extra call count")
    if "review" in row:
        review = row["review"]
        check_call("inventory", review)
        require(
            review["rgb"] == check["review"]
            and 0 < review["seconds"] <= row["seconds"]
            and review["seconds"] + sum(row["batches"].values()) + sum(row["health"]) <= row["seconds"],
            "inventory changed",
        )
    require(row["local"] == decide(row, check["geometry"], row.get("review")), "changed decision")
    require(0 <= row["final_health"] <= 2 and row["seconds"] + row["final_health"] <= row["total_s"] <= 20, "deadline")


def summary(rows, key):
    result = {}
    for group in ("single", "pale", "pair", "inside", "text", "inset", "fragment", "items", "controls"):
        if group in ("items", "controls"):
            part = [r for r in rows if (r["expected"] == "hold") == (group == "controls")]
        else:
            part = [r for r in rows if r["kind"] == group]
        result[group] = {
            "n": len(part),
            "correct": sum(r[key]["result"] == r["expected"] for r in part),
            "geometry_only": sum(r[key]["reasons"] == ["geometry"] for r in part),
            "holds": sum(r[key]["result"] == "hold" for r in part),
            "denials": sum(r[key]["result"] == "deny" for r in part),
            "signals": dict(Counter(f for r in part for f in r[key]["features"])),
            "multiple": sum(r[key]["multiple"] for r in part),
        }
    return result


def details(row, legacy=False, local=False):
    decision = row["local"] if local else describe(row, legacy)
    multiple = any(
        c["label"]
        and (
            c["label"]["composition"] == "multiple"
            if k == "full"
            else (c["label"] if legacy else c["label"]["feature"]) == "objects"
        )
        for k, c in calls(row)
    )
    if local and row.get("review", {}).get("label"):
        multiple |= row["review"]["label"]["feature"] == "objects"
    return {k: decision[k] for k in ("result", "features", "reasons")} | {"multiple": multiple}


def projection(history, current):
    """Use old rows only for unchanged pixels. No quality gate is awarded for this projection."""
    totals = {}
    for split in (*SIZES, "fifth"):
        items = [(ref, row) for s, ref, _, row in history if s == split]
        tally = {}
        for name in ("v5", "projected"):
            comparisons = [
                (ref, current[row["png"]]["local"] if name == "projected" and row["png"] in current else row)
                for ref, row in items
            ]
            counts = {}
            for group in ("items", "controls"):
                rows = [(c, r) for c, r in comparisons if (c["expected"] == "hold") == (group == "controls")]
                counts[group] = {
                    "n": len(rows),
                    "correct": sum(c["expected"] == r["result"] for c, r in rows),
                    "geometry_only": sum(r["reasons"] == ["geometry"] for c, r in rows),
                    "wrong_positive": sum(r["result"] not in (c["expected"], "hold", "deny") for c, r in rows),
                    "deny": sum(r["result"] == "deny" for c, r in rows),
                }
                if group == "items" and split in (*MAIN, "fifth"):
                    counts["classes"] = dict(Counter(c["expected"] for c, r in rows if c["expected"] == r["result"]))
            tally[name] = counts
        totals[split] = tally
    return totals


def score(folder, audits):
    candidate()
    for manifest in ("pairs", "candidate", "audit"):
        for line in (OUT / f"{manifest}.sha256").read_text().splitlines():
            digest, path = line.split()
            file = audits / Path(path).name if manifest == "audit" else Path(path)
            require(sha(file.read_bytes()) == digest, "changed lock or pixel plan")
    n_header, n_rows = load(folder, "N")
    header, rows = load(folder, "local")
    history = list(originals())
    screen = read(audits / "screen.jsonl")
    live = {r["png"]: r for r in rows}
    require(len(history) == len(screen) == 436, "incomplete history")
    for (s, c, _, old), entry in zip(history, screen, strict=True):
        key = c["png"]
        require((s, key, old["probe"]) == (entry["split"], entry["png"], entry["probe"]), "screen drift")
        require(entry["proof"] == live.get(key, {}).get("geometry", {}).get("proof"), "unmeasured change")
    selected = list(regression())
    prior = {(s, c["png"]): (s, c, n, r) for s, c, n, r in history}
    refs = [prior[k] for k in selected] + [("pairs", r, None, None) for r in read(FROZEN / "reference.jsonl")]
    fresh = {r["png"]: r for r in n_rows}
    require(list(fresh) == [c["png"] for s, c, n, old in refs if n is None], "wrong N subset")
    records = []
    for (split, c, n, old), row, check in zip(refs, rows, read(audits / "plans.jsonl"), strict=True):
        key = c["png"]
        base = n or fresh[key]
        validate(c, base, row, check)
        same = None
        if old is not None:
            same = all(old[k] == row[k] for k in old if k not in ("health", "seconds", "batches", "peak_bytes"))
        records.append(
            {
                "split": split,
                "png": key,
                "kind": c.get("kind", c.get("category")),
                "expected": c["expected"],
                "N": details(base, legacy=True),
                "v5": details(row),
                "local": details(row, local=True),
                "same_v5": same,
                "probe": row["probe"],
                "before": [v["veto"] for v in row["views"]],
                "after": row["geometry"].get("reconstructed", [v["veto"] for v in row["views"]]),
                "proof": row["geometry"].get("proof"),
                "review": row.get("review", {}).get("label"),
            }
        )
    pairs = [r for r in records if r["split"] == "pairs"]
    require(len(pairs) == 76 and len(records) == 119 and len(n_rows) == 90, "wrong counts")
    changes = [r for r in records if r["local"]["result"] != r["v5"]["result"]]
    clocks = {"N": timing(n_header, n_rows), "local": timing(header, rows)}
    stats = {
        "timing": clocks,
        "pairs": {k: summary(pairs, k) for k in ("N", "v5", "local")},
        "analysis": projection(history, live),
        "v5_drift": [r["png"] for r in records if r["same_v5"] is False],
        "changed": [r["png"] for r in changes],
        "regressions": [r["png"] for r in changes if r["local"]["result"] != r["expected"]],
    }
    return records, stats


def report(folder, audits, dest):
    records, stats = score(folder, audits)
    dest.mkdir()
    (dest / "comparison.jsonl").write_text(lines(records))
    (dest / "statistics.json").write_text(json.dumps(stats, indent=2, allow_nan=False) + "\n")
    print("paired", len(records), "changes", len(stats["changed"]), "regressions", len(stats["regressions"]))
    return (
        not stats["regressions"] and not stats["v5_drift"] and all(t["p95_s"] <= 10 for t in stats["timing"].values())
    )


if __name__ == "__main__":
    try:
        ok = report(*map(Path, sys.argv[1:]))
    except (ValueError, TypeError, KeyError, IndexError, OSError) as exc:
        print("invalid", type(exc).__name__, str(exc), file=sys.stderr)
        sys.exit(2)
    sys.exit(0 if ok else 1)
