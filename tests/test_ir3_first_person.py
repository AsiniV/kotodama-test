"""First person through the regular v3 planner and builder. No browser, worker or model."""

import hashlib
import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_first_person as live
from tests.test_ir3_scene import _payload, _tree

planner = h11.planner
MODULES = paths.REPO_ROOT / "backend/services/godot_v3"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


async def test_prompt_to_camera_and_back(planner, tmp_path):
    api, calls, replies = planner
    text = "3D: из кафе в зал (ID arena) от первого лица, затем обратно в кафе."
    replies.append({"unsupported": [], "plan": live.plan()})
    response = await api.post(h11.START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    system, user = calls[0]["messages"]
    assert "first_person_zone" in system["content"] and user["content"] == text
    ir = response.json()["game_ir"]
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(live.plan())).model_dump()
    project = Path(integrate_godot_project("eyes", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["routes"]["cafe"]["walk"]["door"]["target"] == "first_person"
    assert modes["routes"]["arena"]["first_person"]["arch"]["target"] == "walk"
    assert modes["modes"]["walk"]["camera"] == "overhead"
    assert modes["modes"]["first_person"] == {
        "mode_id": "first_person",
        "camera": "first_person",
        "controls": "character",
        "ui": "hud",
        "allowed_actions": ["move", "interact", "attack"],
    }
    nodes, _ = _tree(project)
    assert nodes["GameModeManager"]["process_mode"] == "3"
    assert nodes["HUD/ModeMusic"]["type"] == "Button"
    assert "Zone_cafe/Player/WalkInput" in nodes
    for name in ("walk_3d.gd", "walk_input_3d.gd", "game_mode_manager.gd", "first_person_mode_3d.gd"):
        assert (project / "scripts/modules" / name).read_bytes() == (MODULES / name).read_bytes()
    preset = (project / "export_presets.cfg").read_text()
    head = json.loads(preset.split("html/head_include=")[1])
    assert (MODULES / "pointer_lock.js").read_text() in head and "KotodamaSave" in head
    assert text not in head


async def test_bad_zone_or_camera_code_rejected_before_billing(planner):
    api, calls, replies = planner
    for zone in ("absent", {"script": "res://custom.gd"}):
        replies.append({"unsupported": [], "plan": {**live.plan(), "first_person_zone": zone}})
    result = await api.post(h11.START, json={"text_description": "3D: вид от первого лица в кафе"})
    assert result.status_code == 502 and len(calls) == 2
    assert "first_person_zone" in calls[1]["messages"][-1]["content"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("controls", "pointer"),
        ("ui", "map"),
        ("allowed_actions", ["interact", "attack"]),
        ("allowed_actions", ["move", "select", "interact", "attack"]),
    ],
)
def test_bad_camera_context_never_staged(tmp_path, field, value):
    ir = _payload("mode")
    ir["mode_graph"]["modes"][0].update(camera="first_person", **{field: value})
    with pytest.raises(ValueError, match="first_person.mode"):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_opt_in_only_and_unchanged_token_route(tmp_path):
    plan = GamePlan3D.model_validate(h11.proposal()["plan"])
    assert is_web_plan(plan)
    project = Path(integrate_godot_project("token", assemble_game_ir_v3(plan), workspace_path=tmp_path))
    assert "KotodamaPointer" not in (project / "export_presets.cfg").read_text()
    assert not list(project.rglob("*first_person*"))
    plan.first_person_zone = next(z for z in plan.zones if z != plan.start_zone_id)
    assert not is_web_plan(plan)
    assert {m.camera for m in assemble_game_ir_v3(plan).mode_graph.modes} == {"isometric", "first_person"}


def test_single_room_and_incompatible_flight():
    plan = GamePlan3D(
        zones=["hall"], start_zone_id="hall", entities=[], actions=[], transitions=[], first_person_zone="hall"
    )
    graph = assemble_game_ir_v3(plan).mode_graph
    assert graph.start_mode_id == graph.modes[0].mode_id == "first_person"
    with pytest.raises(ValueError, match="flight"):
        assemble_game_ir_v3(GamePlan3D.model_validate({**plan.model_dump(), "flight": {}}))


EVIDENCE = Path(__file__).parent / "live/artifacts/h50"


def test_replay_iframe_observations():
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    live.check(report)
    for name in ("cafe", "locked", "turn", "denied", "returned"):
        frame = (EVIDENCE / f"{name}.png").read_bytes()
        assert hashlib.sha256(frame).hexdigest() == report["samples"][name]["sha256"]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("samples", "ready", "lock"), True),
        (("samples", "escape", "paused"), True),
        (("samples", "walk", "player"), [0, 0, -0.9]),
        (("away", "focused"), True),
        (("samples", "held", "player"), [-3, 0, 0]),
        (("samples", "returned", "cursor"), "none"),
        (("samples", "returned", "sha256"), "changed"),
        (("samples", "denied", "pointer"), "pending"),
        (("samples", "fallback", "zone"), "arena"),
        (("music",), []),
        (("controls",), []),
    ],
)
def test_reject_broken_recovery(path, value):
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    field = report
    for part in path[:-1]:
        field = field[part]
    field[path[-1]] = value
    with pytest.raises(AssertionError):
        live.check(report)
