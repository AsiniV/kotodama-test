"""Opt-in H17. The installed v3 project stays unchanged. Only the worker gets the probe."""

import json
import math
import os
import shutil
from itertools import pairwise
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

FIXTURE = paths.REPO_ROOT / "tests/fixtures/brain_plan_v3.json"


async def run_brain(tmp_path):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    project = Path(integrate_godot_project("cafe", ir.model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 1800})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H17 "))
    return report


def check_brain(r):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["hz"] == 60 and r["speed"] == 1
    assert r["loads"] == ["cafe", "arena"] * 2 and r["doors"] == [[True, 2]] * 3
    assert r["paused"] and r["resumed"] == r["working"]
    assert not r["conflicts"] and r["steps"] > r["moving"] > 150
    assert r["max_requests"] == 1 and 0.049 <= r["max_step"] <= 3 / r["hz"] + 0.0001
    assert 0 <= r["delta_error"] < 0.00001
    assert r["work_ticks"] * 1000 / r["hz"] == 2400

    def phase(key, actor, state, source="", target=""):
        sample = r[key]
        assert (sample["id"], sample["state"], sample["source"], sample["target"]) == (actor, state, source, target)
        return sample

    for key in ("start", "working", "back", "restarted", "rebuilt"):
        work = phase(key, "worker", "WORK", "work", "bar")
        assert work["order"] == "cooking" and math.dist(work["position"], [-3, 0, 0]) <= 1.5
    sent = phase("sent", "worker", "MOVE", "player")
    returning = phase("returning", "worker", "MOVE", "work", "bar")
    timeline = [r[k] for k in ("start", "working", "sent", "returning", "back", "restarted")]
    assert len({s["body"] for s in timeline}) == 1
    assert all(a["tick"] < b["tick"] for a, b in pairwise(timeline))
    assert r["start"]["position"] == r["working"]["position"]
    assert r["start"]["ms"] > r["working"]["ms"] == sent["ms"] == returning["ms"]
    assert returning["ms"] > r["back"]["ms"] > r["restarted"]["ms"] > 0
    assert len(r["orders"]) == 2
    (actor, goal, reason, end), (leaving, point, result, stopped) = r["orders"]
    assert (actor, reason) == ("worker", "arrived") and math.dist(goal, [2, 0, 2]) < 0.001
    assert math.dist(end, goal) <= 0.1 and math.dist(returning["position"], end) <= 0.051
    assert (leaving, result) == ("worker", "zone_changed") and math.dist(point, [3, 0, 2]) < 0.001
    assert math.dist(stopped, point) > 1 and math.dist(stopped, r["rebuilt"]["position"]) <= 0.1
    assert r["rebuilt"]["body"] != sent["body"]
    ready = phase("ready", "worker", "IDLE")
    assert ready["body"] == r["rebuilt"]["body"] and ready["ms"] == 0 and ready["order"] == "ready"
    assert r["stock"] == {"leaves": 0, "tea": 1} and r["journal"] == ["order:A1:cooking", "order:A1:ready"]

    chase = phase("chase", "wolf", "MOVE", "combat", "guard")
    attack = phase("attack", "wolf", "ATTACK", "combat", "guard")
    assert chase["body"] == attack["body"] and chase["ms"] == attack["ms"] == r["restarted"]["ms"]
    assert math.dist(chase["position"], [0, 0, -2.5]) > 2.7 >= math.dist(attack["position"], [0, 0, -2.5])
    before = phase("before_loss", "wolf", "ATTACK", "combat", "guard")
    dropped = phase("dropped", "wolf", "IDLE")
    lost = phase("lost", "wolf", "IDLE")
    assert r["removed"] and before["body"] == dropped["body"] == lost["body"] != chase["body"]
    assert dropped["tick"] - before["tick"] == 2 and lost["tick"] - dropped["tick"] >= 60
    assert before["position"] == dropped["position"] == lost["position"]
    assert r["friend_hp"] == 8 and r["player_hp"] == 12
    assert r["hits"] and r["hits"][0][0] <= attack["tick"] < r["hits"][-1][0]
    last = -48
    for i, (tick, target, actor, damage, hp, distance, friendly_distance, overlap) in enumerate(r["hits"], 1):
        assert last + 48 <= tick <= before["tick"] and (target, actor) == ("guard", "wolf")
        assert damage == 2 and hp == 12 - i * damage and overlap and friendly_distance < distance <= 2.7
        last = tick


async def test_ir3_brain(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_brain(tmp_path)
    check_brain(report)
    artifacts = Path(os.getenv("IR3_BRAIN_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-brain"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
    for sample in report["changes"]:
        print(
            "H17",
            sample["tick"],
            sample["id"],
            sample["body"],
            sample["state"],
            sample["source"],
            sample["target"],
            sample["position"],
            sample["ms"],
        )
    print(
        "H17",
        report["steps"],
        "ticks,",
        report["max_requests"],
        "max movement requests,",
        report["work_ticks"],
        "work ticks, hits",
        report["hits"],
    )
