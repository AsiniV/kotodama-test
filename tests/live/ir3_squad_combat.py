"""Opt-in H23. Only a private worker snapshot receives the trusted input driver."""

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

FIXTURE = paths.REPO_ROOT / "tests/fixtures/squad_combat_plan_v3.json"
TRIO = ["ada", "ben", "cam"]
CASES = ["victory", "removed", "cook_lost"]


def battlefield(case):
    plan = GamePlan3D.model_validate_json(FIXTURE.read_bytes())
    if case == "cook_lost":
        plan.ledger.order.worker_id = "ben"
    ir = assemble_game_ir_v3(plan)
    # Metric test layout. Both possible cooks start at the counter. The
    # decoy is closer than the clicked enemy when the attackers swing.
    ir.zones[0].room.width, ir.zones[0].room.depth = 14, 10
    ir.spawn_transform.position = Vector3(x=-5.4, y=0, z=-2.2)
    positions = {
        "ada": (-3.6, -3.3), "ben": (-3.25, -2.2), "cam": (-3.6, -1.1),
        "counter": (-4.55, -2.8), "guest": (2, 2), "wolf": (4.4, -2.2), "decoy": (0.65, -3.65),
    }
    for entity in ir.entities:
        if entity.entity_id in positions:
            x, z = positions[entity.entity_id]
            entity.transform.position = Vector3(x=x, y=0, z=z)
    return ir


async def run_squad(tmp_path, case):
    project = Path(integrate_godot_project(case, battlefield(case).model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H23 "))
    return report


def _check_hits(report):
    hp = {"ada": 8, "ben": 2, "cam": 8, "wolf": 8}
    last = {}
    defeats = []
    for hit in report["hits"]:
        actor, target, tick = hit["actor"], hit["target"], hit["tick"]
        assert report["sent"]["tick"] < tick < report["finish"]["tick"]
        assert actor in hp and hp[actor] > 0 and hit["overlap"] and hit["lock"] == target
        if actor in TRIO:
            assert target == "wolf"
            damage, reach, cooldown = 1, 2.2, 36
        else:
            assert actor == "wolf" and target in TRIO
            damage, reach, cooldown = 2, 1.25, 66
        assert 0 < hit["distance"] <= reach and tick - last.get(actor, -cooldown) >= cooldown
        assert hp[target] > 0 and hit["damage"] == min(hp[target], damage)
        hp[target] -= hit["damage"]
        assert hit["hp"] == hp[target]
        last[actor] = tick
        if not hp[target]:
            defeats.append([target, actor, "defeat:" + target])
    assert set(TRIO) <= last.keys() and report["defeats"] == defeats
    assert any(h["actor"] in TRIO and h["nearby"] and h["decoy"] < h["distance"] for h in report["hits"])
    return hp


def check_squad(r, case):
    assert r["case"] == case and r["scene"] == "res://scenes/room_3d.tscn"
    assert r["display"] == "X11" and r["hz"] == 60 and r["speed"] == 1 and not r["issues"]
    removed = case == "removed"
    cook = "ben" if case == "cook_lost" else "ada"
    start, sent, fight, finish, back, end = (r[key] for key in ("start", "sent", "fight", "finish", "returned", "end"))
    assert start["selected"] == TRIO and start["workers"][cook]["state"] == "WORK"
    assert start["workers"][cook]["at_counter"] and start["requests"] == 0
    assert 0 < start["ms"] < 4000 and start["tick"] == sent["tick"] < fight["tick"] < finish["tick"]
    for sample in (start, sent, fight, finish):
        assert sample["job"] == "cooking" and sample["ms"] == start["ms"]
    for sample, state in ((sent, "MOVE"), (fight, "ATTACK")):
        for w in sample["workers"].values():
            assert (w["state"], w["source"], w["target"]) == (state, "squad", "wolf")
    assert all(not w["at_counter"] for w in fight["workers"].values())
    status = "target_lost" if removed else "victory"
    assert status in r["panel"] and r["orders"][-1]["status"] == status
    assert all(o["status"] == "attacking" for o in r["orders"][:-1])
    for order in r["orders"]:
        assert (order["id"], order["action"], order["target"]) == (1, "attack", "wolf")
        assert sorted(order["members"]) == TRIO
    assert all(m["status"] == "engaged" for m in r["orders"][0]["members"].values())
    hp = _check_hits(r)
    if removed:
        assert hp["wolf"] > 0 and not finish["present"] and not r["defeats"]
        assert fight["tick"] <= r["removed"] < finish["tick"] <= r["removed"] + 2
        assert r["requests_at_removal"] == finish["requests"]
    else:
        assert hp["wolf"] == hp["ben"] == 0 and finish["present"]
        assert [victim for victim, _, _ in r["defeats"]] == ["ben", "wolf"]
        for victim, actor, key in r["defeats"]:
            assert finish["journal"][key] == {"action": "defeat", "actor_id": actor, "owner_id": victim}
        assert finish["journal"]["reward:drop"] == {"action": "grant", "cause": "defeat:wolf", "actor_id": "player"}
        assert r["loaded"]["journal"] == end["journal"] and r["loaded"]["items"] == end["items"]
    assert finish["requests"] == back["requests"] == end["requests"] == r["requests"]
    assert back["tick"] - finish["tick"] >= 120 and end["tick"] - back["tick"] >= 120
    loot = {"leaves": 0} if removed else {"leaves": 0, "fang": 1}
    assert finish["items"] == r["before_retry"] == r["after_retry"] == loot
    assert back["selected"] == [name for name in TRIO if hp[name]]
    for sample in (start, sent, fight, finish, back, end, r.get("loaded", end)):
        assert sample["cook"] == cook and sample["decoy"] == 6 and sorted(sample["workers"]) == TRIO
        for name, w in sample["workers"].items():
            assert w["count"] == 1
            if sample is not r.get("loaded"):
                assert w["body"] == start["workers"][name]["body"]
            if sample["tick"] >= finish["tick"]:
                assert sample["wolf"] == hp["wolf"] and w["hp"] == hp[name]
                assert w["active"] == w["visible"] == bool(hp[name]) and w["retired"] == (hp[name] == 0)
                assert w["target"] != "wolf" and w["source"] != "squad"
    for name in TRIO:
        assert r["orders"][-1]["members"][name]["status"] == ("released" if hp[name] else "fallen")
        if hp[name] and name != cook:
            assert back["workers"][name]["state"] == "IDLE"
            assert math.dist(start["workers"][name]["post"], back["workers"][name]["post"]) <= 0.1
    if cook == "ben":
        assert "resumed" not in r and end["items"] == loot
        for sample in (back, end, r["loaded"]):
            assert sample["job"] == "cooking" and sample["ms"] == start["ms"] and "ben has fallen" in sample["hud"]
    else:
        resumed = r["resumed"]
        assert finish["tick"] < resumed["tick"] < back["tick"]
        assert resumed["ms"] == pytest.approx(start["ms"] - 1000 / r["hz"])
        for sample in (resumed, back):
            worker = sample["workers"][cook]
            assert worker["at_counter"] and worker["state"] == "WORK" and worker["target"] == "counter"
            assert worker["body"] == start["workers"][cook]["body"]
        assert back["ms"] < resumed["ms"] and end["ms"] == 0 and end["job"] == "ready"
        assert end["items"] == {**loot, "tea": 1} and "Ready" in end["hud"]
    keys = {"order:A1:cooking"}
    if not removed:
        keys.update(("defeat:ben", "defeat:wolf", "reward:drop"))
    if cook != "ben":
        keys.add("order:A1:ready")
    assert end["journal"].keys() == keys


@pytest.mark.parametrize("case", CASES)
async def test_ir3_squad_combat(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_squad(tmp_path, case)
    artifacts = Path(os.getenv("IR3_SQUAD_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-squad-combat"))
    shutil.copytree(tmp_path / "output", artifacts / case, dirs_exist_ok=True)
    for frame in (1, 2):
        with Image.open(tmp_path / "output" / f"frame-{frame}.png") as image:
            assert image.size == (960, 540)
    check_squad(report, case)
    print("H23", case, report["orders"][-1], report["end"]["items"])
