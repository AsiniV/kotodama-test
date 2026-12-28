"""H23 offline. Use the public planner and builder, then replay local worker observations."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_squad_combat as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h23"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


async def test_squad_prompt_to_shared_melee_and_work(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D RTS. Работники кафе атакуют волка (ID wolf) по приказу. Повар (ID ada) вернётся к заказу."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert text == user["content"] and "squad combat" in system["content"] and text not in system["content"]
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    plan["entities"].reverse()
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())["modes"]
    assert modes["rts"]["allowed_actions"] == ["select", "interact", "move", "attack"]
    assert modes["walk"]["allowed_actions"] == ["move", "interact"]
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["order"]["worker_id"] == "ada"
    assert sorted(k for k, v in seed["entities"].items() if v.get("squad_member")) == live.TRIO
    assert seed["rewards"] == {
        "defeated:wolf": [{"rule_id": "drop", "command": "grant", "resource_id": "fang", "quantity": 1}]
    }
    nodes, _ = _tree(project)
    assert nodes["HUD/GroupOrder"]["script"] == 'ExtResource("GroupOrder")'
    assert nodes["HUD/Selection"]["script"] == 'ExtResource("Selection")'
    assert "Zone_cafe/Player/Melee" not in nodes
    for name in [*live.TRIO, "wolf"]:
        actor = f"Zone_cafe/Entity_{name}"
        assert nodes[actor]["script"] == 'ExtResource("Walk")'
        assert nodes[actor + "/Navigator"]["script"] == 'ExtResource("Brain")'
        assert nodes[actor + "/Combat"]["script"] == 'ExtResource("Combat")'
        assert nodes[actor + "/Melee"]["type"] == "Area3D"
    modules = project / "scripts/modules"
    for script in ("world_state", "brain_3d", "group_order_3d", "combat_3d", "rts_selection"):
        name = f"{script}.gd"
        assert (modules / name).read_bytes() == (paths.REPO_ROOT / "backend/services/godot_v3" / name).read_bytes()
    assert [p.name for p in modules.glob("*.gd") if "move_and_slide(" in p.read_text()] == ["walk_3d.gd"]


@pytest.mark.parametrize("case", ["script", "squad_member", "target_id", "ally", "cooldown", "reward"])
async def test_reject_unsafe_or_invalid_squad_after_repair(planner, plan, case):
    api, calls, replies = planner
    worker = plan["entities"][0]
    if case == "ally":
        plan["ledger"]["rewards"][0]["when"]["source_id"] = "ben"
    elif case == "cooldown":
        worker["combat"]["melee"]["cooldown_ms"] = 0
    elif case == "reward":
        plan["ledger"]["rewards"][0]["then"]["operation_id"] = "reward:forged"
    else:
        worker[case] = {"script": "res://custom.gd", "squad_member": True, "target_id": "wolf"}[case]
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START.split("?")[0], json={"text_description": "3D RTS с атакой отряда"})
    assert result.status_code == 502 and len(calls) == 2


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("unarmed", "selection.mode"),
        ("no_move", "selection.mode"),
        ("no_attack", "rewards.context"),
        ("no_enemies", "selection.mode"),
        ("hidden", "rewards.enemy"),
        ("friend", "rewards.enemy"),
        ("unknown", "rewards.enemy"),
        ("duplicate", "rewards.duplicate"),
        ("prepaid", "rewards.loot"),
        ("hostile_worker", "brain.worker"),
        ("cook", "brain.worker"),
    ],
)
def test_invalid_squad_rejected_before_writing(plan, tmp_path, case, code):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()
    actors = {e["entity_id"]: e["components"] for e in ir["entities"]}
    ledger = ir["ledger"]
    actions = ir["mode_graph"]["modes"][1]["allowed_actions"]
    if case == "unarmed":
        for name in live.TRIO:
            actors[name]["combat"]["melee"] = None
    elif case.startswith("no_") and case != "no_enemies":
        actions.remove(case.removeprefix("no_"))
    elif case == "no_enemies":
        for name in ("wolf", "decoy"):
            actors[name]["visible"] = False
    elif case == "hidden":
        actors["wolf"]["visible"] = False
    elif case in ("friend", "unknown"):
        ledger["rewards"][0]["when"]["source_id"] = "cam" if case == "friend" else "phantom"
    elif case == "duplicate":
        ledger["resources"].append({"resource_id": "pelt", "kind": "item"})
        drop = ledger["rewards"][0]
        ledger["rewards"].append({**drop, "rule_id": "extra", "then": {**drop["then"], "resource_id": "pelt"}})
    elif case == "prepaid":
        ledger["initial"][0]["items"].append({"resource_id": "fang", "quantity": 1})
    elif case == "hostile_worker":
        actors["cam"]["combat"]["team"] = "red"
    else:
        ledger["order"]["worker_id"] = "wolf"
    assert code in validate_game_ir(ir).error_codes
    with pytest.raises(ValueError):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_unarmed_and_stationary_allies_get_no_credit(plan, tmp_path):
    del plan["entities"][1]["combat"]["melee"]
    del plan["entities"][2]["brain"]
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("mixed", ir, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert [k for k, v in seed["entities"].items() if v.get("squad_member")] == ["ada"]
    plan["entities"] = [e for e in plan["entities"] if e["entity_id"] in live.TRIO]
    plan.pop("ledger")
    graph = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).mode_graph
    assert graph.modes[1].allowed_actions == ["select", "interact", "move"]


@pytest.mark.parametrize("case", live.CASES)
async def test_mock_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/group_order_3d.gd").is_file()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / case / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_squad(await live.run_squad(tmp_path, case), case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("case", "path", "incorrect"),
    [
        ("victory", ("orders", 0, "target"), "decoy"),
        ("victory", ("start", "selected"), ["ada", "cam"]),
        ("victory", ("sent", "workers", "ada", "state"), "WORK"),
        ("victory", ("hits", 0, "target"), "decoy"),
        ("victory", ("hits", 1, "overlap"), False),
        ("victory", ("hits", 2, "distance"), 5),
        ("victory", ("fight", "ms"), 0),
        ("victory", ("returned", "workers", "ada", "body"), 42),
        ("victory", ("returned", "workers", "cam", "post"), [0, 0]),
        ("victory", ("loaded", "workers", "ben", "count"), 2),
        ("victory", ("after_retry", "fang"), 2),
        ("victory", ("loaded", "items", "fang"), 0),
        ("removed", ("finish", "present"), True),
        ("removed", ("requests_at_removal",), 0),
        ("removed", ("end", "decoy"), 2),
        ("removed", ("end", "items", "fang"), 1),
        ("cook_lost", ("end", "cook"), "cam"),
        ("cook_lost", ("loaded", "workers", "ben", "active"), True),
        ("cook_lost", ("loaded", "ms"), 0),
    ],
)
def test_reject_false_evidence(case, path, incorrect):
    lines = (EVIDENCE / case / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H23 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_squad(report, case)
