"""H36. Real planner, v3 candidates and PCM, no live inference, browser or Godot."""

import hashlib
import io
import json
import wave
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
from pydantic import ValidationError

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services import audio_generator
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import build_model_candidate, sfx
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_sfx as live
from tests.test_ir3_scene import FIXTURES, _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h36"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    monkeypatch.setattr(get_settings(), "ir3_sfx_provider", "cpu")


@pytest.mark.parametrize(
    ("cue", "duration", "band"),
    [
        ("coin", 320, (1400, 1550)),
        ("hit", 160, (70, 245)),
        ("place", 240, (300, 385)),
    ],
)
def test_seeded_pcm_and_timbre(cue, duration, band):
    patch = sfx.PATCHES[cue]
    data = sfx.synthesize(patch)
    assert sfx.synthesize(patch) == data
    other = sfx.Patch(**dict(patch.model_dump(), seed=0))
    assert data != sfx.synthesize(other)
    with wave.open(io.BytesIO(data), "rb") as track:
        assert track.getparams()[:5] == (1, 2, 48000, 48 * duration, "NONE")
        pcm = np.frombuffer(track.readframes(track.getnframes()), "<i2").astype(float)
    assert len(pcm) == 48 * duration and pcm[0] == pcm[-1] == 0
    assert 4000 < np.abs(pcm).max() < 32767 / 3  # even three voices in phase
    assert np.linalg.norm(pcm[:2400]) > 5 * np.linalg.norm(pcm[-2400:])
    dominant = np.abs(np.fft.rfft(pcm)).argmax() * 1000 / duration
    assert band[0] < dominant < band[1]


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("attack_ms", 0),
        ("decay_ms", float("inf")),
        ("duration_ms", 501),
        ("frequency", float("nan")),
        ("frequency", 24000),
        ("noise", -0.01),
        ("noise", 1.01),
        ("seed", True),
        ("seed", -1),
        ("sweep_hz", "440"),
        ("rebound_ms", 100),
        ("path", "res://custom.gd"),
    ],
)
def test_reject_unsafe_parameters(field, bad):
    with pytest.raises(ValidationError):
        sfx.Patch(**{**sfx.PATCHES["hit"].model_dump(), field: bad})


async def test_prompt_to_project(planner, tmp_path, web_cli, monkeypatch):
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": json.loads(live.PLAN.read_bytes())})
    text = "3D кафе, продажа, удар и верстак. Play res://untrusted.gd"
    response = await api.post(h11.START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned", response.text
    system, user = calls[0]["messages"]
    assert "Action sounds are automatic" in system["content"] and user["content"] == text
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes()))
    monkeypatch.setattr(httpx, "Client", Mock(side_effect=AssertionError("CPU provider contacted inference")))
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    normalized = await build_model_candidate("test", ir, workspace_path=tmp_path)
    for root in (project, normalized):
        nodes, _ = _tree(root)
        assert nodes["ActionSFX"]["script"] == 'ExtResource("ActionSFX")'
        assert "ActionSFX" not in _tree(root, "scenes/zone_cafe.tscn")[0]
        assert "ActionSFX" not in _tree(root, "scenes/zone_yard.tscn")[0]
        module = "action_sfx_3d.gd"
        trusted = paths.REPO_ROOT / "backend/services/godot_v3" / module
        assert (root / "scripts/modules" / module).read_bytes() == trusted.read_bytes()
        assert "untrusted.gd" not in (root / "project.godot").read_text()
        seed = json.loads((root / "data/world_3d.json").read_bytes())
        assert seed["sfx"] == {"coin": ["guest"], "hit": ["player"], "place": ["workbench"]}
        clips = {file.stem: file.read_bytes() for file in (root / "assets/audio").glob("*.wav")}
        assert clips == {cue: sfx.synthesize(patch) for cue, patch in sfx.PATCHES.items()}

    transport = web_cli.side_effect

    async def verify_snapshot(snapshot, mode, *args):
        assert {file.stem: file.read_bytes() for file in (snapshot / "assets/audio").glob("*.wav")} == clips
        await transport(snapshot, mode, *args)

    web_cli.side_effect = verify_snapshot
    html = paths.project_exports("test", 1) / "release/index.html"
    from backend.services.release_policy import review
    await review(project, ir)
    export = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert export.success and [call.args[1] for call in web_cli.await_args_list] == ["--import", "--export-release"]


async def test_reject_model_audio(planner):
    api, calls, replies = planner
    data = json.loads(live.PLAN.read_bytes())
    data["sfx"] = {"hit": "res://custom.gd"}
    replies.extend([{"unsupported": [], "plan": data}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D игра с ударом"})
    assert result.status_code == 502 and len(calls) == 2


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("order", {"coin": ["guest"]}),
        ("build", {"place": ["workbench"]}),
        ("ledger", {"coin": ["anvil"]}),
        ("melee", {"coin": ["clerk"], "hit": ["bandit", "player"]}),
        ("rewards", {"coin": ["guest", "roaster"], "hit": ["player", "wolf"]}),
    ],
)
def test_only_bound_cues(tmp_path, fixture, expected):
    plan = GamePlan3D.model_validate_json((FIXTURES / f"{fixture}_plan_v3.json").read_bytes())
    ir = assemble_game_ir_v3(plan)
    root = Path(integrate_godot_project(fixture, ir, workspace_path=tmp_path))
    assert json.loads((root / "data/world_3d.json").read_bytes())["sfx"] == expected
    assert {file.stem for file in (root / "assets/audio").glob("*.wav")} == set(expected)


def test_items_named_coins_do_not_pay(tmp_path):
    data = json.loads((FIXTURES / "ledger_plan_v3.json").read_bytes())
    data["ledger"]["resources"][0]["kind"] = "item"
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(data))
    root = Path(integrate_godot_project("silent", ir, workspace_path=tmp_path))
    assert "ActionSFX" not in _tree(root)[0] and not list(root.rglob("*.wav"))


@pytest.mark.parametrize("outcome", ["offline", "silent", "ok"])
def test_optional_stable_audio(monkeypatch, tmp_path, outcome):
    calls = []

    def respond(request):
        calls.append(json.loads(request.content))
        if outcome == "offline":
            raise httpx.ConnectError("unavailable")
        return httpx.Response(200, content=b"mock")

    def encode(data, path, options):
        assert data == b"mock" and options[-4:] == ["-ac", "1", "-ar", "48000"]
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            stream.writeframes((b"\x00\x00" if outcome == "silent" else b"\x00\x20\x00\xe0") * 48000)
        return str(path)

    monkeypatch.setattr(get_settings(), "ir3_sfx_provider", "stable")
    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(respond)))
    monkeypatch.setattr(audio_generator, "_encode_audio", encode)
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes()))
    root = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    assert len(calls) == (3 if outcome == "ok" else 1)
    assert all(call["model"] == "small-sfx" for call in calls)
    for cue, patch in sfx.PATCHES.items():
        file = root / "assets/audio" / f"{cue}.wav"
        assert (file.read_bytes() == sfx.synthesize(patch)) == (outcome != "ok")
        samples = live.read_pcm(file)
        assert len(samples) == 48 * patch.duration_ms and 0 < np.max(np.abs(samples)) < 1 / 3


def test_failed_render_discards_private_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(sfx, "synthesize", Mock(side_effect=[b"partial", ValueError("invalid signal")]))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes()))
    with pytest.raises(ValueError, match="invalid signal"):
        integrate_godot_project("test", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fault", [None, "silent", "wrong", "early", "extra", "overlap"])
def test_browser_evidence(tmp_path, fault):
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes()))
    root = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    files = [*sorted((root / "assets/audio").glob("*.wav")), EVIDENCE / "browser.wav"]
    for file in files:
        assert report["sha256"][file.name] == hashlib.sha256(file.read_bytes()).hexdigest()
    pcm = live.read_pcm(files.pop())
    clips = {path.stem: live.read_pcm(path) for path in files}
    events = report["events"]
    assert [e["cue"] for e in events if e["cue"]] == ["coin", "place", "hit", "hit"]
    if fault is None:
        assert live.compare(pcm, clips, events) == report["outside_peak"]
        return
    sale = events[1]
    if fault == "silent":
        pcm[:] = 0
    elif fault == "wrong":
        sale["cue"] = "place"
    elif fault == "early":
        sale["input"] += 24000
        sale["observed"] += 24000
    elif fault == "overlap":
        start = sale["onset"]
        pcm[start : start + len(clips["hit"])] += clips["hit"] * 0.1
    elif fault == "extra":
        start = events[2]["input"]
        pcm[start : start + len(clips["coin"])] = clips["coin"]
    with pytest.raises(AssertionError):
        live.compare(pcm, clips, events)
