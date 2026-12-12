"""Required audio through POST /start, real graph, integration and workspace Git."""
import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from backend.schemas.agent_schemas import AudioRequest, PlaytestReport
from backend.services import audio_generator as audio
from backend.services import ir_assembler, orchestration

pytestmark = pytest.mark.usefixtures("offline_audio")
BGM = "bgm_main_theme.ogg"
SFX = "sfx_ui_select.wav"
PASS = PlaytestReport(success=True, stability_score=95)
RETRY = PlaytestReport(success=False, stability_score=10)


def assert_rollback(state):
    workspace = Path(state["workspace_path"])
    assert not state["success"] and "Rollback successful" in state["error_message"]
    assert not state.get("godot_project_path") and not state.get("playtest_report")
    assert not (workspace / "assets/audio").exists()
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=workspace) == b""
    head, baseline = subprocess.check_output(["git", "rev-parse", "HEAD", "baseline"], cwd=workspace).split()
    assert head == baseline


async def test_waits_for_both_before_build(start_generation, memory_progress, monkeypatch, audio_storage):
    waiting, release = asyncio.Event(), asyncio.Event()

    async def upload(path, *args, **kwargs):
        if path.name == SFX:
            waiting.set()
            await release.wait()

    audio_storage.side_effect = upload
    integrate = orchestration.integrate_godot_project

    def observe(game_id, ir, *, workspace_path):
        assert ir.localization_table.entries["en"]["read_gate"] == "Open the gate"
        staging = workspace_path / "assets/audio"
        assert (staging / BGM).read_bytes().startswith(b"OggS")
        assert (staging / SFX).read_bytes().startswith(b"RIFF")
        return integrate(game_id, ir, workspace_path=workspace_path)

    build = Mock(side_effect=observe)
    monkeypatch.setattr(orchestration, "integrate_godot_project", build)
    play = AsyncMock(return_value=PASS)
    run = asyncio.create_task(start_generation(play, omissions=1))
    try:
        await asyncio.wait_for(waiting.wait(), timeout=5)
        build.assert_not_called()
        play.assert_not_awaited()
    finally:
        release.set()
    state = await run
    assert state["success"], state.get("error_message")
    build.assert_called_once()
    play.assert_awaited_once()
    workspace = Path(state["workspace_path"])
    progress = await memory_progress.get_progress(workspace.name)
    # ProgressService.finalize appends a terminal snapshot after the commit node.
    assert progress.events[-1].stage == "commit" and progress.status == "completed"
    assert [e.stage for e in progress.events[:-1] if e.stage in {
        "localization", "generate_audio", "integrate_godot", "playtest", "commit"
    }] == ["localization", "localization", "generate_audio", "integrate_godot", "playtest", "commit"]
    for folder, filename in (("music", BGM), ("audio", SFX)):
        committed = subprocess.check_output(
            ["git", "show", f"HEAD:godot_project/assets/{folder}/{filename}"], cwd=workspace,
        )
        assert committed == (workspace / "assets/audio" / filename).read_bytes()


@pytest.mark.parametrize("failure", ["http", "timeout", "none", "missing", "empty", "wrong_path", "short"])
async def test_partial_failure_never_ready(
    start_generation, memory_progress, monkeypatch, audio_http, offline_audio, failure,
):
    respond = audio_http.side_effect
    process = audio.process_audio_task
    finished = []

    def http(request):
        if failure == "http" and request.method == "POST" and json.loads(request.content).get("model") == "small-sfx":
            return httpx.Response(503)
        return respond(request)

    async def generate(req, *args):
        if req.type == "sfx" and failure == "timeout":
            await asyncio.Event().wait()
        result = await process(req, *args)
        if req.type == "bgm":
            finished.append(Path(result).name)
        elif failure == "none":
            return None  # Even a complete file does not override an explicit failure.
        elif failure == "missing":
            Path(result).unlink()
        elif failure == "empty":
            Path(result).write_bytes(b"")
        elif failure == "wrong_path":
            return str(Path(result).with_name("other.wav"))
        return result

    audio_http.side_effect = http
    if failure == "timeout":
        monkeypatch.setattr(audio, "_GENERATION_TIMEOUT", 0.5)
    if failure == "short":
        ffmpeg = offline_audio.side_effect

        def shorten(args, **kwargs):
            result = ffmpeg(args, **kwargs)
            if args[-1] == "pipe:1" and args[args.index("-i") + 1].endswith(SFX):
                result.stdout = bytes(16000)
            return result

        offline_audio.side_effect = shorten
    monkeypatch.setattr(audio, "process_audio_task", generate)
    play = AsyncMock(return_value=PASS)
    state = await start_generation(play)
    assert finished == [BGM] and SFX in state["error_message"]
    if failure == "timeout":
        assert "TimeoutError" in state["error_message"]
    progress = await memory_progress.get_progress(Path(state["workspace_path"]).name)
    assert progress.status == "failed"
    assert not {"integrate_godot", "playtest", "commit"}.intersection(e.stage for e in progress.events)
    play.assert_not_awaited()
    assert_rollback(state)


@pytest.mark.parametrize("change", ["unchanged", "request", "damaged", "missing", "failed_regeneration"])
async def test_retry_reuses_only_verified_identical_requests(start_generation, monkeypatch, audio_http, change):
    defaults = ir_assembler._default_audio_requests
    builds = []

    def requests(wizard):
        music, effect = defaults(wizard)
        if builds and change in {"request", "failed_regeneration"}:
            music.loop = False  # Same ID, different FFmpeg options.
        return [music, effect]

    async def play(config):
        workspace = Path(config.workspace_path)
        builds.append((workspace / "godot_project/assets/music" / BGM).read_bytes())
        if len(builds) == 1:
            staged = workspace / "assets/audio" / BGM
            if change == "damaged":
                staged.write_bytes(b"OggS truncated")
            elif change == "missing":
                staged.unlink()
            elif change == "failed_regeneration":
                audio_http.side_effect = httpx.ReadTimeout("music service timed out")
            return RETRY
        return PASS

    monkeypatch.setattr(ir_assembler, "_default_audio_requests", requests)
    # The extra audio steps must fit alongside both localization repairs.
    state = await start_generation(play, retry=True, omissions=ir_assembler.MAX_IR_RETRIES)
    assert state["attempt_number"] == 2
    models = [json.loads(c.args[0].content).get("model") for c in audio_http.call_args_list
              if c.args[0].method == "POST"]
    assert models.count("small-sfx") == 1
    assert models.count("acestep-v15-turbo") == (1 if change == "unchanged" else 2)
    if change == "failed_regeneration":
        assert len(builds) == 1 and BGM in state["error_message"]
        assert_rollback(state)
    else:
        assert state["success"] and len(builds) == 2
        assert (builds[0] != builds[1]) == (change == "request")


async def test_empty_list_never_starts_audio(start_generation, monkeypatch, audio_http, offline_audio):
    monkeypatch.setattr(ir_assembler, "_default_audio_requests", lambda _: [])
    engine = Mock(side_effect=AssertionError("unexpected engine"))
    monkeypatch.setattr(audio, "get_audio_engine", engine)
    state = await start_generation(AsyncMock(return_value=PASS))
    assert state["success"] and state["game_ir"]["audio_requests"] == []
    assert not (Path(state["workspace_path"]) / "assets/audio").exists()
    engine.assert_not_called()
    audio_http.assert_not_called()
    offline_audio.assert_not_called()


async def test_custom_ir_only_generates_requested_effect(start_generation, monkeypatch, audio_http, audio_storage):
    latch = AudioRequest(id="gate_latch", type="sfx", description="wooden latch", duration_sec=5)
    monkeypatch.setattr(ir_assembler, "_default_audio_requests", lambda _: [latch])
    audio_storage.side_effect = OSError("MinIO offline")
    state = await start_generation(AsyncMock(return_value=PASS))
    assert state["success"] and state["game_ir"]["audio_requests"] == [latch.model_dump()]
    audio_http.assert_called_once()
    assert "wooden latch" in json.loads(audio_http.call_args.args[0].content)["prompt"]
    project = Path(state["godot_project_path"])
    assert (project / "assets/audio/gate_latch.wav").read_bytes().startswith(b"RIFF")
    assert not list((project / "assets/music").glob("*.ogg"))


async def test_unsafe_id_fails_before_http(start_generation, monkeypatch, audio_http):
    defaults = ir_assembler._default_audio_requests
    requests = defaults(None)
    requests[1].id = "../escape"
    monkeypatch.setattr(ir_assembler, "_default_audio_requests", lambda _: requests)
    state = await start_generation(AsyncMock(return_value=PASS))
    audio_http.assert_not_called()
    assert "Invalid audio ID" in state["error_message"]
    assert_rollback(state)


async def test_lost_godot_copy_blocks_playtest(start_generation, monkeypatch):
    integrate = orchestration.integrate_godot_project

    def broken(*args, **kwargs):
        project = integrate(*args, **kwargs)
        (Path(project) / "assets/music" / BGM).write_bytes(b"OggS incomplete")
        return project

    monkeypatch.setattr(orchestration, "integrate_godot_project", broken)
    play = AsyncMock(return_value=PASS)
    state = await start_generation(play)
    assert BGM in state["error_message"]
    play.assert_not_awaited()
    assert_rollback(state)
