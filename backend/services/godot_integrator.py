"""
GodotIntegrator — ЭТАП 3: сборщик проекта Godot 4.3 из Game IR и ассетов.

Архитектура "шаблон + контент":
- Шаблон (godot_core/) — неизменяемая база: контроллеры, камера, UI,
  система квестов, аудио-менеджер. Интегратор НЕ переписывает движок.
- Контент генерируется из Game IR: уровни, NPC, диалоги, квесты, ассеты.

Интегратор:
1. Копирует immutable core (godot_core) в workspace/{game_id}/godot_project
2. Копирует ассеты (спрайты .png, SFX .wav, BGM .ogg) в res://assets/
3. Генерирует пакеты диалогов и квестов, таблицу переводов и данные сущностей
4. Генерирует сцены уровней (.tscn, текстовый формат Godot 4.x)
5. Генерирует per-entity скрипты (.gd) и регистрирует их в scene_groups.gd
6. Регистрирует AudioManager autoload и обновляет project.godot

Всё это детерминированный Python-код (f-string шаблоны), а не LLM.
"""

import json
import re
import shutil
from collections.abc import Callable, Iterator
from itertools import cycle
from pathlib import Path
from typing import Dict, List, Optional

from backend.core import paths
from backend.schemas.agent_schemas import EntityRequest, GameIR
from backend.services.locale_output import check_runtime_table, write_runtime_table

# LevelLayout rooms, spawn points and entity positions share the same tile grid.
TILE_SIZE = 32

# Неэкранированные идентификаторы узлов допустимы только из [A-Za-z0-9_],
# узел не может называться одним из служебных имён базового шаблона.
_RESERVED_NODE_NAMES = {"MainLevel", "Player", "World", "UI", "Modules"}


def _sanitize_node_name(raw: str, prefix: str = "e") -> str:
    """Превращает произвольный ID сущности в валидное имя узла Godot."""
    name = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    if not name or not (name[0].isalpha() or name[0] == "_"):
        name = f"{prefix}_{name}"
    if name in _RESERVED_NODE_NAMES:
        name = f"{prefix}_{name}"
    return name[:80]


class GodotIntegrator:
    """Собирает проект Godot 4.3 из Game IR и сгенерированных ассетов.

    Работает по принципу: immutable core + generated content.
    """

    def __init__(self, game_id: str, game_ir: GameIR):
        self.game_id = game_id
        self.ir = game_ir
        # Canonical layout (backend/core/paths.py): {workspace_root}/{game_id}/godot_project
        self.workspace_root = paths.project_workspace(game_id)
        self.godot_core_path = paths.template_path()
        self.output_path = paths.godot_project_path(game_id)

        # id AudioRequest -> путь к файлу спрайта/audio внутри проекта (res://...)
        self.sprite_map: Dict[str, str] = {}   # entity sprite stem -> res path
        self._sprite_by_asset: Dict[str, str] = {}
        self._asset_by_entity: Dict[str, str] = {}
        self._audio_paths: dict[str, str] = {}
        self.bgm_files: List[str] = []         # имена .ogg файлов
        self.sfx_files: List[str] = []         # имена .wav файлов

        # Sanitized names are shared by scene nodes and their script filenames.
        self._entity_names: dict[str, str] = {}
        used = {"Rooms", "Spawns", "Camera2D"}
        for entity in self.ir.entities:
            base = _sanitize_node_name(entity.id)
            name = base
            suffix = 2
            while name in used:
                name = f"{base}_{suffix}"
                suffix += 1
            used.add(name)
            self._entity_names[entity.id] = name

    @staticmethod
    def _resolve_godot_core_path() -> Path:
        """Immutable шаблон godot_core — единый источник пути (Phase 4).

        Использует ``backend.core.paths.template_path()`` (настраивается через
        ``GODOT_CORE_PATH``); метод оставлен для обратной совместимости.
        """
        return paths.template_path()

    # ------------------------------------------------------------------
    # Структура папок
    # ------------------------------------------------------------------
    def _create_directory_structure(self):
        """Создаёт структуру папок проекта Godot."""
        dirs = [
            self.output_path / "assets" / "sprites",
            self.output_path / "assets" / "audio",
            self.output_path / "assets" / "music",
            self.output_path / "scenes" / "levels",
            self.output_path / "scenes" / "entities",
            self.output_path / "scripts" / "entities",
            self.output_path / "scripts" / "systems",
            self.output_path / "data" / "dialogues",
            self.output_path / "data" / "quests",
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Точка входа
    # ------------------------------------------------------------------
    def integrate(self) -> str:
        """Главный метод: собирает весь проект.

        Возвращает путь к готовому проекту Godot.
        """
        print(f"🔧 Starting Godot integration for game: {self.game_id}")
        check_runtime_table(self.output_path, self.ir.localization_table)
        self._create_directory_structure()

        # 1. Копируем immutable core
        self._copy_godot_core()

        # 2. Копируем ассеты (спрайты, звук)
        self._copy_assets()

        # 3. Генерируем данные (квесты, диалоги, entities)
        self._generate_data_files()

        # 4. Генерируем сцены уровней
        self._generate_level_scenes()

        # 5. Генерируем скрипты для специфичной логики
        self._generate_custom_scripts()

        # 6. Обновляем project.godot
        self._update_project_settings()

        print(f"✅ Godot project assembled at: {self.output_path}")
        return str(self.output_path)

    # ------------------------------------------------------------------
    # Шаг 1: immutable core
    # ------------------------------------------------------------------
    def _copy_godot_core(self):
        """Копирует immutable core (шаблон) в output."""
        if not self.godot_core_path.exists():
            raise FileNotFoundError(
                f"Godot core template not found at {self.godot_core_path}"
            )

        # Копируем всё, кроме .import файлов (Godot сгенерирует их сам)
        for item in self.godot_core_path.iterdir():
            dest = self.output_path / item.name
            if item.is_dir():
                shutil.copytree(
                    item, dest, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.import", "__pycache__"),
                )
            else:
                shutil.copy2(item, dest)

    # ------------------------------------------------------------------
    # Шаг 2: ассеты
    # ------------------------------------------------------------------
    def _find_assets_root(self) -> Path:
        """Определяет корень ассетов: canonical staging dir
        {workspace_root}/{game_id}/assets (см. backend/core/paths.py и
        эндпоинт /generate-audio, который пишет туда же)."""
        return paths.staging_assets_path(self.game_id)

    def _copy_assets(self):
        """Копирует ассеты из workspace (или MinIO-кэша) в проект Godot."""
        assets_src = self._find_assets_root()

        # Спрайты (.png)
        sprites_src = assets_src / "sprites"
        if sprites_src.exists():
            for file in sorted(sprites_src.glob("*.png")):
                dest = self.output_path / "assets" / "sprites" / file.name
                shutil.copy2(file, dest)
                self.sprite_map[file.stem] = f"res://assets/sprites/{file.name}"

        # Sprites may already be in the project, or staged at their manifest path.
        for entry in self.ir.asset_manifest:
            if entry.kind != "sprite":
                continue
            if entry.entity_id:
                self._asset_by_entity.setdefault(entry.entity_id, entry.id)
            path = self._copy_manifest_resource(entry.path, assets_src)
            if path:
                self._sprite_by_asset[entry.id] = path

        # Звуковые эффекты (.wav) — Godot предпочитает WAV для коротких SFX
        for audio_dir in (assets_src / "audio", assets_src / "sfx"):
            if audio_dir.exists():
                for file in sorted(audio_dir.glob("*.wav")):
                    dest = self.output_path / "assets" / "audio" / file.name
                    shutil.copy2(file, dest)
                    self.sfx_files.append(file.name)

        # Музыка (.ogg) — Godot предпочитает OGG для BGM
        for music_dir in (assets_src / "audio", assets_src / "music", assets_src / "bgm"):
            if music_dir.exists():
                for file in sorted(music_dir.glob("*.ogg")):
                    dest = self.output_path / "assets" / "music" / file.name
                    shutil.copy2(file, dest)
                    self.bgm_files.append(file.name)

        for request in self.ir.audio_requests:
            folder, extension = ("music", "ogg") if request.type == "bgm" else ("audio", "wav")
            filename = f"{request.id}.{extension}"
            if Path(filename).name == filename and (self.output_path / "assets" / folder / filename).is_file():
                self._audio_paths[request.id] = f"res://assets/{folder}/{filename}"
        for entry in self.ir.asset_manifest:
            if entry.kind in ("audio", "music") and Path(entry.path).suffix.lower() in (".wav", ".ogg", ".mp3"):
                path = self._copy_manifest_resource(entry.path, assets_src)
                if path:
                    self._audio_paths[entry.audio_request_id or entry.id] = path

        print(
            f"📦 Assets copied: {len(self.sprite_map)} sprites, "
            f"{len(self.sfx_files)} sfx, {len(self.bgm_files)} bgm"
        )

    def _copy_manifest_resource(self, path: str, staging: Path) -> Optional[str]:
        if not path.startswith(("res://", "assets/")):
            return None
        relative = Path(path.removeprefix("res://"))
        if relative.is_absolute() or ".." in relative.parts:
            return None
        dest = self.output_path / relative
        if not dest.resolve().is_relative_to(self.output_path.resolve()):
            return None
        resource = f"res://{relative.as_posix()}"
        if self.sprite_map.get(relative.stem) == resource and dest.is_file():
            return resource
        if relative.is_relative_to("assets"):
            source = staging / relative.relative_to("assets")
            if source.resolve().is_relative_to(staging.resolve()) and source.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        return resource if dest.is_file() else None

    # ------------------------------------------------------------------
    # Шаг 3: data-файлы
    # ------------------------------------------------------------------
    def _generate_data_files(self):
        """Генерирует JSON-файлы с данными игры (квесты, диалоги, entities)."""
        data_dir = self.output_path / "data"

        for kind, records in (("quests", self.ir.quests), ("dialogues", self.ir.dialogues)):
            self._write_json(data_dir / kind / "generated.json",
                             {kind: [record.model_dump(mode="json") for record in records]})
        write_runtime_table(self.output_path, self.ir.localization_table)

        if self.ir.entities:
            entities_data = {
                "entities": [e.model_dump(mode="json") for e in self.ir.entities]
            }
            self._write_json(data_dir / "entities.json", entities_data)

        if self.ir.audio_requests:
            audio_data = {
                "audio_requests": [a.model_dump(mode="json") for a in self.ir.audio_requests]
            }
            self._write_json(data_dir / "audio.json", audio_data)

        if self.ir.level_layout is not None:
            self._write_json(
                data_dir / "level_layout.json",
                self.ir.level_layout.model_dump(mode="json"),
            )

    @staticmethod
    def _write_json(path: Path, payload: dict):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # Вспомогательные методы для сцен
    # ------------------------------------------------------------------
    def _entity_sprite(self, entity: EntityRequest) -> Optional[str]:
        """Возвращает res:// путь к спрайту сущности, если файл реально скопирован."""
        sprite = entity.components.sprite
        asset_id = (sprite and sprite.asset_id) or self._asset_by_entity.get(entity.id)
        if asset_id:
            return self._sprite_by_asset.get(asset_id)
        return self.sprite_map.get(entity.sprite or entity.id)

    def _entity_sfx_paths(self, entity: EntityRequest) -> List[str]:
        """Res-пути к wav-эффектам, привязанным к сущности через sfx_ids."""
        paths = []
        for sfx_id in entity.sfx_ids:
            fname = f"{sfx_id}.wav"
            if sfx_id in self._audio_paths:
                paths.append(self._audio_paths[sfx_id])
            elif fname in self.sfx_files:
                paths.append(f"res://assets/audio/{fname}")
        return paths

    @staticmethod
    def _interaction_config(entity: EntityRequest) -> dict:
        config = entity.components.model_dump(include={"interactable", "quest_giver"}, exclude_none=True)
        if entity.dialogue_id and "interactable" not in config:
            config["interactable"] = {"trigger": "interact", "dialogue_id": entity.dialogue_id}
        return config

    # ------------------------------------------------------------------
    # Шаг 4: сцена уровня (.tscn)
    # ------------------------------------------------------------------
    def _generate_level_scenes(self):
        """Генерирует .tscn файлы для уровней."""
        level_scene = self._create_level_tscn()
        out = self.output_path / "scenes" / "levels" / "main_level.tscn"
        with open(out, "w", encoding="utf-8") as f:
            f.write(level_scene)

    def _layout_nodes(self) -> list[str]:
        layout = self.ir.level_layout
        if layout is None:
            return []

        nodes = ['[node name="Rooms" type="Node2D" parent="World"]']
        for index, room in enumerate(layout.rooms):
            room_id = room.id or f"room_{index}"
            width, height = room.width * TILE_SIZE, room.height * TILE_SIZE
            nodes.append(
                f'[node name="Room{index}" type="Polygon2D" parent="World/Rooms"]\n'
                f'position = Vector2({room.x * TILE_SIZE}, {room.y * TILE_SIZE})\n'
                f'polygon = PackedVector2Array(0, 0, {width}, 0, {width}, {height}, 0, {height})\n'
                'z_index = -1\ncolor = Color(0.18, 0.2, 0.22, 1)\n'
                f'metadata/room_id = {json.dumps(room_id, ensure_ascii=False)}\n'
                f'metadata/room_type = {json.dumps(room.room_type, ensure_ascii=False)}'
            )
            for marker, target_id in (("StartPoint", layout.start_room), ("EndPoint", layout.end_room)):
                if room_id == target_id:
                    nodes.append(
                        f'[node name="{marker}" type="Marker2D" parent="World/Rooms/Room{index}"]\n'
                        f'position = Vector2({width / 2}, {height / 2})'
                    )
        nodes.append('[node name="Spawns" type="Node2D" parent="World"]')
        for kind, points in (("enemy", layout.enemy_spawn_points), ("item", layout.item_spawn_points)):
            for index, (x, y) in enumerate(points):
                nodes.append(
                    f'[node name="{kind}_{index}" type="Marker2D" parent="World/Spawns" groups=["{kind}_spawn"]]\n'
                    f'position = Vector2({x * TILE_SIZE}, {y * TILE_SIZE})'
                )
        return nodes

    def _positioned_entities(self) -> Iterator[tuple[EntityRequest, float, float]]:
        """Convert layout coordinates once, retaining pixel positions in layout-free IR."""
        layout = self.ir.level_layout
        scale = TILE_SIZE if layout else 1
        default_x = default_y = 100  # Historical pixel fallback for layout-free projects.
        spawns = {}
        if layout:
            if layout.rooms:
                start = next(
                    (room for i, room in enumerate(layout.rooms) if (room.id or f"room_{i}") == layout.start_room),
                    layout.rooms[0],
                )
                default_x = (start.x + start.width // 2) * scale
                default_y = (start.y + start.height // 2) * scale
            spawns = {"enemy": cycle(layout.enemy_spawn_points), "item": cycle(layout.item_spawn_points)}

        for entity in self.ir.entities:
            x, y = entity.position_x, entity.position_y
            fallback_x, fallback_y = default_x, default_y
            if (x is None or y is None) and entity.type in spawns:
                point = next(spawns[entity.type], None)
                if point is not None:
                    fallback_x, fallback_y = point[0] * scale, point[1] * scale
            px = x * scale if x is not None else fallback_x
            py = y * scale if y is not None else fallback_y
            yield entity, px, py

    def _create_level_tscn(self) -> str:
        """Build the main scene with its resources declared before the nodes."""
        resources: dict[tuple[str, str], str] = {}
        shapes: dict[str, str] = {}

        def ext(res_type: str, path: str) -> str:
            key = res_type, path
            resource_id = resources.setdefault(key, str(len(resources) + 1))
            return f'ExtResource("{resource_id}")'

        nodes = ['[node name="MainLevel" type="Node2D"]']
        bg = self.sprite_map.get("background")
        if bg:
            nodes.append(
                '[node name="Background" type="Sprite2D" parent="."]\nz_index = -10\n'
                f'texture = {ext("Texture2D", bg)}'
            )
        if self.ir.dialogues:
            ui = ext("PackedScene", "res://scenes/modules/dialogue_ui.tscn")
            nodes.append(f'[node name="DialogueUI" parent="." instance={ui}]')
        if self.ir.quests:
            nodes.append('[node name="QuestRuntime" type="Node" parent="."]\n'
                         f'script = {ext("Script", "res://scripts/modules/quest_runtime.gd")}')
        nodes.extend(self._audio_map_nodes(ext, shapes))
        nodes.append('[node name="World" type="Node2D" parent="."]')
        nodes.extend(self._layout_nodes())

        player = next((e for e in self.ir.entities if e.type == "player"), None)
        camera_actor = None
        for entity, x, y in self._positioned_entities():
            safe_id = self._entity_names[entity.id]
            name = "Player" if entity is player else safe_id
            group = f' groups=["{entity.type}"]' if entity.type in ("enemy", "player") else ""
            components = entity.components
            body = components.movement is not None or components.combat is not None
            if entity.type == "player" and body and camera_actor is None:
                camera_actor = name
            node_type = "CharacterBody2D" if body else "Sprite2D"
            props = [f'[node name="{name}" type="{node_type}" parent="World"{group}]']
            script = ext("Script", f"res://scripts/entities/{safe_id}.gd")
            props.extend([
                f'script = {script}',
                f'position = Vector2({x}, {y})',
                f'metadata/entity_id = {json.dumps(entity.id, ensure_ascii=False)}',
                f'metadata/entity_type = "{entity.type}"',
            ])
            if body:
                nodes.append("\n".join(props))
                shapes["ActorShape"] = '[sub_resource type="CircleShape2D" id="ActorShape"]\nradius = 8.0'
                nodes.append(f'[node name="Collider" type="CollisionShape2D" parent="World/{name}"]\n'
                             'shape = SubResource("ActorShape")')
                props = [f'[node name="Sprite" type="Sprite2D" parent="World/{name}"]']
            texture = self._entity_sprite(entity)
            if texture:
                props.append(f'texture = {ext("Texture2D", texture)}')
            sprite = entity.components.sprite
            if sprite:
                props.extend([f'flip_h = {str(sprite.flip_h).lower()}', f'z_index = {sprite.z_index}'])
            nodes.append("\n".join(props))
            if self._interaction_config(entity):
                nodes.append(f'[node name="Interaction" type="Area2D" parent="World/{name}"]\n'
                             f'script = {ext("Script", "res://scripts/modules/interactable.gd")}')
            for index, path in enumerate(self._entity_sfx_paths(entity)):
                nodes.append(
                    f'[node name="Sfx{index}" type="AudioStreamPlayer2D" parent="World/{name}"]\n'
                    f'stream = {ext("AudioStream", path)}\nbus = &"SFX"'
                )

        camera = self.ir.camera
        parent = f"World/{camera_actor or 'Player'}" if player is not None else "World"
        nodes.append(
            f'[node name="Camera2D" type="Camera2D" parent="{parent}"]\n'
            f'script = {ext("Script", "res://scripts/systems/level_camera.gd")}\n'
            f'zoom = Vector2({camera.zoom}, {camera.zoom})\n'
            f'mode = "{camera.mode}"\n'
            f'follow_smoothing = {camera.follow_smoothing}\n'
            f'deadzone_px = {camera.deadzone_px}'
        )
        declarations = [
            f'[ext_resource type="{kind}" path={json.dumps(path, ensure_ascii=False)} id="{rid}"]'
            for (kind, path), rid in resources.items()
        ]
        declarations.extend(shapes.values())
        return (f'[gd_scene load_steps={len(declarations) + 1} format=3]\n\n'
                + "\n".join(declarations) + "\n\n" + "\n\n".join(nodes) + "\n")

    def _audio_map_nodes(self, ext: Callable[[str, str], str], shapes: dict[str, str]) -> list[str]:
        audio = self.ir.audio_map
        if not (audio.zones or audio.ambient):
            return []
        nodes = ['[node name="AudioMap" type="Node" parent="."]\n'
                 f'script = {ext("Script", "res://scripts/modules/audio_map.gd")}\n'
                 f'metadata/ambient = {json.dumps(audio.ambient, ensure_ascii=False)}',
                 '[node name="Tracks" type="Node" parent="AudioMap"]',
                 '[node name="Zones" type="Node2D" parent="AudioMap"]']
        used_tracks = set(audio.ambient)
        for index, zone in enumerate(audio.zones):
            x, y, width, height = zone.rect  # AudioMapZone.rect is in pixels.
            shape = f"ZoneShape{index}"
            shapes[shape] = (f'[sub_resource type="RectangleShape2D" id="{shape}"]\n'
                             f'size = Vector2({width}, {height})')
            nodes.append(f'[node name="Zone{index}" type="Area2D" parent="AudioMap/Zones"]\n'
                         f'position = Vector2({x + width / 2}, {y + height / 2})\n'
                         'collision_layer = 0\n'
                         f'metadata/zone_id = {json.dumps(zone.id, ensure_ascii=False)}\n'
                         f'metadata/bgm_id = {json.dumps(zone.bgm_id or "", ensure_ascii=False)}\n'
                         f'metadata/sfx_ids = {json.dumps(zone.sfx_ids, ensure_ascii=False)}')
            nodes.append(f'[node name="Collider" type="CollisionShape2D" parent="AudioMap/Zones/Zone{index}"]\n'
                         f'shape = SubResource("{shape}")')
            used_tracks.update(zone.sfx_ids)
            if zone.bgm_id:
                used_tracks.add(zone.bgm_id)
        for index, request in enumerate(self.ir.audio_requests):
            if request.id not in used_tracks:
                continue
            bus = "Music" if request.type == "bgm" else "SFX"
            track = [f'[node name="Track{index}" type="AudioStreamPlayer" parent="AudioMap/Tracks"]',
                     f'bus = &"{bus}"', f'metadata/audio_id = {json.dumps(request.id, ensure_ascii=False)}',
                     f'metadata/loop = {str(request.loop).lower()}']
            path = self._audio_paths.get(request.id)
            if path:
                track.append(f'stream = {ext("AudioStream", path)}')
            nodes.append("\n".join(track))
        return nodes

    # ------------------------------------------------------------------
    # Шаг 5: скрипты
    # ------------------------------------------------------------------
    def _generate_custom_scripts(self):
        """Генерирует .gd скрипты для специфичной логики."""
        # Level Manager (загрузка данных, инициализация)
        level_mgr_script = self._create_level_manager_gd()
        with open(self.output_path / "scripts" / "systems" / "level_manager.gd",
                  "w", encoding="utf-8") as f:
            f.write(level_mgr_script)

        (self.output_path / "scripts/systems/level_camera.gd").write_text(
            self._create_level_camera_gd(), encoding="utf-8"
        )

        # Per-entity скрипты (диалоги, SFX)
        for entity in self.ir.entities:
            safe_id = self._entity_names[entity.id]
            script = self._create_entity_script_gd(entity)
            with open(self.output_path / "scripts" / "entities" / f"{safe_id}.gd",
                      "w", encoding="utf-8") as f:
                f.write(script)

        # Audio Manager (подключение сгенерированной музыки/звуков)
        if self.ir.audio_requests or self.bgm_files or self.sfx_files:
            audio_script = self._create_audio_manager_gd()
            with open(self.output_path / "scripts" / "systems" / "audio_manager.gd",
                      "w", encoding="utf-8") as f:
                f.write(audio_script)

        # Регистрация сущностей в scene_groups.gd (не переписывая движок,
        # а дополняя существующий реестр)
        self._register_entities_in_scene_groups()

    @staticmethod
    def _create_level_camera_gd() -> str:
        return '''extends Camera2D

@export var mode: String = "top_down"
@export var follow_smoothing: float = 0.1
@export var deadzone_px: int = 48

func _ready() -> void:
    position_smoothing_enabled = follow_smoothing > 0.0
    # IR smoothing is the fraction of the remaining distance covered at 60 Hz.
    position_smoothing_speed = follow_smoothing * 60.0
    drag_horizontal_enabled = deadzone_px > 0
    # Side-view modes follow jumps immediately on the vertical axis.
    drag_vertical_enabled = drag_horizontal_enabled and mode == "top_down"
    get_viewport().size_changed.connect(_update_margins)
    _update_margins()

func _update_margins() -> void:
    var size := get_viewport_rect().size
    # Godot expresses each drag margin as a fraction of half the viewport.
    drag_left_margin = clampf(2.0 * deadzone_px / maxf(size.x, 1.0), 0.0, 1.0)
    drag_right_margin = drag_left_margin
    drag_top_margin = clampf(2.0 * deadzone_px / maxf(size.y, 1.0), 0.0, 1.0)
    drag_bottom_margin = drag_top_margin
'''

    def _create_level_manager_gd(self) -> str:
        """Генерирует GDScript для управления уровнем."""
        return '''extends Node2D
## Level manager: загружает data-файлы (quests/dialogues/entities/audio),
## сгенерированные GodotIntegrator, и инициализирует аудио-менеджер.

var quest_data: Array = []
var dialogue_data: Array = []
var entity_data: Array = []
var audio_data: Array = []

func _ready() -> void:
\tprint("[LevelManager] MainLevel loaded")
\t_load_game_data()
\t_spawn_entities()
\t_start_bgm()

func _load_game_data() -> void:
\tquest_data = _read_json_array("res://data/quests/generated.json", "quests")
\tdialogue_data = _read_json_array("res://data/dialogues/generated.json", "dialogues")
\tentity_data = _read_json_array("res://data/entities.json", "entities")
\taudio_data = _read_json_array("res://data/audio.json", "audio_requests")
\tprint("[LevelManager] quests=%d dialogues=%d entities=%d audio=%d" % [
\t\tquest_data.size(), dialogue_data.size(), entity_data.size(), audio_data.size()])

func _read_json_array(path: String, root_key: String) -> Array:
\tif not FileAccess.file_exists(path):
\t\treturn []
\tvar text := FileAccess.get_file_as_string(path)
\tvar parsed = JSON.parse_string(text)
\tif typeof(parsed) == TYPE_DICTIONARY and parsed.has(root_key):
\t\treturn parsed[root_key]
\treturn []

func _spawn_entities() -> void:
\t# Entities уже размещены интегратором как статические узлы main_level.tscn.
\t# Динамический спавн включается здесь при необходимости (например, враги из
\t# level_layout.json enemy_spawn_points).
\tpass

func _start_bgm() -> void:
\t# AudioManager регистрируется интегратором как autoload "AudioSystem"
\tvar audio_system := get_node_or_null("/root/AudioSystem")
\tif audio_system and audio_system.has_method("play_first_bgm"):
\t\taudio_system.play_first_bgm()
'''

    def _create_entity_script_gd(self, entity: EntityRequest) -> str:
        components = entity.components
        base = "Sprite2D"
        config = {"mode": self.ir.camera.mode}
        if components.movement:
            base = '"res://scripts/modules/movement.gd"'
            config.update(components.movement.model_dump())
        if components.combat:
            # Combat already extends movement. Both use the same CharacterBody2D.
            base = '"res://scripts/modules/combat.gd"'
            config.update(components.combat.model_dump())

        lines = [f"extends {base}", f"const ENTITY_ID := {json.dumps(entity.id, ensure_ascii=False)}",
                 f'const ENTITY_TYPE := "{entity.type}"']
        ready = []
        if components.movement or components.combat:
            ready.extend(["super._ready()", f"apply_ir_config({json.dumps(config, ensure_ascii=False)})"])
            if entity.type != "player" and not (entity.type == "enemy" and components.combat):
                # The inherited player controller registers itself and enables input in _ready.
                ready.extend(['remove_from_group("player")', "set_input_enabled(false)"])

        interaction = self._interaction_config(entity)
        if interaction:
            ready.append(f"$Interaction.apply_ir_config(ENTITY_ID, {json.dumps(interaction, ensure_ascii=False)})")
        sfx = self._entity_sfx_paths(entity)
        if sfx:
            ready.append('add_to_group("has_sfx")')
        if ready:
            lines.extend(["", "func _ready() -> void:", *("\t" + stmt for stmt in ready)])
        if interaction:
            lines.extend(["", "func interact(_player: Node = null) -> bool:", "\treturn $Interaction.interact()"])
        if sfx:
            lines.extend(["", "func play_sfx(index: int = 0) -> void:",
                          f"\tif index < 0 or index >= {len(sfx)}:", "\t\tindex = 0",
                          '\tvar sound := get_node("Sfx%d" % index) as AudioStreamPlayer2D', "\tsound.play()"])
        return "\n".join(lines) + "\n"

    def _create_audio_manager_gd(self) -> str:
        """Генерирует GDScript AudioManager (autoload AudioSystem).

        Управляет BGM (.ogg) и SFX (.wav), подхватывая файлы, скопированные
        интегратором в res://assets/.
        """
        tracks = {
            request.id: {"id": request.id, "path": self._audio_paths[request.id], "loop": request.loop}
            for request in self.ir.audio_requests if request.type == "bgm" and request.id in self._audio_paths
        }
        for filename in self.bgm_files:
            track_id = Path(filename).stem
            tracks.setdefault(track_id, {"id": track_id, "path": f"res://assets/music/{filename}", "loop": True})
        sfx = {Path(name).stem: f"res://assets/audio/{name}" for name in self.sfx_files}
        for request in self.ir.audio_requests:
            if request.type == "sfx" and request.id in self._audio_paths:
                sfx[request.id] = self._audio_paths[request.id]

        script = '''extends Node
## AudioSystem — автогенерированный GodotIntegrator аудио-менеджер.
## Проигрывает BGM (OGG) и предоставляет play_sfx() для SFX (WAV).

var bgm_players: Dictionary = {}
var current_bgm: String = ""
var sfx_pool: Array[AudioStreamPlayer] = []

'''
        script += f"const BGM_TRACKS := {json.dumps(list(tracks.values()), ensure_ascii=False)}\n"
        script += f"const SFX_BY_ID := {json.dumps(sfx, ensure_ascii=False)}\n"
        script += '''
func _ready() -> void:
\tfor i in range(8):
\t\tvar p := AudioStreamPlayer.new()
\t\tp.bus = "SFX"
\t\tadd_child(p)
\t\tsfx_pool.append(p)

func play_bgm(bgm_id: String) -> void:
\tstop_bgm()
\tfor track in BGM_TRACKS:
\t\tif track["id"] == bgm_id and ResourceLoader.exists(track["path"]):
\t\t\tvar stream: AudioStream = load(track["path"])
\t\t\tif track["loop"] and stream is AudioStreamOggVorbis:
\t\t\t\tstream.loop = true
\t\t\tvar player := AudioStreamPlayer.new()
\t\t\tplayer.stream = stream
\t\t\tplayer.bus = "Music"
\t\t\tplayer.volume_db = -10.0
\t\t\tadd_child(player)
\t\t\tplayer.play()
\t\t\tbgm_players[bgm_id] = player
\t\t\tcurrent_bgm = bgm_id
\t\t\tprint("[AudioSystem] Playing BGM: ", bgm_id)
\t\t\treturn
\tprint("[AudioSystem] BGM not found: ", bgm_id)

func play_first_bgm() -> void:
\tfor track in BGM_TRACKS:
\t\tplay_bgm(track["id"])
\t\treturn

func stop_bgm() -> void:
\tfor id in bgm_players.keys():
\t\tvar p = bgm_players[id]
\t\tp.stop()
\t\tp.queue_free()
\tbgm_players.clear()
\tcurrent_bgm = ""

func play_sfx(path_or_id: String) -> void:
\tvar path: String = SFX_BY_ID.get(path_or_id, path_or_id)
\tif not path.ends_with(".wav") and not path.begins_with("res://"):
\t\tpath = "res://assets/audio/" + path_or_id + ".wav"
\telif not path.begins_with("res://"):
\t\tpath = "res://assets/audio/" + path_or_id
\tif not ResourceLoader.exists(path):
\t\tprint("[AudioSystem] SFX not found: ", path)
\t\treturn
\tfor p in sfx_pool:
\t\tif not p.playing:
\t\t\tp.stream = load(path)
\t\t\tp.play()
\t\t\treturn
'''
        return script

    def _register_entities_in_scene_groups(self):
        """Дополняет scene_groups.gd ядром, регистрируя сгенерированные группы.

        Если файла нет — создаёт минимальный реестр. Это аддитивная операция:
        движок не переписывается, добавляется только блок GENERATED.
        """
        sg_path = self.output_path / "scripts" / "core" / "scene_groups.gd"
        existing = sg_path.read_text(encoding="utf-8") if sg_path.exists() else ""

        groups = {"GROUP_PLAYER": "player", "GROUP_HAS_SFX": "has_sfx"}
        for entity in self.ir.entities:
            group = _sanitize_node_name(entity.id)
            base = f"GROUP_{group.upper()}"
            name = base
            suffix = 2
            while name in groups and groups[name] != group:
                name = f"{base}_{suffix}"
                suffix += 1
            groups[name] = group

        generated_block = "# === GENERATED by GodotIntegrator (block between markers) ===\n"
        for name, group in groups.items():
            generated_block += f'const {name} := "{group}"\n'
        generated_block += "# === END GENERATED ===\n"

        marker_re = re.compile(
            r"# === GENERATED by GodotIntegrator.*# === END GENERATED ===\n?",
            re.DOTALL,
        )
        if marker_re.search(existing):
            new_content = marker_re.sub(generated_block, existing)
        elif existing.strip():
            new_content = existing.rstrip() + "\n\n" + generated_block
        else:
            new_content = "extends Node\n## Scene group registry.\n\n" + generated_block

        sg_path.write_text(new_content, encoding="utf-8")

    # ------------------------------------------------------------------
    # Шаг 6: project.godot
    # ------------------------------------------------------------------
    def _update_project_settings(self):
        """Обновляет project.godot: main scene, AudioManager autoload, аудио."""
        project_file = self.output_path / "project.godot"

        if project_file.exists():
            content = project_file.read_text(encoding="utf-8")
        else:
            content = 'config_version=5\n'

        # Главная сцена → собранный уровень (заменяем или добавляем в [application])
        main_scene_line = 'run/main_scene="res://scenes/levels/main_level.tscn"'
        if "run/main_scene=" in content:
            content = re.sub(
                r'run/main_scene=.*', main_scene_line, content, count=1
            )
        elif "[application]" in content:
            content = content.replace(
                "[application]", "[application]\n" + main_scene_line, 1
            )
        else:
            content += f"\n[application]\n{main_scene_line}\n"

        has_audio = bool(self.ir.audio_requests or self.bgm_files or self.sfx_files)
        if has_audio and "AudioSystem=" not in content:
            content = self._set_project_value(
                content, "autoload", "AudioSystem", '"*res://scripts/systems/audio_manager.gd"'
            )
        if self.ir.localization_table.entries:
            content = self._set_project_value(
                content, "autoload", "GameTranslations", '"*res://scripts/modules/localization.gd"'
            )
            fallback = json.dumps(self.ir.localization_table.default_locale, ensure_ascii=False)
            content = self._set_project_value(content, "internationalization", "locale/fallback", fallback)
        if has_audio or self.ir.audio_map.zones or self.ir.audio_map.ambient:
            content = self._set_project_value(
                content, "audio", "buses/default_bus_layout", '"res://scripts/modules/audio_buses.tres"'
            )

        project_file.write_text(content, encoding="utf-8")

    @staticmethod
    def _set_project_value(content: str, section: str, key: str, value: str) -> str:
        """Update one single-line setting, keeping Godot's multiline sections intact."""
        header = f"[{section}]"
        assignment = f"{key}={value}"
        lines = content.splitlines()
        if header not in lines:
            return f"{content.rstrip()}\n\n{header}\n{assignment}\n"
        start = lines.index(header) + 1
        for index in range(start, len(lines)):
            if lines[index].startswith("["):
                break
            if lines[index].partition("=")[0].strip() == key:
                lines[index] = assignment
                return "\n".join(lines) + "\n"
        lines.insert(start, assignment)
        return "\n".join(lines) + "\n"


# ============================================================================
# Функция для вызова из API
# ============================================================================
def integrate_godot_project(game_id: str, game_ir: GameIR) -> str:
    """Точка входа для API. Возвращает путь к готовому проекту Godot."""
    integrator = GodotIntegrator(game_id, game_ir)
    return integrator.integrate()
