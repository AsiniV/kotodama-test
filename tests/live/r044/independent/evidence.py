"""Reconcile private failure and transport receipts without publishing pytest logs."""

import json
import sys
from pathlib import Path

from tests.live.r044.seal import lines, read
from tests.live.r044.v5.inspect_png import calls, result
from tests.live.r044.v5.known import require
from tests.live.r044.v5.profile import POLICY, check_header
from tests.live.r044.v5.score import check_call


def validate_row(worker, row):
    require(row["profile"] == worker["profile"] and row["version"] == POLICY, "wrong worker")
    require(row["cached"] is False and 0 < row["seconds"] <= 20, "failed measurement")
    require(len(row["health"]) == 2 and max(row["health"]) <= 2, "health")
    for kind, call in calls(row):
        check_call(kind, call)
    require(all(row[k] == v for k, v in result(row).items()), "unexpected diagnostic result")


def validate_transport(rows):
    require(len(rows) == 8, "incomplete transport")
    worker = rows[0]["worker"]
    check_header(worker)
    require(rows[-1] == {"reaped": True, "product_cache_unchanged": True}, "worker cleanup")
    for key in ("post", "view", "rgba"):
        require(len({x[key] for x in rows[1:7:2]}) == 3, "duplicate request or output")
    require(len({x["diagnostic"]["seed_sha"] for x in rows[2:7:2]}) == 3, "duplicate seed")
    for trace, observed in zip(rows[1:7:2], rows[2:7:2], strict=True):
        row = observed["diagnostic"]
        validate_row(worker, row)
        require(trace["post_status"] == trace["view_status"] == trace["history_status"] == 200, "HTTP error")
        require(
            trace["calls"] == trace["frames"] == 1 and trace["origin"] == row["source"] == "comfyui",
            "wrong source or count",
        )
        require(trace["input"] == trace["view"] == row["save_image"] == row["png"], "PNG mismatch")
        require(trace["rgba"] == trace["frame"] == row["rgba"], "RGBA mismatch")
        require(trace["policy"] == row["version"] and trace["context"] == row["context"], "context")
        require(
            trace["decision"] == "hold" and trace["allowed"] is False and "published" not in trace,
            "unexpected publication",
        )


def validate_controls(rows):
    require(
        [r["event"] for r in rows]
        == [
            "startup",
            "cold",
            "warm",
            "new_bytes",
            "new_pixels",
            "new_context",
            "new_version_key",
            "new_source",
            "unavailable",
            "restart",
            "timeout",
            "cleanup",
        ],
        "incomplete controls",
    )
    check_header(rows[0])
    check_header(rows[9])
    cold, warm = rows[1:3]
    validate_row(rows[0], cold)
    require(
        warm["cached"] is True
        and warm["views"] == cold["views"]
        and len(warm["health"]) == 1
        and warm["health"][0] <= 2,
        "warm",
    )
    for row, delta in zip(rows[3:8], [{"png"}, {"png", "rgba"}, {"context"}, {"version_key"}, {"source"}], strict=True):
        validate_row(rows[0], row)
        require(
            {k for k in ("png", "rgba", "context", "version_key", "source") if row[k] != cold[k]} == delta,
            "wrong change",
        )
    require(rows[8]["exited"] and not rows[8]["cached"], "dead worker hit")
    require(
        rows[10]["request_sent"]
        and rows[10]["stopped"]
        and rows[10]["seconds"] >= 20
        and rows[10]["cache_entries"] == 0,
        "missing timeout",
    )
    require(
        rows[11]["processes_reaped"] == 2 and rows[11]["product_cache_unchanged"] and rows[11]["cache_entries"] == 0,
        "cleanup",
    )


def extract(folder, dest):
    rows = []
    for line in (folder / "transport.log").read_text().splitlines():
        # Pytest may prefix the next printed object with a test-progress marker.
        line = line.lstrip("F.E ")
        if line.startswith(('{"worker":', '{"allowed":', '{"diagnostic":', '{"reaped":')):
            rows.append(json.loads(line))
    validate_transport(rows)
    controls = read(folder / "controls.jsonl")
    validate_controls(controls)
    dest.mkdir()
    (dest / "transport.jsonl").write_text(lines(rows))
    (dest / "controls.jsonl").write_text(lines(controls))
    exits = {name: int((folder / f"{name}.exit").read_text()) for name in ("controls", "pytest", "transport", "server")}
    (dest / "exits.json").write_text(json.dumps(exits, indent=2) + "\n")


if __name__ == "__main__":
    extract(*map(Path, sys.argv[1:]))
