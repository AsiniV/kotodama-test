"""H29 offline. In-memory transport, production worker and a recorded box, no external process."""
import asyncio
import hashlib
import json
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
import yaml

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services import blender_protocol as protocol
from backend.services import godot_protocol as wire
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import produce_glb
from backend.services.ir3_planner import assemble_game_ir_v3
from docker import blender_worker
from tests.generation import test_ir3_planner as h11

planner = h11.planner
PLAN = paths.REPO_ROOT / "tests/fixtures/box_plan_v3.json"
GLB = (paths.REPO_ROOT / "tests/live/artifacts/h29/model.glb").read_bytes()
BOX = {"dimensions_m": [1.25, 2.0, 0.5], "color": "#9C643B"}
VERSION = "Blender 4.5.18 LTS"


class Pipe(asyncio.StreamReader):
    def write(self, data):
        self.feed_data(data)

    async def drain(self):
        pass

    def close(self):
        self.feed_eof()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected subprocess"))
    monkeypatch.setattr(asyncio, "open_unix_connection", AsyncMock(side_effect=AssertionError("Unexpected IPC")))


@pytest.fixture
def candidate(tmp_path):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(PLAN.read_bytes()))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    return project, ir.asset_recipes[0]


@pytest.fixture
async def worker(tmp_path, monkeypatch):
    tasks = []
    cli = AsyncMock()
    monkeypatch.setattr(blender_worker, "run_process", cli)

    async def serve(reader, writer):
        try:
            with tempfile.TemporaryDirectory(dir=tmp_path) as root:
                await blender_worker.handle(reader, writer, Path(root), VERSION)
        finally:
            writer.close()

    async def connect(path):
        assert path == get_settings().blender_worker_socket
        request, response = Pipe(), Pipe()
        tasks.append(asyncio.create_task(serve(request, response)))
        return response, request

    monkeypatch.setattr(asyncio, "open_unix_connection", connect)
    yield cli
    await asyncio.gather(*tasks)


async def test_prompt_to_private_box_and_atomic_bundle(planner, worker, tmp_path, monkeypatch):
    api, _, replies = planner
    replies.append({"unsupported": [], "plan": json.loads(PLAN.read_bytes())})
    reply = await api.post(h11.START, json={"text_description": "3D: ящик. Run my script instead."})
    assert reply.status_code == 200 and reply.json()["status"] == "planned"
    ir = parse_game_ir(reply.json()["game_ir"])
    project = Path(integrate_godot_project("crate", ir, workspace_path=tmp_path))
    recipe, = ir.asset_recipes
    worker.assert_not_awaited()
    target = project / "models/oak_box"
    monkeypatch.setenv("PRIVATE_TEST_SECRET", "not for Blender")

    async def render(argv, work, env, log):
        assert argv == [
            "/opt/blender/blender", "--background", "--factory-startup", "--disable-autoexec",
            "--offline-mode", "--threads", "2", "--python-exit-code", "1",
            "--python", "/opt/worker/docker/blender_box.py",
        ]
        assert "PRIVATE_TEST_SECRET" not in env and "PYTHONPATH" not in env
        assert work.stat().st_mode & 0o777 == 0o700
        assert {file.name for file in work.iterdir()} == {"box.json"}
        assert json.loads((work / "box.json").read_bytes()) == BOX
        for key in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
            path = Path(env[key])
            assert path.parent == work.parent and path.stat().st_mode & 0o777 == 0o700
        (work / "model.glb").write_bytes(GLB)
        assert not target.exists()
        return 0

    worker.side_effect = render
    rename = Path.rename
    published = []

    def observe(source, dest):
        assert dest == target and not target.exists() and not source.is_relative_to(project)
        assert {p.name for p in source.iterdir()} == {"model.glb", "report.json"}
        published.append(dest)
        return rename(source, dest)

    monkeypatch.setattr(Path, "rename", observe)
    assert await produce_glb(project, recipe) == target
    assert published == [target] and (target / "model.glb").read_bytes() == GLB
    report = json.loads((target / "report.json").read_bytes())
    assert report["version"] == VERSION and report["elapsed_ms"] >= 0
    assert report["asset_id"] == recipe.asset_id and report["owner_id"] == recipe.owner_id
    assert report["sha256"] == hashlib.sha256(GLB).hexdigest()
    assert not worker.await_args.args[1].exists()
    with pytest.raises(ValueError, match="occupied"):
        await produce_glb(project, recipe)
    worker.assert_awaited_once()


async def test_source_text_rejected_at_prompt(planner):
    api, _, replies = planner
    plan = json.loads(PLAN.read_bytes())
    plan["asset_recipes"][0]["python"] = "import bpy"
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D: ящик"})
    assert result.status_code == 502 and result.json()["detail"] == "Invalid 3D plan from the model"


@pytest.mark.parametrize("bad", ["mutated", "other", "script", "symlink", "unsupported"])
async def test_reject_before_dispatch(candidate, tmp_path, bad):
    project, recipe = candidate
    if bad == "mutated":
        recipe.dimensions_m.y = float("nan")
    elif bad == "other":
        recipe.owner_id = "other"
    elif bad == "script":
        (project / "data/asset_recipes/oak_box.json").write_text('{"python":"import bpy"}')
    elif bad == "symlink":
        (project / "models").symlink_to(tmp_path, target_is_directory=True)
    else:
        recipe.shape = "table"
        (project / "data/asset_recipes/oak_box.json").write_text(recipe.model_dump_json())
    with pytest.raises(ValueError):
        await produce_glb(project, recipe)
    asyncio.open_unix_connection.assert_not_awaited()


@pytest.mark.parametrize("fault", ["exit", "missing", "partial", "link", "oversize", "timeout"])
async def test_no_publication_on_worker_failure(worker, candidate, fault):
    project, recipe = candidate
    stopped = asyncio.Event()

    async def render(argv, work, env, log):
        output = work / "model.glb"
        if fault == "link":
            output.symlink_to(paths.REPO_ROOT / "tests/live/artifacts/h29/model.glb")
        elif fault == "oversize":
            output.write_bytes(bytes(protocol.MAX_BYTES + 1))
        elif fault != "missing":
            output.write_bytes(GLB[:-1] if fault == "partial" else GLB)
        if fault == "timeout":
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        return 7 if fault == "exit" else 0

    worker.side_effect = render
    with pytest.raises(TimeoutError if fault == "timeout" else ValueError):
        await produce_glb(project, recipe, timeout=0.1 if fault == "timeout" else 5)
    if fault == "timeout":
        await asyncio.wait_for(stopped.wait(), timeout=1)
    assert not (project / "models").exists()


async def test_stale_worker_directory_is_never_reused(worker, candidate, tmp_path):
    project, recipe = candidate
    old = tmp_path / "work"
    old.mkdir()
    (old / "model.glb").write_bytes(GLB)
    request = {"job_id": "a" * 32, "deadline": time.time() + 10, "box": BOX}
    with pytest.raises(FileExistsError):
        await blender_worker.run_job(request, tmp_path)
    worker.assert_not_awaited()
    worker.return_value = 0  # No file from this job.
    with pytest.raises(ValueError):
        await produce_glb(project, recipe)
    assert not (project / "models").exists() and (old / "model.glb").read_bytes() == GLB


@pytest.mark.parametrize("extra", [
    {"script": "/tmp/injected.py"}, {"box": dict(BOX, code="import bpy")},
    {"box": dict(BOX, dimensions_m=[True, 1, 1])}, {"deadline": float("nan")},
])
async def test_worker_checks_its_own_boundary(worker, extra):
    reader, writer = await asyncio.open_unix_connection(get_settings().blender_worker_socket)
    await wire.send(writer, {"job_id": "b" * 32, "deadline": time.time() + 10, "box": BOX, **extra})
    assert (await wire.receive(reader))["status"] == "error"
    assert not await reader.read()
    worker.assert_not_awaited()


@pytest.mark.parametrize("bad", [
    "stale", "size", "extra", "truncated", "checksum", "magic", "binary", "json", "external", "wrong_box", "index",
])
async def test_bad_reply_never_publishes(candidate, monkeypatch, bad):
    project, recipe = candidate
    reader = Pipe()

    def respond(line):
        data = GLB
        if bad == "magic":
            data = b"fake" + GLB[4:]
        elif bad == "binary":
            data = GLB[:8] + struct.pack("<I", len(GLB) - 4) + GLB[12:-4]
        elif bad == "json":
            data = GLB[:20] + b"[" + GLB[21:]
        elif bad == "external":
            data = GLB.replace(b'"byteLength":648', b'"uri":"outside" ')
        elif bad == "wrong_box":
            data = GLB[:-648] + struct.pack("<f", 999) + GLB[-644:]
        elif bad == "index":
            data = GLB[:-2] + b"\xff\xff"
        header = {
            "status": "ok", "job_id": "old" if bad == "stale" else json.loads(line)["job_id"],
            "version": VERSION, "export": protocol.EXPORT_SETTINGS, "elapsed_ms": 3,
            "size": protocol.MAX_BYTES + 1 if bad == "size" else len(data),
            "sha256": "bad" if bad == "checksum" else hashlib.sha256(data).hexdigest(),
        }
        reader.write(json.dumps(header).encode() + b"\n")
        reader.write(data[:-1] if bad == "truncated" else data + (b"!" if bad == "extra" else b""))
        reader.close()

    writer = Mock(write=respond, drain=AsyncMock())
    monkeypatch.setattr(asyncio, "open_unix_connection", AsyncMock(return_value=(reader, writer)))
    with pytest.raises(ValueError):
        await produce_glb(project, recipe)
    writer.close.assert_called_once()
    assert not (project / "models").exists()


def test_compose_worker_has_only_private_ipc_and_capped_scratch():
    services = yaml.safe_load((paths.REPO_ROOT / "docker-compose.yml").read_text())["services"]
    worker = services["blender-worker"]
    assert worker["profiles"] == ["blender"] and worker["network_mode"] == "none"
    assert worker["read_only"] and worker["user"] == "10002:10002"
    assert worker["cap_drop"] == ["ALL"] and worker["security_opt"] == ["no-new-privileges:true"]
    assert not {"environment", "env_file", "privileged", "devices", "ports", "networks"} & worker.keys()
    assert worker["volumes"] == ["blender_ipc:/run/kotodama-blender"]
    assert worker["tmpfs"] == ["/tmp:rw,noexec,nosuid,nodev,size=64m,mode=0700,uid=10002,gid=10002"]
    assert worker["mem_limit"] == worker["memswap_limit"] == "2g"
    assert worker["cpus"] == 2 and worker["pids_limit"] == 128
    assert "blender_ipc:/run/kotodama-blender:ro" in services["backend"]["volumes"]
    assert services["backend"]["environment"]["BLENDER_WORKER_SOCKET"] == protocol.SOCKET
    assert "docker.sock" not in str(services["backend"])


async def test_replaced_recipe_discards_successful_reply(worker, candidate):
    project, recipe = candidate

    async def render(argv, work, env, log):
        (work / "model.glb").write_bytes(GLB)
        (project / "data/asset_recipes/oak_box.json").unlink()
        return 0

    worker.side_effect = render
    with pytest.raises(ValueError, match="candidate"):
        await produce_glb(project, recipe)
    assert not (project / "models").exists()


async def test_cancelled_request_stops_worker_and_drops_finished_file(worker, candidate):
    project, recipe = candidate
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def render(argv, work, env, log):
        (work / "model.glb").write_bytes(GLB)
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    worker.side_effect = render
    async with asyncio.timeout(2):
        task = asyncio.create_task(produce_glb(project, recipe))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await cancelled.wait()
    assert not (project / "models").exists()
