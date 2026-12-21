"""Exercise the public playtester with a scripted subprocess and real workspace files."""

import asyncio
import base64
import json
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from docker import godot_worker

from backend.agents import playtester
from backend.core.config import get_settings
from backend.schemas.agent_schemas import PlaytestConfig, PlaytestReport

godot_worker_run = godot_worker.run_process

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNo+A8AAgIBgG5WixMAAAAASUVORK5CYII="
)


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_VLM_MODEL", "")
    get_settings.cache_clear()
    project = tmp_path / "godot_project"
    project.mkdir()
    (project / "project.godot").write_text("config_version=5\n")
    yield PlaytestConfig(workspace_path=str(tmp_path), scenario=["move", "talk", "move"], max_frames=45)
    get_settings.cache_clear()


@pytest.fixture
def bot_result(config):
    return {
        "scene": "res://game.tscn", "actions_executed": config.scenario, "frames_rendered": config.max_frames,
        "fps_avg": 48.2, "fps_min": 38.5, "player_displacement": 32.0, "items_collected": 2,
        "dialogues_opened": 1, "quests_started": 1, "has_start_point": True, "has_end_point": True,
        "has_line_of_sight": True, "has_items": True, "has_dialogues": True, "has_quests": True,
    }


@pytest.fixture
def launch(monkeypatch, worker_socket):
    # No command is executed, including binary or display probes.
    proc = AsyncMock()
    monkeypatch.setattr(godot_worker, "run_process", godot_worker_run)
    monkeypatch.setattr(godot_worker.asyncio, "create_subprocess_exec", proc)
    return proc


def test_scenario_one_frame_keeps_order_and_repeated_actions(config):
    config.max_frames = 1
    assert playtester.build_scenario(config) == {
        "max_frames": 1, "steps": [{"frame": 1, "action": action} for action in ["move", "talk", "move"]]
    }


async def test_import_scenario_observations_and_artifacts(config, launch, bot_result, monkeypatch):
    source = Path(config.workspace_path) / "godot_project"
    (source / ".godot").mkdir()
    (source / ".godot" / "old").touch()
    monkeypatch.setenv("LLM_API_KEY", "unused-offline-test")
    projects = []

    async def simulate(*args, cwd, env, stdout, stderr, **kwargs):
        projects.append(cwd)
        assert cwd != source and Path(env["HOME"]).is_relative_to(cwd.parent)
        assert "LLM_API_KEY" not in env
        assert stderr == asyncio.subprocess.STDOUT
        assert args[args.index("--path") + 1] == str(cwd)
        if "--import" in args:
            assert "--headless" in args and not (cwd / ".godot").exists()
            (cwd / ".godot").mkdir()
            (cwd / ".godot" / "imported").touch()
            stdout.write(b"ERROR: import issue\n")
        else:
            assert (cwd / ".godot" / "imported").exists()
            assert args[0] == "xvfb-run"
            assert args[args.index("--script") + 1] == "res://scripts/bot_player/bot_player.gd"
            after_separator = args[args.index("--") + 1:]
            scenario, captures = map(Path, after_separator)
            assert json.loads(scenario.read_text()) == {
                "max_frames": 45, "steps": [{"frame": 1, "action": "move"}, {"frame": 16, "action": "talk"},
                                             {"frame": 31, "action": "move"}],
            }
            for frame in (1, 45):
                (captures / f"frame-{frame}.png").write_bytes(PNG)
            (captures / "unrelated.png").write_bytes(PNG)
            stdout.write(b"module_example ERROR: action warning\n")
            stdout.write(("BotPlayer:report " + json.dumps(bot_result) + "\n").encode())
        return AsyncMock(wait=AsyncMock(return_value=0))

    launch.side_effect = simulate
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert len(projects) == 2 and projects[0] == projects[1] and not projects[0].exists()
    assert not (source / "scripts").exists() and not (source / ".godot/imported").exists()
    assert report.success and report.stability_score == 70 and report.error_message is None
    assert report.frames_rendered == 45 and report.actions_executed == ["move", "talk", "move"]
    assert report.engine_errors == report.module_errors == 1
    assert (report.items_collected, report.fps_avg, report.fps_min) == (2, 48.2, 38.5)
    assert (report.quests_started, report.dialogues_opened, report.player_displacement) == (1, 1, 32)
    assert "import issue" in report.log_output and "action warning" in report.log_output
    assert [Path(p).name for p in report.log_paths] == ["import.log", "bot.log"]
    assert [Path(p).name for p in report.screenshots] == ["frame-1.png", "frame-45.png"]
    assert all(Path(p).read_bytes() == PNG for p in report.screenshots)
    assert all(Path(p).is_relative_to(Path(config.workspace_path) / "playtests")
               for p in report.log_paths + report.screenshots)


@pytest.mark.parametrize(("bot_output", "message"), [
    ("", "did not produce"), ("{", "Invalid BotPlayer"), ("short", "did not complete"),
    ("wrong-actions", "did not complete"),
])
async def test_zero_exit_requires_a_complete_bot_report(config, launch, bot_result, bot_output, message):
    async def simulate(*args, stdout, **kwargs):
        if "--import" in args:
            # Even a complete summary in the import log is not a bot result.
            stdout.write(("BotPlayer:report " + json.dumps(bot_result) + "\n").encode())
        else:
            if bot_output in {"short", "wrong-actions"}:
                if bot_output == "short":
                    bot_result["frames_rendered"] = 1
                else:
                    bot_result["actions_executed"] = ["talk"]
                payload = json.dumps(bot_result)
            else:
                payload = bot_output
            if payload:
                stdout.write(("BotPlayer:report " + payload + "\n").encode())
        return AsyncMock(wait=AsyncMock(return_value=0))

    launch.side_effect = simulate
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert not report.success and report.stability_score == 0
    assert message in report.error_message


async def test_module_parse_feedback_is_bounded_without_discounting_errors(config, launch, bot_result):
    def diagnostic(message, line):
        return (f"SCRIPT ERROR: Parse Error: {message}\n"
                f"          at: GDScript::reload (res://modules/gate/gate.gd:{line})\n")

    async def simulate(*args, stdout, **kwargs):
        if "--import" in args:
            text = diagnostic("duplicate", 1) + diagnostic("duplicate", 2)
            text += "".join(diagnostic(f"{i} " + "x" * 500, i) for i in range(3, 18))
        else:
            text = diagnostic("from bot", 1) + "BotPlayer:report " + json.dumps(bot_result)
        stdout.write(text.encode())
        return AsyncMock(wait=AsyncMock(return_value=0))

    launch.side_effect = simulate
    report = await playtester.AIPlaytesterAgent().execute(config)
    assert not report.success and report.engine_errors == 18
    assert len(report.import_errors) == 12
    first, last = report.import_errors[0], report.import_errors[-1]
    assert (first.file_path, first.line_number, first.message) == ("modules/gate/gate.gd", 1, "duplicate")
    assert last.line_number == 13 and last.message == "13 " + "x" * 237


async def test_failed_import_stops_before_bot(config, launch):
    launch.return_value = AsyncMock(wait=AsyncMock(return_value=3))
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert launch.await_count == 1 and "--import" in launch.await_args.args
    assert not report.success and report.crashed and "import exited with code 3" in report.error_message
    assert report.screenshots == [] and [Path(p).name for p in report.log_paths] == ["import.log"]


async def test_timeout_keeps_diagnostics_and_reaps_bot(config, launch, monkeypatch):
    config.timeout_seconds = 1
    process = AsyncMock()
    process.pid = 42
    killed = []
    monkeypatch.setattr(godot_worker.os, "killpg", lambda pid, sig: killed.append(pid), raising=False)

    async def stalled():
        if process.wait.await_count == 1:
            await asyncio.Event().wait()
        return -9

    process.wait.side_effect = stalled

    async def simulate(*args, stdout, **kwargs):
        if "--import" in args:
            return AsyncMock(wait=AsyncMock(return_value=0))
        stdout.write(b"Started scenario\n")
        return process

    launch.side_effect = simulate
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert not report.success and report.timed_out and not report.crashed
    assert "bot timed out" in report.error_message and "Started scenario" in report.log_output
    assert process.wait.await_count == 2
    if godot_worker.os.name == "posix":
        assert killed == [42]
    else:
        process.kill.assert_called_once()


async def test_symlink_in_source_is_rejected(config, launch, tmp_path):
    (tmp_path / "godot_project" / "outside.gd").symlink_to(tmp_path / "external.gd")
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert not report.success and "Symlink" in report.error_message
    launch.assert_not_awaited()


async def test_missing_worker_on_existing_project(config, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "godot_worker_socket", str(tmp_path / "missing.sock"))
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert not report.success and "Godot worker unavailable" in report.error_message


class TestVisualQA:
    @pytest.fixture
    def run_playtest(self, config, bot_result, monkeypatch, worker_socket):
        monkeypatch.setenv("LLM_VLM_BASE_URL", "https://vision.test/v1/")
        monkeypatch.setenv("LLM_VLM_MODEL", "test-vision")
        monkeypatch.setenv("LLM_VLM_API_KEY", "")
        monkeypatch.setenv("LLM_API_KEY", "text-service-only")

        async def run(handler, *, captures=True, exit_code=0):
            async def simulate(command, project, env, log):
                if "--import" in command:
                    log.touch()
                    return 0
                if captures:
                    golden = Path(__file__).parent / "golden/artifacts"
                    for frame, label in ((1, "first"), (config.max_frames, "final")):
                        png = (golden / f"forest-lantern-{label}.png").read_bytes()
                        (Path(command[-1]) / f"frame-{frame}.png").write_bytes(png)
                log.write_text(playtester.REPORT_PREFIX + json.dumps(bot_result))
                return exit_code

            worker_socket.side_effect = simulate
            client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
            monkeypatch.setattr(httpx, "AsyncClient", client)
            return await playtester.AIPlaytesterAgent("godot").execute(config)

        return run

    @pytest.mark.parametrize(("verdict", "api_key", "bot_exit"), [
        ("pass", "", 0), ("fail", "vision-service-only", 0), ("pass", "", 3),
    ])
    async def test_verdict_and_frames(self, run_playtest, monkeypatch, verdict, api_key, bot_exit):
        monkeypatch.setenv("LLM_VLM_API_KEY", api_key)
        received = []
        result = {"verdict": verdict, "summary": "The game UI is visible." if verdict == "pass" else "Blank viewport."}

        def respond(request):
            assert request.method == "POST" and str(request.url) == "https://vision.test/v1/chat/completions"
            assert request.headers.get("authorization") == (f"Bearer {api_key}" if api_key else None)
            body = json.loads(request.content)
            assert body["model"] == "test-vision"
            content = body["messages"][-1]["content"]
            frames = []
            for part in content:
                if part["type"] == "image_url":
                    prefix, encoded = part["image_url"]["url"].split(",", 1)
                    assert prefix == "data:image/png;base64"
                    frames.append(base64.b64decode(encoded, validate=True))
            received.append(frames)
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

        report = await run_playtest(respond, exit_code=bot_exit)
        assert [Path(path).name for path in report.screenshots] == ["frame-1.png", "frame-45.png"]
        assert received == [[Path(path).read_bytes() for path in report.screenshots]]
        assert received[0][0] != received[0][1]
        assert report.model_dump(mode="json")["visual_qa"] == result
        assert report.success is (bot_exit == 0) and report.crashed is (bot_exit != 0)
        assert report.stability_score == (100 if bot_exit == 0 else 0)

    @pytest.mark.parametrize(("url", "model", "captures"), [
        ("", "", True), ("", "test-vision", True), ("https://vision.test", "", True),
        ("https://vision.test", "test-vision", False),
    ])
    async def test_skips_without_config_or_frames(self, run_playtest, monkeypatch, url, model, captures, caplog):
        monkeypatch.setenv("LLM_VLM_BASE_URL", url)
        monkeypatch.setenv("LLM_VLM_MODEL", model)

        def unexpected(request):
            pytest.fail("Skipped visual QA sent an HTTP request")

        report = await run_playtest(unexpected, captures=captures)
        assert report.success and report.stability_score == 100 and report.visual_qa is None
        assert bool(report.screenshots) is captures
        assert "visual qa" not in caplog.text.lower()

    @pytest.mark.parametrize("failure", ["timeout", "http", "empty choices", "invalid verdict"])
    async def test_unavailable_review_preserves_runtime_result(self, run_playtest, failure):
        def respond(request):
            if failure == "timeout":
                raise httpx.ReadTimeout("offline timeout", request=request)
            if failure == "http":
                return httpx.Response(503)
            if failure == "empty choices":
                return httpx.Response(200, json={"choices": []})
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"verdict":"maybe"}'}}]})

        report = await run_playtest(respond)
        assert report.success and report.stability_score == 100 and report.error_message is None
        assert len(report.screenshots) == 2 and report.visual_qa is None

    def test_existing_reports_load_without_visual_qa(self):
        assert PlaytestReport.model_validate({"stability_score": 70, "success": True}).visual_qa is None
