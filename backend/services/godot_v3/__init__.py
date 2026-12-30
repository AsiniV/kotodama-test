"""Metric rooms in a fresh Godot project. Only fixed, trusted files enter the candidate."""

import asyncio
import hashlib
import json
import math
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from backend.core import paths
from backend.schemas.agent_schemas import (
    AssetRecipe,
    Entity3D,
    EntityComponents3D,
    GameIRV3,
    LocalTransform3D,
    Mode3D,
    ModeGraph3D,
    Room3D,
    Vector3,
)
from backend.services import generated_policy
from backend.services.blender_dispatch import blender_version, render_box
from backend.services.blender_protocol import MAX_SECONDS
from backend.services.godot_v3 import materials, module_api, module_manifest, music, rig, sfx
from backend.services.godot_v3.geometry import Model, models_for, normalize
from backend.services.godot_v3.model_cache import ModelCache, cache_directory, read_bundle, read_file, write_bundle
from backend.services.ir_validator import validate_game_ir

OVERHEAD_YAW = 22
MAIN_SCENE = "scenes/room_3d.tscn"
SIGNAL_BUS = "scripts/core/signal_bus.gd"
INPUT_MANAGER = "scripts/core/input_manager.gd"
STATE_MACHINE = "scripts/core/state_machine.gd"
WORLD_STATE = "scripts/modules/world_state.gd"
AUDIO_BUSES = "scripts/modules/audio_buses.tres"
PROJECT = f"""config_version=5

[application]
config/name="Kotodama 3D"
config/features=PackedStringArray("4.3", "GL Compatibility")
run/main_scene="res://{MAIN_SCENE}"

[autoload]
SignalBus="*res://{SIGNAL_BUS}"
InputManager="*res://{INPUT_MANAGER}"
StateMachine="*res://{STATE_MACHINE}"
WorldState="*res://{WORLD_STATE}"

[display]
window/size/viewport_width=960
window/size/viewport_height=540

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.web="gl_compatibility"
environment/defaults/default_clear_color=Color(0.06, 0.09, 0.14, 1)
"""


def _vector(v: Vector3) -> str:
    return f"Vector3({v.x}, {v.y}, {v.z})"


def _transform(t: LocalTransform3D) -> list[str]:
    if min(t.scale.x, t.scale.y, t.scale.z) <= 0:
        raise ValueError("Godot physics requires positive scale")
    return [
        f"position = {_vector(t.position)}",
        f"rotation_degrees = {_vector(t.rotation_degrees)}",
        f"scale = {_vector(t.scale)}",
    ]


INTERACTION_SCRIPTS = {
    "Interactable": "interactable_3d.gd",
    "InteractInput": "interact_input_3d.gd",
}


class _Scene:
    def __init__(
        self, scripts: dict[str, str], player_team: str | None, rewards: bool, selection: bool, build: bool,
        courtyard: bool = False,
    ) -> None:
        self.player_team = player_team
        self.rewards = rewards
        self.selection = selection
        self.build = build
        self.builtin_hero = "BuiltinHero" in scripts
        self.pickups = "Pickup" in scripts
        self.group_order = "GroupOrder" in scripts
        self.music = "ModeMusic" in scripts
        self.courtyard = courtyard
        self.resources = [
            f'[ext_resource type="Script" path="res://scripts/modules/{file}" id="{key}"]'
            for key, file in scripts.items()
        ]
        self.packed_scenes: dict[str, str] = {}
        self.has_clips = False
        self.nodes: list[str] = []
        self.shapes: dict[tuple[str, str], int] = {}

    def node(self, name: str, kind: str, parent: str, *properties: str, player: bool = False) -> str:
        # WorldId excludes Godot's path delimiters and quotes. Prefixes separate IDs from built-in nodes.
        owner = f' parent="{parent}"' if parent else ""
        group = ' groups=["player"]' if player else ""
        self.nodes.append("\n".join([f'[node name="{name}" type="{kind}"{owner}{group}]', *properties]))
        return name if parent == "." else f"{parent}/{name}"

    def geometry(
        self,
        parent: str,
        material: str,
        size: tuple[float, float, float] | None = None,
        *,
        visible: bool = True,
        feet: bool = False,
        rock: bool = False,
    ) -> None:
        # A single physical root owns the IR transform. Both children use the same local origin and dimensions.
        if size:
            primitive = "Box"
            dimensions = f"size = Vector3{size}"
            center = size[1] / 2
        else:
            primitive = "Capsule"
            dimensions = "radius = 0.35\nheight = 1.8"
            center = 0.9
        key = dimensions, material
        if key not in self.shapes:
            index = len(self.shapes)
            self.shapes[key] = index
            # Only the builder selects paint keys. Keep the physics envelope independent of decoration.
            self.resources.append(
                f'[sub_resource type="{primitive}Mesh" id="Mesh{index}"]\n{dimensions}\n'
                f'metadata/paint = "{material}"'
            )
            self.resources.append(f'[sub_resource type="{primitive}Shape3D" id="Shape3D{index}"]\n{dimensions}')
        index = self.shapes[key]
        offset = [f"position = Vector3(0, {center}, 0)"] if feet else []
        self.node("Collision", "CollisionShape3D", parent, *offset, f'shape = SubResource("Shape3D{index}")')
        if visible:
            self.node("Visual", "MeshInstance3D", parent, *offset, f'mesh = SubResource("Mesh{index}")',
                      *(['script = ExtResource("Rock")'] if rock else []))

    def room(
        self, parent: str, room: Room3D, scale: Vector3, yaw_degrees: int = OVERHEAD_YAW, *, islands: bool = False,
    ) -> None:
        w, d, h = room.width, room.depth, room.height
        for name, position, size, material in (
            ("Floor", (0, -0.1, 0), (w, 0.2, d), "Courtyard" if self.courtyard else "Floor"),
            ("North", (0, h / 2, -(d + 0.2) / 2), (w + 0.4, h, 0.2), "Wall"),
            ("South", (0, h / 2, (d + 0.2) / 2), (w + 0.4, h, 0.2), "Glass"),
            ("West", (-(w + 0.2) / 2, h / 2, 0), (0.2, h, d), "Wall"),
            ("East", ((w + 0.2) / 2, h / 2, 0), (0.2, h, d), "Glass"),
        ):
            if islands and name == "Floor":
                continue
            body = self.node(name, "StaticBody3D", parent, f"position = Vector3{position}")
            self.geometry(body, material, size, visible=not islands)
        if islands:
            wall = self.node("Wall", "StaticBody3D", parent, f"position = Vector3(0, {h / 2}, 0)")
            self.geometry(wall, "Wall", (0.5, h, 4))

        # Orthographic framing of the projected room bounds at the candidate's 16:9 aspect ratio.
        pitch_degrees = 65 if islands else 50
        pitch, yaw = math.radians(pitch_degrees), math.radians(yaw_degrees)
        horizontal = w * math.cos(yaw) + d * math.sin(yaw)
        depth = w * math.sin(yaw) + d * math.cos(yaw)
        # Camera3D's orthographic size and clipping distances are world-space lengths.
        extent = max(scale.x, scale.y, scale.z)
        view_size = 1.15 * extent * max(horizontal * 9 / 16, depth * math.sin(pitch) + h * math.cos(pitch))
        # At isometric pitch and 45° yaw the vertical span bounds both axes at 16:9.
        iso_size = 1.15 * extent * (w + d + 2 * h) / math.sqrt(6)
        distance = w + d + h
        pivot = self.node(
            "View", "Node3D", parent, f"position = Vector3(0, {h/2}, 0)",
            f"rotation_degrees = Vector3(-{pitch_degrees}, {yaw_degrees}, 0)",
        )
        self.node(
            "Camera3D",
            "Camera3D",
            pivot,
            "current = true",
            "projection = 1",
            f"size = {view_size}",
            f"metadata/isometric_size = {iso_size}",
            f"position = Vector3(0, 0, {distance})",
            f"far = {distance * 2 * extent}",
        )
        self.node(
            "Sun",
            "DirectionalLight3D",
            parent,
            "rotation_degrees = Vector3(-60, -32, 0)",
            "shadow_enabled = true",
        )
        self.node(
            "Fill", "DirectionalLight3D", parent, "rotation_degrees = Vector3(-25, 115, 0)"
        )

    def model_geometry(self, parent: str, model: Model, visible: bool, animated: bool) -> None:
        recipe = model.recipe
        key = f"Model{len(self.resources)}"
        kind, dimensions, offset = model.collision()
        yaw = f"rotation_degrees = Vector3(0, {recipe.rotation_degrees.y}, 0)"
        self.resources.append(f'[sub_resource type="{kind}" id="{key}"]\n{dimensions}')
        self.node("Collision", "CollisionShape3D", parent, f"position = Vector3{offset}", yaw,
                  f'shape = SubResource("{key}")')
        if visible:
            if model.resource_id not in self.packed_scenes:
                self.packed_scenes[model.resource_id] = key
                self.resources.append(
                    f'[ext_resource type="PackedScene" path="res://{model.glb_path}" id="{key}"]'
                )
            key = self.packed_scenes[model.resource_id]
            script = "Rig" if animated else "Model"
            if animated and not self.has_clips:
                self.resources.append(f'[ext_resource type="AnimationLibrary" path="res://{rig.LIBRARY}" id="Clips"]')
                self.has_clips = True
            self.node("Visual", "Node3D", parent, yaw, f'script = ExtResource("{script}")',
                      *(['clips = ExtResource("Clips")'] if animated else []),
                      f'source = ExtResource("{key}")', f"dimensions = Vector3{model.size}",
                      f"parts = {json.dumps(model.parts)}", f"materials = {json.dumps(model.materials)}")
            if animated:
                self.node("ClipControl", "Node", parent, 'script = ExtResource("ClipControl")')

    def entity(
        self, entity: Entity3D, body: str, parent: str, *, player: bool = False, action: str = "",
        model: Model | None = None, rock: bool = False,
    ) -> str:
        kind = {"actor": "CharacterBody3D", "static": "StaticBody3D", "rigid": "RigidBody3D",
                "trigger": "Area3D", "entry": "Marker3D"}
        if model and model.recipe.shape == "door":
            kind["static"] = "AnimatableBody3D"
        brain = entity.components.brain
        combat = entity.components.combat
        path = self.node(
            "Player" if player else f"Entity_{entity.entity_id}",
            kind[body],
            parent,
            *_transform(entity.transform),
            *(["freeze = true"] if self.pickups and body == "rigid" else []),
            f'metadata/entity_id = "{entity.entity_id}"',
            *([f'metadata/team = "{combat.team}"'] if combat else []),
            *([f'metadata/brain = "{brain}"'] if brain else []),
            *(['script = ExtResource("Walk")'] if player or brain else []),
            # Layer 2 separates removable solids from the room during candidate bakes.
            *(["collision_mask = 3"] if self.build and body == "actor" else []),
            player=player,
        )
        if brain:
            self.node("Navigator", "NavigationAgent3D", path, 'script = ExtResource("Brain")')
        if player and self.builtin_hero:
            self.geometry(path, "Player", None, feet=True, visible=False)
            self.resources.append(f'[ext_resource type="AnimationLibrary" path="res://{rig.LIBRARY}" id="Clips"]')
            self.node("Visual", "Node3D", path, 'script = ExtResource("BuiltinHero")', 'clips = ExtResource("Clips")')
            self.node("ActionClips", "Node", path, 'script = ExtResource("ClipControl")', "confirmed_only = true")
        elif model:
            self.model_geometry(path, model, entity.components.visible, player or bool(brain))
        elif body != "entry":
            material = "Static" if body == "rigid" else body.title()
            if combat and combat.team == self.player_team:
                material = "Ally"
            elif body == "trigger" and self.selection:
                material = "Pad"
            elif body == "static" and (action or entity.components.interactable):
                material = "Station"
            elif body == "actor" and not combat:
                material = "Neutral"
            self.geometry(
                path,
                "Player" if player else material,
                None if body == "actor" else (1, 1, 1),
                feet=True,
                visible=entity.components.visible,
                rock=rock,
            )
        if combat:
            self.node(
                "Combat",
                "Label3D",
                path,
                'script = ExtResource("Combat")',
                # The top camera hides overhead stats, which would cover the projected capsule.
                *(["layers = 2", "compact = true"] if self.selection else []),
                # Keep the gold player's HP below the feet, clear of the crew's overhead names.
                *(["offset = Vector2(0, -28)", "no_depth_test = true"] if player and self.selection
                  else ["position = Vector3(0, 2.38, 0)"]),
                "billboard = 1",
                "font_size = 26",
                "pixel_size = 0.012",
                "outline_size = 10",
                f"visible = {str(entity.components.visible).lower()}",
            )
            if melee := combat.melee:
                shape = f"Melee{len(self.resources)}"
                self.resources.append(f'[sub_resource type="SphereShape3D" id="{shape}"]\nradius = {melee.radius}')
                area = self.node("Melee", "Area3D", path, "collision_layer = 0", "monitorable = false")
                self.node("Collision", "CollisionShape3D", area, f'shape = SubResource("{shape}")')
        elif action in ("cook", "serve") or (action == "exchange" and self.rewards):
            self.node(
                "Nameplate",
                "Label3D",
                path,
                f'text = "{entity.entity_id}"',
                f"position = Vector3(0, {2.35 if body == 'actor' else 1.55}, 0)",
                "billboard = 1",
                "font_size = 30",
                "pixel_size = 0.012",
                "outline_size = 10",
            )
        if action:
            self.node(
                "Interactable",
                "Area3D",
                path,
                'script = ExtResource("Interactable")',
                f'action = "{action}"',
                "radius = 1.5",
            )
        elif interaction := entity.components.interactable:
            self.node(
                "Interactable",
                "Area3D",
                path,
                'script = ExtResource("Interactable")',
                f"radius = {interaction.radius}",
                f'action = "{interaction.action}"',
                f'token_id = "{interaction.token_id}"',
                f"one_shot = {str(interaction.one_shot).lower()}",
            )
        return path

    def hud(self, *, tokens: bool, modes: bool, inventory: bool, order: bool, combined: bool) -> None:
        layer = self.node("HUD", "CanvasLayer", ".")
        if self.selection:
            pointers = {"Selection": "Build" if self.build else "Selection"}
            if combined:
                pointers = {"Selection": "Selection", "Construction": "Build"}
            for name, script in pointers.items():
                self.node(
                    name, "Control", layer, f'script = ExtResource("{script}")',
                    "visible = false", "mouse_filter = 2", "anchor_right = 1.0", "anchor_bottom = 1.0",
                )
            self.resources.append(
                '[sub_resource type="StyleBoxFlat" id="ModeBar"]\n'
                "bg_color = Color(0.035, 0.075, 0.12, 0.96)\n"
                "content_margin_left = 16.0\ncontent_margin_right = 16.0\n"
                "content_margin_top = 9.0\ncontent_margin_bottom = 9.0\n"
                "corner_radius_top_left = 8\ncorner_radius_top_right = 8\n"
                "corner_radius_bottom_left = 8\ncorner_radius_bottom_right = 8"
            )
            if self.build:
                self.node(
                    "Build", "Label", layer, "visible = false", "mouse_filter = 2",
                    "offset_left = 24.0", "offset_top = 18.0",
                    'theme_override_styles/normal = SubResource("ModeBar")',
                    "theme_override_font_sizes/font_size = 18",
                )
            if self.group_order:
                self.node(
                    "GroupOrder", "Label", layer,
                    'script = ExtResource("GroupOrder")', "visible = false", "mouse_filter = 2",
                    "offset_left = 24.0", "offset_top = 18.0",
                    'theme_override_styles/normal = SubResource("ModeBar")',
                    "theme_override_font_sizes/font_size = 16",
                )
        if modes:
            placement = (
                [
                    "anchor_top = 1.0",
                    "anchor_bottom = 1.0",
                    "offset_top = -62.0",
                    "offset_bottom = -18.0",
                    'theme_override_styles/normal = SubResource("ModeBar")',
                    "theme_override_font_sizes/font_size = 18",
                ]
                if self.selection
                else ["offset_top = 486.0", "theme_override_font_sizes/font_size = 22"]
            )
            self.node(
                "Mode",
                "Label",
                layer,
                "offset_left = 24.0",
                *placement,
                "theme_override_constants/outline_size = 5",
                "mouse_filter = 2",
            )
        if inventory:
            self.node(
                "Inventory",
                "Label",
                layer,
                'script = ExtResource("InventoryHUD")',
                "offset_left = 24.0",
                f"offset_top = {58.0 if tokens else 18.0}",
                f"offset_right = {784.0 if self.music else 936.0}",
                "autowrap_mode = 3",
                f"theme_override_font_sizes/font_size = {18 if self.rewards else 22}",
                "theme_override_colors/font_outline_color = Color(0.06, 0.09, 0.14, 1)",
                "theme_override_constants/outline_size = 6",
                "mouse_filter = 2",
            )
        if order:
            self.node(
                "Order",
                "Label",
                layer,
                'script = ExtResource("OrderHUD")',
                "offset_left = 24.0",
                "offset_right = 936.0",
                *(["anchor_top = 1.0", "anchor_bottom = 1.0", "offset_bottom = -70.0", "horizontal_alignment = 2"]
                  if combined else ["offset_bottom = 475.0"]),
                "grow_vertical = 0",
                "vertical_alignment = 2",
                "autowrap_mode = 3",
                f"theme_override_font_sizes/font_size = {18 if combined else 21}",
                "theme_override_colors/font_color = Color(1, 0.86, 0.52, 1)",
                "theme_override_constants/outline_size = 6",
                "mouse_filter = 2",
            )
        if not tokens:
            return
        self.node(
            "Tokens",
            "Label",
            layer,
            'script = ExtResource("TokenHUD")',
            "offset_left = 24.0",
            "offset_top = 18.0",
            "theme_override_font_sizes/font_size = 24",
            "theme_override_colors/font_color = Color(1, 0.84, 0.45, 1)",
            "theme_override_colors/font_outline_color = Color(0.06, 0.09, 0.14, 1)",
            "theme_override_constants/outline_size = 6",
        )

    def render(self) -> str:
        header = f"[gd_scene load_steps={len(self.resources) + 1} format=3]"
        # Godot 4.3 requires every external resource before the first sub-resource.
        resources = sorted(self.resources, key=lambda block: block.startswith("[sub_resource"))
        return "\n\n".join([header, *resources, *self.nodes]) + "\n"


def _recipe_path(asset_id: str) -> str:
    # WorldId is a single ASCII identifier. Only the builder chooses directories and extensions.
    return f"data/asset_recipes/{asset_id}.json"


async def produce_glb(
    project: Path, recipe: AssetRecipe, *, timeout: float = MAX_SECONDS, normalized: bool = False,
    cache: ModelCache | None = None,
) -> Path:
    """Explicit production step on a private v3 candidate. Planning stays unbilled and offline."""
    recipe = AssetRecipe.model_validate(recipe)
    project = project.absolute()
    source = project / _recipe_path(recipe.asset_id)
    expected = recipe.model_dump_json().encode()
    models = project / "models"
    target = models / recipe.asset_id

    def check_candidate() -> None:
        if (source.resolve() != source or not source.is_file()
                or source.stat().st_size != len(expected) or source.read_bytes() != expected):
            raise ValueError("Expected the candidate's validated asset recipe")
        if models.is_symlink() or target.exists() or target.is_symlink():
            raise ValueError("Unsafe or occupied model destination")

    check_candidate()
    model = normalize(recipe) if normalized else None

    async def render() -> tuple[dict, bytes]:
        report, data = await render_box(model.box_recipe() if model else recipe, timeout=timeout)
        if model:
            data = model.compose(data)
            if not cache:
                model.check_glb(data)
            report.update(source_sha256=report["sha256"], sha256=hashlib.sha256(data).hexdigest(),
                          size=len(data), dimensions_m=model.size, pivot_m=model.pivot, collision_owner="room")
        check_candidate()
        return report, data

    report, data = await cache.get_or_create(model, render) if cache and model else await render()
    check_candidate()  # A newer request may have replaced the recipe or won publication.
    report.update(asset_id=recipe.asset_id, owner_id=recipe.owner_id)
    models.mkdir(exist_ok=True)
    if models.resolve() != models:
        raise ValueError("Unsafe model directory")
    write_bundle(target, project.parent, report, data)
    return target


def _binding(recipe: AssetRecipe, model: Model | None) -> dict:
    binding = {"asset_id": recipe.asset_id, "slot": recipe.slot, "resource": f"res://{_recipe_path(recipe.asset_id)}"}
    if model:
        binding.update(resource_id=model.resource_id, glb=f"res://{model.glb_path}")
    return binding


def check_module_snapshot(project: Path) -> None:
    """Recheck installed packages and the bindings actually sent to the import worker."""
    root = project / module_manifest.ROOT
    world = project / "data/world_3d.json"
    if not (project / WORLD_STATE).is_file() and not (world.is_file() and root.is_dir()):
        return  # A legacy project may have its own data/modules directory.
    if not world.is_file():
        raise ValueError("Missing v3 world seed")
    seed = module_manifest.decode_object(read_file(world, 16 * 1024 * 1024))
    from backend.services.godot_v3 import module_edit

    if (project / module_edit.REGISTRY).exists():
        module_edit.verify_registry(project, seed, module_manifest.load_modules(root))
        return
    if "modules" not in seed and not root.exists():
        return
    modules = module_manifest.load_modules(root)
    if seed.get("modules") != {m.manifest.module_id: m.seed() for m in modules}:
        raise ValueError("Module inventory or manifest changed")
    for module in modules:
        for recipe in module.recipes:
            path = project / _recipe_path(recipe.asset_id)
            expected = recipe.model_dump_json().encode()
            try:
                binding = seed["entities"][recipe.owner_id]["asset"]
                if (read_file(path, len(expected)) != expected
                        or any(binding[k] != v for k, v in _binding(recipe, None).items())):
                    raise ValueError("Invalid asset binding")
            except (OSError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Changed module recipe or binding {recipe.asset_id}") from exc


def _world_seed(
    game_id: str, ir: GameIRV3, player: Entity3D, models: dict[str, Model], cues: dict[str, list[str]],
    extensions: list[module_manifest.Module],
) -> str:
    """Initial session data. Keep even the project ID out of executable resources."""
    entities = {}
    positions = {}
    # Bind credit to trusted squad actors. A stationary ally or an autonomous
    # fighter in an ordinary H18 arena cannot earn the player's loot.
    graph = _modes(ir)
    squad_modes = {m.mode_id for m in graph.modes if m.camera == "rts" and "attack" in m.allowed_actions}
    squad_zones = {edge.source.zone_id for edge in graph.transitions if edge.source.mode_id in squad_modes}
    for entity in [player, *ir.entities]:
        record: dict[str, object] = {"zone_id": entity.zone_id}
        if interaction := entity.components.interactable:
            record["interactable"] = interaction.model_dump()
        if combat := entity.components.combat:
            record["combat"] = combat.model_dump(exclude_none=True)
        if brain := entity.components.brain:
            record["brain"] = brain
            if (brain == "worker" and entity.zone_id in squad_zones
                    and combat and combat.melee and entity.components.visible):
                record["squad_member"] = True
        entities[entity.entity_id] = record
        if entity.zone_id == ir.start_zone_id:
            pos = entity.transform.position
            positions[entity.entity_id] = [pos.x, pos.y, pos.z]
    for recipe in ir.asset_recipes:
        entities[recipe.owner_id]["asset"] = _binding(recipe, models.get(recipe.owner_id))
    seed = {
        "world_id": game_id,
        "module_api": module_api.API.runtime(),
        "player_id": player.entity_id,
        "entities": entities,
        "zone_snapshot": {"zone_id": ir.start_zone_id, "positions": positions},
    }
    if extensions:
        seed["modules"] = {m.manifest.module_id: m.seed() for m in extensions}
    if cues:
        seed["sfx"] = cues
    if build := ir.build:
        room = next(z.room for z in ir.zones if z.zone_id == ir.start_zone_id)
        seed["build"] = {
            "zone_id": ir.start_zone_id,
            "object_id": build.object_id,
            "price": {build.price.resource_id: build.price.quantity},
            "half_extent": [room.width / 2, room.depth / 2],
        }
        if build.requires_defeat:
            seed["build"]["requires_defeat"] = build.requires_defeat
    if ledger := ir.ledger:
        seed["resources"] = {r.resource_id: r.kind for r in ledger.resources}
        for inventory in ledger.initial:
            entities[inventory.owner_id]["inventory"] = {r.resource_id: r.quantity for r in inventory.items}
        for rule in ledger.exchanges:
            entities[rule.entity_id]["exchange"] = {
                "source_id": rule.source_id,
                "recipient_id": rule.recipient_id,
                "price": {r.resource_id: r.quantity for r in rule.price},
                "grant": {r.resource_id: r.quantity for r in rule.grant},
            }
        if order := ledger.order:
            recipe = next(r for r in ledger.recipes if r.recipe_id == order.recipe_id)
            seed["order"] = {
                **order.model_dump(exclude={"payment"}, exclude_none=True),
                "payment": {order.payment.resource_id: order.payment.quantity},
                "ingredients": {r.resource_id: r.quantity for r in recipe.ingredients},
                "product_id": recipe.product_id,
                "duration_ms": recipe.duration_ms,
            }
            if follow := order.follow_up:
                seed["order"]["follow_up"]["payment"] = {order.payment.resource_id: follow.payment}
            if not order.worker_id:
                # The validator admits this H17 shorthand only for a single worker.
                for entity in ir.entities:
                    if entity.components.brain == "worker":
                        seed["order"]["worker_id"] = entity.entity_id
            if ledger.rewards:
                # Only the builder can bind a transaction to its prerequisite journal entry.
                rules = {}
                for reward in sorted(ledger.rewards, key=lambda r: r.rule_id):
                    source = reward.when.source_id
                    key = f"{reward.when.event}:{source}"
                    cmd = reward.then
                    rules.setdefault(key, []).append({"rule_id": reward.rule_id, **cmd.model_dump()})
                    if cmd.command == "equip":
                        entities[source]["exchange"]["requires"] = f"order:{order.order_id}:served"
                    elif cmd.command == "unlock":
                        offer = entities[cmd.exchange_id]["exchange"]
                        offer["requires"] = f"reward:{reward.rule_id}"
                        offer["loot_id"] = source
                        for other in ledger.recipes:
                            if (other.recipe_id != order.recipe_id
                                    and offer["price"] == {i.resource_id: i.quantity for i in other.ingredients}
                                    and offer["grant"] == {other.product_id: 1}):
                                offer["recipe_id"] = other.recipe_id
                                break
                seed["rewards"] = rules
    return json.dumps(seed, allow_nan=False, sort_keys=True)


def _modes(ir: GameIRV3) -> ModeGraph3D:
    if ir.mode_graph:
        return ir.mode_graph
    # Graphless rooms keep the original H04 view and direct H05/H06 controls.
    default = Mode3D(
        mode_id="default", controls="character", camera="overhead", ui="hud", allowed_actions=["move", "interact"]
    )
    return ModeGraph3D(start_mode_id=default.mode_id, modes=[default])


def _mode_data(graph: ModeGraph3D) -> str:
    routes: dict[str, dict[str, dict[str, dict]]] = {}
    for edge in graph.transitions:
        route = {
            "target": edge.target.mode_id,
            "action": edge.action or "",
            "condition": edge.model_dump()["condition"],
        }
        if edge.source.zone_id != edge.target.zone_id:
            route.update(zone=edge.target.zone_id, entry=edge.entry_point_id)
        elif edge.entry_point_id is not None:
            continue  # Same-room teleport is distinct from a position-preserving mode switch.
        zone = routes.setdefault(edge.source.zone_id, {})
        zone.setdefault(edge.source.mode_id, {})[edge.trigger_id] = route
    return json.dumps(
        {
            "start": graph.start_mode_id,
            "modes": {mode.mode_id: mode.model_dump() for mode in graph.modes},
            "routes": routes,
        },
        sort_keys=True,
    )


def _scene(
    ir: GameIRV3, player: Entity3D | None, graph: ModeGraph3D, scripts: dict[str, str], models: dict[str, Model],
    extensions: list[module_manifest.Module], zone_id: str | None = None,
) -> str:
    # Main owns the session views. A door loads only the target zone, even on the way back.
    main = zone_id is None
    zone = next(z for z in ir.zones if z.zone_id == (zone_id or ir.start_zone_id))
    zone_scripts = {"Interactable", "Combat", "Model", "Pickup", "Rock"}
    if any(e.zone_id == zone.zone_id and e.components.brain for e in ir.entities):
        zone_scripts.update(("Walk", "Brain", "Rig", "ClipControl"))
    workshop = bool(ir.build and ir.build.requires_defeat)
    scene = _Scene(
        scripts if main else {k: v for k, v in scripts.items() if k in zone_scripts},
        ir.player_combat.team if ir.player_combat else None,
        rewards=bool(ir.ledger and ir.ledger.rewards),
        selection="Selection" in scripts,
        build=ir.build is not None,
        courtyard=workshop and zone.zone_id == ir.start_zone_id,
    )
    if main:
        scene.node(
            "World",
            "Node3D",
            "",
            'script = ExtResource("Room")',
            f'player_path = NodePath("Zone_{zone.zone_id}/Player")',
        )
    # Preserve access even to temporarily locked doors. Local control switches
    # and permanently disabled transitions are not physical exits.
    exits = sorted({
        edge.trigger_id for edge in graph.transitions
        if edge.source.zone_id == zone.zone_id and edge.target.zone_id != zone.zone_id
        and edge.condition is not False
    })
    scene.node(
        f"Zone_{zone.zone_id}",
        "Node3D",
        "." if main else "",
        *_transform(zone.transform),
        f'metadata/zone_id = "{zone.zone_id}"',
        *([f"metadata/flight = {json.dumps(ir.flight.model_dump())}",
           f"metadata/respawn = {_vector(ir.spawn_transform.position)}"] if ir.flight else []),
        *([f"metadata/build_exits = {json.dumps(exits)}"] if ir.build and zone.zone_id == ir.start_zone_id else []),
    )
    parent = f"Zone_{zone.zone_id}" if main else "."
    # Align the walk camera with the courtyard grid for the continuous cafe floor.
    scene.room(parent, zone.room, zone.transform.scale, 0 if workshop or ir.flight else OVERHEAD_YAW,
               islands=ir.flight is not None)
    if ir.navigation or ir.build:
        scene.node("Walkable", "NavigationRegion3D", parent, "use_edge_connections = false")
    inferred = {edge.entry_point_id: "entry" for edge in graph.transitions if edge.entry_point_id}
    inferred.update({m.qualify(p.entity_id): "entry" for m in extensions for p in m.manifest.entry_points})
    inferred.update({edge.trigger_id: "trigger" for edge in graph.transitions})
    actions = {rule.entity_id: "exchange" for rule in ir.ledger.exchanges} if ir.ledger else {}
    if ir.ledger and (order := ir.ledger.order):
        actions.update({order.station_id: "cook", order.customer_id: "serve"})
    rocks = ir.material_profile.rocks if ir.material_profile != "ink" else {}
    for entity in ir.entities:
        if entity.zone_id == zone.zone_id:
            body = entity.components.body or inferred.get(entity.entity_id, "static")
            path = scene.entity(entity, body, parent, action=actions.get(entity.entity_id, ""),
                                model=models.get(entity.entity_id), rock=entity.entity_id in rocks)
            if ir.flight:
                # The trigger origin is the top of its solid island. No continuous floor spans the gap.
                point = entity.transform.position
                pad = scene.node(
                    f"Island_{entity.entity_id}", "StaticBody3D", parent,
                    f"position = Vector3({point.x}, {point.y - 0.4}, {point.z})",
                    f'metadata/flight_pad = "{entity.entity_id}"',
                )
                scene.geometry(pad, "Floor", (3.6, 0.8, 3.6))
            if workshop and (body == "trigger" or entity.entity_id == "gate"):
                label = entity.entity_id.split("_switch")[0]
                scene.node("Sign", "Label3D", path, f'text = "{label}"', "position = Vector3(0, 1.4, 0)",
                           "billboard = 1", "font_size = 28", "pixel_size = 0.012", "outline_size = 10")
    if not main:
        return scene.render()

    assert player is not None
    player_path = scene.entity(player, "actor", parent, player=True, model=models.get(player.entity_id))
    if "Pickup" in scripts:
        ids = {model.recipe.shape: owner for owner, model in models.items()}
        scene.node("Grip", "Node3D", player_path, 'script = ExtResource("Pickup")',
                   "position = Vector3(0.65, 0.9, 0)", f'tool_id = "{ids["tool"]}"', f'reward_id = "{ids["reward"]}"')
    if ir.navigation or ir.build:
        scene.node("Navigator", "NavigationAgent3D", player_path, 'script = ExtResource("Navigator")')
    for action, script in (("move", "WalkInput"), ("interact", "InteractInput")):
        if script in scripts and any(m.controls == "character" and action in m.allowed_actions for m in graph.modes):
            scene.node(script, "Node", player_path, f'script = ExtResource("{script}")')
    if "TokenHUD" in scripts or ir.mode_graph or ir.ledger:
        scene.hud(
            tokens="TokenHUD" in scripts,
            modes=ir.mode_graph is not None,
            inventory=ir.ledger is not None,
            order="OrderHUD" in scripts,
            combined=bool(ir.build and any("select" in m.allowed_actions for m in graph.modes)),
        )
    if "Pickup" in scripts:
        scene.node("Controls", "Label", "HUD", 'text = "WASD   Move     ·     E   Pick up"',
                   "offset_left = 24.0", "offset_top = 486.0", "theme_override_font_sizes/font_size = 22",
                   "theme_override_constants/outline_size = 5", "mouse_filter = 2")
    if scene.music:
        scene.node(
            "ModeMusic", "Button", "HUD", 'script = ExtResource("ModeMusic")', "process_mode = 3",
            "anchor_left = 1.0", "anchor_right = 1.0", "offset_left = -158.0", "offset_right = -24.0",
            "offset_top = 18.0", "offset_bottom = 54.0",
            "focus_mode = 0", "toggle_mode = true", "theme_override_font_sizes/font_size = 16",
        )
    if "Projectiles" in scripts:
        scene.node("Projectiles", "Node3D", ".", 'script = ExtResource("Projectiles")')
        scene.node("Reticle", "Label", "HUD", "visible = false", 'text = "+"', "mouse_filter = 2",
                   "anchor_left = 0.5", "anchor_right = 0.5", "anchor_top = 0.5", "anchor_bottom = 0.5",
                   "offset_left = -16", "offset_right = 16", "offset_top = -16", "offset_bottom = 16",
                   "horizontal_alignment = 1", "vertical_alignment = 1", "theme_override_font_sizes/font_size = 22",
                   "theme_override_constants/outline_size = 4")
    if "ActionSFX" in scripts:
        scene.node("FeedbackComponent", "Node2D", ".", 'script = ExtResource("FeedbackComponent")',
                   "process_mode = 3")
        scene.node("ActionSFX", "Node", ".", 'script = ExtResource("ActionSFX")')
    scene.node("GameModeManager", "Node", ".", 'script = ExtResource("GameModeManager")', "process_mode = 3")
    return scene.render()


def build_candidate(
    game_id: str, ir: GameIRV3, *, workspace_path: Path | None, modules_root: Path | None = None,
) -> Path:
    project, _, _ = _build_candidate(game_id, ir, workspace_path, normalized=False, modules_root=modules_root)
    return project


def _rig_owner(ir: GameIRV3, models: dict[str, Model]) -> str | None:
    # Bind by actor identity. H32 can share a GLB even with a stationary actor.
    if ir.player_id in models:
        return ir.player_id
    for entity in ir.entities:
        if entity.components.brain and entity.components.visible and entity.entity_id in models:
            return entity.entity_id
    return None


class DamagedModelError(ValueError):
    """Only a broken bundle may go back to model production. Never rebind an owner."""

    def __init__(self, model: Model):
        super().__init__(f"Mismatched required GLB {model.glb_path} for entity {model.recipe.owner_id}")
        self.model = model


def check_required_models(project: Path, ir: GameIRV3) -> None:
    if ir.player_clips:
        rig.check_library(project, ir.player_id)
    if not ir.asset_recipes:
        return
    models = models_for(ir)
    entities = json.loads((project / "data/world_3d.json").read_bytes())["entities"]
    if owner := _rig_owner(ir, models):
        rig.check_library(project, owner)
    checked = set()
    for recipe in ir.asset_recipes:
        model = models[recipe.owner_id]
        label = f"required GLB {model.glb_path} for entity {recipe.owner_id}"
        try:
            expected = recipe.model_dump_json().encode()
            if (read_file(project / _recipe_path(recipe.asset_id), len(expected)) != expected
                    or entities[recipe.owner_id]["asset"] != _binding(recipe, model)):
                raise ValueError("Invalid asset binding")
        except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
            raise ValueError(f"Mismatched {label}") from exc
        try:
            if model.resource_id in checked:
                continue
            report, _ = read_bundle((project / model.glb_path).parent, model)
            if report["asset_id"] != model.recipe.asset_id or report["owner_id"] != model.recipe.owner_id:
                raise ValueError("Invalid resource owner")
            checked.add(model.resource_id)
        except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
            raise DamagedModelError(model) from exc


async def build_model_candidate(
    game_id: str, ir: GameIRV3, *, workspace_path: Path | None = None, account_id: int | None = None,
    modules_root: Path | None = None,
    repair_model: Callable[[Path, Model, ModelCache], Awaitable[None]] | None = None,
) -> Path:
    """Explicit local conversion. Return a private project only after all assets are published."""
    ir = GameIRV3.model_validate(ir)
    project, models, ir = await asyncio.to_thread(
        _build_candidate, game_id, ir, workspace_path, normalized=True, modules_root=modules_root,
    )
    try:
        cache = None
        for recipe in ir.asset_recipes:
            if models[recipe.owner_id].recipe.asset_id != recipe.asset_id:
                continue
            try:
                if cache is None:
                    directory = cache_directory(project.parent.parent, game_id, account_id)
                    cache = ModelCache(directory, await blender_version())
                await produce_glb(project, recipe, normalized=True, cache=cache)
            except (ValueError, OSError, TimeoutError) as exc:
                raise ValueError(f"Required GLB {recipe.asset_id} for entity {recipe.owner_id}: "
                                 f"{str(exc) or type(exc).__name__}") from exc
        for _ in range(len(models) + 1):
            try:
                check_required_models(project, ir)
                return project
            except DamagedModelError as exc:
                if not repair_model or not cache:
                    raise
                try:
                    await repair_model(project, exc.model, cache)
                except (ValueError, OSError, TimeoutError) as failure:
                    raise ValueError(f"{exc}: {failure}") from failure
        raise ValueError("Unresolved 3D models")
    except BaseException:
        shutil.rmtree(project.parent)
        raise


def _build_candidate(
    game_id: str, ir: GameIRV3, workspace_path: Path | None, *, normalized: bool, modules_root: Path | None,
) -> tuple[Path, dict[str, Model], GameIRV3]:
    extensions = []
    if modules_root is not None:
        ir, extensions = module_manifest.compose(ir, modules_root)
    generated_policy.check(ir, final=True)
    report = validate_game_ir(ir)
    if not report.ok:
        raise ValueError(report.render())
    models = models_for(ir) if normalized else {}
    scripts = {
        "Room": "room_3d.gd",
        "Walk": "walk_3d.gd",
        "WalkInput": "walk_input_3d.gd",
        "GameModeManager": "game_mode_manager.gd",
    }
    bases = []
    if ir.material_profile != "ink":
        bases.extend(("natural_3d.gd", "natural.gdshader"))
        if rocks := ir.material_profile.rocks:
            scripts["Rock"] = "rock_3d.gd"
            if any(rock.quality == "triplanar" for rock in rocks.values()):
                bases.append("rock.gdshader")
    if ir.flight:
        bases.extend((scripts["Walk"], scripts["GameModeManager"]))
        scripts.update(Walk="flight_3d.gd", GameModeManager="flight_mode_3d.gd")
    cues = sfx.bindings(ir)
    if cues:
        scripts["FeedbackComponent"] = "feedback_3d.gd"
        scripts["ActionSFX"] = "action_sfx_3d.gd"
    if any(entity.components.interactable for entity in ir.entities):
        scripts.update(INTERACTION_SCRIPTS)
        scripts["TokenHUD"] = "token_hud.gd"
    if ir.ledger:
        if ir.ledger.exchanges or ir.ledger.order:
            scripts.update(INTERACTION_SCRIPTS)
        if ir.ledger.order:
            scripts["OrderHUD"] = "order_hud.gd"
        scripts["InventoryHUD"] = "inventory_hud.gd"
    if ir.player_combat:
        scripts["Combat"] = "combat_3d.gd"
        if ir.player_combat.projectile:
            scripts["Projectiles"] = "projectile_3d.gd"
    if ir.navigation or ir.build:
        scripts["Navigator"] = "navigation_3d.gd"
    if any(entity.components.brain for entity in ir.entities):
        scripts["Brain"] = "brain_3d.gd"
    player = Entity3D(
        entity_id=ir.player_id,
        zone_id=ir.start_zone_id,
        transform=ir.spawn_transform,
        components=EntityComponents3D(body="actor", combat=ir.player_combat),
    )
    graph = _modes(ir)
    # Bind by capability, never by a user-supplied mode/zone name.
    first_person = any(m.camera == "first_person" for m in graph.modes)
    if first_person:
        bases.append(scripts["GameModeManager"])
        scripts["GameModeManager"] = "first_person_mode_3d.gd"
    if len({"attack" in m.allowed_actions for m in graph.modes}) == 2:
        scripts["ModeMusic"] = "mode_music_3d.gd"
    if any(m.camera == "rts" for m in graph.modes):
        scripts["Selection"] = "rts_selection.gd"
        if ir.build:
            scripts["Build"] = "build_3d.gd"
        if any(m.camera == "rts" and "move" in m.allowed_actions for m in graph.modes):
            scripts["GroupOrder"] = "group_order_3d.gd"
    if ir.player_clips:
        bases.extend(("model_3d.gd", "rig_3d.gd"))
        scripts.update(BuiltinHero="builtin_hero_3d.gd", ClipControl="clip_control_3d.gd")
    if models:
        scripts["Model"] = "model_3d.gd"
        if _rig_owner(ir, models):
            scripts["Rig"] = "rig_3d.gd"
            scripts["ClipControl"] = "clip_control_3d.gd"
        pickups = {
            models[e.entity_id].recipe.shape for e in ir.entities
            if e.entity_id in models and e.components.visible and e.components.interactable
            and e.components.interactable.one_shot
        }
        if (len(ir.zones) == 1 and len(models) == 3 and pickups == {"tool", "reward"}
                and any(model.recipe.shape == "table" for model in models.values())):
            scripts["Pickup"] = "pickup_3d.gd"
    scene = _scene(ir, player, graph, scripts, models, extensions)
    targets = {edge.target.zone_id for edge in graph.transitions if edge.source.zone_id != edge.target.zone_id}
    if not isinstance(game_id, str) or not game_id:
        raise ValueError("Invalid project ID")
    if workspace_path is None and (game_id in (".", "..") or Path(game_id).name != game_id):
        raise ValueError("Invalid project ID")
    workspace = workspace_path or paths.project_workspace(game_id)
    core = paths.template_path()
    if workspace.absolute() != workspace.resolve() or workspace.resolve().is_relative_to(core):
        raise ValueError("Unsafe candidate workspace")
    workspace.mkdir(parents=True, exist_ok=True)
    candidate = Path(tempfile.mkdtemp(prefix="candidate-", dir=workspace))
    project = candidate / paths.GODOT_PROJECT_DIR_NAME
    try:
        # Never overlay an existing project or copy a tree containing generated scripts or editor caches.
        modules = Path(__file__).parent
        audio = bool(cues) or "ModeMusic" in scripts
        for source, target in (
            (core / SIGNAL_BUS, SIGNAL_BUS),
            *([(core / AUDIO_BUSES, AUDIO_BUSES)] if audio else []),
            (core / INPUT_MANAGER, INPUT_MANAGER),
            (core / STATE_MACHINE, STATE_MACHINE),
            (modules / "world_state.gd", WORLD_STATE),
            (modules / "save_3d.gd", "scripts/modules/save_3d.gd"),
            (modules / "save_adapter.gd", "scripts/modules/save_adapter.gd"),
            (modules / "extension_registry.gd", "scripts/modules/extension_registry.gd"),
            (modules / "zone_candidate.gd", "scripts/modules/zone_candidate.gd"),
            *((modules / file, f"scripts/modules/{file}") for file in (*bases, *scripts.values())),
            (modules / "style_3d.gd", "scripts/modules/style_3d.gd"),
            (modules / "ink.gdshader", "scripts/modules/ink.gdshader"),
        ):
            if source.resolve() != source or not source.is_file():
                raise ValueError(f"Missing or unsafe trusted resource: {target}")
            (project / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, project / target)
        (project / MAIN_SCENE).parent.mkdir()
        (project / MAIN_SCENE).write_text(scene, encoding="utf-8")
        for zone_id in sorted(targets):
            path = project / "scenes" / f"zone_{zone_id}.tscn"
            path.write_text(_scene(ir, player, graph, scripts, models, extensions, zone_id), encoding="utf-8")
        if "Rig" in scripts or ir.player_clips:
            (project / "models").mkdir()
            (project / rig.LIBRARY).write_bytes(rig.library())
        if cues:
            sfx.render(project, cues)
        if "ModeMusic" in scripts:
            music.render(project)
        (project / "data").mkdir()
        materials.stage(project, ir)
        for extension in extensions:
            extension.stage(project)
        if ir.asset_recipes:
            (project / "data/asset_recipes").mkdir()
            for recipe in ir.asset_recipes:
                # Stage the exact input required for explicit, isolated production.
                (project / _recipe_path(recipe.asset_id)).write_text(recipe.model_dump_json(), encoding="utf-8")
        seed = _world_seed(game_id, ir, player, models, cues, extensions)
        (project / "data/world_3d.json").write_text(seed, encoding="utf-8")
        (project / "data/modes_3d.json").write_text(_mode_data(graph), encoding="utf-8")
        if report.progression:
            manifest = {
                "progression": ir.progression.model_dump() if ir.progression else None,
                "check": report.progression.model_dump(),
            }
            (project / "data/progression_3d.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        settings = PROJECT
        if audio:
            settings += f'\n[audio]\nbuses/default_bus_layout="res://{AUDIO_BUSES}"\n'
        (project / "project.godot").write_text(settings, encoding="utf-8")
        # Only trusted bridge code goes into HTML. IDs and model output stay in JSON.
        bridges = [modules / "save_web.js"]
        if first_person:
            bridges.append(modules / "pointer_lock.js")
        template = core / "export_presets.cfg"
        for resource in (*bridges, template):
            if resource.resolve() != resource or not resource.is_file():
                raise ValueError(f"Missing or unsafe trusted resource: {resource.name}")
        head = "".join("<script>" + bridge.read_text(encoding="utf-8") + "</script>" for bridge in bridges)
        preset = template.read_text(encoding="utf-8")
        (project / "export_presets.cfg").write_text(
            preset.rstrip() + "\nhtml/head_include=" + json.dumps(head) + "\n", encoding="utf-8"
        )
        return project, models, ir
    except Exception:
        shutil.rmtree(candidate)
        raise
