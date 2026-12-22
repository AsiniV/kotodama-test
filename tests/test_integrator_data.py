"""Phase 13 checks the files the public integrator ships. No Godot import is needed."""

import json
import re
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import DialogueTreeList, GameIR, QuestGraphList
from backend.services.godot_integrator import integrate_godot_project


@pytest.fixture
def golden():
    return json.loads((Path(__file__).parent / "fixtures/golden_ir.json").read_text())


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")

    def integrate(payload, staged=()):
        for name in staged:
            asset = paths.staging_assets_path("data") / name
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_bytes(name.encode())
        project = integrate_godot_project("data", GameIR.model_validate(payload))
        return Path(project)

    return integrate


def main_scene(project):
    return (project / "scenes/levels/main_level.tscn").read_text()


def node(scene, name, parent):
    return next(block for block in scene.split("\n\n")
                if block.startswith(f'[node name="{name}" ') and f'parent="{parent}"' in block.splitlines()[0])


def resource(scene, block, prop):
    rid = re.search(rf'{prop}\s*=\s*ExtResource\("(\d+)"\)', block)[1]
    return re.search(rf'\[ext_resource type="\w+" path="([^"]+)" id="{rid}"\]', scene)[1]


def test_runtime_bundles(build, golden):
    project = build(golden)
    scene = main_scene(project)
    for kind, model in (("dialogues", DialogueTreeList), ("quests", QuestGraphList)):
        records = []
        for file in sorted((project / "data" / kind).glob("*.json")):
            bundle = model.model_validate_json(file.read_bytes())
            records.extend(bundle.model_dump(mode="json")[kind])
        assert records == golden[kind]
    ui = resource(scene, node(scene, "DialogueUI", "."), "instance")
    assert ui == "res://scenes/modules/dialogue_ui.tscn"
    assert "res://scripts/modules/dialogue_runtime.gd" in (project / ui.removeprefix("res://")).read_text()
    assert resource(scene, node(scene, "QuestRuntime", "."), "script") == "res://scripts/modules/quest_runtime.gd"


def test_actor_modules_bind_full_ir_to_physics_bodies(build, golden):
    golden["camera"]["mode"] = "platformer"
    wisp = next(e for e in golden["entities"] if e["id"] == "enemy_shadow_wisp")
    wisp["components"]["sprite"] = dict(asset_id="sprite_enemy", flip_h=True, z_index=7)
    project = build(golden, ["sprites/enemy.png", "audio/sfx_wisp_idle.wav"])
    scene = main_scene(project)
    for actor_id, module, group in (("player_hero", "movement", "player"), (wisp["id"], "combat", "enemy")):
        actor = node(scene, actor_id, "World")
        assert 'type="CharacterBody2D"' in actor and f'groups=["{group}"]' in actor
        script = (project / resource(scene, actor, "script").removeprefix("res://")).read_text()
        assert script.startswith(f'extends "res://scripts/modules/{module}.gd"')
        components = next(e["components"] for e in golden["entities"] if e["id"] == actor_id)
        config = json.loads(re.search(r'^\s*apply_ir_config\((\{.*\})\)$', script, re.M)[1])
        assert config == {"mode": "platformer", **components["movement"], **(components["combat"] or {})}
        collider = node(scene, "Collider", f"World/{actor_id}")
        shape = re.search(r'shape = SubResource\("([^"]+)"\)', collider)[1]
        assert f'[sub_resource type="CircleShape2D" id="{shape}"]' in scene
    sprite = node(scene, "Sprite", f'World/{wisp["id"]}')
    assert resource(scene, sprite, "texture") == "res://assets/sprites/enemy.png"
    assert {"flip_h = true", "z_index = 7"}.issubset(sprite.splitlines())
    sfx = node(scene, "Sfx0", f'World/{wisp["id"]}')
    assert resource(scene, sfx, "stream") == "res://assets/audio/sfx_wisp_idle.wav"
    assert 'bus = &"SFX"' in sfx
    assert 'type="Sprite2D"' in node(scene, "item_lantern", "World")


def test_interactions_bind_giver_prompt_trigger_and_dialogue(build, golden):
    # The golden givers use both components. Also exercise each one independently.
    extras = [
        {"id": "solo", "components": {"quest_giver": {"quest_ids": ["q_light_beacon"]}}},
        {"id": "pickup", "components": {"interactable": {"trigger": "pickup"}}},
        {"id": "legacy", "dialogue_id": "dlg_elder_intro"},
    ]
    golden["entities"].extend(extras)
    project = build(golden)
    scene = main_scene(project)
    for entity in golden["entities"]:
        components = entity.get("components", {})
        expected = {k: components[k] for k in ("interactable", "quest_giver") if components.get(k)}
        if entity["id"] == "legacy":
            expected = {"interactable": {"trigger": "interact", "dialogue_id": entity["dialogue_id"]}}
        if not expected:
            continue
        parent = node(scene, entity["id"], "World")
        script = (project / resource(scene, parent, "script").removeprefix("res://")).read_text()
        assert f'const ENTITY_ID := "{entity["id"]}"' in script
        config = json.loads(re.search(r'\$Interaction\.apply_ir_config\(ENTITY_ID, (.*)\)', script)[1])
        assert config == expected
        area = node(scene, "Interaction", f'World/{entity["id"]}')
        assert 'type="Area2D"' in area
        assert resource(scene, area, "script") == "res://scripts/modules/interactable.gd"


def test_audio_zones_sharing_ambient_tracks_and_buses(build, golden):
    audio = golden["audio_map"]
    audio["ambient"].append("sfx_pickup")
    golden["asset_manifest"].append(dict(id="chime", audio_request_id="sfx_pickup", kind="audio",
                                         path="res://assets/foley/chime.wav"))
    project = build(golden, ["audio/bgm_main_theme.ogg", "sfx/sfx_footstep.wav", "foley/chime.wav"])
    scene = main_scene(project)
    root = node(scene, "AudioMap", ".")
    assert resource(scene, root, "script") == "res://scripts/modules/audio_map.gd"
    assert json.loads(re.search(r"metadata/ambient = (.+)", root)[1]) == audio["ambient"]
    for i, zone in enumerate(audio["zones"]):
        area = node(scene, f"Zone{i}", "AudioMap/Zones")
        assert f'metadata/zone_id = "{zone["id"]}"' in area
        assert f'metadata/bgm_id = "{zone["bgm_id"] or ""}"' in area
        assert json.loads(re.search(r"metadata/sfx_ids = (.+)", area)[1]) == zone["sfx_ids"]
        x, y, w, h = zone["rect"]
        assert f"position = Vector2({x + w / 2}, {y + h / 2})" in area
        collider = node(scene, "Collider", f"AudioMap/Zones/Zone{i}")
        shape = re.search(r'shape = SubResource\("([^"]+)"\)', collider)[1]
        assert f'[sub_resource type="RectangleShape2D" id="{shape}"]\nsize = Vector2({w}, {h})' in scene
    for audio_id, bus, path in (("bgm_main_theme", "Music", "music/bgm_main_theme.ogg"),
                                ("sfx_footstep", "SFX", "audio/sfx_footstep.wav"),
                                ("sfx_pickup", "SFX", "foley/chime.wav")):
        track, = [block for block in scene.split("\n\n") if f'metadata/audio_id = "{audio_id}"' in block]
        assert f'bus = &"{bus}"' in track
        assert resource(scene, track, "stream") == f"res://assets/{path}"
        assert (project / "assets" / path).is_file()
    settings = (project / "project.godot").read_text()
    layout = re.search(r'buses/default_bus_layout="res://([^"]+)"', settings)[1]
    assert {'bus/1/name = &"Music"', 'bus/2/name = &"SFX"'}.issubset((project / layout).read_text().splitlines())


class TestRuntimeAudioMap:
    def test_cells_to_pixels_once_and_staged_streams(self, build, runtime_audio_ir):
        ir = runtime_audio_ir
        staged = ["audio/grove.ogg", "audio/chime.wav", "audio/tower.ogg"]
        project = build(ir.model_dump(mode="json"), staged)
        scene = main_scene(project)
        assert ir.audio_map.ambient == ["grove"]
        assert [zone.bgm_id for zone in ir.audio_map.zones] == ["grove", "tower"]
        assert "position = Vector2(2368.0, 1632.0)" in node(scene, "Player", "World")
        for i, zone in enumerate(ir.audio_map.zones):
            room = ir.level_layout.rooms[i]
            x, y, w, h = (n * 32 for n in (room.x, room.y, room.width, room.height))
            assert zone.rect == (x, y, w, h)
            assert f"position = Vector2({x}, {y})" in node(scene, f"Room{i}", "World/Rooms")
            area = node(scene, f"Zone{i}", "AudioMap/Zones")
            assert f"position = Vector2({x + w / 2}, {y + h / 2})" in area
            collider = node(scene, "Collider", f"AudioMap/Zones/Zone{i}")
            shape = re.search(r'shape = SubResource\("([^"]+)"\)', collider)[1]
            bounds = re.search(
                rf'\[sub_resource type="RectangleShape2D" id="{shape}"\]\nsize = Vector2\(([^)]+)\)', scene,
            )
            assert tuple(map(float, bounds[1].split(","))) == (w, h)
            assert f'metadata/bgm_id = "{zone.bgm_id}"' in area
            assert 'metadata/sfx_ids = ["chime"]' in area
        for source in staged:
            track, = (b for b in scene.split("\n\n") if f'metadata/audio_id = "{Path(source).stem}"' in b)
            path = resource(scene, track, "stream")
            expected = source.replace("audio/", "music/") if source.endswith(".ogg") else source
            assert path == f"res://assets/{expected}"
            assert (project / path.removeprefix("res://")).read_bytes() == source.encode()
            assert ('bus = &"Music"' if source.endswith(".ogg") else 'bus = &"SFX"') in track

    def test_interaction_is_wired_separately_from_music(self, build, runtime_audio_ir):
        project = build(runtime_audio_ir)
        scene = main_scene(project)
        area = node(scene, "Interaction", "World/bell")
        emitter = (project / resource(scene, area, "script").removeprefix("res://")).read_text()
        assert "module_interacted.emit(" in emitter
        script = resource(scene, node(scene, "AudioMap", "."), "script")
        player = (project / script.removeprefix("res://")).read_text()
        assert 'bus.connect(&"module_interacted", _on_interacted, CONNECT_DEFERRED)' in player
        event = player.split("func _on_interacted(", 1)[1].split("\nfunc ", 1)[0]
        assert 'get_meta("sfx_ids")' in event and ".play()" in event
        update = player.split("func _update_tracks()", 1)[1].split("\nfunc ", 1)[0]
        assert "sfx_ids" not in update and "id not in _active" in update
        assert "func _process(" not in player and "func _physics_process(" not in player

    @pytest.mark.parametrize("legacy", [{}, {"audio_map": {"zones": [], "ambient": []}}])
    def test_empty_map_keeps_legacy_audio_api(self, build, legacy):
        project = build(legacy, ["audio/theme.ogg"])
        assert "AudioMap" not in main_scene(project)
        assert 'AudioSystem="*res://scripts/systems/audio_manager.gd"' in (project / "project.godot").read_text()
        assert "res://assets/music/theme.ogg" in (project / "scripts/systems/audio_manager.gd").read_text()


def test_localization_available_to_tr_at_startup(build, golden):
    table = golden["localization_table"]
    table["default_locale"] = "ru"
    table["entries"]["ru"] = {"dlg_elder_intro_prompt": 'Сказать «да»,\nпоговорить'}
    project = build(golden)
    settings = (project / "project.godot").read_text()
    assert 'locale/fallback="ru"' in settings
    loader = re.search(r'GameTranslations="\*res://([^"]+)"', settings)[1]
    script = (project / loader).read_text()
    assert "TranslationServer.add_translation(translation)" in script
    data = re.search(r'FileAccess.get_file_as_string\("res://([^"]+)"\)', script)[1]
    assert json.loads((project / data).read_text()) == table


class TestLocaleOutput:
    def test_regional_table_keeps_names_and_fallback(self, build):
        table = {
            "default_locale": "pt_BR",
            "entries": {"pt_BR": {"greet": "Olá!"}, "ru-RU": {"greet": "Привет!"}},
        }
        project = build({"localization_table": table})
        assert json.loads((project / "data/localization.json").read_bytes()) == table
        assert 'locale/fallback="pt_BR"' in (project / "project.godot").read_text()

    @pytest.mark.parametrize("field", ["default_locale", "entries"])
    def test_bad_locale_leaves_previous_bundle_intact(self, build, field):
        project = build({})
        bundle = project / "data/localization.json"
        previous = bundle.read_bytes()
        table = {"default_locale": "en", "entries": {"en": {"greet": "New"}}}
        if field == "default_locale":
            table[field] = "../other"
        else:
            table[field]["../other"] = {}
        with pytest.raises(ValueError, match="(?i)invalid locale"):
            build({"localization_table": table})
        assert bundle.read_bytes() == previous

    @pytest.mark.parametrize("target", ["godot_project", "data", "localization.json"])
    def test_symlink_rejected_before_project_setup(self, build, tmp_path, target):
        project = paths.godot_project_path("data")
        outside = tmp_path / "outside"
        outside.mkdir()
        sentinel = outside / "original.json"
        sentinel.write_bytes(b"original")
        link = {"godot_project": project, "data": project / "data",
                "localization.json": project / "data/localization.json"}[target]
        link.parent.mkdir(parents=True)
        link.symlink_to(sentinel if target == "localization.json" else outside,
                        target_is_directory=target != "localization.json")

        with pytest.raises(ValueError, match="(?i)localization.*path"):
            build({"localization_table": {"entries": {"en": {"greet": "New"}}}})

        assert list(outside.iterdir()) == [sentinel]
        assert sentinel.read_bytes() == b"original"
        assert not (project / "project.godot").exists()


def test_unstaged_audio_preserves_zone_ids_without_dangling_streams(build, golden):
    project = build(golden)
    scene = main_scene(project)
    assert 'metadata/bgm_id = "bgm_main_theme"' in node(scene, "Zone0", "AudioMap/Zones")
    tracks = [block for block in scene.split("\n\n") if 'parent="AudioMap/Tracks"' in block]
    assert len(tracks) == 2
    assert all("stream =" not in track for track in tracks)
    assert '[ext_resource type="AudioStream"' not in scene


def test_rebuild_removes_old_records_and_bindings(build, golden):
    project = build(golden)
    preserved = project / "scripts/entities/handwritten.gd"
    preserved.write_text("extends Node\n")
    stale = [project / name for name in (
        "data/entities.json", "data/audio.json", "data/level_layout.json",
        "scripts/systems/audio_manager.gd", "scripts/entities/enemy_shadow_wisp.gd",
    )]
    assert all(path.is_file() for path in stale)
    project = build({})
    assert not any(path.exists() for path in stale)
    assert preserved.read_text() == "extends Node\n"
    for kind in ("dialogues", "quests"):
        assert all(json.loads(file.read_text())[kind] == [] for file in (project / "data" / kind).glob("*.json"))
    assert json.loads((project / "data/localization.json").read_text())["entries"] == {}
    scene = main_scene(project)
    assert all(name not in scene for name in ("DialogueUI", "QuestRuntime", "AudioMap", "Interaction", "enemy_shadow_wisp"))
    settings = (project / "project.godot").read_text()
    assert "GameTranslations=" not in settings and "AudioSystem=" not in settings


def test_pickup_hides_only_its_own_visual_on_consumption(build, golden):
    golden["entities"] = [
        {"id": "pearl", "type": "item", "components": {"interactable": {"trigger": "pickup"}}},
        {"id": "shell", "type": "item", "components": {"interactable": {"trigger": "interact"}}},
    ]
    project = build(golden)
    item = (project / "scripts/entities/pearl.gd").read_text()
    assert "$Interaction.module_interacted.connect(hide.unbind(1), CONNECT_ONE_SHOT)" in item
    assert "hide" not in (project / "scripts/entities/shell.gd").read_text()


def test_large_object_sprite_fits_without_scaling_trigger(build, golden):
    from PIL import Image
    image = paths.staging_assets_path("data") / "sprites" / "helm.png"
    image.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (768, 768)).save(image)
    golden["entities"].append({"id": "helm", "type": "npc", "components": {"interactable": {}}})
    scene = main_scene(build(golden))
    assert "scale =" not in node(scene, "helm", "World")
    assert "scale =" not in node(scene, "Interaction", "World/helm")
    visual = node(scene, "Sprite", "World/helm")
    assert resource(scene, visual, "texture").endswith("helm.png")
    assert "scale = Vector2(0.09375, 0.09375)" in visual


def test_local_effect_waits_for_interaction(build, golden):
    golden["entities"].append({"id": "gong", "components": {"interactable": {}}, "sfx_ids": ["sfx_pickup"]})
    project = build(golden, ["audio/sfx_pickup.wav"])
    scene = main_scene(project)
    sfx = node(scene, "Sfx0", "World/gong")
    assert 'type="AudioStreamPlayer"' in sfx and "autoplay" not in sfx
    assert resource(scene, sfx, "stream") == "res://assets/audio/sfx_pickup.wav"
    script = (project / "scripts/entities/gong.gd").read_text()
    assert "$Interaction.module_interacted.connect(play_sfx.unbind(1))" in script


def test_controlled_sprite_stays_above_large_slot_art_at_spawn(build, golden):
    from PIL import Image
    player = golden["entities"][0]
    player["components"]["movement"] = {"behavior": "player", "speed": 120}
    player["components"]["sprite"] = {"z_index": 0}
    golden["entities"].append({"id": "trinket", "type": "item", "position_x": player["position_x"],
                               "position_y": player["position_y"]})
    path = paths.staging_assets_path("data") / "sprites" / "trinket.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (512, 512)).save(path)
    scene = main_scene(build(golden))
    assert "z_index = 2" in node(scene, "Sprite", "World/Player")
    assert "scale = Vector2(0.09375, 0.09375)" in node(scene, "Sprite", "World/trinket")
