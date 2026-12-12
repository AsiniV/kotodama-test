"""Read the files produced by the public integration entry point, without running Godot."""

import base64
import json
import re
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import EntityRequest, GameIR, GeneratedAsset
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir_assembler import assemble_game_ir


GOLDEN = Path(__file__).parent / "fixtures/golden_ir.json"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNo+A8AAgIBgG5WixMAAAAASUVORK5CYII="
)


@pytest.fixture
def golden():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")

    def integrate(payload, *, staged=(), installed=()):
        for root, files in (
            (paths.staging_assets_path("geometry"), staged),
            (paths.project_assets_path("geometry"), installed),
        ):
            for rel in files:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(PNG)
        project = Path(integrate_godot_project("geometry", GameIR.model_validate(payload)))
        scene = (project / "scenes/levels/main_level.tscn").read_text(encoding="utf-8")
        nodes = re.split(r"(?=^\[node )", scene, flags=re.M)[1:]
        return project, scene, nodes

    return integrate


def node_with(nodes, line):
    node, = [node for node in nodes if line in node.splitlines()]
    return node


def resource_path(scene, node, prop):
    rid = re.search(rf'^{prop} = ExtResource\("([^"]+)"\)$', node, re.M)[1]
    return re.search(rf'^\[ext_resource type="\w+" path="([^"]+)" id="{rid}"\]$', scene, re.M)[1]


def test_golden_room_bounds_and_spawn_markers(build, golden):
    _, _, nodes = build(golden)
    layout = golden["level_layout"]
    rooms = [node for node in nodes if 'type="Polygon2D"' in node]
    assert len(rooms) == len(layout["rooms"])
    for room in layout["rooms"]:
        node = node_with(rooms, f'metadata/room_id = "{room["id"]}"')
        assert 'parent="World/Rooms"' in node
        assert f'metadata/room_type = "{room["room_type"]}"' in node
        assert f'position = Vector2({32 * room["x"]}, {32 * room["y"]})' in node
        w, h = 32 * room["width"], 32 * room["height"]
        assert f'polygon = PackedVector2Array(0, 0, {w}, 0, {w}, {h}, 0, {h})' in node
    for name, target in (("StartPoint", layout["start_room"]), ("EndPoint", layout["end_room"])):
        index, room = next((i, r) for i, r in enumerate(layout["rooms"]) if r["id"] == target)
        marker = node_with(nodes, f'[node name="{name}" type="Marker2D" parent="World/Rooms/Room{index}"]')
        assert f'position = Vector2({16.0 * room["width"]}, {16.0 * room["height"]})' in marker
    for kind in ("enemy", "item"):
        spawns = [n for n in nodes if f'groups=["{kind}_spawn"]' in n]
        points = layout[f"{kind}_spawn_points"]
        assert len(spawns) == len(points)
        for x, y in points:
            marker = node_with(spawns, f"position = Vector2({32 * x}, {32 * y})")
            assert 'type="Marker2D" parent="World/Spawns"' in marker


def test_generated_group_constants_are_unique_after_normalization(build, golden):
    golden["entities"].extend([{"id": "npc!"}, {"id": "NPC!"}, {"id": "has_sfx"}])
    project, _, _ = build(golden)
    script = (project / "scripts/core/scene_groups.gd").read_text()
    declarations = re.findall(r'^const (GROUP_\w+) := "([^"]+)"$', script, re.M)
    assert len(dict(declarations)) == len(declarations)
    assert ("GROUP_PLAYER", "player") in declarations and ("GROUP_HAS_SFX", "has_sfx") in declarations
    assert {"npc_", "NPC_"} <= {group for _, group in declarations}


def assert_player_binding(scene, nodes, actor_id, texture_path):
    actor = node_with(nodes, f'metadata/entity_id = "{actor_id}"')
    assert 'type="CharacterBody2D"' in actor and 'groups=["player"]' in actor
    name = re.search(r'name="([^"]+)"', actor)[1]
    sprite = node_with(nodes, f'[node name="Sprite" type="Sprite2D" parent="World/{name}"]')
    assert resource_path(scene, sprite, "texture") == texture_path
    binding, = (line for line in sprite.splitlines() if line.startswith("texture = "))
    assert scene.splitlines().count(binding) == 1
    node_with(nodes, f'[node name="Camera2D" type="Camera2D" parent="World/{name}"]')
    return sprite


@pytest.mark.parametrize("controller", ["movement", "combat"])
def test_player_binding_fresh_ir(build, golden, controller):
    hero = EntityRequest(id="trail-runner", type="player", position_x=5, position_y=5,
                         components={controller: {}, "sprite": {"flip_h": True, "z_index": 3}})
    asset = GeneratedAsset(slot="player", path="assets/cast/wren.png", asset_type="sprite",
                           tags=[], used_in=[], prompt_used="runner", provider="local",
                           generated_at="2026-12-12T00:00:00Z")
    quest = golden["quests"][0]
    quest["npcs_involved"].append(hero.id)
    state = {
        "entities": [{"type": "enemy", "id": "guard", "components": {"movement": {}}}, hero,
                     {"type": "item", "id": "item_lantern"}],
        "generated_assets": [asset], "quest_graphs": [quest], "level_layout": golden["level_layout"],
    }
    result = assemble_game_ir(state)
    assert result.ok, result.error_summary
    ir = result.ir
    player, = (e for e in ir.entities if e.type == "player")
    entry, = ir.asset_manifest
    assert entry.entity_id == player.id == hero.id
    assert entry.id == player.components.sprite.asset_id == "sprite_wren"
    assert hero.components.sprite.asset_id is None  # assembly must not mutate coder output
    assert ir.quests[0].model_dump(mode="json") == quest
    assert {e.id for e in ir.entities} == {"guard", hero.id, "npc_elder_rowan", "item_lantern"}
    project, scene, nodes = build(ir, installed=["cast/wren.png"])
    sprite = assert_player_binding(scene, nodes, hero.id, "res://assets/cast/wren.png")
    assert {"flip_h = true", "z_index = 3"}.issubset(sprite.splitlines())
    assert json.loads((project / "data/quests/generated.json").read_bytes())["quests"] == [quest]


def test_player_binding_golden_entities_camera_and_resources(build, golden):
    sprites = [entry for entry in golden["asset_manifest"] if entry["kind"] == "sprite"]
    project, scene, nodes = build(
        golden, staged=[entry["path"].removeprefix("res://assets/") for entry in sprites]
    )
    assert 'run/main_scene="res://scenes/levels/main_level.tscn"' in (project / "project.godot").read_text()
    for entity in golden["entities"]:
        node = node_with(nodes, f'metadata/entity_id = "{entity["id"]}"')
        assert f'position = Vector2({32 * entity["position_x"]}, {32 * entity["position_y"]})' in node
        path = resource_path(scene, node, "script")
        assert f'const ENTITY_ID := "{entity["id"]}"' in (project / path.removeprefix("res://")).read_text()
    for entry in sprites:
        node = node_with(nodes, f'metadata/entity_id = "{entry["entity_id"]}"')
        if entry["entity_id"] == "player":
            # The frozen manifest points to a static placeholder. Preserve its ID and path.
            assert "texture =" not in node
            assert_player_binding(scene, nodes, "player_hero", entry["path"])
        else:
            assert resource_path(scene, node, "texture") == entry["path"]
        assert (project / entry["path"].removeprefix("res://")).read_bytes() == PNG

    camera = node_with(nodes, '[node name="Camera2D" type="Camera2D" parent="World/player_hero"]')
    assert 'groups=["player"]' in node_with(nodes, 'metadata/entity_id = "player"')
    assert {"zoom = Vector2(1.0, 1.0)", 'mode = "top_down"', "follow_smoothing = 0.1",
            "deadzone_px = 48"}.issubset(camera.splitlines())
    assert (project / resource_path(scene, camera, "script").removeprefix("res://")).is_file()


@pytest.mark.parametrize("components", [{}, {"movement": {"speed": 96}}, {"combat": {"damage": 2}}])
def test_single_player_keeps_camera_on_player(build, components):
    _, _, nodes = build({"entities": [{"id": "hero", "type": "player", "components": components}]})
    node_with(nodes, '[node name="Camera2D" type="Camera2D" parent="World/Player"]')


@pytest.mark.parametrize("mode", ["platformer", "first_person"])
def test_camera_overrides_and_script(build, golden, mode):
    golden["camera"] = dict(mode=mode, zoom=1.75, follow_smoothing=0.25, deadzone_px=12)
    project, scene, nodes = build(golden)
    camera = node_with(nodes, '[node name="Camera2D" type="Camera2D" parent="World/player_hero"]')
    assert {"zoom = Vector2(1.75, 1.75)", f'mode = "{mode}"', "follow_smoothing = 0.25",
            "deadzone_px = 12"}.issubset(camera.splitlines())
    script = (project / resource_path(scene, camera, "script").removeprefix("res://")).read_text()
    assert "extends Camera2D" in script
    assert "position_smoothing_speed = follow_smoothing * 60.0" in script
    assert 'drag_vertical_enabled = drag_horizontal_enabled and mode == "top_down"' in script
    assert "2.0 * deadzone_px / maxf(size.x" in script and "2.0 * deadzone_px / maxf(size.y" in script


def test_sprite_component_precedes_owner_and_legacy_stem(build, golden):
    # Distinct paths and IDs distinguish real manifest binding from filename guesses.
    player, npc = golden["entities"][:2]
    player["sprite"] = "legacy"
    player["components"]["sprite"] = dict(asset_id="sprite_npc", flip_h=True, z_index=7)
    npc_asset = golden["asset_manifest"][1]
    npc_asset["path"] = "res://assets/portraits/guide.png"
    _, scene, nodes = build(golden, installed=["portraits/guide.png"], staged=["sprites/legacy.png"])
    for entity in (player, npc):
        node = node_with(nodes, f'metadata/entity_id = "{entity["id"]}"')
        assert resource_path(scene, node, "texture") == npc_asset["path"]
    assert scene.count('path="res://assets/portraits/guide.png"') == 1
    assert {"flip_h = true", "z_index = 7"}.issubset(node_with(nodes, 'metadata/entity_id = "player"').splitlines())
    assert "texture =" not in node_with(nodes, 'metadata/entity_id = "enemy"')


@pytest.mark.parametrize("binding", ["manifest", "component", "both"])
def test_player_binding_legacy_nested_sprite_and_missing_room_id(build, golden, binding):
    golden["level_layout"]["rooms"][0]["id"] = None
    entry = golden["asset_manifest"][0]
    entry["id"] = "portrait_17"
    entry["path"] = "res://assets/sprites/heroes/wren.png"
    if binding != "manifest":
        golden["entities"][0]["components"]["sprite"] = {"asset_id": entry["id"]}
    if binding == "component":
        entry["entity_id"] = None
    hero = next(e for e in golden["entities"] if e["components"]["movement"] and e["type"] == "player")
    hero["id"] = "custom-runner"
    golden["entities"].reverse()
    project, scene, nodes = build(golden, staged=["sprites/heroes/wren.png"])
    node_with(nodes, 'metadata/room_id = "room_0"')
    node = node_with(nodes, 'metadata/entity_id = "player"')
    assert "texture =" not in node
    assert_player_binding(scene, nodes, hero["id"], entry["path"])
    assert (project / "assets/sprites/heroes/wren.png").read_bytes() == PNG


@pytest.mark.parametrize("binding", ["manifest", "component"])
def test_player_binding_explicit_hero_art_wins_over_legacy_slot(build, golden, binding):
    hero = next(e for e in golden["entities"] if e["components"]["movement"] and e["type"] == "player")
    asset = {"id": "coat", "kind": "sprite", "path": "res://assets/outfits/blue.png"}
    golden["asset_manifest"].append(asset)
    if binding == "manifest":
        asset["entity_id"] = hero["id"]
    else:
        hero["components"]["sprite"] = {"asset_id": asset["id"]}
    _, scene, nodes = build(golden, staged=["sprites/player.png", "outfits/blue.png"])
    assert_player_binding(scene, nodes, hero["id"], asset["path"])


def test_missing_positions_use_start_room_and_typed_spawns(build, golden):
    golden["level_layout"]["start_room"] = "room_2"
    for entity in golden["entities"]:
        if entity["type"] in ("player", "enemy", "item"):
            entity["position_x"] = entity["position_y"] = None
    next(e for e in golden["entities"] if e["id"] == "item")["position_x"] = 2.5
    _, _, nodes = build(golden)
    expected = {
        "player": (51, 36), "enemy": (30, 10), "enemy_shadow_wisp": (50, 36),
        "item": (2.5, 6), "item_lantern": (52, 39),
    }
    for entity_id, (x, y) in expected.items():
        node = node_with(nodes, f'metadata/entity_id = "{entity_id}"')
        assert f"position = Vector2({32 * x}, {32 * y})" in node


def test_legacy_no_layout_keeps_pixels_and_sprite_stem(build):
    ir = {"entities": [{"id": "guide", "sprite": "npc", "position_x": 0.0, "position_y": 4.5}]}
    _, scene, nodes = build(ir, staged=["sprites/npc.png"])
    npc = node_with(nodes, 'metadata/entity_id = "guide"')
    assert "position = Vector2(0.0, 4.5)" in npc
    assert resource_path(scene, npc, "texture") == "res://assets/sprites/npc.png"
    node_with(nodes, '[node name="Camera2D" type="Camera2D" parent="World"]')
