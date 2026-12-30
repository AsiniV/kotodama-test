"""Public playtest and export routes across real Unix IPC, with only the worker CLI scripted."""
import asyncio
import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from backend.agents.playtester import AIPlaytesterAgent
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import PlaytestConfig
from backend.services.export_service import ExportConfig, GodotExportService


@pytest.fixture(autouse=True)
def no_local_execution(monkeypatch, tmp_path):
    launch = AsyncMock(side_effect=AssertionError("unexpected backend subprocess"))
    sync = Mock(side_effect=AssertionError("unexpected backend process"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    monkeypatch.setattr(subprocess, "Popen", sync)
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setenv("LLM_VLM_BASE_URL", "")
    get_settings.cache_clear()
    yield
    launch.assert_not_awaited()
    sync.assert_not_called()
    get_settings.cache_clear()


def project_configs(name, timeout=5, platform="web"):
    source = paths.godot_project_path(name)
    source.mkdir(parents=True)
    (source / "project.godot").write_text("config_version=5\n")
    (source / "owner.txt").write_text(name)
    (source.parent / "private.txt").write_text("outside")
    play = PlaytestConfig(workspace_path=str(source.parent), scenario=["move"], max_frames=45,
                          timeout_seconds=timeout)
    export = ExportConfig(
        project_path=source, output_path=paths.project_exports(name, 1) / "job" / "game.html",
        platform=platform, preset_name="Web", timeout_seconds=timeout,
    )
    from tests.conftest import fixture_review
    fixture_review(source)
    return play, export


async def test_two_projects_get_disjoint_inputs_imports_and_outputs(worker_socket):
    projects = [project_configs(name) for name in ("red", "blue")]
    imports = {}

    async def simulate(command, project, env, log):
        owner = (project / "owner.txt").read_text()
        assert not (project.parent / "private.txt").exists()
        assert project.name == "input" and Path(env["HOME"]).parent == project.parent
        assert (project.parent / "output").is_dir()
        cache = project / ".godot"
        if "--import" in command:
            assert project not in imports and not cache.exists()
            imports[project] = owner
            cache.mkdir()
            (cache / "marker").write_text(owner)
            log.write_text(f"import {owner}")
            await asyncio.sleep(0)
            return 0
        assert imports[project] == (cache / "marker").read_text() == owner
        if "--script" in command:
            assert command[0] == "xvfb-run" and env["LIBGL_ALWAYS_SOFTWARE"] == "1"
            assert (project / "scripts/bot_player/bot_player.gd").is_file()
            assert json.loads(Path(command[-2]).read_bytes())["max_frames"] == 45
            (Path(command[-1]) / "frame-1.png").write_bytes(owner.encode())
            data = {
                "scene": f"res://{owner}.tscn", "actions_executed": ["move"], "frames_rendered": 45,
                "player_displacement": 32, "fps_avg": 60, "fps_min": 60, "has_start_point": True,
                "has_end_point": True, "has_line_of_sight": True, "has_items": False,
                "has_dialogues": False, "has_quests": False,
            }
            log.write_text("BotPlayer:report " + json.dumps(data))
        else:
            assert "--export-release" in command and command[-2] == "Web"
            assert (project / "export_presets.cfg").is_file()
            for ext in (".html", ".js", ".wasm", ".pck"):
                Path(command[-1]).with_suffix(ext).write_text({".pck": "GDPC", ".wasm": "\0asm"}.get(ext, "") + owner)
        return 0

    worker_socket.side_effect = simulate
    agent, service = AIPlaytesterAgent(), GodotExportService()
    results = await asyncio.gather(*(call for play, build in projects for call in (
        agent.execute(play), service.export_project(build),
    )))
    assert len(imports) == 4 and worker_socket.await_count == 8
    for index, (play, build) in enumerate(projects):
        name = Path(play.workspace_path).name
        report, result = results[2 * index:2 * index + 2]
        assert report.success and report.scene == f"res://{name}.tscn"
        assert Path(report.screenshots[0]).read_text() == name
        assert Path(report.log_paths[0]).read_text() == f"import {name}"
        assert result.success and result.godot_version == "4.3.stable"
        assert result.output_file == build.output_path and result.output_file.read_text() == name
        assert {file.name for file in build.project_path.iterdir()} == {"owner.txt", "project.godot"}
    assert all(not path.parent.exists() for path in imports)


@pytest.mark.parametrize("failure", ["unavailable", "import", "timeout"])
async def test_both_routes_fail_closed(worker_socket, monkeypatch, tmp_path, failure):
    play, build = project_configs("broken", timeout=1)

    async def reject(command, project, env, log):
        assert "--import" in command
        log.write_text("bad import")
        if failure == "timeout":
            await asyncio.Event().wait()
        return 11

    worker_socket.side_effect = reject
    if failure == "unavailable":
        monkeypatch.setattr(get_settings(), "godot_worker_socket", str(tmp_path / "absent.sock"))
    report, result = await asyncio.gather(
        AIPlaytesterAgent("/usr/bin/true").execute(play),
        GodotExportService("/usr/bin/true").export_project(build),
    )
    assert not report.success and not result.success and not build.output_path.parent.exists()
    assert report.timed_out == (failure == "timeout") and report.crashed == (failure == "import")
    expected = {"unavailable": "worker unavailable", "import": "import exited with code 11", "timeout": "timed out"}
    assert expected[failure] in report.error_message and expected[failure] in result.error_message
    assert worker_socket.await_count == (0 if failure == "unavailable" else 2)


async def test_deadline_also_bounds_an_unresponsive_peer(monkeypatch):
    async def stall(*args):
        await asyncio.Event().wait()

    monkeypatch.setattr(asyncio, "open_unix_connection", stall)
    play, build = project_configs("stalled", timeout=1)
    async with asyncio.timeout(4):
        report, result = await asyncio.gather(
            AIPlaytesterAgent().execute(play), GodotExportService().export_project(build),
        )
    assert report.timed_out and not report.success
    assert not result.success and "timed out" in result.error_message


async def test_non_web_export_also_uses_worker(worker_socket):
    _, build = project_configs("desktop", platform="linux")
    build.output_path = build.output_path.with_suffix(".x86_64")
    build.preset_name = "Linux"
    build.debug = True

    async def generate(command, project, env, log):
        if "--import" not in command:
            assert command[-3:-1] == ["--export-debug", "Linux"]
            Path(command[-1]).write_bytes(b"linux")
        return 0

    worker_socket.side_effect = generate
    result = await GodotExportService().export_project(build)
    assert result.success and worker_socket.await_count == 2 and result.output_file.read_bytes() == b"linux"


async def test_worker_rejects_option_instead_of_preset(worker_socket):
    _, build = project_configs("invalid")
    build.preset_name = "--script"
    result = await GodotExportService().export_project(build)
    assert not result.success and "Invalid Godot preset" in result.error_message
    worker_socket.assert_not_awaited()


async def test_reject_symlink_before_dispatch(worker_socket):
    play, build = project_configs("red")
    _, other = project_configs("blue")
    (build.project_path / "other").symlink_to(other.project_path)
    report = await AIPlaytesterAgent().execute(play)
    result = await GodotExportService().export_project(build)
    assert "Symlink" in report.error_message and "Symlink" in result.error_message
    worker_socket.assert_not_awaited()


async def test_cancellation_releases_the_worker(worker_socket):
    play, _ = project_configs("cancel")
    started, stopped = asyncio.Event(), asyncio.Event()

    async def simulate(*args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    worker_socket.side_effect = simulate
    async with asyncio.timeout(2):
        task = asyncio.create_task(AIPlaytesterAgent().execute(play))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await stopped.wait()


@pytest.mark.parametrize("name", ["../outside", "/absolute", "sub/file", "a\\b", "game.html"])
async def test_untrusted_or_truncated_reply_never_publishes(monkeypatch, worker_socket, name):
    from backend.services import godot_protocol as wire
    from docker import godot_worker

    async def invalid_reply(reader, writer, root, version):
        await wire.receive(reader)
        await wire.receive_files(reader, root / "input")
        await wire.send(writer, {"status": "ok", "version": version})
        await wire.send(writer, {"name": name, "size": 20})
        writer.write(b"incomplete")

    monkeypatch.setattr(godot_worker, "handle", invalid_reply)
    _, build = project_configs("broken")
    result = await GodotExportService().export_project(build)
    assert not result.success and not build.output_path.parent.exists()
    assert "worker unavailable" in result.error_message
    if name != "game.html":
        assert "Invalid worker" in result.error_message
    else:
        assert "20 expected" in result.error_message
