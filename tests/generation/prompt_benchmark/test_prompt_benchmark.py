"""No inference, IP sockets or Godot. Exercise the same runner, owner API and worker protocol."""
import hashlib
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.schemas.agent_schemas import PlaytestReport
from backend.schemas.api_schemas import PromptStartRequest
from backend.services import art_pipeline, web_build
from backend.services.prompt_start import wizard_from_prompt
from tests.generation import test_animation_assets, test_auto_web_export
from tests.generation.prompt_benchmark import runner
from tests.generation.prompt_benchmark.score import MANIFEST, Case, Observation, Row, assess, load_cases, summarize

renderer = test_animation_assets.renderer
api = test_auto_web_export.api


async def test_fixed_adventures(install_fake_llm):
    fake = install_fake_llm([{}])
    assert hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == (
        "170e896436dbc8a9eb2ef472527edcee895352e2ce46a8ca50675b9c5350987e"
    )
    cases = load_cases()
    for case in cases:
        wizard = await wizard_from_prompt(PromptStartRequest(text_description=case.text))
        assert (wizard.genre, wizard.perspective) == ("adventure", "top_down")
    assert [call["prompt"] for call in fake.calls] == [case.text for case in cases]
    for invalid in ({"expected": []}, {"slots": ["door"]}, {"expected": ["generation_ready"]}, {"route": []}):
        with pytest.raises(ValidationError):
            Case.model_validate({**cases[0].model_dump(), **invalid})


def observation(events):
    return Observation(scene="res://scenes/levels/main_level.tscn", frames=120, travel=172, deaths=0,
                       visible_hero=True, route_complete=True, missing_targets=[], events=events,
                       animations=["walk"], audio=["Music:bgm", "SFX:bell"])


def test_scoring_recomputes_order_and_counts_every_failure():
    cases = load_cases()
    rows = [Row(id=c.id, profile="live", report="report.json", versions={}, project_id=c.id, run_id=c.id,
                job_id="web", web_sha256="b" * 64, build="web.zip", actual_slots=c.slots, stability=99,
                runtime_errors=0, observation=observation(c.expected)) for c in cases]
    assert summarize("live", rows)["pass_percent"] == 100
    rows[0].timed_out = True
    rows[1].observation.events.reverse()
    rows[2].web_sha256 = None
    rows[3].runtime_errors = 1
    rows[4].observation.events = ["interact:amber"]
    rows[5].actual_slots = ["player"]
    rows[6].stability = 59
    rows[7].observation.events = ["dialogue:postmaster", "quest:unrelated"]
    rows[8].observation = None
    assert assess(cases[5], rows[5])["missing_slots"] == ["item"]
    assert assess(cases[5], rows[5])["goal_passed"]
    assert summarize("live", rows)["pass_percent"] == 10
    assert summarize("live", [])["pass_percent"] is None
    for invalid in (rows[:-1], [rows[0], *rows[:-1]], rows * 2):
        with pytest.raises(ValueError):
            summarize("live", invalid)
    for row in rows:
        row.profile = "scripted"
    assert summarize("scripted", rows)["pass_percent"] is None


async def test_ten_posts_including_errors_timeouts_and_stale_status(tmp_path):
    cases = load_cases()
    sent = []
    pid = str(uuid4())

    async def handle(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"version": "0.1"})
        if request.method == "POST":
            assert request.url.path == runner.GEN + "/start-prompt"
            sent.append(json.loads(request.content))
            if len(sent) == 1:
                return httpx.Response(402, text="private details")
            if len(sent) == 2:
                raise httpx.ReadTimeout("private details")
            return httpx.Response(200, json={
                "success": True, "project_id": pid, "run_id": pid, "estimated_credits": 1, "message": "queued",
            })
        if request.url.path.endswith(f"/runs/{pid}"):
            return httpx.Response(200, json={"run_id": pid, "events": [{"stage": "coder"}, {"stage": "failed"}]})
        assert request.url.path == f"{runner.GEN}/status/{pid}"
        web = {"status": "blocked", "run_id": pid}
        state = {"status": "failed", "progress": 50, "project_id": pid, "run_id": pid, "web_export": web}
        if len(sent) == 3:
            web.update(status="ready", run_id=str(uuid4()))
        if len(sent) == 4:
            state.update(status="running", current_agent="playtest")
        return httpx.Response(200, json=state)

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handle)) as http:
        output = await runner.run(http, tmp_path, "live", timeout=0.1, poll=1)
    assert sent == [{"text_description": c.text} for c in cases]
    log = (output / "results.jsonl").read_text()
    assert "private details" not in log
    rows = [json.loads(line) for line in log.splitlines()]
    assert [row["id"] for row in rows] == [case.id for case in cases]
    assert [r["failure_stage"] for r in rows] == ["start-prompt", "start-prompt", "status", "playtest"] + ["coder"] * 6
    assert [r["timed_out"] for r in rows] == [False, True, False, True] + [False] * 6
    for row in rows:
        assert row["seconds"]["total"] > 0 and not row["passed"]
        assert row["observation"] is row["actual_slots"] is row["build"] is None
        assert (output / row["report"]).is_file()
    assert json.loads((output / "summary.json").read_bytes())["pass_percent"] == 0


@pytest.mark.parametrize("bad", ["pck", "html", "wasm", "js"])
def test_web_requires_a_complete_download(bad):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for ext, content in {"html": b"<html>", "pck": b"GDPC", "wasm": b"\0asm", "js": b"code"}.items():
            archive.writestr(f"game_web.{ext}", content if ext != bad else b"")
    with pytest.raises(ValueError):
        runner.verified_zip(data.getvalue(), "game")


@pytest.mark.parametrize("shutdown", ["", "\nERROR: 2 resources still in use at exit."])
async def test_start_prompt_through_web_and_worker(
    shutdown, api, prepare_generation, worker_socket, renderer, monkeypatch, tmp_path,
):
    monkeypatch.setattr(art_pipeline, "get_minio_service", lambda: AsyncMock(upload_asset=AsyncMock(return_value="ok")))
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=93))
    graph = prepare_generation(play, from_prompt=True, player_prompt={
        "slot": "player", "animations": ["walk"], "style": "pixel-art",
        "prompt": "forest courier", "width": 48, "height": 48,
    })
    export = worker_socket.side_effect

    async def simulate(command, project, env, log):
        if "--script" not in command:
            return await export(command, project, env, log)
        assert json.loads(Path(command[-2]).read_bytes()) == {"route": ["end"], "max_frames": runner.FRAME_LIMIT}
        assert (project / runner.BOT_SCRIPT).read_bytes() == runner.DRIVER.read_bytes()
        for frame in (1, runner.FRAME_LIMIT):
            Image.new("RGB", (4, 4), "red").save(Path(command[-1]) / f"frame-{frame}.png")
        log.write_text(runner.PREFIX + observation(["end"]).model_dump_json() + shutdown)
        return 0

    worker_socket.side_effect = simulate
    case = load_cases()[0]
    row = Row(id=case.id, profile="live", versions={}, report="report.json")
    await runner.run_case(api, case, row, tmp_path, 0)
    checkpoint = await graph.get_checkpoint_state("1", row.project_id)
    assert checkpoint["wizard_input"].text_description == case.text
    assert row.seed == 31 and row.art_seeds["player"] == str(renderer.graphs["player_walk"]["3"]["inputs"]["seed"])
    assert row.requested_slots == row.actual_slots == ["player"]
    assert row.stage_seconds["playtest"] and row.stability == 93
    assert row.versions["godot"] == row.versions["export_godot"] == "4.3.stable"
    assert row.web_sha256 == hashlib.sha256((tmp_path / "web.zip").read_bytes()).hexdigest()
    assert assess(case, row)["passed"] == (not shutdown)
    assert row.runtime_errors == int(bool(shutdown))
    original = web_build.source_root(row.project_id) / row.run_id / runner.BOT_SCRIPT
    assert original.read_bytes() != runner.DRIVER.read_bytes()


async def test_real_failed_run_keeps_playtest_timeout_and_retry_times(api, prepare_generation, tmp_path):
    play = AsyncMock(return_value=PlaytestReport(success=False, stability_score=45, timed_out=True))
    prepare_generation(play, retry=True, from_prompt=True)
    case = load_cases()[1]
    row = Row(id=case.id, profile="live", versions={}, report="report.json")
    await runner.run_case(api, case, row, tmp_path, 0)
    assert row.failure_stage == "playtest" and row.timed_out
    assert play.await_count == len(row.stage_seconds["playtest"]) == 2
    assert row.seed == 31 and row.stability == 45
    assert row.observation is row.web_sha256 is row.build is None
    assert not assess(case, row)["passed"]


def test_a_ready_game_does_not_prove_playback_or_passage():
    case = load_cases()[-1]
    row = Row(id=case.id, profile="live", versions={}, report="report.json", project_id="p", run_id="p",
              actual_slots=["player"], stability=100, job_id="web", web_sha256="b" * 64, build="web.zip",
              runtime_errors=0, observation=observation(case.expected))
    row.observation.audio.clear()
    assert not assess(case, row)["goal_passed"]
    row.observation = observation(case.expected)
    row.observation.animations.clear()
    assert not assess(case, row)["goal_passed"]
    row.observation = observation(case.expected)
    row.requested_slots = ["player", "background"]
    result = assess(case, row)
    assert result["goal_passed"] and result["missing_slots"] == ["background"] and not result["passed"]
    assert row.actual_slots == ["player"]


def test_inventory_checks_png_bytes(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "item.png").write_bytes(b"not an image")
    Image.new("RGB", (4, 4), "red").save(assets / "player.png")
    Image.new("RGB", (4, 4), "blue").save(assets / "player_idle.png")
    assert runner.inventory(tmp_path) == ["player"]
