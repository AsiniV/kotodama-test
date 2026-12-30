"""One real /start graph. Only ComfyUI's HTTP transport and external services are faked."""
import io
import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.schemas.agent_schemas import AssetPrompt, GameIR, GeneratedAsset
from backend.services import art_pipeline
from backend.services.ir_validator import validate_game_ir


@pytest.fixture
def renderer(monkeypatch):
    # The scripted renderer is a stand-in for both local inference and review.
    # Recognize only the exact neutral tiles it returns to this fixture.
    from backend.services import media_policy

    tiles = set()
    original = media_policy._frame_allowed
    monkeypatch.setattr(media_policy, "_frame_allowed", lambda frame: frame.tobytes() in tiles or original(frame))
    graphs = {}
    uploads = []
    failures = {}

    def respond(request):
        path = request.url.path
        if path.endswith("/upload/image"):
            name, = [name for name in ("idle", "walk", "attack")
                     if f'filename="kotodama_{name}.png"'.encode() in request.content]
            assert (art_pipeline._POSES / f"{name}.png").read_bytes() in request.content
            uploads.append(name)
            return httpx.Response(200, json={"name": f"{name} (1).png"})
        if path.endswith("/prompt"):
            workflow = json.loads(request.content)["prompt"]
            job = workflow["9"]["inputs"]["filename_prefix"].split("/")[-1]
            graphs[job] = workflow
            return httpx.Response(200, json={"prompt_id": job})
        if "/history/" in path:
            job = path.split("/")[-1]
            return httpx.Response(200, json={job: {"outputs": {"9": {"images": [{"filename": job}]}}}})
        assert path.endswith("/view")
        name = request.url.params["filename"].removeprefix("player_")
        failure = failures.get(name)
        if failure == "http":
            return httpx.Response(503)
        if name == "player":
            image = Image.new("RGB", (48, 48), "purple")
        else:
            with Image.open(art_pipeline._POSES / f"{name}.png") as guide:
                image = guide.copy()
            # A visible, ordered marker in each hood distinguishes rendered output from inputs.
            for i in range(4):
                image.putpixel((48 * i + 21, 15), (10 + i, 20, 200, 255))
            if failure == "short":
                image = image.crop((0, 0, 144, 48))
            elif failure == "empty":
                image.paste((12, 0, 0, 0), (48, 0, 96, 48))
            elif failure == "repeat":
                image.paste(image.crop((0, 0, 48, 48)), (96, 0))
                image.putpixel((96, 0), (17, 0, 0, 0))  # invisible noise
            elif failure == "reordered":
                first = image.crop((0, 0, 48, 48))
                image.paste(image.crop((48, 0, 96, 48)), (0, 0))
                image.paste(first, (48, 0))
        for x in range(0, image.width, 48):
            tiles.add(image.crop((x, 0, x + 48, 48)).convert("RGBA").tobytes())
        data = io.BytesIO()
        image.save(data, format="PNG")
        return httpx.Response(200, content=data.getvalue())

    client = partial(httpx.AsyncClient, transport=httpx.MockTransport(respond))
    monkeypatch.setattr(art_pipeline, "httpx", SimpleNamespace(AsyncClient=client))
    return SimpleNamespace(graphs=graphs, failures=failures, uploads=uploads)


def test_frozen_single_png_manifest():
    ir = GameIR.model_validate_json((Path(__file__).parents[1] / "fixtures/golden_ir.json").read_bytes())
    assert validate_game_ir(ir).ok
    player = next(entry for entry in ir.asset_manifest if entry.id == "sprite_player")
    assert player.path == "res://assets/sprites/player.png" and not player.clips


@pytest.mark.parametrize(("slot", "names"), [
    ("enemy", ["idle"]), ("player", ["jump"]), ("player", ["walk", "walk"]),
])
def test_request_must_use_the_player_slot_once_per_action(slot, names):
    with pytest.raises(ValidationError):
        AssetPrompt(slot=slot, prompt="hero", style="pixel", animations=names)


async def test_minio_backup_keeps_local_hero_and_ordered_atlases(generate_player, renderer):
    state, uploaded = await generate_player(("attack", "walk", "idle"))
    project = Path(state["godot_project_path"])
    ir = state["game_ir"]
    entry, = ir["asset_manifest"]
    asset, = state["generated_assets"]
    assert asset.path.startswith("minio://") and asset.dimensions == (48, 48)
    with pytest.raises(ValidationError):
        GeneratedAsset.model_validate({**asset.model_dump(), "dimensions": (48, 16)})
    with pytest.raises(ValidationError):
        GeneratedAsset.model_validate({**asset.model_dump(), "slot": "npc"})
    assert entry["slot"] == "player" and entry["path"] == "res://assets/player.png"
    hero, = [e for e in ir["entities"] if e["type"] == "player"]
    assert entry["entity_id"] == hero["id"] == "sprout"
    assert hero["components"]["sprite"]["asset_id"] == entry["id"]
    local = ["assets/player.png", "assets/player_idle.png", "assets/player_walk.png", "assets/player_attack.png"]
    assert state["asset_paths"] == local
    assert "minio://" not in json.dumps(ir)
    for path in local:
        assert uploaded[f"assets/{project.parent.name}/{Path(path).name}"] == (project / path).read_bytes()
    disk = json.loads((project / "data/player_animations.json").read_bytes())
    assert disk == {k: v for k, v in entry.items() if v is not None}
    assert validate_game_ir(ir, project_root=project).ok
    assert renderer.uploads == ["idle", "walk", "attack"]
    assert len({g["3"]["inputs"]["seed"] for g in renderer.graphs.values()}) == 1
    assert len({g["6"]["inputs"]["text"] for g in renderer.graphs.values()}) == 1
    assert set(entry["clips"]) == {"idle", "walk", "attack"}
    for name, fps in (("idle", 4), ("walk", 8), ("attack", 10)):
        graph = renderer.graphs[f"player_{name}"]
        assert graph["10"]["inputs"]["image"] == f"{name} (1).png"
        assert graph["5"]["class_type"] == "VAEEncode"
        assert graph["3"]["inputs"]["latent_image"] == ["5", 0]
        assert 0 < graph["3"]["inputs"]["denoise"] < 1
        assert graph["9"]["inputs"]["images"] == ["13", 0]
        assert graph["13"]["inputs"]["alpha"] == ["10", 1]
        assert entry["clips"][name] == {
            "atlas": f"res://assets/player_{name}.png", "frame_count": 4,
            "frame_width": 48, "frame_height": 48, "fps": fps, "loop": name != "attack",
        }
        with Image.open(project / f"assets/player_{name}.png") as atlas:
            assert atlas.size == (192, 48)
            assert [atlas.getpixel((i * 48 + 21, 15))[0] for i in range(4)] == [10, 11, 12, 13]
            if name == "idle":
                with Image.open(project / "assets/player.png") as sprite:
                    assert sprite.tobytes() == atlas.crop((0, 0, 48, 48)).tobytes()


async def test_player_animation_after_generation(generate_player, renderer):
    """The normal /start path should bind the downloaded strips to the coder's moving hero."""
    state, _ = await generate_player()
    project = Path(state["godot_project_path"])
    scene = (project / "scenes/levels/main_level.tscn").read_text()
    assert 'metadata/entity_id = "sprout"' in scene
    assert '[node name="Sprite" type="AnimatedSprite2D" parent="World/Player"]' in scene
    assert 'autoplay = "idle"' in scene
    assert scene.count('type="AtlasTexture"') == 12
    for action in ("idle", "walk", "attack"):
        assert f'path="res://assets/player_{action}.png"' in scene
        assert f'"name": &"{action}"' in scene


@pytest.mark.parametrize("failure", ["http", "short", "empty", "repeat", "reordered"])
async def test_bad_walk_is_omitted_as_a_unit(generate_player, renderer, failure):
    renderer.failures["walk"] = failure
    state, uploaded = await generate_player()
    project = Path(state["godot_project_path"])
    assert set(state["game_ir"]["asset_manifest"][0]["clips"]) == {"idle", "attack"}
    assert "assets/player_walk.png" not in state["asset_paths"]
    assert not (project / "assets/player_walk.png").exists()
    assert all(not path.endswith("walk.png") for path in uploaded)
    assert not list((project / "assets").glob("tmp*"))


@pytest.mark.parametrize("animations", [(), ("idle",)])
async def test_static_or_no_complete_clip_preserves_png(generate_player, renderer, animations):
    renderer.failures["idle"] = "short"
    state, _ = await generate_player(animations)
    project = Path(state["godot_project_path"])
    assert renderer.uploads == list(animations)
    assert renderer.graphs["player"]["5"]["class_type"] == "EmptyLatentImage"
    assert state["asset_paths"] == ["assets/player.png"]
    assert not state["game_ir"]["asset_manifest"][0]["clips"]
    assert not (project / "data/player_animations.json").exists()
    assert "res://assets/player.png" in (project / "scenes/levels/main_level.tscn").read_text()


async def test_reject_misbound_or_damaged_declared_clip(generate_player, renderer):
    state, _ = await generate_player(("walk",))
    project = Path(state["godot_project_path"])
    ir = state["game_ir"]
    entry, = ir["asset_manifest"]
    clip = entry["clips"]["walk"]
    for record, key, bad in [
        (entry, "slot", "npc"), (entry, "entity_id", "gate"), (entry, "kind", "audio"),
        (clip, "atlas", "res://assets/player_idle.png"), (clip, "atlas", "minio://art/player_walk.png"),
        (clip, "frame_count", 1), (clip, "fps", 0), (clip, "frame_width", 47), (clip, "frame_height", 0),
    ]:
        original, record[key] = record[key], bad
        assert not validate_game_ir(ir, project_root=project).ok, (key, bad)
        record[key] = original
    assert validate_game_ir(ir, project_root=project).ok
    (project / "assets/player_walk.png").unlink()
    assert "manifest.bad_atlas" in validate_game_ir(ir, project_root=project).error_codes


async def test_coder_can_reuse_or_restore_the_same_atlases(generate_player, renderer, tmp_path):
    state, uploaded = await generate_player(("walk",))
    pipeline = art_pipeline.ArtPipelineService()
    assets = state["generated_assets"]
    workspace = Path(state["workspace_path"])
    paths = ["assets/player.png", "assets/player_walk.png"]
    assert await pipeline.get_asset_paths_for_coder(assets, workspace) == paths
    pipeline.minio.download_asset.assert_not_awaited()

    async def download(key, dest):
        dest.write_bytes(uploaded[key])

    pipeline.minio.download_asset.side_effect = download
    restored = tmp_path / "restored"
    assert await pipeline.get_asset_paths_for_coder(assets, restored) == paths
    for rel in paths:
        assert (restored / "godot_project" / rel).read_bytes() == (workspace / "godot_project" / rel).read_bytes()
