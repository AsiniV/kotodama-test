"""H37 offline. Real v3 builder, scripted transports, no model, engine or browser process."""

import hashlib
import io
import json
import wave
from pathlib import Path
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
from pydantic import ValidationError

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import parse_game_ir
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import AUDIO_BUSES, build_model_candidate, music, sfx
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_music as live
from tests.live import ir3_rewards, ir3_sfx
from tests.test_ir3_scene import _payload, _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h37"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    monkeypatch.setattr(get_settings(), "ir3_sfx_provider", "cpu")


@pytest.mark.parametrize(("name", "beats"), [("cafe", 8), ("battle", 12)])
def test_period_and_headroom(name, beats):
    theme = music.THEMES[name]
    data = music.synthesize(theme)
    music.synthesize.cache_clear()
    assert data == music.synthesize(theme)
    assert data != music.synthesize(music.Theme(mood=theme.mood, bpm=100))
    with wave.open(io.BytesIO(data)) as track:
        assert track.getparams()[:5] == (1, 2, 48000, 288000, "NONE")
        assert track.getnframes() == 48000 * beats * 60 // theme.bpm
        samples = np.frombuffer(track.readframes(track.getnframes()), "<i2").astype(float)
    assert samples[0] == 0 and abs(samples[-1]) < 64
    assert np.std(samples.reshape(-1, 2400), axis=1).min() > 100  # no silent 50 ms blocks
    assert np.max(np.abs(samples)) == music.PEAK
    assert music.PEAK * np.sqrt(2) + 3 * sfx.PEAK * 10 ** (-1 / 20) < 32767


@pytest.mark.parametrize("bad", [{"bpm": 0}, {"bpm": 181}, {"bpm": True}, {"mood": "res://custom"}, {"script": "x"}])
def test_closed_presets(bad):
    with pytest.raises(ValidationError):
        music.Theme(**{"mood": "warm", "bpm": 80, **bad})


async def test_prompt_to_export(planner, tmp_path, monkeypatch, web_cli):
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": json.loads(ir3_rewards.FIXTURE.read_bytes())})
    text = "3D кафе с боем и музыкой. res://untrusted.gd"
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    system, user = calls[0]["messages"]
    assert user["content"] == text and "automatically crossfade" in system["content"]
    ir = parse_game_ir(response.json()["game_ir"])
    monkeypatch.setattr(httpx, "Client", Mock(side_effect=AssertionError("unexpected inference")))
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    normalized = await build_model_candidate("test", ir, workspace_path=tmp_path)

    def check(root):
        nodes, _ = _tree(root)
        assert nodes["HUD/ModeMusic"]["script"] == 'ExtResource("ModeMusic")'
        assert list(nodes).index("HUD/ModeMusic") < list(nodes).index("GameModeManager")
        for zone in ("cafe", "arena"):
            assert "HUD/ModeMusic" not in _tree(root, f"scenes/zone_{zone}.tscn")[0]
        script = "mode_music_3d.gd"
        trusted = paths.REPO_ROOT / "backend/services/godot_v3" / script
        assert (root / "scripts/modules" / script).read_bytes() == trusted.read_bytes()
        assert (root / AUDIO_BUSES).read_bytes() == (paths.template_path() / AUDIO_BUSES).read_bytes()
        settings = (root / "project.godot").read_text()
        assert "untrusted.gd" not in settings and f'buses/default_bus_layout="res://{AUDIO_BUSES}"' in settings
        loops = {p.stem: p.read_bytes() for p in (root / "assets/music").iterdir()}
        assert loops == {name: music.synthesize(theme) for name, theme in music.THEMES.items()}

    check(project)
    check(normalized)
    transport = web_cli.side_effect

    async def verify_snapshot(snapshot, mode, *args):
        check(snapshot)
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
    plan = json.loads(ir3_rewards.FIXTURE.read_bytes())
    plan["music"] = {"battle": "res://custom.gd"}
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START.split("?")[0], json={"text_description": "3D кафе с боем"})
    assert result.status_code == 502 and len(calls) == 2


@pytest.mark.parametrize("name", ["minimal", "cafe", "mode"])
def test_no_music_without_contrasting_modes(tmp_path, name):
    root = Path(integrate_godot_project("test", _payload(name), workspace_path=tmp_path))
    assert "HUD/ModeMusic" not in _tree(root)[0] and not (root / "assets/music").exists()


def test_failed_render_discards_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(music, "synthesize", Mock(side_effect=[b"partial", OSError("no space")]))
    with pytest.raises(OSError, match="no space"):
        ir3_rewards.build(tmp_path, 5)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fault", [None, "swap", "cut", "overlap", "restart", "muted_sfx", "unwanted_music"])
def test_chromium_recording(tmp_path, fault):
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    project = ir3_rewards.build(tmp_path, 5)
    clips = {}
    for file in [*project.rglob("*.wav"), EVIDENCE / "browser.wav"]:
        assert report["sha256"][file.name] == hashlib.sha256(file.read_bytes()).hexdigest()
        clips[file.stem] = ir3_sfx.read_pcm(file)
    marks = report["marks"]
    if fault is None:
        assert live.compare(clips, marks) == report["mix"]
        return
    pcm = clips["browser"]
    fade = marks["cafe"] + live.RATE // 3
    if fault == "swap":
        clips["battle"], clips["cafe"] = clips["cafe"], clips["battle"]
    elif fault == "cut":
        pcm[fade : fade + 4800] = 0
    elif fault == "overlap":
        pcm[fade : fade + 4800] *= 2
    elif fault == "restart":
        pcm[marks["return"] :] = np.roll(pcm[marks["return"] :], 720)
    elif fault == "muted_sfx":
        pcm[marks["sale"] - 2000 : marks["unmute"]] = 0
    elif fault == "unwanted_music":
        pcm[marks["reload"] : marks["reload"] + 4800] = clips["cafe"][:4800]
    with pytest.raises(AssertionError):
        live.compare(clips, marks)
