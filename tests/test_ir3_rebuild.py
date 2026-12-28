"""H25 offline. Run the normal admission and builder and replay the recorded worker transport."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_rebuild as live
from tests.test_ir3_scene import _tree

planner = h11.planner
START = "/api/v1/generation/start-prompt"
EVIDENCE = Path(__file__).parent / "live/artifacts/h25"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


async def test_workbench_prompt_protects_the_exit(planner, tmp_path):
    api, calls, replies = planner
    plan = json.loads(live.FIXTURE.read_bytes())
    replies.append({"unsupported": [], "plan": plan})
    text = "3D песочница с работником и выходом во двор. Верстак стоит 5 монет. Перенос и снос с возвратом."
    response = await api.post(START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and "full demolition refund" in system["content"]
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(compiled) and ir.navigation
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    for scene, zone in [(None, "Zone_workshop"), ("scenes/zone_workshop.tscn", ".")]:
        nodes, _ = _tree(project, scene)
        assert json.loads(nodes[zone]["metadata/build_exits"]) == ["door"]
        prefix = "" if zone == "." else zone + "/"
        assert nodes[prefix + "Walkable"]["type"] == "NavigationRegion3D"
        assert nodes[prefix + "Entity_worker"]["collision_mask"] == "3"
        assert nodes[prefix + "Entity_worker/Navigator"]["script"] == 'ExtResource("Brain")'
        if scene is None:
            assert nodes["Zone_workshop/Player"]["collision_mask"] == "3"
            assert nodes["Zone_workshop/Player/Navigator"]["script"] == 'ExtResource("Navigator")'
            assert nodes["HUD/Selection"]["script"] == 'ExtResource("Build")'
    for name in ("build_3d.gd", "navigation_3d.gd", "game_mode_manager.gd", "world_state.gd"):
        assert (project / "scripts/modules" / name).read_bytes() == (
            paths.REPO_ROOT / "backend/services/godot_v3" / name
        ).read_bytes()


@pytest.mark.parametrize("bad", [{"refund": 50}, {"exits": []}, {"radius": 0}, {"on_move": "res://custom.gd"}])
async def test_model_cannot_override_rebuild_policy(planner, bad):
    api, calls, replies = planner
    plan = json.loads(live.FIXTURE.read_bytes())
    plan["build"].update(bad)
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(START, json={"text_description": "3D: установить и снести верстак"})
    assert result.status_code == 502 and len(calls) == 2


def test_h24_direct_ir_cannot_bypass_navigation_or_hide_locked_exits(tmp_path):
    plan = json.loads(live.FIXTURE.with_name("build_plan_v3.json").read_bytes())
    for name in ("locked", "disabled"):
        plan["entities"].append({"entity_id": name, "zone_id": "workshop", "body": "trigger"})
        plan["transitions"].append({"trigger_id": name, "target_zone_id": "yard", "action": "interact"})
    plan["actions"] = [{"action": "grant_token", "entity_id": "crate", "token_id": "pass"}]
    plan["transitions"][-2]["requires_entity_id"] = "crate"
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    ir.navigation = False
    next(e for e in ir.mode_graph.transitions if e.trigger_id == "disabled").condition = False
    project = Path(integrate_godot_project("legacy", ir.model_dump_json(), workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert json.loads(nodes["Zone_workshop"]["metadata/build_exits"]) == ["door", "locked"]
    assert "Zone_workshop/Player/Navigator" in nodes and "Zone_workshop/Walkable" in nodes
    ir.spawn_transform.scale.x = 0.1
    with pytest.raises(ValueError, match="navigation.transform"):
        integrate_godot_project("unsafe", ir, workspace_path=tmp_path)


async def test_worker_trace_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert driver.with_name("build_driver.gd").is_file()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_rebuild(await live.run_rebuild(tmp_path))
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(("path", "bad"), [
    (("bake",), 0.01),
    (("blocked", "preview"), "Ready"),
    (("blocked", "unchanged"), False),
    (("blocked_move", "same_map"), False),
    (("blocked_move", "state", "coins"), 10),
    (("aborted", "state", "bodies"), [{}]),
    (("events", 1, 1), "blocked"),
    (("edits", 1, 2), 0),
    (("loaded", "route"), []),
    (("moved_load", "placements"), {}),
    (("returned", "bodies", 0, "solid"), False),
    (("outbound", "reason"), "stuck"),
    (("outbound", "positions", 60), [-2, 0.5]),
    (("repeated", "paths"), []),
    (("repeated", "contacts"), 1),
    (("removed", "coins"), 15),
    (("removed_load", "journal"), {}),
    (("direct", "positions", 120), [-1, 1.5]),
    (("retry_load",), "ok"),
    (("stale",), "ok"),
    (("reused_load", "bodies", 0, "id"), "old"),
    (("reroute", "paths", 1, 0), 0),
])
def test_reject_false_evidence(path, bad):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H25 "))
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    with pytest.raises(AssertionError):
        live.check_rebuild(report)
