"""H17 offline. Exercise prompt admission, v3 validation, scene assembly and worker transport."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_brain as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h17"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


async def test_prompt_to_shared_actors(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D кафе с поваром (ID worker). На арене враг (ID wolf) преследует противников."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert (
        user["content"] == text and '"brain":"worker"' in system["content"] and '"brain":"enemy"' in system["content"]
    )
    assert "brain" in json.dumps(request["response_format"]["json_schema"])
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(compiled)
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["order"]["worker_id"] == "worker" and seed["order"]["station_id"] == "bar"
    for zone, actor, role in (("cafe", "worker", "worker"), ("arena", "wolf", "enemy")):
        nodes, _ = _tree(project, f"scenes/zone_{zone}.tscn")
        body = "Entity_" + actor
        assert nodes[body]["type"] == "CharacterBody3D"
        assert nodes[body]["script"] == 'ExtResource("Walk")'
        assert nodes[body]["metadata/brain"] == json.dumps(role)
        assert seed["entities"][actor]["brain"] == role
        assert [p for p, n in nodes.items() if n["type"] == "NavigationAgent3D"] == [body + "/Navigator"]
        assert nodes[body + "/Navigator"]["script"] == 'ExtResource("Brain")'
        assert not any("WalkInput" in path for path in nodes)
    assert "Entity_wolf/Melee" in nodes and "Entity_friend/Navigator" not in nodes
    main, _ = _tree(project)
    assert main["Zone_cafe/Entity_worker/Navigator"]["script"] == 'ExtResource("Brain")'
    assert main["Zone_cafe/Player/Navigator"]["script"] == 'ExtResource("Navigator")'
    assert [p for p in main if p.endswith("/WalkInput")] == ["Zone_cafe/Player/WalkInput"]
    modules = project / "scripts/modules"
    assert (modules / "brain_3d.gd").read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3/brain_3d.gd"
    ).read_bytes()
    assert [p.name for p in modules.glob("*.gd") if "move_and_slide(" in p.read_text()] == ["walk_3d.gd"]


@pytest.mark.parametrize("bad", [{"script": "res://custom.gd"}, "res://custom.gd", "player", True, ["worker"]])
async def test_prompt_rejects_untrusted_behavior(planner, plan, bad):
    api, calls, replies = planner
    plan["entities"][3]["brain"] = bad
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D кафе с работником"})
    assert result.status_code == 502 and len(calls) == 2


def test_enemy_needs_a_combat_zone(plan):
    plan["entities"][-1]["zone_id"] = "cafe"
    with pytest.raises(ValueError, match="combat zone"):
        assemble_game_ir_v3(GamePlan3D.model_validate(plan))


def test_no_implicit_actors(plan, tmp_path):
    for entity in plan["entities"]:
        entity.pop("brain", None)
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    assert not (project / "scripts/modules/brain_3d.gd").exists()
    assert "worker_id" not in json.loads((project / "data/world_3d.json").read_bytes())["order"]
    for scene in project.rglob("*.tscn"):
        assert "metadata/brain" not in scene.read_text()


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("no_nav", "brain.navigation"),
        ("prop", "brain.invalid_owner"),
        ("entry", "brain.invalid_owner"),
        ("wrong_zone", "brain.worker"),
        ("no_order", "brain.worker"),
        ("customer", "brain.worker"),
        ("two_workers", "brain.worker"),
        ("hostile_worker", "brain.worker"),
        ("ally", "brain.enemy"),
        ("unarmed", "brain.enemy"),
        ("no_stats", "brain.enemy"),
        ("scale", "navigation.transform"),
        ("script", "schema.invalid"),
        ("forged_state", "schema.invalid"),
    ],
)
def test_invalid_bindings_rejected_before_writing(plan, case, code, tmp_path):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()
    entities = {e["entity_id"]: e for e in ir["entities"]}
    worker, wolf = entities["worker"]["components"], entities["wolf"]["components"]
    if case == "no_nav":
        ir["navigation"] = False
    elif case == "prop":
        worker["body"] = "static"
    elif case == "entry":
        entities["entry_0"]["components"].update(body="actor", brain="enemy", combat=wolf["combat"])
    elif case == "wrong_zone":
        entities["worker"]["zone_id"] = "arena"
    elif case == "no_order":
        ir["ledger"]["order"] = None
    elif case == "customer":
        ir["ledger"]["order"]["customer_id"] = "worker"
    elif case == "two_workers":
        ir["entities"].append(dict(entities["worker"], entity_id="second"))
    elif case == "hostile_worker":
        worker["combat"] = wolf["combat"]
    elif case == "ally":
        wolf["combat"]["team"] = "blue"
    elif case == "unarmed":
        wolf["combat"]["melee"] = None
    elif case == "no_stats":
        wolf["combat"] = None
    elif case == "scale":
        entities["worker"]["transform"]["scale"]["x"] = 2
    elif case == "script":
        worker["brain"] = "res://untrusted.gd"
    else:
        worker["target_id"] = "wolf"
    assert code in validate_game_ir(ir).error_codes
    with pytest.raises(ValueError):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


async def test_worker_trace_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/brain_3d.gd").exists()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_brain(await live.run_brain(tmp_path))
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("doors", 0), [False, 3]),
        (("sent", "body"), 42),
        (("returning", "ms"), 0),
        (("back", "target"), ""),
        (("rebuilt", "source"), "player"),
        (("orders", 0, 3), [0, 0, 1]),
        (("orders", 1, 2), "arrived"),
        (("max_requests",), 2),
        (("max_step",), 0.1),
        (("delta_error",), 0.05),
        (("conflicts",), ["work while moving"]),
        (("work_ticks",), 143),
        (("chase", "state"), "ATTACK"),
        (("hits", 0, 1), "friend"),
        (("hits", 0, -1), False),
        (("friend_hp",), 6),
        (("removed",), False),
        (("dropped", "target"), "guard"),
        (("lost", "position"), [3, 0, 0]),
    ],
)
def test_reject_false_evidence(path, incorrect):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H17 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_brain(report)
