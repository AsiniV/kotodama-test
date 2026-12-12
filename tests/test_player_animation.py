"""Inspect the playable scene produced by the public integrator without starting Godot."""
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from backend.core import paths
from backend.schemas.agent_schemas import EntityRequest
from backend.services.godot_integrator import MAIN_SCENE_PATH, integrate_godot_project


def build(ir):
    project = Path(integrate_godot_project("animation", ir))
    scene = (project / MAIN_SCENE_PATH).read_text()
    assert f'run/main_scene="res://{MAIN_SCENE_PATH}"' in (project / "project.godot").read_text()
    return project, scene


def animations(scene):
    """Resolve the actual SpriteFrames reference and decode its Godot dictionary array."""
    rid = re.search(r'^sprite_frames = SubResource\("([^"]+)"\)$', scene, re.M)[1]
    raw = scene.split(f'[sub_resource type="SpriteFrames" id="{rid}"]\nanimations = ')[1].split("\n\n")[0]
    raw = re.sub(r'(Ext|Sub)Resource\("([^"]+)"\)', r'"\1:\2"', raw.replace('&"', '"'))
    clips = json.loads(raw)
    assert len({c["name"] for c in clips}) == len(clips)
    return {c["name"]: c for c in clips}


def test_frame_regions_order_and_timing(player_animation_ir):
    entry, = player_animation_ir.asset_manifest
    # Exercise manifest-driven dimensions and rate independently of the 48px defaults.
    idle = entry.clips["idle"]
    idle.frame_count, idle.frame_width, idle.frame_height, idle.fps = 3, 5, 7, 3.5
    strip = Image.new("RGB", (15, 7))
    for i, color in enumerate(("red", "green", "blue")):
        strip.paste(color, (i * 5, 0, (i + 1) * 5, 7))
    strip.save(paths.staging_assets_path("animation") / "player_idle.png")
    project, scene = build(player_animation_ir)
    clips = animations(scene)
    assert set(clips) == {"idle", "walk", "attack"}
    atlases = dict(re.findall(r'\[ext_resource type="Texture2D" path="(.+?)" id="(\d+)"\]', scene))
    regions = {rid: (atlas, tuple(map(int, rect.split(", ")))) for rid, atlas, rect in re.findall(
        r'\[sub_resource type="AtlasTexture" id="(.+?)"\]\natlas = ExtResource\("(\d+)"\)\nregion = Rect2\((.+?)\)',
        scene,
    )}
    assert len(regions) == 11
    for name, clip in entry.clips.items():
        resource = clips[name]
        assert resource["loop"] == clip.loop == (name != "attack")
        assert resource["speed"] == clip.fps
        assert len(resource["frames"]) == clip.frame_count
        with Image.open(project / clip.atlas.removeprefix("res://")) as image:
            for i, frame in enumerate(resource["frames"]):
                assert frame["duration"] == 1 and frame["texture"].startswith("Sub:")
                atlas, rect = regions[frame["texture"][4:]]
                assert atlas == atlases[clip.atlas]
                assert rect == (i * clip.frame_width, 0, clip.frame_width, clip.frame_height)
                if name == "idle":
                    assert image.getpixel(rect[:2]) == strip.getpixel((i * 5, 0))


@pytest.mark.parametrize("controller", ["movement", "combat"])
def test_only_controlled_body_uses_animation(player_animation_ir, controller):
    hero, guard = player_animation_ir.entities
    hero.components.sprite.flip_h = True
    if controller == "movement":
        hero.components.combat = None
    else:
        hero.components.movement = None
    project, scene = build(player_animation_ir)
    assert scene.count('type="AnimatedSprite2D"') == scene.count('type="SpriteFrames"') == 1
    assert '[node name="Player" type="CharacterBody2D" parent="World" groups=["player"]]' in scene
    for name, kind in (("Camera2D", "Camera2D"), ("Collider", "CollisionShape2D"), ("Sprite", "AnimatedSprite2D")):
        assert f'[node name="{name}" type="{kind}" parent="World/Player"]' in scene
    assert '[node name="Sprite" type="Sprite2D" parent="World/Player"]' not in scene
    assert f'[node name="Sprite" type="Sprite2D" parent="World/{guard.id}"]' in scene
    sprite = next(block for block in scene.split("\n\n") if 'type="AnimatedSprite2D"' in block)
    assert {'animation = &"idle"', 'autoplay = "idle"', "flip_h = true", "z_index = 3"} <= set(sprite.splitlines())
    script = re.search(r'script = ExtResource\("(\d+)"\)', sprite)[1]
    assert f'path="res://scripts/modules/player_animation.gd" id="{script}"' in scene
    assert f'extends "res://scripts/modules/{controller}.gd"' in (project / "scripts/entities/sprout.gd").read_text()
    modules = project / "scripts/modules"
    playback = (modules / "player_animation.gd").read_text()
    for module, signal in (("movement", "module_motion_changed"), ("combat", "module_attacked")):
        assert signal in json.loads((modules / f"{module}.json").read_text())["signals"]
        assert f"{signal}.emit(self" in (modules / f"{module}.gd").read_text()
        assert f'bus.connect(&"{signal}"' in playback
    assert 'play(&"attack")' in playback and 'animation_finished.connect(_resume_motion)' in playback
    assert '&"walk" if moving and sprite_frames.has_animation(&"walk") else &"idle"' in playback
    assert 'if animation != &"attack":' in playback and 'play(_locomotion)' in playback


@pytest.mark.parametrize("names", [("idle",), ("idle", "attack"), ("walk",), ("attack",)])
def test_partial_clips_keep_a_resting_pose(player_animation_ir, names):
    entry, = player_animation_ir.asset_manifest
    entry.clips = {name: entry.clips[name] for name in names}
    _, scene = build(player_animation_ir)
    clips = animations(scene)
    assert set(clips) == {"idle", *names}
    if "idle" not in names:
        rid = re.search(r'path="res://assets/player.png" id="(\d+)"', scene)[1]
        assert clips["idle"]["frames"] == [{"duration": 1.0, "texture": f"Ext:{rid}"}]
    for name in ("idle", "walk", "attack"):
        assert (f"res://assets/player_{name}.png" in scene) == (name in names)


def test_legacy_slot_sends_clips_to_the_existing_controller(player_animation_ir):
    hero, _ = player_animation_ir.entities
    slot = EntityRequest(id="player", type="player", components={"sprite": hero.components.sprite})
    hero.components.sprite = None
    player_animation_ir.entities.insert(0, slot)
    player_animation_ir.asset_manifest[0].entity_id = slot.id
    _, scene = build(player_animation_ir)
    placeholder = next(block for block in scene.split("\n\n") if 'metadata/entity_id = "player"' in block)
    assert 'type="Sprite2D"' in placeholder and "texture =" not in placeholder
    assert '[node name="Sprite" type="AnimatedSprite2D" parent="World/sprout"]' in scene
    assert '[node name="Collider" type="CollisionShape2D" parent="World/sprout"]' in scene
    assert '[node name="Camera2D" type="Camera2D" parent="World/sprout"]' in scene


def test_rebuild_ignores_stale_atlases_for_static_player(player_animation_ir):
    build(player_animation_ir)
    player_animation_ir.asset_manifest[0].clips.clear()
    project, scene = build(player_animation_ir)
    assert not (project / "data/player_animations.json").exists()
    assert all(s not in scene for s in ("SpriteFrames", "AnimatedSprite2D", "AtlasTexture", "player_animation.gd"))
    rid = re.search(r'path="res://assets/player.png" id="(\d+)"', scene)[1]
    assert ('[node name="Sprite" type="Sprite2D" parent="World/Player"]\n'
            f'texture = ExtResource("{rid}")') in scene
