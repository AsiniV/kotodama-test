"""Opt-in H18. Test the same worker input against two different IR prices."""

import json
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

FIXTURE = paths.REPO_ROOT / "tests/fixtures/rewards_plan_v3.json"
PRICES = (5, 7)


def build(tmp_path, price):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    ir.ledger.exchanges[0].price[0].quantity = price
    return Path(integrate_godot_project("cafe", ir.model_dump_json(), workspace_path=tmp_path))


async def run_rewards(tmp_path, price):
    project = build(tmp_path, price)
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=90, kind="playtest", scenario={"max_frames": 1800})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H18 "))
    return report


def check_rewards(r, price):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["hz"] == 60 and r["speed"] == 1
    assert r["targets"] == [
        "outfit",
        "bar",
        "guest",
        "guest",
        "roaster",
        "outfit",
        "outfit",
        "roaster",
        "roaster",
        "outfit",
    ]
    checks = (
        "forged",
        "poor",
        "served",
        "locked",
        "outfit",
        "rebuy",
        "callback",
        "roaster",
        "repeat_sale",
        "reload0",
        "reload1",
        "after_reload",
    )
    assert r["unchanged"] == dict.fromkeys(checks, True)
    assert r["loads"] == ["cafe", "arena"] * 3 + ["cafe"]
    assert len({v[0] for v in r["views"]}) == 3
    assert [v[1:] for v in r["views"]] == [[True, False], [False, True], [False, True]]

    poor = r["poor"]
    assert poor["items"] == {"leaves": 2, "beans": 4} and poor["damage"] == 2 and not poor["journal"]
    assert "Insufficient funds" in poor["hud"] and f"{price} coins" in poor["hud"]
    assert r["ready"]["order"] == "ready" and r["ready"]["items"] == {"leaves": 0, "beans": 4, "tea": 1}
    paid = {"leaves": 0, "tea": 0, "beans": 4, "coins": 7}
    for key in ("paid", "locked"):
        assert r[key]["order"] == "served" and r[key]["items"] == paid and r[key]["damage"] == 2
    assert "Locked    roaster" in r["locked"]["hud"] and "Find fang" in r["locked"]["hud"]
    armed = dict(paid, coins=7 - price, blade=1)
    assert r["armed"]["items"] == armed and r["armed"]["damage"] == 6 and "Attack  6" in r["armed"]["hud"]
    assert r["armed"]["enemy_hp"] == 6 and r["hits"] == [["player", "wolf", 1, 11], ["wolf", "player", 6, 0]]
    assert r["defeat"][:3] == ["wolf", "player", "defeat:wolf"]
    won = dict(armed, fang=1)
    for sample in (r["defeat"][3], r["won"], r["open"]):
        assert sample["enemy_hp"] == 0 and sample["items"] == won
        assert sample["journal"][-3:] == ["defeat:wolf", "reward:drop", "reward:improve"]
    assert r["won"]["zone"] == "arena" and r["open"]["zone"] == "cafe"
    assert "E    roaster" in r["open"]["hud"] and "fang  1" in r["open"]["hud"]
    sale = dict(won, beans=2, coins=11 - price)
    assert r["trades"] == [
        ["outfit", "player", "exchange:outfit:1", 6, armed],
        ["roaster", "player", "exchange:roaster:1", 6, sale],
    ]
    assert r["sale"] == r["end"]
    assert r["end"]["items"] == sale and r["end"]["damage"] == 6 and r["end"]["enemy_hp"] == 0
    assert r["end"]["journal"] == [
        "order:A1:cooking",
        "order:A1:ready",
        "order:A1:served",
        "exchange:outfit:1",
        "reward:arm",
        "defeat:wolf",
        "reward:drop",
        "reward:improve",
        "exchange:roaster:1",
    ]
    assert set(r["operations"]) == set(r["end"]["journal"])
    for key, command, cause in (
        ("arm", "equip", "exchange:outfit:1"),
        ("drop", "grant", "defeat:wolf"),
        ("improve", "unlock", "reward:drop"),
    ):
        assert r["operations"]["reward:" + key] == {"action": command, "actor_id": "player", "cause": cause}


@pytest.mark.parametrize("price", PRICES)
async def test_ir3_rewards(tmp_path, price):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_rewards(tmp_path, price)
    check_rewards(report, price)
    artifacts = Path(os.getenv("IR3_REWARDS_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-rewards"))
    shutil.copytree(tmp_path / "output", artifacts / str(price), dirs_exist_ok=True)
    print("H18", price, report["hits"], report["loads"], report["end"]["items"])
