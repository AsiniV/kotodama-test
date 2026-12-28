"""Opt-in H25. Exercise the installed sandbox, native saves and the H17 worker in Godot."""

import json
import math
import os
import shutil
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

FIXTURE = paths.REPO_ROOT / "tests/fixtures/rebuild_plan_v3.json"


def workshop():
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    zone = next(z for z in ir.zones if z.zone_id == ir.start_zone_id)
    zone.room.width, zone.room.depth = 16, 10
    zone.transform.position = Vector3(x=7, y=2, z=3)
    zone.transform.rotation_degrees.y = 25
    # The only opening spans z=-0.5..1.5. A 1 m deep bench leaves two
    # collision-free 0.5 m slits, narrower than the 0.70 m H05 capsule.
    positions = {
        "north": (3, -2.75), "south": (3, 3.25), "worker": (-5, 0.5),
        "bar": (-6, -3), "guest": (-4, -3), "door": (5, 0.5),
    }
    ir.spawn_transform.position = Vector3(x=-5, y=0, z=2.5)
    for entity in ir.entities:
        if entity.zone_id == zone.zone_id:
            x, z = positions.get(entity.entity_id, (-5, 2.5))
            entity.transform.position = Vector3(x=x, y=0, z=z)
            if entity.entity_id in ("north", "south"):
                entity.transform.scale = Vector3(x=0.5, y=2, z=4.5 if entity.entity_id == "north" else 3.5)
    return ir


async def run_rebuild(tmp_path):
    project = Path(integrate_godot_project("rebuild", workshop().model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_name("ir3_build.gd"), driver.with_name("build_driver.gd"))
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    assert logs[1].count("Local save: loaded") == 4
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H25 "))
    return report


async def test_ir3_rebuild(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb for real rebuilds")
    report = await run_rebuild(tmp_path)
    check_rebuild(report)
    for frame in (1, 2):
        with Image.open(tmp_path / "output" / f"frame-{frame}.png") as image:
            assert image.size == (960, 540)
    print("H25", report["events"], "worker samples", len(report["outbound"]["positions"]))
    artifacts = Path(os.getenv("IR3_REBUILD_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-rebuild"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)


def _travel(leg, start, goal, *, detour):
    points = leg["positions"]
    assert leg["reason"] == "arrived" and len(points) > 100
    assert math.dist(points[0], start) <= 0.1 and math.dist(points[-1], goal) <= 0.1
    assert max(map(math.dist, points, points[1:])) <= 3 / 60 + 0.0002
    if detour:
        # Minimum distance to the entire footprint, including both corners.
        clearance = min(
            math.hypot(max(abs(x + 2) - 1, 0), max(abs(z - goal[1]) - 0.5, 0)) for x, z in points
        )
        assert clearance >= 0.35
    else:
        assert max(abs(z - goal[1]) for _, z in points) < 0.02


def check_rebuild(r):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["yaw"] == 25 and r["hz"] == 60
    assert math.isclose(r["radius"], 0.35, abs_tol=1e-6) and math.isclose(r["bake"], 0.4, abs_tol=1e-6)
    assert r["events"] == [
        ["build", "inactive", 10], ["build", "exit", 10], ["build", "ok", 5],
        ["move_build", "exit", 5], ["move_build", "ok", 5], ["move_build", "ok", 5],
        ["remove_build", "ok", 10], ["remove_build", "missing", 10], ["remove_build", "missing", 10],
        ["build", "ok", 5], ["remove_build", "missing", 5], ["build", "ok", 0],
    ]
    first = "build:workbench:workshop:-3:0"
    new = first + ":4"
    assert r["edits"] == [
        ["build", first, 5], ["move_build", first, 5], ["move_build", first, 5],
        ["remove_build", first, 10], ["build", new, 5], ["build", "build:workbench:workshop:-3:2", 0],
    ]
    for key, before in (("aborted", "initial"), ("blocked", "initial"), ("blocked_move", "placed")):
        row = r[key]
        assert row["unchanged"] and row["same_map"] and row["state"] == r[before]
        if key == "aborted":
            assert "Ready" in row["preview"]
        else:
            assert "Exit blocked" in row["preview"] and "Exit blocked" in row["after"]
    assert r["initial"]["journal"] == {}
    assert r["placed"] == r["loaded"] and r["moved"] == r["moved_load"]
    assert r["removed"] == r["removed_load"] and r["reused"] == r["reused_load"]
    assert r["retry"] == r["retry_load"] == r["stale"] == "missing"
    for key in ("initial", "removed"):
        assert r[key]["coins"] == 10 and r[key]["bodies"] == [] and r[key]["placements"] == {}
    journal = {}
    for key, action, uid, z in (
        ("placed", "build", first, 0.5), ("moved", "move_build", first, -1.5),
        ("returned", "move_build", first, 0.5), ("removed", "remove_build", first, 0.5),
        ("reused", "build", new, 0.5),
    ):
        row = r[key]
        record = {
            "action": action, "actor_id": "player", "instance_id": uid, "object_id": "workbench",
            "zone_id": "workshop", "x": -2, "z": z, "turn": 0,
        }
        journal[uid if action == "build" else f"{action}:{uid}:{len(journal)}"] = record
        assert row["journal"] == journal
        if key != "removed":
            assert row["coins"] == 5 and row["placements"] == {uid: record}
            assert len(row["bodies"]) == 1
            body = row["bodies"][0]
            assert body["id"] == uid and body["solid"] and body["box"] and body["meshes"] > 0
            assert body["pose"] == [-2, 0, z, 0]
    start, goal = [-5, 0.5], [5, 0.5]
    for key in ("initial", "placed", "moved", "returned", "removed", "reused"):
        route = r[key]["route"]
        assert route and route[0] == start and route[-1] == goal
        deviation = max(abs(z - 0.5) for _, z in route)
        if key in ("initial", "moved", "removed"):
            assert deviation < 0.01
        else:
            assert deviation >= 0.85
    for key in ("outbound", "repeated", "direct"):
        leg = r[key]
        assert leg["airborne"] == leg["contacts"] == 0 and len(leg["paths"]) == 1
        if key == "direct":
            _travel(leg, goal, start, detour=False)
        else:
            _travel(leg, start, goal, detour=True)
    assert r["outbound"]["paths"] == r["repeated"]["paths"]
    a, b = r["outbound"]["positions"], r["repeated"]["positions"]
    assert len(a) == len(b) and max(map(math.dist, a, b)) < 0.001
    reroute = r["reroute"]
    _travel(reroute, [-5, 2.5], [1, 2.5], detour=True)
    assert len(reroute["paths"]) == 2
    (old, straight), (fresh, detour) = reroute["paths"]
    assert fresh > old and max(abs(z - 2.5) for _, z in straight) < 0.01
    assert max(abs(z - 2.5) for _, z in detour) >= 0.85
