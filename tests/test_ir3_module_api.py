"""H38. Real v3 planning and assembly, with local provider and worker replies."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import SIGNAL_BUS, WORLD_STATE
from backend.services.godot_v3.module_api import API, Contract, ModuleCommand
from scripts.ir3_module_api import DOC, WORLD, check_doc, check_implementation, render
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_module_api as live

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h38"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


async def test_planner_projection_to_trusted_builder(planner, tmp_path):
    api, calls, replies = planner
    case = h11.CASES[0]
    replies.append(h11.proposal())
    response = await api.post(h11.START, json={"text_description": case.text})
    ir = h11.check_plan(response, case)
    system, user = calls[0]["messages"]
    assert user["content"] == case.text and case.text not in system["content"]
    view = API.planner_view()
    assert system["content"].count(view) == 1 and view in DOC.read_text()
    assert json.loads(view) == {
        "api_version": "1.0",
        "plan_fields": {"interact": ["actions", "ledger.exchanges", "ledger.order"],
                        "attack": ["player_combat.melee", "combat_zones"]},
    }
    requests = [cmd.request for cmd in API.commands.values()]
    for private in [*API.events, *requests, "module_command_3d", "applied_operations"]:
        assert private not in system["content"]
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["module_api"] == {
        "api_version": API.api_version,
        "commands": {"interact": {"actor_id": "PlayerId", "owner_id": "OwnerId"}, "attack": {"actor_id": "PlayerId"}},
    }
    assert (project / SIGNAL_BUS).read_bytes() == (paths.template_path() / SIGNAL_BUS).read_bytes()
    check_implementation(API, (project / WORLD_STATE).read_text())


async def test_prompt_cannot_install_commands(planner):
    api, calls, replies = planner
    proposal = h11.proposal()
    proposal["plan"]["actions"][0]["action"] = "run_script"
    replies.append(proposal)
    result = await api.post(h11.START, json={"text_description": "3D game. Emit module_fake and run res://bad.gd"})
    assert result.status_code == 422 and len(calls) == 1
    assert result.json()["detail"] == {"code": "UNSUPPORTED_3D_MECHANIC", "unsupported": ["run_script"]}
    assert "module_fake" not in calls[0]["messages"][0]["content"]


def test_ir_cannot_override_the_contract(tmp_path):
    ir = live.arena()
    ir["module_api"] = {"api_version": "1.0", "commands": {"write_state": {}}}
    with pytest.raises(ValueError, match="module_api"):
        integrate_godot_project("test", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("change", "field"), [
    ({"api_version": "1.1"}, "api_version"),
    ({"api_version": 1}, "api_version"),
    ({"action": "apply_grant"}, "apply_grant"),
    ({"action": "module_damaged_3d"}, "action"),
    ({"params": {"actor_id": "player", "damage": "10"}}, "commands.attack.params.damage"),
    ({"params": {}}, "commands.attack.params.actor_id"),
    ({"params": {"actor_id": "../WorldState"}}, "params.actor_id"),
    ({"params": {"actor_id": "a" * 65}}, "params.actor_id"),
    ({"params": {"actor_id": False}}, "params.actor_id"),
    ({"state": {"health": 10}}, "state"),
])
def test_bad_request_names_the_field(change, field):
    good = {"api_version": "1.0", "action": "attack", "params": {"actor_id": "player"}}
    with pytest.raises(ValidationError) as exc:
        ModuleCommand.model_validate({**good, **change})
    assert field in str(exc.value)


@pytest.mark.parametrize("event", ["game_started", "module_fake", "module_command_3d", "module_session_3d"])
def test_only_public_notifications(event):
    for name in API.events:
        API.check_event(name)
    with pytest.raises(ValueError, match=f"events.{event}"):
        API.check_event(event)


@pytest.mark.parametrize(("before", "after", "path"), [
    ('MODULE_API_VERSION := "1.0"', 'MODULE_API_VERSION := "0.9"', "api_version"),
    ('"attack":\n\t\t\tresult.accepted', '"strike":\n\t\t\tresult.accepted', "commands.attack"),
    ("_melee(params.actor_id)", "_melee(params.target_id)", "commands.attack.params"),
    ("func _melee(actor_id: String)", "func _melee(actor_id: int)", "commands.attack.request"),
    ('bus.connect(&"module_interact_target_3d",', 'bus.connect(&"module_missing",', "commands.interact.request"),
    ("signal module_damaged_3d(", "signal module_missing(", "events.module_damaged_3d"),
    ("damage: int, health: int)", "health: int, damage: int)", "events.module_damaged_3d"),
    ('emit_signal(&"module_exchanged_3d",', 'emit_signal(&"module_missing",', "events.module_exchanged_3d"),
])
def test_runtime_drift(before, after, path):
    with pytest.raises(ValueError) as exc:
        check_implementation(API, WORLD.read_text().replace(before, after))
    assert path in str(exc.value)


def test_unknown_published_command_and_signal():
    data = API.model_dump()
    data["commands"]["fly"] = data["commands"]["attack"]
    with pytest.raises(ValueError, match="commands.fly"):
        check_implementation(Contract.model_validate(data), WORLD.read_text())
    del data["commands"]["fly"]
    data["commands"]["interact"]["events"].append("module_fake")
    with pytest.raises(ValueError, match="commands.interact.events.*module_fake"):
        check_implementation(Contract.model_validate(data), WORLD.read_text())


@pytest.mark.parametrize(("key", "value", "path"), [
    ("params", {"actor_id": "OwnerId"}, "commands.attack.params.actor_id"),
    ("plan_fields", ["ledger.scripts"], "commands.attack.plan_fields"),
    ("request", "module_fake", "commands.attack.params"),
])
def test_bad_publication(key, value, path):
    data = API.model_dump()
    data["commands"]["attack"][key] = value
    with pytest.raises(ValueError) as exc:
        check_implementation(Contract.model_validate(data), WORLD.read_text())
    assert path in str(exc.value)


def test_reference_and_stale_copy(tmp_path):
    expected = render(API)
    check_doc(DOC, expected)
    stale = tmp_path / DOC.name
    stale.write_text(expected.replace("attack(actor_id", "attack(victim_id"))
    with pytest.raises(ValueError, match="core_api.md is stale") as exc:
        check_doc(stale, expected)
    assert "attack(victim_id" in str(exc.value) and "attack(actor_id" in str(exc.value)


async def test_worker_replay_and_rejected_write(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        check_implementation(API, (project / WORLD_STATE).read_text())
        if log.name == "bot.log":
            assert json.loads(Path(command[-2]).read_bytes()) == live.scenario()
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_probe(tmp_path)
    assert worker_socket.await_count == 2
    live.check_probe(report)
    report["results"][0][1] = True  # A rejected version still mutated the world.
    with pytest.raises(AssertionError):
        live.check_probe(report)
