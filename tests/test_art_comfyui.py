"""Exercise the art pipeline with the real agent schema and a ComfyUI HTTP transport."""
import io
import json
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image

from backend.core.config import get_settings
from backend.schemas.agent_schemas import ArchitecturePlan
from backend.services import art_pipeline as art


def plan(slots):
    return ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=slots)


def prompt(slot):
    return dict(slot=slot, prompt=f"paint {slot}", negative_prompt="blur", style="pixel",
                width=64, height=32)


def png(color):
    data = io.BytesIO()
    Image.new("RGB", (64, 32), color).save(data, format="PNG")
    return data.getvalue()


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("COMFYUI_URL", "http://renderer.test/custom/")
    monkeypatch.setenv("STABLE_DIFFUSION_CHECKPOINT", "fixture.safetensors")
    monkeypatch.setenv("STABLE_DIFFUSION_STEPS", "7")
    get_settings.cache_clear()
    service = art.ArtPipelineService()
    service.minio = AsyncMock()
    yield service
    get_settings.cache_clear()


@pytest.fixture
def transport(monkeypatch):
    def install(handler):
        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(art.httpx, "AsyncClient", client)
    return install


@pytest.mark.asyncio
async def test_workflow_publishes_the_correct_slot_pngs(
    pipeline, transport, install_fake_llm, tmp_path, monkeypatch,
):
    colors = {"enemy": "red", "player": "blue"}
    install_fake_llm([{"prompts": [prompt(slot) for slot in colors], "assets": []}])
    polls = []
    uploaded = {}

    def respond(request):
        assert request.url.host == "renderer.test"
        path = request.url.path
        if path == "/custom/prompt":
            assert request.method == "POST"
            workflow = json.loads(request.content)["prompt"]
            nodes = {node["class_type"]: node["inputs"] for node in workflow.values()}
            sampler = nodes["KSampler"]

            def source(link, expected_class, output=0):
                node_id, index = link
                assert workflow[node_id]["class_type"] == expected_class and index == output
                return workflow[node_id]["inputs"]

            save = nodes["SaveImage"]
            slot = save["filename_prefix"].split("/")[-1]
            decode = source(save["images"], "VAEDecode")
            assert source(decode["samples"], "KSampler") == sampler
            checkpoint = source(sampler["model"], "CheckpointLoaderSimple")
            assert source(decode["vae"], "CheckpointLoaderSimple", 2) == checkpoint
            assert checkpoint["ckpt_name"] == "fixture.safetensors"
            for label, expected in (("positive", f"paint {slot}"), ("negative", "blur")):
                encode = source(sampler[label], "CLIPTextEncode")
                assert encode["text"] == expected
                assert source(encode["clip"], "CheckpointLoaderSimple", 1) == checkpoint
            assert source(sampler["latent_image"], "EmptyLatentImage") == {
                "width": 64, "height": 32, "batch_size": 1,
            }
            assert sampler["steps"] == 7 and sampler["seed"] >= 0
            return httpx.Response(200, json={"prompt_id": f"job-{slot}"})
        assert request.method == "GET"
        if path.startswith("/custom/history/job-"):
            job_id = path.rsplit("/", 1)[1]
            polls.append(job_id)
            if polls.count(job_id) == 1:
                return httpx.Response(200, json={"unrelated": {"outputs": {}}})
            descriptor = {"filename": f"{job_id} 01.png", "subfolder": "batch/a", "type": "output"}
            return httpx.Response(200, json={job_id: {
                "outputs": {"9": {"images": [descriptor]}}, "status": {"status_str": "success"},
            }})
        assert path == "/custom/view"
        slot = request.url.params["filename"].removeprefix("job-").removesuffix(" 01.png")
        assert dict(request.url.params) == {
            "filename": f"job-{slot} 01.png", "subfolder": "batch/a", "type": "output",
        }
        return httpx.Response(200, content=png(colors[slot]))

    async def upload(path, object_name):
        uploaded[object_name] = path.read_bytes()
        if path.stem == "player":
            return path.as_uri()  # MinIO's local fallback
        return f"minio://art/{object_name}"

    transport(respond)
    monkeypatch.setattr(art.asyncio, "sleep", AsyncMock())
    pipeline.minio.upload_asset.side_effect = upload
    result = await pipeline.generate_project_assets(plan(["player", "enemy"]), project_id="game-42")
    assert polls == ["job-enemy", "job-enemy", "job-player", "job-player"]
    assert [a.slot for a in result.assets] == ["enemy", "player"]
    assert [a.path for a in result.assets] == ["minio://art/assets/game-42/enemy.png", "assets/player.png"]
    for asset in result.assets:
        path = tmp_path / "game-42" / "godot_project" / "assets" / f"{asset.slot}.png"
        assert path.read_bytes() == uploaded[f"assets/game-42/{path.name}"] == png(colors[asset.slot])
        assert (asset.dimensions, asset.prompt_used, asset.provider) == ((64, 32), f"paint {asset.slot}", "local")

    local = await pipeline.get_asset_paths_for_coder([result.assets[1]], tmp_path / "game-42")
    assert local == ["assets/player.png"]
    pipeline.minio.download_asset.assert_not_awaited()


@pytest.mark.asyncio
async def test_standalone_render_keeps_a_usable_png_after_another_slot_fails(
    pipeline, transport, install_fake_llm, tmp_path,
):
    install_fake_llm([{"prompts": [prompt("player"), prompt("icon")], "assets": []}])
    icon = png("yellow")

    def respond(request):
        if request.url.path.endswith("/prompt"):
            workflow = json.loads(request.content)["prompt"]
            if workflow["9"]["inputs"]["filename_prefix"].endswith("/player"):
                return httpx.Response(503)
            return httpx.Response(200, json={"prompt_id": "ok"})
        if request.url.path.endswith("/history/ok"):
            return httpx.Response(200, json={"ok": {"outputs": {"9": {"images": [{"filename": "ok.png"}]}}}})
        assert request.url.path.endswith("/view")
        return httpx.Response(200, content=icon)

    transport(respond)
    pipeline.minio.upload_asset.side_effect = OSError("storage offline")
    result = await pipeline.generate_project_assets(plan(["player", "icon"]))
    assert [asset.slot for asset in result.assets] == ["icon"]
    assert Path(result.assets[0].path).read_bytes() == icon
    workspace = tmp_path / "destination"
    assert await pipeline.get_asset_paths_for_coder(result.assets, workspace) == ["assets/icon.png"]
    assert (workspace / "godot_project" / "assets" / "icon.png").read_bytes() == icon
    pipeline.minio.download_asset.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["submit", "execution", "missing-output", "view", "invalid-png", "timeout"])
async def test_failed_job_preserves_previous_png(
    failure, pipeline, install_fake_llm, transport, tmp_path, monkeypatch,
):
    install_fake_llm([{"prompts": [prompt("enemy")], "assets": []}])
    dest = tmp_path / "game" / "godot_project" / "assets" / "enemy.png"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(png("green"))
    if failure == "timeout":
        monkeypatch.setattr(art, "_JOB_TIMEOUT", 0.02)

    def respond(request):
        if request.url.path.endswith("/prompt"):
            return httpx.Response(400 if failure == "submit" else 200, json={"prompt_id": "job"})
        if request.url.path.endswith("/history/job"):
            if failure == "timeout":
                return httpx.Response(200, json={})
            images = [] if failure == "missing-output" else [{"filename": "image.png"}]
            status = "error" if failure == "execution" else "success"
            return httpx.Response(200, json={"job": {
                "status": {"status_str": status}, "outputs": {"9": {"images": images}},
            }})
        assert request.url.path.endswith("/view") and failure in ("view", "invalid-png")
        return httpx.Response(503 if failure == "view" else 200, content=b"invalid")

    transport(respond)
    result = await pipeline.generate_project_assets(plan(["enemy"]), project_id="game")
    assert result.assets == []
    pipeline.minio.upload_asset.assert_not_awaited()
    assert dest.read_bytes() == png("green")
    assert list(dest.parent.iterdir()) == [dest]


@pytest.mark.asyncio
@pytest.mark.parametrize(("requested", "generated", "message"), [
    (["tree"], [], "Invalid asset slot"),
    (["enemy", "enemy"], [], "Duplicate asset slots"),
    (["player"], ["enemy"], "unrequested slot"),
    (["enemy"], ["enemy", "enemy"], "Duplicate asset slots"),
])
async def test_invalid_slots_never_reach_comfyui(
    requested, generated, message, pipeline, install_fake_llm, transport,
):
    transport(lambda _: pytest.fail("unexpected HTTP call"))
    install_fake_llm([{"prompts": [prompt(slot) for slot in generated], "assets": []}])
    with pytest.raises(ValueError, match=message):
        await pipeline.generate_project_assets(plan(requested), project_id="game")
    pipeline.minio.upload_asset.assert_not_awaited()


def test_closed_slot_vocabulary(pipeline):
    slots = ["player", "enemy", "background", "ui_button", "tileset", "item",
             "npc", "projectile", "hazard", "icon"]
    assert pipeline.validate_asset_slots(slots) == (True, [])
