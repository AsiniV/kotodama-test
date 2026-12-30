"""H43. Real HTTP planning, trusted assembly and evidence checks, no live processes."""

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import SIGNAL_BUS, build_model_candidate
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_feedback as live
from tests.live import ir3_sfx
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h43"


@pytest.fixture(autouse=True)
def core(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(get_settings(), "ir3_sfx_provider", "cpu")


async def test_prompt_to_web_snapshot(planner, tmp_path, web_cli, monkeypatch):
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": json.loads(live.PLAN.read_bytes())})
    text = "3D игра с продажей руды, верстаком и боем. res://untrusted.gd"
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned", response.text
    system, user = calls[0]["messages"]
    assert "Automatic visual feedback" in system["content"] and user["content"] == text
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes()))
    monkeypatch.setattr(httpx, "Client", Mock(side_effect=AssertionError("unexpected inference")))
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    normalized = await build_model_candidate("test", ir, workspace_path=tmp_path)

    def verify(root):
        nodes, _ = _tree(root)
        assert nodes["FeedbackComponent"]["type"] == "Node2D"
        assert nodes["FeedbackComponent"]["script"] == 'ExtResource("FeedbackComponent")'
        main = (root / "scenes/room_3d.tscn").read_text()
        assert 'path="res://scripts/modules/feedback_3d.gd" id="FeedbackComponent"' in main
        for zone in ("cafe", "yard"):
            assert "FeedbackComponent" not in _tree(root, f"scenes/zone_{zone}.tscn")[0]
        for name in ("world_state", "feedback_3d", "action_sfx_3d"):
            trusted = paths.REPO_ROOT / "backend/services/godot_v3" / f"{name}.gd"
            assert (root / "scripts/modules" / trusted.name).read_bytes() == trusted.read_bytes()
        assert (root / SIGNAL_BUS).read_bytes() == (paths.template_path() / SIGNAL_BUS).read_bytes()
        assert not list(root.rglob("untrusted.gd"))
        assert "untrusted.gd" not in (root / "project.godot").read_text()

    verify(project)
    verify(normalized)
    transport = web_cli.side_effect

    async def verify_snapshot(snapshot, mode, *args):
        verify(snapshot)
        await transport(snapshot, mode, *args)

    web_cli.side_effect = verify_snapshot
    html = paths.project_exports("test", 1) / "release/index.html"
    from backend.services.release_policy import review
    await review(project, ir)
    export = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert export.success and [call.args[1] for call in web_cli.await_args_list] == ["--import", "--export-release"]


async def test_model_cannot_install_effects(planner):
    api, calls, replies = planner
    plan = json.loads(live.PLAN.read_bytes())
    plan["feedback"] = {"script": "res://custom.gd", "signal": "module_operation_committed_3d"}
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D игра с продажей"})
    assert result.status_code == 502 and len(calls) == 2


@pytest.mark.parametrize(("cost", "grant", "present"), [(2, 9, True), (2, 2, False), (2, 1, False)])
def test_net_sale_only(tmp_path, cost, grant, present):
    plan = GamePlan3D.model_validate_json(live.PLAN.read_bytes())
    plan.player_combat = plan.build = None
    plan.combat_zones = []
    plan.entities.pop()
    trade = plan.ledger.exchanges[0]
    trade.price[1].quantity = cost
    trade.grant[0].quantity = grant
    ir = assemble_game_ir_v3(plan)
    root = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    nodes, _ = _tree(root)
    assert ("FeedbackComponent" in nodes) == ("ActionSFX" in nodes) == present
    assert (root / "scripts/modules/feedback_3d.gd").exists() == present


def read(name):
    return json.loads((EVIDENCE / f"{name}.json").read_bytes())


def test_recorded_worker_parity_and_bound():
    assert live.check_worker(read("on"), 0) == live.check_worker(read("off"), 2)
    burst = read("burst")
    assert len(burst["commits"]) == 10 and len(burst["burst"]) == 6 and not burst["drained"]


@pytest.mark.parametrize("fault", ["double", "false_reward", "listener", "stale", "early", "wrong_amount"])
def test_worker_counterexamples(fault):
    report = read("on")
    sale = report["actions"][1]
    if fault == "double":
        sale["visible"] *= 2
    elif fault == "false_reward":
        report["actions"][0]["visible"] = sale["visible"]
    elif fault == "listener":
        report["zones"][-1][1].append("FeedbackComponent")
    elif fault == "stale":
        sale["late"] = sale["visible"]
    elif fault == "early":
        report["commits"][0]["frame"] = sale["input"] - 1
    else:
        sale["visible"][0][1] = "+9 shells"
    with pytest.raises(AssertionError):
        live.check_worker(report, 0)


def test_recorded_web_frames_and_audio(tmp_path):
    report = read("web")
    events = report["events"]
    counts = live.check_web(EVIDENCE, events)
    assert counts == report["pixels"]
    for name in [*counts, "browser.wav"]:
        assert hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest() == report["sha256"][name]
    root = live.project(tmp_path)
    clips = {file.stem: ir3_sfx.read_pcm(file) for file in (root / "assets/audio").glob("*.wav")}
    assert ir3_sfx.compare(ir3_sfx.read_pcm(EVIDENCE / "browser.wav"), clips, events) == report["outside_peak"]


@pytest.mark.parametrize(("wrong", "replacement"), [
    ("funds", "place"), ("sold-out", "sale"), ("hit", "hit-after"), ("sale-after", "sale"),
])
def test_wrong_web_frame_fails(tmp_path, wrong, replacement):
    report = read("web")
    for name in report["pixels"]:
        source = f"{replacement}.png" if name == f"{wrong}.png" else name
        (tmp_path / name).write_bytes((EVIDENCE / source).read_bytes())
    with pytest.raises(AssertionError):
        live.check_web(tmp_path, report["events"])
