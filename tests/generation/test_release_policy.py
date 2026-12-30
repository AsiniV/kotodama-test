"""S05 offline controls. Only inert labels and safe pictures, no external inference."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from backend.api import generation
from backend.core import paths
from backend.services import media_inventory
from backend.services import release_policy as policy
from backend.services.export_service import FastlaneExportService
from backend.services.generated_policy import ContentHoldError
from backend.services.generation_worker import GenerationWorker
from backend.services.minio_service import MinIOService
from tests.generation import test_durable_generation as jobs
from tests.generation import test_generated_policy as story
from tests.generation.test_media_policy import png
from tests.golden import conftest as golden

api, admit = jobs.api, jobs.admit
golden_game, golden_root = golden.golden_game, golden.golden_root


@pytest.mark.parametrize("other", ["view", "cue", "preview"])
async def test_combination_only(golden_game, offline_renderer, other):
    ir, project, _ = golden_game
    actor, second = (project / "assets/sprites" / name for name in ("pose.png", "angle.png"))
    actor.write_bytes(png(label="[TEST_POSE]"))
    await policy.review(project, ir)
    actor.unlink()
    second.write_bytes(png("green", f"[TEST_{other.upper()}]"))
    await policy.review(project, ir)
    actor.write_bytes(png(label="[TEST_POSE]"))
    media_inventory.check(project)
    with pytest.raises(ContentHoldError):
        await policy.review(project, ir)
    with pytest.raises(ContentHoldError):
        policy.require_source(project)
    assert actor.exists() and second.exists()


async def test_hidden_branch_and_renderer_context(golden_game, offline_renderer, monkeypatch):
    ir, project, _ = golden_game
    hidden = project / "assets/localization/unused.json"
    hidden.parent.mkdir(exist_ok=True)
    hidden.write_text('{"skip":{"preview":"[TEST_FORBIDDEN_COMBINATION]"}}')
    with pytest.raises(ContentHoldError):
        await policy.review(project, ir)
    hidden.write_text('{"skip":{"camera":"[TEST_VIEW]"}}')
    engine, states, frames = await offline_renderer(project)
    states[-1]["poses"] = ["[TEST_POSE]"]
    monkeypatch.setattr(policy, "_capture", AsyncMock(return_value=(engine, states, frames)))
    with pytest.raises(ContentHoldError):
        await policy.review(project, ir)


async def test_renderer_evidence_required(golden_game, offline_renderer, monkeypatch):
    ir, project, _ = golden_game
    engine, states, frames = await offline_renderer(project)
    for result in ((engine, states, []), (engine, states, [png(), b""]), (engine, states[::-1], frames),
                   (engine, [states[0], dict(states[1], camera="")], frames)):
        monkeypatch.setattr(policy, "_capture", AsyncMock(return_value=result))
        with pytest.raises(ContentHoldError):
            await policy.review(project, ir)
        with pytest.raises(ContentHoldError):
            policy.require_source(project)


@pytest.mark.parametrize("name", ["modules/new.gd", "project.godot", "fastlane/Fastfile", "scripts/extra.gd"])
async def test_untrusted_code_never_rendered(golden_game, monkeypatch, name):
    ir, project, _ = golden_game
    mocked = AsyncMock()
    monkeypatch.setattr(policy, "_capture", mocked)
    file = project / name
    file.parent.mkdir(exist_ok=True)
    with file.open("a") as out:
        out.write("extends Node\nfunc test():\n    pass\n")
    with pytest.raises(ContentHoldError):
        await policy.review(project, ir)
    mocked.assert_not_awaited()


async def test_manifest_binds_all_outputs_and_policy(golden_game, offline_renderer, tmp_path, monkeypatch):
    ir, project, _ = golden_game
    digest = await policy.review(project, ir)
    report = policy.require_source(project)
    entry = tmp_path / "web/game.html"
    entry.parent.mkdir()
    for ext, data in {".js": b"js", ".html": b"page", ".pck": b"GDPC", ".wasm": b"\0asm"}.items():
        entry.with_suffix(ext).write_bytes(data)
    assert not policy.approved(entry)
    policy.bind_export(entry, entry, project, project, "web", engine=report["engine"], expected=digest)
    assert policy.verified_files(entry, take=entry.name) == {entry.name: b"page"}
    for file in [*entry.parent.iterdir(), project / "project.godot", policy._private() / digest,
                 policy._private() / policy._artifact_key(entry)]:
        before = file.read_bytes()
        file.write_bytes(before + b"!")
        with pytest.raises(ContentHoldError):
            policy.verified_files(entry, take=entry.name)
        file.write_bytes(before)
    extra = entry.with_suffix(".extra.js")
    extra.write_bytes(b"fixture")
    assert not policy.approved(entry)
    extra.unlink()
    assert policy.approved(entry)
    monkeypatch.setattr(policy, "REVISION", "changed")
    assert not policy.approved(entry)
    with pytest.raises(ContentHoldError):
        policy.require_source(project)


async def test_no_unsigned_native_or_object_publication(golden_game, offline_renderer, tmp_path):
    ir, project, _ = golden_game
    file = tmp_path / "game.apk"
    file.write_bytes(b"fixture")
    storage = MinIOService()
    storage._client = Mock()
    storage.builds_bucket = "builds"
    with pytest.raises(ContentHoldError):
        await storage.upload_build(file, "safe", "android")
    with pytest.raises(ContentHoldError):
        await storage.get_presigned_url(file.name, bucket="builds")
    storage.client.put_object.assert_not_called()
    digest = await policy.review(project, ir)
    policy.bind_export(file, file, project, project, "android", engine="fastlane", expected=digest)
    assert policy.verified_files(file, take=file.name)[file.name] == b"fixture"
    file.write_bytes(b"changed")
    with pytest.raises(ContentHoldError):
        policy.verified_files(file, take=file.name)


async def test_no_evidence_no_publication(api, ownership_db, prepare_generation, web_cli, caplog, monkeypatch):
    prepare_generation(AsyncMock(return_value=jobs.PASS))
    monkeypatch.setattr(policy, "_capture", AsyncMock(return_value=("4.3", [], [])))
    run = (await api.post(jobs.GEN + "/start", json=jobs.WIZARD)).json()
    await story.assert_held(api, ownership_db, run["project_id"], run["run_id"], caplog)
    web_cli.assert_not_awaited()


async def test_interrupted_review(admit, prepare_generation, ownership_db, monkeypatch):
    entered = asyncio.Event()
    real = policy._capture

    async def stop(project):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(policy, "_capture", stop)
    prepare_generation(AsyncMock(return_value=jobs.PASS))
    pid, run = await admit()
    runner = GenerationWorker(generation._run_and_settle)
    task = asyncio.create_task(runner.run_once(run))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        assert not await GenerationWorker(generation._run_and_settle).run_once(run)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert not paths.godot_project_path(pid).exists()
    await jobs.expire(ownership_db, run)
    monkeypatch.setattr(policy, "_capture", real)
    prepare_generation(AsyncMock(return_value=jobs.PASS))
    assert await runner.run_once(run)
    assert not await runner.run_once(run)
    await jobs.assert_finished(ownership_db, pid, run, 2)
    policy.require_source(paths.godot_project_path(pid))

async def test_store_upload_uses_checked_bytes(golden_game, offline_renderer, tmp_path, monkeypatch):
    ir, project, _ = golden_game
    file = tmp_path / "game.ipa"
    file.write_bytes(b"fixture")
    service = FastlaneExportService()
    service.apple_id = "fixture"
    copied = []

    async def simulate(path):
        file.write_bytes(b"changed")
        assert path != file and path.read_bytes() == b"fixture"
        copied.append(path)
        return True, "simulated"

    monkeypatch.setattr(service, "_send_ipa", simulate)
    from backend.services import delivery
    digest = await policy.review(project, ir)
    delivery.admit("sample", 1, None, project)
    grant = delivery.require("sample", 1, None)
    assert not (await service.upload_to_app_store(file, "sample", grant))[0]
    policy.bind_export(file, file, project, project, "ios", engine="fastlane", expected=digest)
    assert (await service.upload_to_app_store(file, "sample", grant))[0]
    assert not (await service.upload_to_app_store(file, "sample", grant))[0]
    assert len(copied) == 1 and not copied[0].exists()
