"""H06 offline. Assemble trusted scenes and replay worker reports with a scripted engine CLI."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir_validator import validate_game_ir
from tests.live import ir3_interact
from tests.test_ir3_scene import _payload, _tree

EVIDENCE = Path(__file__).parent / "live/artifacts/h06"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.mark.parametrize("name", ["counter", "kiosk"])
def test_object_owned_areas_and_one_input(tmp_path, name):
    payload = _payload(name)
    payload["entities"].reverse()
    ir = parse_game_ir(json.dumps(payload))
    project = Path(integrate_godot_project(name, ir.model_dump_json(), workspace_path=tmp_path))
    nodes, _ = _tree(project)
    zone = "Zone_" + ir.start_zone_id
    player = zone + "/Player"
    inputs = [p for p, n in nodes.items() if n.get("script") == 'ExtResource("InteractInput")']
    assert inputs == [player + "/InteractInput"]
    assert nodes["HUD"]["type"] == "CanvasLayer"
    assert nodes["HUD/Tokens"]["script"] == 'ExtResource("TokenHUD")'
    areas = {p for p, n in nodes.items() if n.get("script") == 'ExtResource("Interactable")'}
    for entity in ir.entities:
        interaction = entity.components.interactable
        if not interaction:
            continue
        parent = f"{zone}/Entity_{entity.entity_id}"
        path = parent + "/Interactable"
        areas.remove(path)
        assert nodes[parent]["metadata/entity_id"] == json.dumps(entity.entity_id)
        assert nodes[parent]["metadata/entity_id"] != nodes[player]["metadata/entity_id"]
        area = nodes[path]
        assert area["type"] == "Area3D" and area["action"] == '"grant_token"'
        assert area["radius"] == str(interaction.radius)
        assert area["token_id"] == json.dumps(interaction.token_id)
        assert area["one_shot"] == "true"
    assert not areas
    for script in ("interactable_3d.gd", "interact_input_3d.gd", "token_hud.gd"):
        source = paths.REPO_ROOT / "backend/services/godot_v3" / script
        assert (project / "scripts/modules" / script).read_bytes() == source.read_bytes()


@pytest.mark.parametrize(
    ("controls", "actions", "enabled"),
    [("character", ["interact"], True), ("character", ["move"], False), ("pointer", ["interact"], False)],
)
def test_input_respects_start_mode_independently_of_walking(tmp_path, controls, actions, enabled):
    payload = _payload("counter")
    payload["mode_graph"]["modes"][0].update(controls=controls, allowed_actions=actions)
    nodes, _ = _tree(Path(integrate_godot_project("test", payload, workspace_path=tmp_path)))
    assert ("Zone_lobby/Player/InteractInput" in nodes) is enabled


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("owner_id", "player"),
        ("operation_id", "forged"),
        ("script", "res://bad.gd"),
        ("action", "run_script"),
        ("token_id", 'x"]\n[node name="other'),
        ("radius", 0),
        ("radius", -1),
        ("radius", float("inf")),
        ("radius", "1.5"),
        ("one_shot", 1),
    ],
)
def test_invalid_action_never_writes_a_candidate(tmp_path, field, bad):
    payload = _payload("counter")
    payload["entities"][0]["components"]["interactable"][field] = bad
    (issue,) = validate_game_ir(payload).errors
    assert (issue.code, issue.path) == ("schema.invalid", f"entities.0.components.interactable.{field}")
    with pytest.raises(ValueError):
        integrate_godot_project("bad", payload, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", ["counter", "kiosk"])
async def test_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        observer = project / "scripts/bot_player/bot_player.gd"
        assert observer.read_bytes() == Path(ir3_interact.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/interactable_3d.gd").is_file()
        log.write_bytes((EVIDENCE / case / ("import.log" if "--import" in command else "bot.log")).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await ir3_interact.run_interact(tmp_path, case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    ir3_interact.check_interact(case, report)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("owners", 0), "player_0"),
        (("sources", 0), "player_0"),
        (("grants", 0, 0), "player_0"),
        (("grants", 0, 4), ""),
        (("far", "events"), 1),
        (("edge", "grants"), 1),
        (("before", "overlaps"), {"desk-7": 1.3}),
        (("after", "grants"), 2),
        (("after", "hud"), "Tokens: 0"),
        (("repeat", "grants"), 2),
        (("reentry", "hud"), "Tokens: 2"),
    ],
)
def test_reject_incorrect_evidence(path, incorrect):
    lines = (EVIDENCE / "kiosk/bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H06 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        ir3_interact.check_interact("kiosk", report)
