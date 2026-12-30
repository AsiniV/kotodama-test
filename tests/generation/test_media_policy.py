"""S04. Neutral bytes only. Denials use inert labels, missing evidence and mock decisions."""

import asyncio
import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image, PngImagePlugin

from backend.api import generation
from backend.core import paths
from backend.schemas.agent_schemas import AudioRequest, GeneratedAsset
from backend.services import art_pipeline, audio_generator, godot_dispatch, media_inventory, media_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import rig, sfx
from backend.services.marketplace_service import MarketplaceService, ModuleMetadata
from backend.services.minio_service import MinIOService
from tests import test_ir3_model_cache as models
from tests import test_ownership as owners
from tests.fixtures.style_v3 import rock_room
from tests.generation import test_durable_generation as jobs
from tests.generation import test_generated_policy as story
from tests.test_audio_backends import tone_wav

api, admit, client = jobs.api, jobs.admit, owners.client
worker, build = models.worker, models.build


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(media_policy, "_approved", {})


def png(color="blue", label=""):
    buffer = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("comment", label)
    Image.new("RGB", (16, 8), color).save(buffer, "PNG", pnginfo=info)
    return buffer.getvalue()


def test_positive_cache_scoped_to_type_origin_metadata_and_version(monkeypatch):
    checker = Mock(wraps=media_policy._frame_allowed)
    monkeypatch.setattr(media_policy, "_frame_allowed", checker)
    data = png()
    first = media_policy.image(data, "reference", {})
    assert first.sha256 == media_policy.sha(data)
    assert media_policy.image(data, "reference", {}) == first
    checker.assert_called_once()
    media_policy.image(data, "upload", {})
    media_policy.image(data, "reference", {"label": "sky"})
    media_policy.image(png("green"), "reference", {})
    assert checker.call_count == 4
    monkeypatch.setattr(media_policy, "REVIEW_VERSION", "next")
    checker.return_value = None
    with pytest.raises(ContentHoldError):
        media_policy.image(data, "reference", {})
    checker.return_value = True
    second = media_policy.image(data, "reference", {})
    assert second.policy != first.policy and second.sha256 == first.sha256
    assert media_policy.image(data, "reference", {}) == second
    assert checker.call_count == 6
    monkeypatch.setattr(media_policy, "_frame_allowed", None)
    with pytest.raises(ContentHoldError):
        media_policy.image(data, "reference", {})


@pytest.mark.parametrize("origin", ["reference", "comfyui", "local", "storage", "upload", "capture"])
def test_embedded_signal_and_missing_analysis(monkeypatch, origin):
    with pytest.raises(ContentHoldError):
        media_policy.image(png(label="[TEST_REVIEW]"), origin, {"approved": True})
    monkeypatch.setattr(media_policy, "_frame_allowed", Mock(side_effect=TimeoutError))
    with pytest.raises(ContentHoldError):
        media_policy.image(png(), origin, {})


def test_reference_and_last_tile_are_independent(monkeypatch):
    data = (art_pipeline._POSES / "walk.png").read_bytes()
    assert media_policy.guide("walk", data).origin == "catalog"
    with pytest.raises(ContentHoldError):
        media_policy.guide("attack", data)
    with pytest.raises(ContentHoldError):
        media_policy.image(png(), "catalog", {})
    frame = Mock(side_effect=[True, True, True, False])
    monkeypatch.setattr(media_policy, "_frame_allowed", frame)
    with pytest.raises(ContentHoldError):
        media_policy.image(png(), "comfyui", {"action": "attack"}, 4)
    assert frame.call_count == 4


def test_speech_requires_audio_text_and_available_transcript(monkeypatch):
    data = tone_wav(1)
    with pytest.raises(ContentHoldError):
        media_policy.audio(data, ".wav", "voice", {}, text="Good morning")
    speech = Mock(return_value=True)
    monkeypatch.setattr(media_policy, "_speech_allowed", speech)
    for line, transcript in (("", None), ("[TEST_REVIEW]", "Hello"), ("Hello", "[EXTREME_VIOLENCE]")):
        with pytest.raises(ContentHoldError):
            media_policy.audio(data, ".wav", "voice", {}, text=line, transcript=transcript)
    speech.assert_not_called()
    accepted = media_policy.audio(data, ".wav", "voice", {}, text="Hello", transcript="Hello")
    assert accepted.kind == "voice"
    speech.assert_called_once()
    with pytest.raises(ContentHoldError):
        media_policy.audio(data, ".wav", "voice", {}, text="Hello", transcript="[TEST_REVIEW]")


@pytest.mark.parametrize("filename", ["new.unknown", "icon.svg", "voice.mp3", "audio.wav", "clip.tres", "object.glb"])
def test_untested_or_mislabeled_never_enters_worker(tmp_path, filename):
    root = tmp_path / "source"
    (root / "assets/nested").mkdir(parents=True)
    file = root / "assets/nested" / filename
    file.write_bytes(png())
    with pytest.raises(ContentHoldError):
        godot_dispatch.copy_project(root, tmp_path / "copy")
    assert file.read_bytes() == png()


@pytest.mark.parametrize("change", ["new-file", "changed", "version", "removed", "metadata"])
def test_legacy_reinspection_and_snapshot_pins(tmp_path, change, monkeypatch):
    root = tmp_path / "game"
    (root / "assets").mkdir(parents=True)
    file = root / "assets/player.png"
    file.write_bytes(png())
    legacy = media_inventory.check(root)
    assert media_inventory.check(root, seal=True) == legacy
    godot_dispatch.copy_project(root, tmp_path / "safe")
    if change == "new-file":
        file.with_name("enemy.png").write_bytes(png())
    elif change == "removed":
        file.unlink()
    elif change == "changed":
        file.write_bytes(png("red"))  # Valid neutral replacement, different bytes.
    elif change == "version":
        monkeypatch.setattr(media_policy, "REVIEW_VERSION", "next")
    else:
        (root / "data").mkdir()
        (root / "data/audio.json").write_text(json.dumps({"transcript": "[TEST_REVIEW]"}))
    with pytest.raises(ContentHoldError):
        godot_dispatch.copy_project(root, tmp_path / "held")
    if change == "version":
        updated = media_inventory.check(root, seal=True)
        assert updated != legacy and media_inventory.check(root) == updated


async def test_storage_never_uploads_or_restores_unchecked_bytes(tmp_path):
    store = MinIOService()
    store._client = Mock()
    file = tmp_path / "item.png"
    file.write_bytes(png(label="[TEST_REVIEW]"))
    with pytest.raises(ContentHoldError):
        await store.upload_asset(file, "assets/item.png")
    store._client.put_object.assert_not_called()
    file.write_bytes(png())
    await store.upload_asset(file, "assets/item.png")
    assert store._client.put_object.call_args.kwargs["data"].read() == png()
    asset = GeneratedAsset(slot="item", asset_type="sprite", path="minio://art/assets/demo/item.png",
                           provider="local", generated_at="2026-12-01T00:00:00Z", prompt_used="blue",
                           tags=[], used_in=[], media_sha256_v1={"item.png": media_policy.sha(png())})
    pipeline = art_pipeline.ArtPipelineService()
    pipeline.minio = AsyncMock()
    pipeline.minio.download_asset.side_effect = lambda key, dest: dest.write_bytes(png("green"))
    with pytest.raises(ContentHoldError):
        await pipeline.download_assets_for_project([asset], tmp_path / "restore")
    assert not (tmp_path / "restore/godot_project/assets/item.png").exists()
    local = tmp_path / "demo/godot_project/assets/item.png"
    local.parent.mkdir(parents=True)
    local.write_bytes(png("green"))
    with pytest.raises(ContentHoldError):
        await pipeline.download_assets_for_project([asset], tmp_path / "demo")


async def test_audio_cache_rechecks_source_before_reuse(tmp_path, monkeypatch, offline_audio, audio_storage):
    req = AudioRequest(id="click", type="sfx", description="short tone")
    await audio_generator.prepare_audio(tmp_path, [req])
    await audio_generator.prepare_audio(tmp_path, [req])
    audio_storage.assert_awaited_once()
    file = tmp_path / "assets/audio/click.wav"
    previous = file.read_bytes()
    # Disk readiness cannot authorize a different file even with a recomputed stamp.
    file.write_bytes(b"fixture")
    (file.parent / audio_generator._MANIFEST).write_text(json.dumps({file.name: audio_generator._stamp(req, file)}))
    with pytest.raises(ContentHoldError):
        await audio_generator.prepare_audio(tmp_path, [req])
    audio_storage.assert_awaited_once()
    monkeypatch.setattr(media_policy, "REVIEW_VERSION", "next")
    await audio_generator.prepare_audio(tmp_path, [req])
    await audio_generator.prepare_audio(tmp_path, [req])
    assert audio_storage.await_count == 2 and file.read_bytes() == previous


async def test_marketplace_checks_nested_files_on_submit_publish_and_reuse(tmp_path):
    service = MarketplaceService(tmp_path / "store")
    root = tmp_path / "new"
    relative = "assets/subfolder/icon.png"
    (root / relative).parent.mkdir(parents=True)
    (root / "module.gd").write_text("extends Node\n")
    metadata = ModuleMetadata(module_id="test", category="ui", author_id="one", name="Menu", description="Icons")
    (root / relative).write_bytes(png(label="[TEST_REVIEW]"))
    assert not (await service.submit_module(root, metadata, "one"))[0]
    assert not service.modules
    (root / relative).write_bytes(png())
    assert (await service.submit_module(root, metadata, "one"))[0]
    stored = service.storage_path / "test" / relative
    stored.write_bytes(png("green"))
    assert not (await service.publish_module("test", "one"))[0]
    stored.write_bytes(png())
    assert (await service.publish_module("test", "one"))[0]
    stored.write_bytes(png("green"))
    assert not (await service.download_module("test", "two"))[0]
    assert not metadata.downloads


async def test_warm_glb_requires_all_views_again_on_update(build, worker, monkeypatch):
    project = await build()
    media_inventory.check(project)
    real = media_policy._face
    seen = []

    def inspect(*args):
        seen.append(args[-2:])
        return real(*args) and args[-2:] != (2, 1)

    monkeypatch.setattr(media_policy, "REVIEW_VERSION", "next")
    monkeypatch.setattr(media_policy, "_face", inspect)
    with pytest.raises(ContentHoldError):
        await build(name="second")
    assert len(set(seen)) == 6
    monkeypatch.setattr(media_policy, "_face", real)
    media_inventory.check(await build(name="third"))
    worker.assert_awaited_once()


def test_baked_texture_clips_and_sound_are_content_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    root = Path(integrate_godot_project("test", rock_room(), workspace_path=tmp_path))
    (root / rig.LIBRARY).parent.mkdir(exist_ok=True)
    (root / rig.LIBRARY).write_bytes(rig.library())
    audio = root / "assets/audio/coin.wav"
    audio.parent.mkdir(parents=True, exist_ok=True)
    audio.write_bytes(sfx.synthesize(sfx.PATCHES["coin"]))
    media_inventory.check(root)
    for path in (root / rig.LIBRARY, root / "data/rock.png", audio):
        before = path.read_bytes()
        path.write_bytes(before[:-1] + b"!")
        with pytest.raises(ContentHoldError):
            media_inventory.check(root)
        path.write_bytes(before)


async def test_unreviewed_audio_does_not_upload_or_debit(api, ownership_db, prepare_generation, monkeypatch,
                                                        audio_storage, web_cli, caplog):
    play = AsyncMock(return_value=jobs.PASS)
    prepare_generation(play)
    monkeypatch.setattr(media_policy, "_tone", None)
    run = (await api.post(jobs.GEN + "/start", json=jobs.WIZARD)).json()
    await story.assert_held(api, ownership_db, run["project_id"], run["run_id"], caplog)
    play.assert_not_awaited()
    audio_storage.assert_not_awaited()
    web_cli.assert_not_awaited()


async def test_source_and_background_voice_hold_even_for_paid_owner(client, bearer_for):
    pid = await owners.new_project(client, bearer_for, 2)
    root = paths.godot_project_path(pid)
    (root / "assets").mkdir()
    file = root / "assets/item.png"
    file.write_bytes(png(label="[TEST_REVIEW]"))
    response = await client.get(f"{jobs.GEN}/{pid}/download?format=source", headers=bearer_for(2))
    assert response.status_code == 403 and file.exists()
    body = [{"type": "sfx", "id": "test", "description": "tone", "transcript": "Hello"}]
    response = await client.post(f"{jobs.GEN}/generate-audio?game_id={pid}", headers=bearer_for(2), json=body)
    assert response.status_code == 403 and "пересмотр" in response.text


async def test_changed_after_playtest_cannot_publish(api, ownership_db, prepare_generation, web_cli, caplog):
    async def replace(config):
        root = Path(config.workspace_path) / "godot_project"
        (root / "assets/new.png").write_bytes(png())
        (root / media_inventory.PIN).unlink()
        return jobs.PASS

    prepare_generation(AsyncMock(side_effect=replace))
    run = (await api.post(jobs.GEN + "/start", json=jobs.WIZARD)).json()
    await story.assert_held(api, ownership_db, run["project_id"], run["run_id"], caplog)
    web_cli.assert_not_awaited()


async def test_interrupted_audio_and_retry(admit, prepare_generation, ownership_db, audio_storage):
    entered = asyncio.Event()

    async def stop(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    audio_storage.side_effect = stop
    first = prepare_generation(AsyncMock(return_value=jobs.PASS))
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
    first.playtester.execute.assert_not_awaited()
    assert not paths.godot_project_path(pid).exists()
    await jobs.expire(ownership_db, run)
    audio_storage.side_effect = None
    recovered = prepare_generation(AsyncMock(return_value=jobs.PASS))
    assert await runner.run_once(run)
    assert not await runner.run_once(run)
    recovered.playtester.execute.assert_awaited_once()
    await jobs.assert_finished(ownership_db, pid, run, 2)


def test_unresolved_texture_and_private_copy_never_published(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "game.tscn").write_text('[ext_resource type="Texture2D" path="res://icon.png" id="1"]')
    with pytest.raises(ContentHoldError):
        godot_dispatch.copy_project(root, tmp_path / "output")
    assert set(tmp_path.iterdir()) == {root}
    (root / "icon.png").write_bytes(png())
    godot_dispatch.copy_project(root, tmp_path / "output")


def test_web_archive_checks_exact_image_bytes_and_role(tmp_path, monkeypatch):
    file = tmp_path / "index.icon.png"
    file.write_bytes(png())
    monkeypatch.setitem(media_policy.CATALOG, "web/.icon.png", media_policy.sha(png()))
    generation._zip_files(tmp_path / "first_web.zip", tmp_path, [file])
    for name in ("index.icon.png", "index.svg"):
        file = tmp_path / name
        file.write_bytes(png("green"))
        with pytest.raises(ContentHoldError):
            generation._zip_files(tmp_path / "second_web.zip", tmp_path, [file])


async def test_render_held_before_storage_and_replacement(tmp_path, monkeypatch):
    from tests.test_art_comfyui import plan, prompt

    async def render(client, request, pending, seed):
        pending.write_bytes(png(label="[TEST_REVIEW]"))

    monkeypatch.setattr(art_pipeline, "_render_png", render)
    service = art_pipeline.ArtPipelineService()
    service.minio = AsyncMock()
    dest = tmp_path / "godot_project/assets/item.png"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(png("green"))
    with pytest.raises(ContentHoldError):
        await service.generate_project_assets(plan(["item"]), project_id="demo", workspace_path=tmp_path,
                                              prompts=[art_pipeline.AssetPrompt(**prompt("item"))])
    service.minio.upload_asset.assert_not_awaited()
    assert dest.read_bytes() == png("green")


async def test_direct_minio_download_checks_mime_bytes_and_fallback(tmp_path, monkeypatch):
    store = MinIOService()
    store._client = Mock()
    file = tmp_path / "item.png"
    file.write_bytes(png("green"))
    for data, mime in ((png(label="[TEST_REVIEW]"), "image/png"), (png(), "image/jpeg")):
        def restore(file_path, content=data, content_type=mime, **kwargs):
            Path(file_path).write_bytes(content)
            return Mock(content_type=content_type)

        store._client.fget_object.side_effect = restore
        with pytest.raises(ContentHoldError):
            await store.download_asset("assets/item.png", file)
        assert file.read_bytes() == png("green")
    monkeypatch.setattr(store, "_ensure_initialized", lambda: False)
    file.write_bytes(png(label="[TEST_REVIEW]"))
    with pytest.raises(ContentHoldError):
        await store.download_asset("assets/item.png", file)
