"""Opt-in H15. Only the private worker snapshot contains the trusted input driver."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/melee_plan_v3.json"


def plan(case):
    data = json.loads(FIXTURE.read_bytes())
    if case == "loss":
        data["player_combat"]["melee"]["radius"] = 1.9
        data["player_combat"]["max_health"] = 1
    return GamePlan3D.model_validate(data)


async def run_melee(tmp_path, case):
    ir = assemble_game_ir_v3(plan(case))
    project = Path(integrate_godot_project("arena", ir.model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    scenario = {"max_frames": 1100, "loss": case == "loss"}
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario=scenario)
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H15 "))
    return report


def check_melee(report, case):
    loss = case == "loss"
    radius = 1.9 if loss else 2.25
    initial = 1 if loss else 10
    assert report["scene"] == "res://scenes/room_3d.tscn" and report["display"] == "X11"
    assert report["speed"] == 1 and report["hz"] == 60 and report["radius"] == pytest.approx(radius)
    assert report["loads"] == ["cafe", "arena"] * (1 if loss else 3)
    assert report["paused"] is True
    target, actor = ("player", "bandit") if loss else ("bandit", "player")
    defeat = "defeat:" + target
    record = {"action": "defeat", "actor_id": actor, "owner_id": target}
    assert report["defeats"] == [[target, actor, defeat, record]]
    exchange = "exchange:clerk:1"
    assert report["journal"] == {
        exchange: {
            "action": "exchange",
            "actor_id": "player",
            "owner_id": "clerk",
            "quantity": 1,
            "source_id": "player",
            "recipient_id": "player",
        },
        defeat: record,
    }

    def sample(stage, player_hp, enemy_hp, hits, presses):
        s = report[stage]
        zone = "cafe" if stage in ("service", "away", "left") else "arena"
        assert s["zone"] == s["view"] == zone and s["same"] is True
        if player_hp == 0:
            assert s["hud"] == "Defeated"
        else:
            assert ("attack" in s["hud"]) == (zone == "arena")
        assert s["health"] == {"clerk": 4, "friend": 8, "rival": 6, "player": player_hp, "bandit": enemy_hp}
        assert s["hits"] == hits and s["presses"] == presses
        assert s["items"] == {"ore": 0, "coins": 2}
        assert s["operations"] == ([exchange, defeat] if 0 in (player_hp, enemy_hp) else [exchange])
        if zone == "arena":
            assert s["enemy"] == [enemy_hp > 0, enemy_hp == 0, f"bandit [red]  {enemy_hp}/7"]
        return s

    service = sample("service", initial, 7, 0, 0)
    assert service["overlaps"] == ["clerk"] and service["distances"]["clerk"] < radius
    far = sample("far", initial, 7, 0, 1)
    assert min(far["distances"].values()) > radius and "bandit" not in far["overlaps"]
    friend = sample("friendly", initial, 7, 0, 2)
    assert friend["overlaps"] == ["friend"] and friend["distances"]["friend"] < radius
    resumed = sample("resumed", initial, 7, 0, 2)
    assert set(resumed["overlaps"]) == {"bandit", "friend"}
    assert resumed["distances"]["friend"] < resumed["distances"]["bandit"] < 2.1
    stages = ["far", "friendly"] + (["short"] if loss else ["hit", "cooldown", "recovered", "pair", "returned"])
    assert report["attacks"] == [["combat", report[stage]["tick"]] for stage in stages]

    if loss:
        short = sample("short", 1, 7, 0, 3)
        assert "bandit" in short["overlaps"] and short["distances"]["bandit"] > radius
        sample("loss", 0, 7, 1, 3)
        assert report["game_state"] == "GAME_OVER"
        assert report["damage"] == [["player", "bandit", 1, 0, 0, True]]
        return

    assert len(set(report["views"])) == len(report["views"]) == 3
    assert report["damage"] == [
        ["player", "bandit", 2, 8, 8, False],
        ["bandit", "player", 3, 4, 4, False],
        ["bandit", "player", 3, 1, 1, False],
        ["bandit", "player", 1, 0, 0, True],
    ]
    sample("incoming", 8, 7, 1, 2)
    hit = sample("hit", 8, 4, 2, 3)
    retry = sample("cooldown", 8, 4, 2, 4)
    held = sample("held", 8, 4, 2, 4)
    recovered = sample("recovered", 8, 1, 3, 5)
    assert retry["tick"] - hit["tick"] == 24 < 0.6 * report["hz"] < held["tick"] - hit["tick"] == 44
    assert recovered["tick"] == held["tick"]
    for s in (hit, retry, held, recovered):
        assert "bandit" in s["overlaps"] and s["distances"]["bandit"] < radius
    sample("away", 8, 1, 3, 5)
    sample("wounded", 8, 1, 3, 5)
    pair = sample("pair", 8, 1, 3, 5)
    assert set(pair["overlaps"]) == {"bandit", "rival"}
    assert pair["distances"]["bandit"] < pair["distances"]["rival"] < radius
    dead = sample("defeat", 8, 0, 4, 6)
    assert dead["tick"] - pair["tick"] == 45 and dead["overlaps"] == ["rival"]
    sample("left", 8, 0, 4, 6)
    returned = sample("returned", 8, 0, 4, 7)
    assert returned["distances"]["bandit"] < radius and returned["overlaps"] == ["friend"]


@pytest.mark.parametrize("case", ["win", "loss"])
async def test_ir3_melee(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_melee(tmp_path, case)
    check_melee(report, case)
    output = tmp_path / "output"
    for frame in (1, 1100):
        with Image.open(output / f"frame-{frame}.png") as image:
            assert image.size == (960, 540)
            image.verify()
    artifacts = Path(os.getenv("IR3_MELEE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-melee"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
    print("H15", case, report["attacks"], report["damage"], report["defeats"])
