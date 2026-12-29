"""Opt-in H51. Vary both rendering and physics inside the private Godot worker."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/projectile_plan_v3.json"
LANES = {"near": (0, -1.6), "far": (0, -6), "friend": (-2, 0), "behind": (-5, 0), "covered": (5, 0), "late": (0, 8.15)}
RATES = (15, 60)
SPEEDS = {24: 322, 240: 32}


def arena(speed):
    plan = GamePlan3D.model_validate_json(FIXTURE.read_bytes())
    weapon = plan.player_combat.projectile
    weapon.speed_mps, weapon.lifetime_ms = speed, SPEEDS[speed]
    ir = assemble_game_ir_v3(plan)
    ir.zones[0].room.width = ir.zones[0].room.depth = 24
    for entity in ir.entities:
        entity.transform.position.x, entity.transform.position.z = LANES[entity.entity_id]
    return ir


async def run_shots(tmp_path, speed, hz):
    project = Path(integrate_godot_project("range", arena(speed), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"hz": hz, "max_frames": 300})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H51 "))
    return report


def check_shots(report, speed, hz):
    assert report["hz"] == report["cap"] == hz and report["display"] == "X11"
    assert report["fps"] == pytest.approx(report["frames"] * 1_000_000 / report["elapsed_us"])
    assert report["capture"] == [True, True, 0] and report["released"] is True
    assert report["cooldown"] == pytest.approx(0.010) and report["excess_rejected"] is True
    assert report["wall"] == pytest.approx([1.13, 0.02])
    assert report["damage"] == [
        ["near", "near", "player", 2, 3, 3],
        ["melee", "near", "player", 3, 0, 0],
        ["far", "far", "player", 2, 1, 1],
        ["finish", "far", "player", 1, 0, 0],
    ]
    assert report["health"] == {"player": 10, "near": 0, "far": 0, "friend": 6, "behind": 7, "covered": 8, "late": 9}
    assert report["defeats"] == [[name, "player", f"defeat:{name}"] for name in ("near", "far")]
    assert report["journal"] == {
        op: {"action": "defeat", "actor_id": actor, "owner_id": target} for target, actor, op in report["defeats"]
    }
    assert report["feedback"] == ["hit:near:3", "hit:near:0", "hit:far:1", "hit:far:0"]
    assert report["receipts"] == [
        [i, op, d[3]] for i, (op, d) in enumerate(zip(report["feedback"], report["damage"], strict=True), 1)
    ]
    # The eye at 1.60 m cuts the upper hemisphere of a 1.8 m capsule 0.15 m above its center.
    front = math.sqrt(0.35**2 - 0.15**2)
    reach = speed * SPEEDS[speed] / 1000
    assert reach < LANES["late"][1] - front < math.ceil(reach * hz / speed) * speed / hz
    expected = {
        "near": (1.6 - front, 1),
        "far": (6 - front, 3),
        "finish": (6 - front, 4),
        "wall": (1.12, 4),
        "friendly": (2 - front, 4),
        "expiry": (reach, 4),
        "miss": (reach, 4),
    }
    assert report["shots"].keys() == expected.keys()
    for ticket, (stage, (distance, damage_count)) in enumerate(expected.items(), 1):
        shot = report["shots"][stage]
        assert shot["owner"] is True and shot["origin_error"] < 1e-5 and shot["alignment"] > 0.99999
        assert shot["speed"] == pytest.approx(speed) and shot["ticket"] == ticket
        assert shot["ticks"] == math.ceil(distance * hz / speed)
        assert shot["distance"] == pytest.approx(distance, abs=0.001)
        assert shot["damage_count"] == damage_count and shot["active"] == 0
    pool = report["pool"]
    assert pool["size"] == 4 and pool["same"] is True and pool["tickets"] == pool["visible"] == 0
    assert pool["attempts"] == 32
    if speed == 24:
        assert report["peak"] == 4 and 4 < pool["launched"] < pool["attempts"]
    else:
        assert 0 < report["peak"] <= 4 and pool["launched"] == pool["attempts"]


def compare(reports):
    for speed in SPEEDS:
        low, high = (reports[speed, hz] for hz in RATES)
        assert high["fps"] > low["fps"] * 1.2, "Two distinct measured frame rates required"
        for key in ("damage", "defeats", "journal", "health", "receipts", "feedback"):
            assert low[key] == high[key]


async def test_ir3_projectile(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    artifacts = Path(os.getenv("IR3_PROJECTILE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-projectile"))
    reports = {}
    for speed in SPEEDS:
        for hz in RATES:
            case = f"{speed}mps-{hz}hz"
            folder = tmp_path / case
            report = await run_shots(folder, speed, hz)
            check_shots(report, speed, hz)
            reports[speed, hz] = report
            shutil.copytree(folder / "output", artifacts / case, dirs_exist_ok=True)
            print("H51", case, round(report["fps"], 1), "fps", report["damage"], report["pool"])
    compare(reports)
