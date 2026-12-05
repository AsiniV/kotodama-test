"""Exercise the public playtester with a scripted subprocess and real workspace files."""

import asyncio
import base64
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.agents import playtester
from backend.schemas.agent_schemas import PlaytestConfig

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNo+A8AAgIBgG5WixMAAAAASUVORK5CYII="
)


@pytest.fixture
def config(tmp_path):
    project = tmp_path / "godot_project"
    project.mkdir()
    (project / "project.godot").write_text("config_version=5\n")
    return PlaytestConfig(workspace_path=str(tmp_path), scenario=["move", "talk", "move"], max_frames=45)


@pytest.fixture
def bot_result(config):
    return {
        "scene": "res://game.tscn", "actions_executed": config.scenario, "frames_rendered": config.max_frames,
        "fps_avg": 48.2, "fps_min": 38.5, "player_displacement": 32.0, "items_collected": 2,
        "dialogues_opened": 1, "quests_started": 1, "has_start_point": True, "has_end_point": True,
        "has_line_of_sight": True, "has_items": True, "has_dialogues": True, "has_quests": True,
    }


@pytest.fixture
def launch(monkeypatch):
    # No command is executed, including binary or display probes.
    monkeypatch.setattr(playtester.shutil, "which", lambda name: "/bin/" + name)
    proc = AsyncMock()
    monkeypatch.setattr(playtester.asyncio, "create_subprocess_exec", proc)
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
    monkeypatch.setattr(playtester.os, "killpg", lambda pid, sig: killed.append(pid), raising=False)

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
    if playtester.os.name == "posix":
        assert killed == [42]
    else:
        process.kill.assert_called_once()


async def test_symlink_in_source_is_rejected(config, launch, tmp_path):
    (tmp_path / "godot_project" / "outside.gd").symlink_to(tmp_path / "external.gd")
    report = await playtester.AIPlaytesterAgent("godot").execute(config)
    assert not report.success and "Symlink" in report.error_message
    launch.assert_not_awaited()


async def test_missing_binary_on_existing_project(config, monkeypatch):
    monkeypatch.setattr(playtester.shutil, "which", lambda name: None)
    report = await playtester.AIPlaytesterAgent("missing-godot").execute(config)
    assert not report.success and "Godot executable not found: missing-godot" in report.error_message
