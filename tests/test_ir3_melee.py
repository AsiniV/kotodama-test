"""H15 offline. Exercise the real prompt, planner and builder with local transport fixtures."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_melee as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h15"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def world():
    return assemble_game_ir_v3(live.plan("win")).model_dump()


async def test_melee_prompt_to_one_walker_and_combat_areas(planner, tmp_path):
    api, calls, replies = planner
    text = "3D: обмен у кассира (ID clerk). Ближний бой с врагом (ID bandit) только на арене (ID arena)."
    replies.append({"unsupported": [], "plan": json.loads(live.FIXTURE.read_bytes())})
    response = await api.post(h11.START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert "combat_zones" in system["content"] and "player_combat" in system["content"]
    assert "cooldown_ms" in json.dumps(request["response_format"]["json_schema"]) and user["content"] == text
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(live.plan("win")) and not is_web_plan(live.plan("win"))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["start"] == "walk" and "attack" not in modes["modes"]["walk"]["allowed_actions"]
    assert modes["routes"]["cafe"]["walk"]["door"]["target"] == "combat"
    assert modes["routes"]["arena"]["combat"]["arch"]["target"] == "walk"
    assert modes["modes"]["combat"]["allowed_actions"] == ["move", "interact", "attack"]
    main, shapes = _tree(project)
    hero = "Zone_cafe/Player"
    assert [p for p, n in main.items() if 'groups=["player"]' in n["header"]] == [hero]
    assert main[hero]["script"] == 'ExtResource("Walk")'
    assert all(f"{hero}/{key}" in main for key in ["WalkInput", "InteractInput", "Combat", "Melee"])
    assert main[hero + "/Melee"]["type"] == "Area3D"
    assert shapes[main[hero + "/Melee/Collision"]["shape"]] == {"type": "SphereShape3D", "radius": "2.25"}
    assert main["Zone_cafe/Entity_clerk/Interactable"]["action"] == '"exchange"'
    assert main["Zone_cafe/Entity_clerk/Combat"]["script"] == 'ExtResource("Combat")'
    arena, shapes = _tree(project, "scenes/zone_arena.tscn")
    assert "Player" not in arena and "Entity_friend/Melee" not in arena
    assert all(arena[f"Entity_{k}/Combat"]["script"] == 'ExtResource("Combat")' for k in ("friend", "bandit", "rival"))
    assert shapes[arena["Entity_bandit/Melee/Collision"]["shape"]]["radius"] == "2.1"
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["entities"]["player"]["combat"] == {
        "team": "blue",
        "max_health": 10,
        "melee": {"damage": 3, "radius": 2.25, "cooldown_ms": 600},
    }
    assert seed["entities"]["friend"]["combat"] == {"team": "blue", "max_health": 8}
    assert (project / "scripts/modules/combat_3d.gd").read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3/combat_3d.gd"
    ).read_bytes()


async def test_invalid_melee_fails_after_one_repair(planner):
    api, calls, replies = planner
    data = json.loads(live.FIXTURE.read_bytes())
    data["player_combat"]["melee"]["cooldown_ms"] = 0
    replies.extend([{"unsupported": [], "plan": data}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D бой в кафе"})
    assert len(calls) == 2 and result.status_code == 502
    assert result.json()["detail"] == "Invalid 3D plan from the model"


async def test_token_plan_with_combat_stays_preview_only(planner):
    api, _, replies = planner
    reply = h11.proposal()
    data = reply["plan"]
    assert is_web_plan(GamePlan3D.model_validate(data))
    data.update(combat_zones=[data["start_zone_id"]], player_combat=live.plan("win").player_combat.model_dump())
    data["entities"][0].update(body="actor", combat={"team": "red", "max_health": 5})
    replies.append(reply)
    result = await api.post(h11.START, json={"text_description": "3D: бой и один жетон"})
    assert result.status_code == 200 and result.json()["status"] == "planned"
    assert not is_web_plan(GamePlan3D.model_validate(result.json()["plan"]))


def test_single_arena_and_reserved_player_id(tmp_path):
    data = json.loads(live.FIXTURE.read_bytes())
    data.update(start_zone_id="arena", zones=["arena"], transitions=[], ledger=None)
    data["entities"] = [e for e in data["entities"] if e["entity_id"] == "bandit"]
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(data))
    assert ir.mode_graph.start_mode_id == "combat" and not ir.mode_graph.transitions
    ir.entities[0].entity_id = "player"
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["player_id"] == "player_0"
    assert seed["entities"]["player_0"]["combat"]["team"] == "blue"
    assert seed["entities"]["player"]["combat"]["team"] == "red"


@pytest.mark.parametrize("zones", [[], ["unknown"], ["arena", "arena"]])
def test_combat_context_requires_distinct_known_rooms(zones):
    data = json.loads(live.FIXTURE.read_bytes())
    data["combat_zones"] = zones
    with pytest.raises(ValueError, match="combat_zones"):
        assemble_game_ir_v3(GamePlan3D.model_validate(data))


def test_service_order_and_melee_share_a_player_but_not_an_input_mode():
    data = json.loads((live.FIXTURE.parent / "order_plan_v3.json").read_bytes())
    data.update(combat_zones=["yard"], player_combat=live.plan("win").player_combat.model_dump())
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(data))
    assert ir.ledger.order and ir.mode_graph.start_mode_id == "walk"
    data["combat_zones"].append("cafe")
    with pytest.raises(ValueError, match="service"):
        assemble_game_ir_v3(GamePlan3D.model_validate(data))


@pytest.mark.parametrize("field", ["max_health", "damage", "cooldown_ms"])
@pytest.mark.parametrize("bad", [0, -1, 1.0, 0.1, True, None, "4", 2**31])
def test_positive_integer_rules(world, field, bad):
    spec = world["player_combat"]
    (spec if field == "max_health" else spec["melee"])[field] = bad
    assert validate_game_ir(world).error_codes == {"schema.invalid"}


@pytest.mark.parametrize("bad", [0, -1, "1.5", True, float("inf"), float("nan"), 1e40])
def test_bounded_numeric_radius(world, bad):
    world["player_combat"]["melee"]["radius"] = bad
    assert validate_game_ir(world).error_codes == {"schema.invalid"}


@pytest.mark.parametrize(
    "patch",
    [
        {"team": ""},
        {"team": 'blue"]\n[node name="other'},
        {"health": 0},
        {"defeated": True},
        {"script": "res://custom.gd"},
        {"melee": {"target_id": "bandit"}},
        {"melee": None},
    ],
)
def test_no_unsafe_data_or_injected_session_state(tmp_path, world, patch):
    world["player_combat"].update(patch)
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("owner", ["door", "entry_0", "prop", "no_player", "pointer", "peaceful", "no_graph"])
def test_invalid_combat_bindings_fail_before_writing_a_candidate(tmp_path, world, owner):
    entities = {e["entity_id"]: e["components"] for e in world["entities"]}
    if owner in ("door", "entry_0"):
        entities[owner]["combat"] = entities["bandit"]["combat"]
    elif owner == "prop":
        entities["bandit"]["body"] = "static"
    elif owner == "no_player":
        del world["player_combat"]
    elif owner == "no_graph":
        del world["mode_graph"]
    else:
        mode = next(m for m in world["mode_graph"]["modes"] if m["mode_id"] == "combat")
        if owner == "pointer":
            mode["controls"] = "pointer"
        else:
            mode["allowed_actions"].remove("attack")
    assert any(e.startswith("combat.") for e in validate_game_ir(world).error_codes)
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", ["win", "loss"])
async def test_offline_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["entities"]["player"]["combat"]["max_health"] == (1 if case == "loss" else 10)
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
            assert json.loads(Path(command[-2]).read_bytes()) == {"max_frames": 1100, "loss": case == "loss"}
        log.write_bytes((EVIDENCE / case / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_melee(tmp_path, case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    live.check_melee(report, case)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("far", "hits"), 1),
        (("friendly", "health", "friend"), 5),
        (("service", "presses"), 1),
        (("hit", "overlaps"), ["friend"]),
        (("cooldown", "hits"), 3),
        (("held", "health", "bandit"), 1),
        (("recovered", "tick"), 0),
        (("wounded", "health", "bandit"), 7),
        (("pair", "overlaps"), ["bandit"]),
        (("damage", 3, 5), False),
        (("defeat", "health", "rival"), 3),
        (("defeats",), []),
        (("returned", "operations"), []),
        (("returned", "enemy", 0), True),
        (("returned", "same"), False),
    ],
)
def test_reject_incorrect_worker_evidence(path, incorrect):
    lines = (EVIDENCE / "win/bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H15 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_melee(report, "win")
