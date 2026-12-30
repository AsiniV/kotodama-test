"""Mobile build routes with real ownership checks and a scripted Fastlane process."""
import asyncio
import signal
import threading
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest

from backend.core import paths
from backend.main import app
from backend.models.schemas import Project
from backend.services import godot_dispatch
from backend.services.export_service import get_fastlane_service

EXT = {"android": "apk", "ios": "ipa"}


def tree(root):
    """Include empty directories, hidden files and exact bytes."""
    return {
        p.relative_to(root): p.readlink() if p.is_symlink() else p.read_bytes() if p.is_file() else None
        for p in root.rglob("*")
    }


@pytest.fixture
async def mobile(ownership_db, bearer_for, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    pid = str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, user_id=1, name="Mobile"))

    project = paths.godot_project_path(pid)
    (project / "fastlane").mkdir(parents=True)
    (project / "fastlane/Fastfile").write_bytes(b"# My own lane\r\n")
    (project / "project.godot").write_bytes(b"[application]\n")
    (project / "ios/Game.xcworkspace").mkdir(parents=True)
    (project / "ios/Game.xcworkspace/contents.xcworkspacedata").write_bytes(b"workspace")
    (project / "old.apk").write_bytes(b"stale")
    (project.parent / ".git").mkdir()
    (project.parent / "assets").mkdir()
    (project.parent / "assets/raw").write_bytes(b"\x00\xff")

    from tests.conftest import fixture_review
    fixture_review(project)
    from backend.services import delivery
    delivery.admit(pid, 1, None, project)
    launch = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    get_fastlane_service.cache_clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/export/",
                                 headers=bearer_for(1), params={"project_id": pid}) as client:
        android = {"keystore_path": "/keys/test", "keystore_password": "mock-store",
                   "key_alias": "game", "key_password": "mock-key"}
        ios = {"apple_id": "builder@example.org", "apple_password": "mock-apple"}
        for platform, params in (("android", android), ("ios", ios)):
            assert (await client.post(f"configure/{platform}", params=params)).status_code == 200
        yield client, pid, launch
    get_fastlane_service.cache_clear()


@pytest.mark.parametrize("platform", ["android", "ios"])
@pytest.mark.parametrize("outcome", ["success", "failed", "missing", "empty", "symlink"])
async def test_mobile_build(mobile, platform, outcome):
    client, pid, launch = mobile
    project = paths.godot_project_path(pid)
    before = tree(project.parent)
    ext = EXT[platform]
    output = paths.project_exports(pid, 1) / f"{pid}.{ext}"
    output.parent.mkdir(parents=True)
    output.write_bytes(b"previous")
    workspace = Path("ios/Game.xcworkspace")
    params = {} if platform == "android" else {"scheme": "Puzzle", "workspace": str(project / workspace)}

    async def run(binary, target, lane, *, cwd, env, **kwargs):
        copy = Path(cwd)
        assert (target, lane) == (platform, "build")
        assert not copy.is_relative_to(project.parent) and not copy.is_relative_to(paths.exports_dir())
        assert copy.parent.stat().st_mode & 0o077 == 0
        assert Path(env["KOTODAMA_PROJECT_PATH"]) == copy
        for name in ("HOME", "TMPDIR", "XDG_CACHE_HOME", "GRADLE_USER_HOME", "ANDROID_USER_HOME"):
            assert Path(env[name]).is_relative_to(copy)
        assert (copy / "project.godot").read_bytes() == before[Path("godot_project/project.godot")]
        fastfile = (copy / "fastlane/Fastfile").read_text()
        assert f"platform :{platform}" in fastfile and "mock-" not in fastfile
        assert f"KOTODAMA_{ext.upper()}_PATH" in fastfile
        assert tree(project.parent) == before
        if target == "ios":
            assert env["KOTODAMA_IOS_SCHEME"] == "Puzzle"
            assert Path(env["KOTODAMA_IOS_WORKSPACE"]) == copy / workspace
            assert (copy / workspace / "contents.xcworkspacedata").read_bytes() == b"workspace"
        else:
            assert env["KOTODAMA_KEY_PASSWORD"] == "mock-key"
        (copy / "project.godot").write_bytes(b"modified")
        (copy / "fastlane/report.xml").write_text("private")
        artifact = Path(env[f"KOTODAMA_{ext.upper()}_PATH"])
        assert artifact.is_relative_to(copy) and artifact.name == output.name and not artifact.exists()
        artifact.with_name(f"other.{ext}").write_bytes(b"unrelated")
        if outcome == "symlink":
            artifact.symlink_to(project / "project.godot")
        elif outcome != "missing":
            artifact.write_bytes(b"" if outcome == "empty" else b"signed")
        return Mock(returncode=int(outcome == "failed"), communicate=AsyncMock(return_value=(b"", b"failed")))

    launch.side_effect = run
    response = await client.post(f"{platform}/build", params=params)
    launch.assert_awaited_once()
    assert tree(project.parent) == before
    assert not Path(launch.await_args.kwargs["cwd"]).exists()
    if outcome == "success":
        assert response.status_code == 200, response.text
        assert response.json() == {"success": True, "message": f"{ext.upper()} built successfully",
                                   f"{ext}_path": str(output)}
    else:
        assert response.status_code == 400
        if outcome == "failed":
            assert response.json()["detail"] == "Fastlane build failed: failed"
        else:
            assert f"Missing or invalid {ext.upper()} artifact" in response.json()["detail"]
    assert tree(output.parent) == {Path(output.name): b"signed" if outcome == "success" else b"previous"}


async def test_parallel_builds_have_private_fastfiles(mobile):
    client, pid, launch = mobile
    workspace = paths.project_workspace(pid)
    before = tree(workspace)
    barrier = asyncio.Barrier(2)
    copies = set()

    async def run(binary, platform, lane, *, cwd, env, **kwargs):
        copy = Path(cwd)
        copies.add(copy)
        ext = EXT[platform]
        if platform == "ios":
            assert Path(env["KOTODAMA_IOS_WORKSPACE"]) == copy / "ios/Game.xcworkspace"
        (copy / "fastlane/report.xml").write_text(platform)
        await asyncio.wait_for(barrier.wait(), timeout=5)
        assert tree(workspace) == before
        assert f"platform :{platform}" in (copy / "fastlane/Fastfile").read_text()
        assert (copy / "fastlane/report.xml").read_text() == platform
        Path(env[f"KOTODAMA_{ext.upper()}_PATH"]).write_bytes(platform.encode())
        return Mock(returncode=0, communicate=AsyncMock(return_value=(b"", b"")))

    launch.side_effect = run
    responses = await asyncio.gather(client.post("android/build"),
                                     client.post("ios/build", params={"workspace": "ios/Game.xcworkspace"}))
    assert [r.status_code for r in responses] == [200, 200], [r.text for r in responses]
    assert len(copies) == 2 and not any(p.exists() for p in copies)
    assert tree(workspace) == before
    assert tree(paths.project_exports(pid, 1)) == {Path(f"{pid}.{e}"): p.encode() for p, e in EXT.items()}


async def test_cancel_stops_build_before_removing_copy(mobile, monkeypatch):
    client, pid, launch = mobile
    workspace = paths.project_workspace(pid)
    before = tree(workspace)
    started = asyncio.Event()
    stopped = asyncio.Event()
    kill = Mock(side_effect=lambda *_: stopped.set())
    monkeypatch.setattr("os.killpg", kill)

    async def communicate():
        started.set()
        await asyncio.wait_for(stopped.wait(), timeout=5)
        return b"", b""

    process = Mock(pid=1234, communicate=communicate)
    launch.return_value = process
    request = asyncio.create_task(client.post("ios/build"))
    await asyncio.wait_for(started.wait(), timeout=5)
    kwargs = launch.await_args.kwargs
    copy = Path(kwargs["cwd"])
    assert (copy / "fastlane/Fastfile").is_file()
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert kwargs["start_new_session"] and "KOTODAMA_IOS_WORKSPACE" not in kwargs["env"]
    kill.assert_called_once_with(process.pid, signal.SIGKILL)
    assert not copy.exists() and not paths.project_exports(pid, 1).exists()
    assert tree(workspace) == before


async def test_cancel_during_snapshot_waits_for_copy_thread(mobile, monkeypatch):
    client, pid, launch = mobile
    before = tree(paths.project_workspace(pid))
    loop = asyncio.get_running_loop()
    started = loop.create_future()
    resume = threading.Event()
    copy = godot_dispatch.copy_project

    def paused_copy(source, destination):
        loop.call_soon_threadsafe(started.set_result, destination)
        assert resume.wait(timeout=5)
        copy(source, destination)

    monkeypatch.setattr(godot_dispatch, "copy_project", paused_copy)
    request = asyncio.create_task(client.post("android/build"))
    destination = await asyncio.wait_for(started, timeout=5)
    request.cancel()
    try:
        await asyncio.sleep(0)
        assert not request.done() and destination.parent.is_dir()
    finally:
        resume.set()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert not destination.parent.exists()
    assert tree(paths.project_workspace(pid)) == before
    launch.assert_not_awaited()


@pytest.mark.parametrize("location", ["source", "exports"])
async def test_build_rejects_redirects(mobile, location):
    client, pid, launch = mobile
    project = paths.godot_project_path(pid)
    if location == "exports":
        paths.exports_dir().symlink_to(project, target_is_directory=True)
    else:
        (project / "fastlane/Fastfile").unlink()
        (project / "fastlane/Fastfile").symlink_to(project / "project.godot")
    before = tree(project.parent)
    result = await client.post("android/build")
    assert result.status_code == 400
    launch.assert_not_awaited()
    assert tree(project.parent) == before
