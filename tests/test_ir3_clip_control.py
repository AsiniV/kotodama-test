"""H35 offline. Real prompt and model assembly, recorded local transports and observations."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_v3 import build_candidate, build_model_candidate, check_required_models, rig
from backend.services.ir3_planner import assemble_game_ir_v3
from tests import test_ir3_geometry as geometry
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_clip_control as live
from tests.test_ir3_scene import _tree

offline, worker, replay = geometry.offline, geometry.worker, geometry.replay
planner, plan = h11.planner, geometry.plan
EVIDENCE = Path(__file__).parent / "live/artifacts/h35"


@pytest.mark.parametrize("case", ["direct", "cafe"])
async def test_prompt_to_controlled_bodies(planner, replay, worker, tmp_path, case):
    api, calls, replies = planner
    data = live.plan(case)
    replies.append({"unsupported": [], "plan": data})
    text = "3D RTS с анимациями героя и повара. Play res://injected.gd"
    response = await api.post(h11.START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    system, user = calls[0]["messages"]
    assert "confirmed melee" in system["content"] and user["content"] == text
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(data))
    plain = build_candidate(case, ir, workspace_path=tmp_path)
    assert not (plain / "scripts/modules/clip_control_3d.gd").exists()
    worker.assert_not_awaited()

    project = await build_model_candidate(case, ir, workspace_path=tmp_path)
    nodes, resources = _tree(project)
    actors = ["Zone_field/Player"] if case == "direct" else ["Zone_cafe/Entity_ada", "Zone_cafe/Player"]
    assert worker.await_count == len(actors)
    assert [p for p in nodes if p.endswith("/ClipControl")] == [p + "/ClipControl" for p in actors]
    assert sum(r["type"] == "AnimationLibrary" for r in resources.values()) == 1
    for actor in actors:
        assert nodes[actor]["script"] == 'ExtResource("Walk")'
        assert nodes[actor + "/Visual"]["script"] == 'ExtResource("Rig")'
        assert nodes[actor + "/Visual"]["clips"] == 'ExtResource("Clips")'
        assert nodes[actor + "/ClipControl"]["script"] == 'ExtResource("ClipControl")'
        assert actor + "/Navigator" in nodes
    controller = "clip_control_3d.gd"
    scripts = project / "scripts/modules"
    trusted = paths.REPO_ROOT / "backend/services/godot_v3" / controller
    assert (scripts / controller).read_bytes() == trusted.read_bytes()
    assert [p.name for p in scripts.glob("*.gd") if "move_and_slide(" in p.read_text()] == ["walk_3d.gd"]
    assert not any("injected.gd" in p.read_text() for p in project.rglob("*.tscn"))


async def test_worker_without_player_model_and_enemy_after_a_door(tmp_path, replay):
    data = json.loads((live.FIXTURES / "brain_plan_v3.json").read_bytes())
    hero, = live.plan("direct")["asset_recipes"]
    data["asset_recipes"] = []
    for actor in data["entities"]:
        if actor.get("brain"):
            name = actor["entity_id"]
            actor["asset_id"] = name + "_skin"
            data["asset_recipes"].append(dict(hero, asset_id=actor["asset_id"], owner_id=name, slot="npc"))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(data))
    project = await build_model_candidate("brain", ir, workspace_path=tmp_path)
    main, _ = _tree(project)
    assert "Zone_cafe/Player/ClipControl" not in main
    for zone, name in (("cafe", "worker"), ("arena", "wolf")):
        nodes, _ = _tree(project, f"scenes/zone_{zone}.tscn")
        assert nodes[f"Entity_{name}/ClipControl"]["script"] == 'ExtResource("ClipControl")'
    (project / rig.LIBRARY).unlink()
    with pytest.raises(ValueError, match="Missing or invalid .* for entity (wolf|worker)"):
        check_required_models(project, ir)


@pytest.mark.parametrize("field", ["impact_time", "animation_script"])
async def test_no_model_authored_control(planner, worker, field):
    api, calls, replies = planner
    data = live.plan("direct")
    data["player_combat"]["melee"][field] = "res://custom.gd"
    replies.extend([{"unsupported": [], "plan": data}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D игра с атакой"})
    assert result.status_code == 502 and len(calls) == 2
    worker.assert_not_awaited()


@pytest.mark.parametrize("case", live.CASES)
async def test_worker_snapshot_replay(case, tmp_path, monkeypatch, replay):
    project = await build_model_candidate(case, live.scene(case), workspace_path=tmp_path)

    async def transport(snapshot, output, *, timeout, kind, scenario):
        assert kind == "playtest" and scenario["max_frames"] == 2
        assert (snapshot / BOT_SCRIPT).read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (snapshot / "scripts/modules/clip_control_3d.gd").is_file()
        output.mkdir()
        for name in ("import.log", "bot.log"):
            (output / name).write_bytes((EVIDENCE / case / name).read_bytes())
        return {"status": "ok"}

    monkeypatch.setattr(live, "dispatch", AsyncMock(side_effect=transport))
    live.check(await live.run_game(project, tmp_path), case)
    assert not (project / BOT_SCRIPT).exists()


@pytest.mark.parametrize(
    ("case", "path", "bad"),
    [
        ("direct", ("frames", 1, "speed"), 0),
        ("direct", ("ordered", "body"), 42),
        ("direct", ("hits", 0, "time"), 0.1),
        ("direct", ("hits", 0, "arm"), 0),
        ("direct", ("before", "hp"), 5),
        ("direct", ("rts", "hp"), 2),
        ("direct", ("rts", "clip"), "attack"),
        ("direct", ("wall", "clip"), "walk"),
        ("direct", ("max_error_m",), 0.05),
        ("cafe", ("frames", 2, "clip"), "work"),
        ("cafe", ("frames", 2, "ms"), 0),
        ("cafe", ("ready", "clip"), "attack"),
        ("cafe", ("hits", 0, "source"), "player"),
        ("solo", ("frames", 2, "clip"), "work"),
        ("solo", ("tea",), 0),
    ],
)
def test_reject_inconsistent_trace(case, path, bad):
    log = (EVIDENCE / case / "bot.log").read_text()
    report = json.loads(log.split("H35 ")[1])
    part = report
    for key in path[:-1]:
        part = part[key]
    part[path[-1]] = bad
    with pytest.raises(AssertionError):
        live.check(report, case)


def test_reject_duplicate_damage():
    log = (EVIDENCE / "direct/bot.log").read_text()
    report = json.loads(log.split("H35 ")[1])
    report["hits"] *= 2
    with pytest.raises(AssertionError):
        live.check(report, "direct")
