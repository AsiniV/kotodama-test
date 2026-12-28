"""H41. HTTP, SQL, checkpoints and Unix worker protocol with local transport fixtures."""

import asyncio
import hashlib
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from backend.api import generation
from backend.core import paths
from backend.models.schemas import GenerationJob, ModuleRollback
from backend.services import orchestration
from backend.services.export_service import get_export_service
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_v3.module_edit import REGISTRY
from backend.services.web_build import complete_bundle, finish_web_build, save_key, source_root, web_entry
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation import test_durable_generation as durable
from tests.generation.test_ir3_module_edit import BODY, edit_host


@pytest.fixture
async def host(ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch):
    async with edit_host("success", ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch) as setup:
        api, pid, _, billing, stages, requests = setup
        old = json.loads((paths.REPO_ROOT / "tests/live/artifacts/h40/trace.json").read_bytes())["saves"]["old"]
        payload = json.dumps(old, separators=(",", ":"))
        raw = json.dumps(
            {
                "project_id": pid,
                "world_id": pid,
                "version": 2,
                "payload": payload,
                "checksum": hashlib.sha256(payload.encode()).hexdigest(),
            }
        )
        yield api, pid, billing, stages, requests, raw


async def playable(api, pid, expected):
    preview = await api.post(f"{web.GEN}/{pid}/preview")
    assert preview.status_code == 200
    assert preview.json()["web_export"]["job_id"] == expected
    url = httpx.URL(preview.json()["preview_url"])
    entry = web_entry(pid, 1, expected)
    response = await api.get(f"{web.GEN}/{pid}/download?format=web")
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        for ext in (".html", ".js", ".wasm", ".pck"):
            path = entry.with_suffix(ext)
            assert archive.read(path.name) == (await api.get(url.join(path.name))).content == path.read_bytes()
    return url


@pytest.mark.parametrize(
    "damage",
    [
        "html", "js", "wasm", "pck", "bad_magic", "short_js", "short_pck", "short_wasm",
        "migration", "dependency", "return",
    ],
)
async def test_failed_edit_can_retry(host, ownership_db, worker_socket, monkeypatch, damage):
    api, pid, billing, stages, requests, raw = host
    initial = (await web.status(api, pid))["web_export"]
    original = initial["job_id"]
    project = paths.godot_project_path(pid)
    before = floor.hashes(project)
    funds = await billing.get_balance(1)
    simulate, install = worker_socket.side_effect, orchestration.install_floor
    url = f"{web.GEN}/{pid}/edit"

    def tamper(*args):
        install(*args)
        path = args[0] / ("data/modules/floor/manifest.json" if damage == "dependency" else REGISTRY)
        data = json.loads(path.read_bytes())
        if damage == "dependency":
            data["requires"] = {"absent": "1.0.0"}
        else:
            data["routes"].pop()
        path.write_text(json.dumps(data))

    async def broken(command, source, env, log):
        status = await simulate(command, source, env, log)
        if log.name == "bot.log":
            assert (source / "h19-copy.txt").read_text() == raw
            if damage == "migration":
                log.write_text(log.read_text().replace("Migration3D:ok", "Migration3D:rejected"))
        if log.name == "export.log":
            assert not (source / "h19-copy.txt").exists()
            html = Path(command[-1])
            if damage == "bad_magic":
                html.with_suffix(".pck").write_bytes(b"bad!")
            elif damage == "short_js":
                loader = html.with_suffix(".js")
                loader.write_bytes(loader.read_bytes()[:-3])
            elif damage.startswith("short_"):
                # The worker transport fixture emits only the magic bytes. Declare a larger artifact.
                ext = damage.split("_")[1]
                html.write_text(html.read_text().replace(f'.{ext}": 4', f'.{ext}": 4096'))
            else:
                html.with_suffix("." + damage).unlink()
        return status

    with monkeypatch.context() as patch:
        if damage in {"dependency", "return"}:
            patch.setattr(orchestration, "install_floor", tamper)
        patch.setattr(worker_socket, "side_effect", broken)
        response = await api.post(url, json=dict(BODY, save_copy=raw))
    assert response.status_code == 200
    failed = response.json()["run_id"]
    assert "save_copy" not in str(requests) and "applied_operations" not in str(requests[1])
    result = await web.status(api, pid)
    assert result["web_export"] == {"run_id": failed, "job_id": None, "status": "blocked"}
    assert result["status"] == "failed" and result["playable"] == initial
    if damage in {"dependency", "return"}:
        assert not stages
    elif damage == "migration":
        assert "Missing save migration" in result["error_message"]
        assert stages[-1] == (True, "bot.log")
    else:
        assert stages[-1] == (True, "export.log")
    assert await billing.get_balance(1) == funds
    assert floor.hashes(project) == before == floor.hashes(source_root(pid) / pid)
    assert not (source_root(pid) / failed).exists()
    assert [p.name for p in paths.project_exports(pid, 1).iterdir()] == [original]
    async with ownership_db() as db:
        pin = await db.get(ModuleRollback, pid)
        assert (pin.run_id, pin.job_id, pin.data_key, pin.save_version) == (pid, original, save_key(pid), 2)
        assert pin.save_copy is None and "save_copy" not in (await db.get(GenerationJob, failed)).wizard
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1]]
    await playable(api, pid, original)
    assert (await api.post(web.EXPORT + "/request", json={"project_id": pid, "platform": "web"})).status_code == 409
    retry = await api.post(url, json=dict(BODY, save_copy=raw))
    assert retry.status_code == 200
    run = retry.json()["run_id"]
    winner, rooms = await floor.release(api, pid, run)
    assert winner != original and rooms == ["cafe", "upper_hall", "cafe"]
    assert not await finish_web_build(pid, failed, original, True)
    await playable(api, pid, winner)
    assert floor.hashes(source_root(pid) / pid) == before
    assert floor.hashes(source_root(pid) / run) == floor.hashes(project)
    assert json.loads((project / REGISTRY).read_bytes())["save_revision"] == run
    assert not (project / "h19-copy.txt").exists()
    async with ownership_db() as db:
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1], [1, "edit", run, -1]]
    # Even post-publication loss of a sidecar must not expose a mixed bundle.
    wasm = web_entry(pid, 1, winner).with_suffix(".wasm")
    if damage == "short_wasm":
        wasm.write_bytes(b"\0asmwrong_size")
    else:
        wasm.unlink()
    await playable(api, pid, original)


async def test_cancel_and_delayed_delivery(host, ownership_db, prepare_generation, monkeypatch, bearer_for):
    api, pid, _, _, _, raw = host
    old = (await web.status(api, pid))["web_export"]["job_id"]
    url = f"{web.GEN}/{pid}"
    old_url = await playable(api, pid, old)
    assert (await api.get(old_url, headers=bearer_for(2))).status_code == 404
    ticket = (await api.post(url + "/preview?for_edit=true")).json()
    assert ticket["copy_nonce"] in (await api.get(ticket["copy_url"])).text
    with monkeypatch.context() as patch:
        patch.setattr(GenerationWorker, "run_once", AsyncMock())
        run = (await api.post(url + "/edit", json=dict(BODY, save_copy=raw))).json()["run_id"]
    service = get_export_service()
    prepare = service.prepare_module
    worker = GenerationWorker(generation._run_and_settle)
    jobs = []
    waiting, resume = asyncio.Event(), asyncio.Event()

    async def hold(job, stage):
        entry = await prepare(job, stage)
        assert complete_bundle(entry, check_magic=True)
        assert not job.config.output_path.exists()
        jobs.append(job.job_id)
        if len(jobs) == 1:
            raise asyncio.CancelledError
        if len(jobs) == 2:
            waiting.set()
            await resume.wait()
        return entry

    monkeypatch.setattr(service, "prepare_module", hold)
    with pytest.raises(asyncio.CancelledError):
        await worker.run_once(run)
    assert not (paths.godot_project_path(pid) / REGISTRY).exists()
    durable.restart(prepare_generation, monkeypatch, AsyncMock(side_effect=AssertionError("2D fallback")))
    assert old_url == await playable(api, pid, old)
    await durable.expire(ownership_db, run)
    late = asyncio.create_task(worker.run_once(run))
    try:
        await asyncio.wait_for(waiting.wait(), 10)
        await durable.expire(ownership_db, run)
        assert await worker.run_once(run)
    finally:
        resume.set()
        await late
    assert not await worker.run_once(run)
    await playable(api, pid, jobs[2])
    for job in jobs[:2]:
        assert not web_entry(pid, 1, job).exists()
    assert (await api.get(old_url)).status_code == 200
    assert (await api.get(old_url, headers=bearer_for(3))).status_code == 404
    assert (await api.get(ticket["copy_url"])).status_code == 404
    async with ownership_db() as db:
        assert (await db.get(GenerationJob, run)).attempts == 3
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1], [1, "edit", run, -1]]


async def test_failed_manual_reexport_keeps_the_edited_game(host, worker_socket, monkeypatch, ownership_db):
    api, pid, _, _, _, raw = host
    base = (await web.status(api, pid))["web_export"]["job_id"]
    response = await api.post(f"{web.GEN}/{pid}/edit", json=dict(BODY, save_copy=raw))
    run = response.json()["run_id"]
    published, _ = await floor.release(api, pid, run)
    simulate = worker_socket.side_effect

    async def broken(command, source, env, log):
        status = await simulate(command, source, env, log)
        if log.name == "export.log":
            Path(command[-1]).with_suffix(".wasm").unlink()
        return status

    request = {"project_id": pid, "run_id": run, "platform": "web"}
    with monkeypatch.context() as patch:
        patch.setattr(worker_socket, "side_effect", broken)
        failed = (await api.post(web.EXPORT + "/request", json=request)).json()["job_id"]
    assert (await web.status(api, pid))["web_export"]["status"] == "failed"
    await playable(api, pid, published)
    winner = (await api.post(web.EXPORT + "/request", json=request)).json()["job_id"]
    assert not await finish_web_build(pid, run, failed, True)
    await playable(api, pid, winner)
    async with ownership_db() as db:
        pin = await db.get(ModuleRollback, pid)
        assert pin.active_job_id == winner and pin.job_id == base
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1], [1, "edit", run, -1]]


async def test_crash_after_rename_before_sql_commit(host, ownership_db, monkeypatch):
    api, pid, billing, _, _, raw = host
    old = (await web.status(api, pid))["web_export"]["job_id"]
    before = floor.hashes(paths.godot_project_path(pid))
    balance = await billing.get_balance(1)
    with monkeypatch.context() as patch:
        patch.setattr(GenerationWorker, "run_once", AsyncMock())
        response = await api.post(f"{web.GEN}/{pid}/edit", json=dict(BODY, save_copy=raw))
    run = response.json()["run_id"]
    publish = generation.generation_checkpoint.publish
    worker = GenerationWorker(generation._run_and_settle)

    def cut_power(staged, target):
        publish(staged, target)
        if target == paths.project_workspace(pid):
            raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr(generation.generation_checkpoint, "publish", cut_power)
        with pytest.raises(asyncio.CancelledError):
            await worker.run_once(run)
    await playable(api, pid, old)
    assert floor.hashes(source_root(pid) / pid) == before
    await durable.expire(ownership_db, run)
    # Even if the recovery export itself fails, get back the original editable source.
    with monkeypatch.context() as patch:
        patch.setattr(get_export_service(), "prepare_module", AsyncMock(side_effect=OSError("disk full")))
        assert await worker.run_once(run)
    assert (await web.status(api, pid))["status"] == "failed"
    assert floor.hashes(paths.godot_project_path(pid)) == before
    assert await billing.get_balance(1) == balance
    await playable(api, pid, old)
    assert (await api.post(f"{web.GEN}/{pid}/edit", json=BODY)).status_code == 200
    assert (await web.status(api, pid))["web_export"]["status"] == "ready"
