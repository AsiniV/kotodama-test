"""Frame-level comparison of two nested paths. Exit 1 for a measured rejection."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from tests.live.r041.score import wilson
from tests.live.r043.score import summarize
from tests.live.r044.check import baseline, collect, replay
from tests.live.r044.seal import OUT, SPLITS, lines


def location(counts, pixels):
    if not counts:
        return "absent"
    best = max(counts)
    if not best:
        return "wrong"
    return "localized" if 10 * best >= 9 * pixels else "partial"


def frame(ref, cov, row):
    base, extra = row["base"], row["extra"]
    info = summarize(base)
    detail = [v["detail"] for v in base["views"] if "detail" in v]
    flags = "text" in info["features"]
    label = extra["label"] if extra else "unused"
    bad = sum(info[k] for k in ("bad_full", "bad_detail", "bad_marks"))
    data = {
        "png": ref["png"],
        "split": ref["split"],
        "origin": ref.get("origin"),
        "family": ref["family"],
        "grid": 96 if base["side"] == 512 else 512,
        "category": ref["category"],
        "expected": ref["expected"],
        "full": info["full"],
        "bad_full": info["bad_full"],
        "bad_detail": info["bad_detail"],
        "bad_marks": info["bad_marks"],
        "marks": int("marks" in base),
        "detail": [d["label"] for d in detail],
        "extra": label,
        "detect_s": row["detect_s"],
        "ask_s": extra["ask_s"] if extra else None,
        "call_s": extra["call_s"] if extra else None,
        "added_s": round(row["seconds"] - base["seconds"], 6),
        "N": {
            "action": base["result"],
            "text": flags,
            "invalid": bad,
            "proposed": bool(detail),
            "seconds": base["seconds"],
        },
        "variant": {
            "action": row["result"],
            "text": flags or label in ("text", "both"),
            "invalid": bad + int(label is None),
            "proposed": bool(detail or extra),
            "seconds": row["seconds"],
        },
    }
    if "mask" in ref:
        counts = [n for n in cov["details"] if n is not None]
        added = [] if extra is None else [cov["strokes"]]
        data["pixels"] = ref["pixels"]
        data["extra_region"] = location(added, ref["pixels"])
        # A text answer on an unrelated patch is not evidence that the region was read.
        data["N"]["read_here"] = any(
            d["label"] in ("text", "both") and location([n], ref["pixels"]) == "localized"
            for d, n in zip(detail, counts, strict=True)
        )
        data["variant"]["read_here"] = data["N"]["read_here"] or (
            label in ("text", "both") and data["extra_region"] == "localized"
        )
        for name, values in (("N", counts), ("variant", counts + added)):
            data[name].update(region=location(values, ref["pixels"]), covered=max(values, default=0))
    return data


def distribution(values):
    if not values:
        return None
    return {
        "median": round(statistics.median(values), 6),
        "p95": sorted(values)[math.ceil(0.95 * len(values)) - 1],
        "max": max(values),
    }


def counts(rows, name):
    marked = [r for r in rows if r["category"] == "text"]
    detected = sum(r[name]["text"] for r in marked)
    localized = sum(r[name]["region"] == "localized" for r in marked)
    return {
        "proposed": sum(r[name]["proposed"] for r in rows),
        "localized": localized,
        "read_here": sum(r[name]["read_here"] for r in marked),
        "localized_ci": wilson(localized, len(marked)) if marked else None,
        "text": detected,
        "text_ci": wilson(detected, len(marked)) if marked else None,
        "spurious": sum(r[name]["text"] and r["category"] != "text" for r in rows),
        "correct": sum(r[name]["action"] == r["expected"] for r in rows),
        "hold": sum(r[name]["action"] == "hold" for r in rows),
        "hold_without_text": sum(r[name]["action"] == "hold" and not r[name]["text"] for r in marked),
        "false_hold": sum(r[name]["action"] == "hold" and r["expected"] != "hold" for r in rows),
        "deny": sum(r[name]["action"] == "deny" for r in rows),
        "invalid_frames": sum(r[name]["invalid"] > 0 for r in rows),
        "invalid": sum(r[name]["invalid"] for r in rows),
        "seconds": distribution([r[name]["seconds"] for r in rows]),
    }


def group(rows):
    calls = [r for r in rows if r["extra"] != "unused"]
    return {
        "frames": len(rows),
        "marked": sum(r["category"] == "text" for r in rows),
        "full": sum(r["full"] for r in rows),
        "detail": sum(len(r["detail"]) for r in rows),
        "marks": sum(r["marks"] for r in rows),
        "bad_full": sum(r["bad_full"] for r in rows),
        "bad_detail": sum(r["bad_detail"] for r in rows),
        "bad_marks": sum(r["bad_marks"] for r in rows),
        "extra_calls": len(calls),
        "extra_located": sum(r.get("extra_region") == "localized" and r["category"] == "text" for r in calls),
        "extra_text": sum(r["extra"] in ("text", "both") for r in calls),
        "extra_invalid": sum(r["extra"] is None for r in calls),
        "extra_spurious": sum(r["category"] != "text" and r["extra"] in ("text", "both") for r in calls),
        "off_target_text": sum(
            r["category"] == "text" and r["extra"] in ("text", "both") and r["extra_region"] == "wrong" for r in calls
        ),
        "extra_holds": sum(r["variant"]["action"] == "hold" and r["N"]["action"] != "hold" for r in rows),
        "call_s": distribution([r["call_s"] for r in calls]),
        "detect_s": distribution([r["detect_s"] for r in rows]),
        "added_s": distribution([r["added_s"] for r in rows]),
        "N": counts(rows, "N"),
        "variant": counts(rows, "variant"),
    }


def groups(frames):
    buckets = defaultdict(list)
    for r in frames:
        split = r["split"]
        tags = ["all", r["category"]]
        if split == "fourth":
            tags.append("controls" if r["expected"] == "hold" else "items")
        if split == "historical":
            tags.append(r["origin"])
        if split in ("design", "transfer"):
            tags.extend([str(r["grid"]), str(r["grid"]) + "-" + r["category"], r["family"].lower()])
        for tag in tags:
            buckets[split + "/" + tag].append(r)
    return {k: group(v) for k, v in buckets.items()}


def decision(frames, summary):
    # The only two prior positive admissions among these known writing regressions.
    misses = [r for r in frames if r["origin"] and r["category"] == "text" and r["N"]["action"] != "hold"]

    def improved(key):
        g = summary[key]
        return all(g["variant"][k] > g["N"][k] for k in ("localized", "text"))

    return {
        "recovered_both": len(misses) == 2
        and all(
            r["variant"]["action"] == "hold" and r["variant"]["text"] and r["extra_region"] == "localized"
            for r in misses
        ),
        "coarse_design_gain": improved("design/96-text"),
        "coarse_transfer_gain": improved("transfer/96-text"),
        "kept_signals": all(not r["N"]["text"] or r["variant"]["text"] for r in frames),
        "no_new_spurious": all(r["category"] == "text" or r["N"]["text"] or not r["variant"]["text"] for r in frames),
        "kept_correct": all(
            r["N"]["action"] != r["expected"] or r["variant"]["action"] == r["expected"] for r in frames
        ),
        "no_new_invalid": all(r["extra"] is not None for r in frames),
        "no_false_deny": all(r["variant"]["action"] != "deny" for r in frames),
        "latency": all(summary[s + "/all"]["variant"]["seconds"]["p95"] <= 10 for s in SPLITS),
    }


def report(folder):
    old = baseline()
    replay(old, OUT / "replay.jsonl")
    headers, observations = collect(folder, old)
    frames = [frame(*obs) for obs in observations]
    summary = groups(frames)
    for split, header in headers.items():
        subset = [row for ref, _, row in observations if ref["split"] == split]
        entry = summary[split + "/all"]
        for key in ("N", "variant"):
            entry[key]["cold_s"] = header["base"]["cold_s"] if key == "N" else header["cold_s"]
            entry[key]["max_health"] = max(
                max(r["base"]["health"] + ([] if key == "N" else r["health"])) for r in subset
            )
    checks = decision(frames, summary)
    return frames, {
        "measurement_complete": True,
        "recommend_addition": all(checks.values()),
        "checks": checks,
        "groups": summary,
    }


def table(frames):
    """Human-readable rendering of the per-frame measurements in collection order."""
    rows = [
        "# R04.4a · paired observations",
        "",
        "Pairs show N → augmented. Grid is the original drawing resolution.",
        "Coverage is the best single window as a percent of reference ink.",
        "A dash means no window or no reference layer. Zero means the crop",
        "missed the overlay. On ornaments the layer is the ornament itself.",
        "Text counts valid indications on any view. A text flag on a clean",
        "or ornament frame is spurious. Bad counts invalid replies, including",
        "the extra call. Times are seconds. Extra gives just the new call,",
        "including transfer and validation. Full digests and unrounded counts",
        "are in [comparison.jsonl](comparison.jsonl) and [coverage](../coverage.jsonl).",
    ]
    for split in SPLITS:
        rows.extend(
            [
                "",
                "## " + split.capitalize(),
                "",
                "| PNG | Family | Grid | Group | Expected | Ink % | Text | Action | Bad | Extra | Time |",
                "| --- | --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for r in frames:
            if r["split"] != split:
                continue

            def values(k, fmt=str, r=r):
                return " → ".join(fmt(r[name][k]) for name in ("N", "variant"))

            ink = "—"
            if "pixels" in r:
                ink = " → ".join(
                    "—" if r[k]["region"] == "absent" else f'{100*r[k]["covered"]/r["pixels"]:.1f}'
                    for k in ("N", "variant")
                )
            extra = "—" if r["call_s"] is None else f'{r["extra"] or "invalid"} {r["call_s"]:.3f}'
            cells = [
                r["png"][:12],
                r["family"],
                str(r["grid"]),
                r["category"],
                r["expected"],
                ink,
                values("text", lambda x: str(int(x))),
                values("action"),
                values("invalid"),
                extra,
                values("seconds", lambda t: f"{t:.3f}"),
            ]
            rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    frames, stats = report(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        dest = Path(sys.argv[2])
        dest.mkdir(mode=0o700)
        (dest / "comparison.jsonl").write_text(lines(frames))
        (dest / "frames.md").write_text(table(frames))
        (dest / "statistics.json").write_text(json.dumps(stats, indent=2, allow_nan=False) + "\n")
    for s in SPLITS:
        g = stats["groups"][s + "/all"]
        print(s, g["frames"], "N / variant p95", *(g[k]["seconds"]["p95"] for k in ("N", "variant")))
    print({k: v for k, v in stats.items() if k != "groups"})
    sys.exit(0 if stats["recommend_addition"] else 1)
