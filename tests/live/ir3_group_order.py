"""Opt-in H22. Drive H21 through the real viewport and inspect every physical step."""

import json
import math
import os
import shutil
from itertools import combinations, pairwise
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, Vector3
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/group_order_plan_v3.json"
TRIO = ["ada", "ben", "cam"]


def doorway():
    # Trusted metric fixture. Model output never supplies geometry or input events.
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    zone = ir.zones[0]
    zone.room.width, zone.room.depth = 16, 10
    zone.transform.position = Vector3(x=7, y=2, z=3)
    zone.transform.rotation_degrees.y = 25
    entities = {e.entity_id: e for e in ir.entities}
    for key, x, z in (
        ("ada", -5.5, -1),
        ("ben", -5.5, 0.3),
        ("cam", -5.5, 1.6),
        ("counter", -3.4, -4),
        ("barista", -3.4, -3),
        ("guest", -5, -4),
    ):
        entities[key].transform.position = Vector3(x=x, y=0, z=z)
    # 1.4 m opening at x = -1.8. The third wall isolates a real strip of floor.
    entities["divider"] = entities["south"].model_copy(deep=True, update={"entity_id": "divider"})
    ir.entities.append(entities["divider"])
    for key, x, z, depth in (("north", -1.8, -1.85, 6.3), ("south", -1.8, 3.85, 2.3), ("divider", 5.2, 0, 10)):
        transform = entities[key].transform
        transform.position = Vector3(x=x, y=0, z=z)
        transform.scale = Vector3(x=0.5, y=2, z=depth)
    return ir


async def run_group(tmp_path):
    project = Path(integrate_godot_project("group", doorway().model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H22 "))
    return report


def _check_path(points, goal, crossing):
    assert max(map(math.dist, points, points[1:])) <= 3 / 60 + 0.0001
    assert all(abs(y) < 0.002 for _, y, _ in points)
    assert math.dist(points[-1], goal) <= 0.1
    assert len(points) > 15 and all(math.dist(p, points[-1]) < 0.001 for p in points[-15:])
    if crossing:
        assert crossing * (points[0][0] + 1.8) < -2 and crossing * (points[-1][0] + 1.8) > 2
        # Both slab corners and the straight sides must clear the actual capsule.
        clearance = min(math.hypot(max(abs(x + 1.8) - 0.25, 0), max(0.7 - abs(z - 2), 0)) for x, _, z in points)
        assert clearance >= 0.35
        assert any(abs(x + 1.8) < 0.0251 and 1.65 <= z <= 2.35 for x, _, z in points)


def check_group(r):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["hz"] == 60 and r["speed"] == 1 and r["ignored"] == 0
    assert r["barista_orders"] == 0 and 0 <= r["barista_drift"] < 0.001
    assert math.dist(r["cook"], r["counter"]) == pytest.approx(1, abs=0.001)
    removed, survivors = r["removed"], r["survivors"]
    assert removed in TRIO and survivors == [key for key in TRIO if key != removed]
    first, out, island, back, replaced, single = r["legs"]
    assert all(leg["selection"] == TRIO for leg in (first, out, island, back))
    assert replaced["selection"] == survivors and len(single["selection"]) == 1
    assert single["selection"][0] in survivors
    assert all(prev["positions"][-1] == leg["positions"][0] for prev, leg in pairwise(r["legs"]))
    assert all(p == out["positions"][-1] for p in island["positions"])
    assert removed in back["positions"][0] and removed not in back["positions"][-1]
    assert all(set(row) == set(survivors) for row in single["positions"])
    (stopped,) = set(survivors) - set(single["selection"])
    assert math.dist(replaced["positions"][0][stopped], replaced["positions"][-1][stopped]) > 0.25
    assert all(math.dist(row[stopped], single["positions"][0][stopped]) < 0.001 for row in single["positions"])

    targets = [(-6.5, -2.3), (2.8, 2), (6.6, 2), (-5, 1.7), (-3, 2), (-6.5, 1.5)]
    statuses = ["cancelled", "completed", "failed", "partial", "cancelled", "completed"]
    assert sorted({e["id"] for e in r["events"]}) == list(range(1, 7))
    assert [route[0] for route in r["routes"]] == [1, 2, 2, 2, 4, 4, 4, 5, 6]
    for i, (leg, (x, z), status) in enumerate(zip(r["legs"], targets, statuses, strict=True), 1):
        ids = leg["selection"]
        events = [e for e in r["events"] if e["id"] == i]
        assert [e["status"] for e in events] == ["moving"] * (len(events) - 1) + [status]
        for event in events:
            assert event["action"] == "move" and event["target"] == pytest.approx([x, 0, z], abs=0.001)
            assert sorted(event["members"]) == ids
        final = events[-1]["members"]
        routes = [route for route in r["routes"] if route[0] == i]
        for _, key, goal, error, tick in routes:
            assert key in ids and 0 <= error <= 0.1 and goal == final[key]["target"]
            assert events[0]["tick"] <= tick <= events[-1]["tick"]
            assert math.dist(goal, [x, 0, z]) <= 1.151
            assert any(e["members"][key]["status"] == "moving" for e in events)
        if status == "cancelled":
            assert all(member["status"] == "cancelled" for member in final.values())
            assert events[-1]["tick"] == next(e["tick"] for e in r["events"] if e["id"] == i + 1)
            continue
        assert status in leg["hud"]
        if status == "failed":
            assert all(m == {"status": "unreachable"} for m in final.values())
            assert "unreachable" in leg["hud"] and "0/3" in leg["hud"]
            continue
        assert sorted(route[1] for route in routes) == ids
        assert all(math.dist(a["target"], b["target"]) >= 1 for a, b in combinations(final.values(), 2))
        positions = leg["positions"]
        assert all(math.dist(a, b) >= 0.699 for row in positions for a, b in combinations(row.values(), 2))
        assert f"{len(ids) - int(i == 4)}/{len(ids)}" in leg["hud"]
        for key in ids:
            if i == 4 and key == removed:
                assert final[key]["status"] == "unavailable" and "unavailable" in leg["hud"]
                assert math.dist(positions[0][key], positions[8][key]) > 0.25
                continue
            assert final[key]["status"] == "arrived" and key in leg["hud"]
            _check_path([p[key] for p in positions], final[key]["target"], {2: 1, 4: -1}.get(i, 0))


async def test_ir3_group_order(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_group(tmp_path)
    for frame in (1, 2):
        with Image.open(tmp_path / "output" / f"frame-{frame}.png") as image:
            assert image.size == (960, 540)
    artifacts = Path(os.getenv("IR3_GROUP_ORDER_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-group-order"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
    check_group(report)
    for event in report["events"]:
        if event["status"] != "moving":
            print("H22", event["id"], event["status"], event["members"])
    print("Barista", report["barista_orders"], "orders, max drift", report["barista_drift"], "m")
