"""Opt-in Fedora run. Signal only the Blender child in this test's own worker scope."""
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import produce_glb
from backend.services.ir3_planner import assemble_game_ir_v3

ROOT = paths.REPO_ROOT


@pytest.fixture
async def worker(monkeypatch):
    blender = os.getenv("BLENDER_DIR")
    if not blender or not (Path(blender) / "blender").is_file():
        pytest.skip("Set BLENDER_DIR to the unpacked official Blender 4.5 Linux x64 directory")
    for tool in ("systemd-run", "bwrap", "assimp"):
        if not shutil.which(tool):
            pytest.skip(f"Install {tool} for the isolated Fedora profile and independent GLB import")
    monkeypatch.setattr(paths, "template_path", lambda: ROOT / "godot_core")
    with tempfile.TemporaryDirectory() as temp:
        ipc = Path(temp) / "ipc"
        address = ipc / "blender.sock"
        monkeypatch.setattr(get_settings(), "blender_worker_socket", str(address))
        process = subprocess.Popen(
            [ROOT / "scripts/blender_worker_fedora.sh", blender, ipc], stdin=subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(15):
                while not address.is_socket():
                    assert process.poll() is None, "Fedora Blender worker failed during startup"
                    await asyncio.sleep(0.02)
            scope = Path(f"/proc/{process.pid}/cgroup").read_text().strip().split("::")[1]
            assert scope != Path("/proc/self/cgroup").read_text().strip().split("::")[1]
            group = Path("/sys/fs/cgroup") / scope.lstrip("/")
            limits = {k: (group / k).read_text().strip() for k in (
                "memory.max", "memory.swap.max", "pids.max", "cpu.max",
            )}
            assert limits == {
                "memory.max": "2147483648", "memory.swap.max": "0", "pids.max": "128", "cpu.max": "200000 100000",
            }
            print("Fedora worker cgroup", limits)
            yield group
        finally:
            process.terminate()
            process.wait(timeout=5)


async def kill_blender(group):
    async with asyncio.timeout(10):
        while True:
            for pid in (group / "cgroup.procs").read_text().split():
                proc = Path("/proc") / pid
                try:
                    fd = os.pidfd_open(int(pid))
                except ProcessLookupError:
                    continue
                try:
                    argv = (proc / "cmdline").read_bytes().split(b"\0")
                    if argv[0] != b"/opt/blender/blender" or b"/opt/worker/docker/blender_box.py" not in argv:
                        continue
                    assert (proc / "ns/net").readlink() != Path("/proc/self/ns/net").readlink()
                    assert not (proc / "root/home").exists() and not (proc / "root/var/run/docker.sock").exists()
                    assert (proc / "cwd/box.json").is_file()
                    assert (proc / "cwd").stat().st_mode & 0o777 == 0o700
                    assert "CapEff:\t0000000000000000" in (proc / "status").read_text()
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                    print("Sent SIGKILL to isolated Blender with private 0700 workdir and box.json")
                    return
                except (ProcessLookupError, FileNotFoundError):
                    continue
                finally:
                    os.close(fd)
            await asyncio.sleep(0.005)


async def test_real_glb_and_killed_job(worker, tmp_path):
    plan = GamePlan3D.model_validate_json((ROOT / "tests/fixtures/box_plan_v3.json").read_bytes())
    ir = assemble_game_ir_v3(plan)
    recipe, = ir.asset_recipes
    first, second = (
        Path(integrate_godot_project(name, ir, workspace_path=tmp_path)) for name in ("first", "second")
    )
    bundle = await produce_glb(first, recipe)
    report = json.loads((bundle / "report.json").read_bytes())
    print("Published", report)
    assert report["elapsed_ms"] > 0
    info = subprocess.check_output(["assimp", "info", bundle / "model.glb"], text=True, timeout=10)
    for field, expected in (("Meshes", 1), ("Vertices", 24), ("Faces", 12)):
        assert re.search(rf"^{field}:\s+{expected}$", info, re.M)
    print("Assimp imported 1 mesh, 24 vertices, 12 faces")

    task = asyncio.create_task(produce_glb(second, recipe))
    try:
        await kill_blender(worker)
        with pytest.raises(ValueError, match="Blender exited with code -9"):
            await task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert not (second / "models").exists()
    assert json.loads((bundle / "report.json").read_bytes()) == report
    print("Blender exit -9, no publication, first bundle unchanged")
    retry = await produce_glb(second, recipe)
    recovered = json.loads((retry / "report.json").read_bytes())
    assert recovered["job_id"] != report["job_id"]
    print("Fresh retry", recovered)
    if output := os.getenv("IR3_BLENDER_ARTIFACTS"):
        shutil.copytree(bundle, output)
