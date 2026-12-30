"""GameIR validator — deterministic, offline cross-reference checks.

``parse_game_ir`` selects the structural contract. The 3D checks cover
game-wide IDs, zone membership and logical paths between (zone, mode)
states. They make no claim about physical access to a trigger. The 2D checks cover:

- referential integrity: unique ids everywhere; entity ``dialogue_id`` /
  ``sfx_ids``, quest ``npcs_involved`` / ``items_required`` / ``dependencies``,
  dialogue ``npc_id``, component references (interactable→dialogue,
  quest_giver→quest, sprite→asset manifest) and audio-map references all point
  at things that exist in the same IR;
- quest graph is acyclic **and** every quest is reachable from a root quest
  (a quest with no unresolved dependencies);
- spawns (enemy/item spawn points and positioned entities) fall inside rooms
  of the level layout;
- asset manifest paths are well-formed Godot resource paths (``res://`` or an
  absolute filesystem path) and — when a project root is provided — the files
  actually exist on disk;
- every tr() key referenced by dialogues (node/choice ``text_key``), interact
  prompts and quest titles is present in the localization table for the
  default locale.

The validator never raises on bad content: it collects :class:`IRError` items
(code + dot-path + human message) and reports them together with non-fatal
:class:`IRWarning` items (e.g. quests whose declared item requirements are not
modelled as ``type='item'`` entities — the item registry lives outside the IR
today). A corrupted IR is therefore rejected with *precise*, machine-readable
errors instead of one opaque exception.

Usage::

    report = validate_game_ir(ir)            # GameIR | GameIRV3 | dict
    if not report.ok:
        raise ValueError(report.render())
"""
from __future__ import annotations

import re
from collections import defaultdict, deque
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional, Union

from pydantic import ValidationError

from backend.schemas.agent_schemas import (
    GameIR,
    GameIRV3,
    ModeGraph3D,
    ModeState3D,
    ProgressionCheck3D,
    RequiredGoal3D,
    ResourceAmount3D,
    ResourceBundle3D,
    RuntimeFlag3D,
    UnsupportedGameIRVersionError,
    parse_game_ir,
)
from backend.services import ir3_flight
from backend.services.animation_assets import check_atlas
from backend.services.ir3_progression import check_progression

__all__ = [
    "IRError",
    "IRWarning",
    "ValidationReport",
    "validate_game_ir",
]

#: Paths accepted in ``AssetManifestEntry.path``: Godot res:// (or user://)
#: resource paths, or absolute filesystem paths.
_PATH_RE = re.compile(r"^(res://|user://|[A-Za-z]:[\\/]|/)[^|]+$")


@dataclass(frozen=True)
class IRError:
    """One precise validation failure."""

    code: str
    path: str
    message: str
    missing_key: str | None = None

    def __str__(self) -> str:
        return f"[{self.code}] {self.path}: {self.message}"


@dataclass(frozen=True)
class IRWarning:
    """Non-fatal consistency observation (does not make the IR invalid)."""

    code: str
    path: str
    message: str

    def __str__(self) -> str:
        return f"[{self.code}] {self.path}: {self.message}"


@dataclass
class ValidationReport:
    """Outcome of :func:`validate_game_ir`."""

    errors: list[IRError]
    warnings: list[IRWarning]
    progression: ProgressionCheck3D | None = None

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def error_codes(self) -> set[str]:
        return {e.code for e in self.errors}

    @property
    def missing_keys(self) -> set[str]:
        """Exact tr() keys, independent of how many paths reference each one."""
        return {e.missing_key for e in self.errors if e.missing_key is not None}

    def render(self, limit: int = 50) -> str:
        """Human/machine-readable multi-line summary used in logs and CI."""
        lines = [f"GameIR validation: {'PASS' if self.ok else 'FAIL'}"]
        for err in self.errors[:limit]:
            lines.append(f"  ERROR {err}")
        if len(self.errors) > limit:
            lines.append(f"  ... {len(self.errors) - limit} more errors")
        for warn in self.warnings[:limit]:
            lines.append(f"  WARN  {warn}")
        return "\n".join(lines)


def _dedupe(items: Iterable[Union[IRError, IRWarning]]) -> list[Any]:
    seen: set[tuple[str, str, str]] = set()
    out: list[Any] = []
    for item in items:
        key = (item.code, item.path, item.message)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def validate_game_ir(
    ir: GameIR | GameIRV3 | dict[str, Any] | str | bytes | None,
    *,
    project_root: Optional[Path] = None,
    check_files: bool = True,
) -> ValidationReport:
    """Validate a 2D or 3D GameIR model, dictionary or JSON document.

    Args:
        ir: the intermediate representation to check.
        project_root: Godot project directory (contains the ``res://`` tree).
            Required for on-disk existence checks of manifest paths.
        check_files: when False, manifest paths are only syntax-checked even if
            ``project_root`` is given.
    """
    errors: list[IRError] = []
    warnings: list[IRWarning] = []

    def err(code: str, path: str, message: str, *, missing_key: str | None = None) -> None:
        errors.append(IRError(code=code, path=path, message=message, missing_key=missing_key))

    def warn(code: str, path: str, message: str) -> None:
        warnings.append(IRWarning(code=code, path=path, message=message))

    # ------------------------------------------------------------------ #
    # Select the schema before interpreting any coordinates.
    # ------------------------------------------------------------------ #
    if ir is None:
        err("schema.invalid", "$", "GameIR is missing (None)")
        return ValidationReport(errors=_dedupe(errors), warnings=_dedupe(warnings))

    try:
        model = parse_game_ir(ir)
    except UnsupportedGameIRVersionError as exc:
        err("schema.version_unsupported", "schema_version", str(exc))
        return ValidationReport(errors, warnings)
    except ValidationError as exc:
        for issue in exc.errors():
            loc = ".".join(str(p) for p in issue["loc"]) or "$"
            message = str(issue["msg"])
            if loc.startswith("mode_graph.") and loc.endswith("_id") and isinstance(issue["input"], str):
                message = f"invalid ID {issue['input'][:65]!r}: {message}"
            err("schema.invalid", loc, message)
        return ValidationReport(_dedupe(errors), warnings)
    except ValueError as exc:
        err("schema.invalid", "$", str(exc))
        return ValidationReport(errors, warnings)

    # ------------------------------------------------------------------ #
    # Local id registries + duplicate detection
    # ------------------------------------------------------------------ #
    def collect_ids(objects: Iterable[Any], coll: str, attr: str = "id") -> dict[str, int]:
        registry: dict[str, int] = {}
        for i, obj in enumerate(objects):
            oid = getattr(obj, attr, None)
            if oid is None:
                continue
            if oid in registry:
                err(
                    "ids.duplicate",
                    f"{coll}[{i}].{attr}",
                    f"duplicate {attr} {oid!r} (first seen at {coll}[{registry[oid]}])",
                )
            else:
                registry[oid] = i
        return registry

    if isinstance(model, GameIRV3):
        zone_ids = collect_ids(model.zones, "zones", "zone_id")
        entity_ids = collect_ids(model.entities, "entities", "entity_id")
        if model.start_zone_id not in zone_ids:
            err("level.unknown_start_zone", "start_zone_id", f"unknown start zone {model.start_zone_id!r}")
        graph = model.mode_graph
        trigger_ids = {edge.trigger_id for edge in graph.transitions} if graph else set()
        entries = {edge.entry_point_id for edge in graph.transitions} if graph else set()
        owners = {
            e.entity_id: e
            for e in model.entities
            if e.components.body != "trigger" and e.entity_id not in trigger_ids and e.entity_id not in entries
        }
        if model.material_profile != "ink":
            for key in model.material_profile.props:
                prop = owners.get(key)
                if prop is None or prop.components.body not in (None, "static") or prop.components.asset_id:
                    err("material.invalid_owner", f"material_profile.props.{key}", "Expected a static prop without GLB")
        asset_ids = collect_ids(model.asset_recipes, "asset_recipes", "asset_id")
        # The built-in character has no entity record on the wire. Its ID is reserved by the builder.
        player_asset = False
        for i, recipe in enumerate(model.asset_recipes):
            if recipe.owner_id == model.player_id and recipe.shape == "character" and recipe.slot == "player":
                if player_asset:
                    err("asset.invalid_owner", f"asset_recipes[{i}].owner_id", "Only one built-in player model")
                player_asset = True
                continue
            owner = owners.get(recipe.owner_id)
            if owner is None or owner.components.asset_id != recipe.asset_id:
                err(
                    "asset.invalid_owner", f"asset_recipes[{i}].owner_id",
                    f"expected a prop or actor bound to {recipe.asset_id!r}, got {recipe.owner_id!r}",
                )
        if model.navigation or model.build:
            # H05 moves in world XZ. Keep the floor, capsule and all H09 spawns in
            # the same metric frame. Static obstacle boxes may still be scaled.
            frames = {"spawn_transform": model.spawn_transform}
            for i, zone in enumerate(model.zones):
                # The H24 plot check owns the same bounds and frame in the starting room.
                if model.build and zone.zone_id == model.start_zone_id:
                    continue
                frames[f"zones[{i}].transform"] = zone.transform
                # Bound the 5 cm bake grid to 2,000 cells per side before allocating it.
                if max(zone.room.width, zone.room.depth) > 100:
                    err("navigation.room_size", f"zones[{i}].room", "navigation supports floors up to 100 x 100 m")
            for i, entity in enumerate(model.entities):
                if entity.entity_id in entries or entity.components.brain:
                    frames[f"entities[{i}].transform"] = entity.transform
            for path, frame in frames.items():
                scale = frame.scale
                if frame.rotation_degrees.x or frame.rotation_degrees.z or (scale.x, scale.y, scale.z) != (1, 1, 1):
                    err("navigation.transform", path, "navigation requires an upright, unit-scale room and walker")
        rts = {
            m.mode_id for m in graph.modes if m.camera == "rts" and "build" not in m.allowed_actions
        } if graph else set()
        attack = graph and any(m.controls == "character" and "attack" in m.allowed_actions for m in graph.modes)
        # A selection-only room uses H15 teams and health without granting the player an attack.
        if model.player_combat and (not rts or attack or model.player_combat.melee):
            if not model.player_combat.melee:
                err("combat.missing_melee", "player_combat.melee", "player combat requires a melee attack")
            if not attack:
                err("combat.missing_mode", "mode_graph", "player combat requires a character mode allowing attack")
        if model.player_clips and (model.asset_recipes or model.flight or not model.player_combat
                                   or not model.player_combat.melee or model.player_combat.projectile):
            err("clips.binding", "player_clips", "built-in clips require the melee player without external models")
        order = model.ledger.order if model.ledger else None
        station = model.entities[entity_ids[order.station_id]] if order and order.station_id in entity_ids else None
        workers = {e.entity_id for e in model.entities if e.components.brain == "worker"}
        # H17 inferred the only worker. Never pick a cook by iteration order in an RTS room.
        cook = None
        if order:
            cook = order.worker_id or (next(iter(workers)) if len(workers) == 1 else None)
            if (workers or cook) and cook not in workers:
                err("brain.worker", "ledger.order.worker_id", "name the single worker assigned to this order")
        movers = set()
        for i, entity in enumerate(model.entities):
            asset_id = entity.components.asset_id
            if asset_id and (
                asset_id not in asset_ids or model.asset_recipes[asset_ids[asset_id]].owner_id != entity.entity_id
            ):
                err(
                    "asset.invalid_binding", f"entities[{i}].components.asset_id",
                    f"expected recipe {asset_id!r} owned by {entity.entity_id!r}",
                )
            if entity.components.body == "rigid" and (
                asset_id not in asset_ids or model.asset_recipes[asset_ids[asset_id]].shape != "tool"
            ):
                err("asset.invalid_binding", f"entities[{i}].components.body", "A rigid body requires a tool recipe")
            if entity.zone_id not in zone_ids:
                err("refs.missing_zone", f"entities[{i}].zone_id", f"unknown zone {entity.zone_id!r}")
            if entity.entity_id in trigger_ids and entity.components.body not in (None, "trigger"):
                err(
                    "transitions.conflicting_body", f"entities[{i}].components.body",
                    f"transition trigger {entity.entity_id!r} cannot have a {entity.components.body} body",
                )
            if entity.components.combat:
                path = f"entities[{i}].components.combat"
                if entity.components.body != "actor" or entity.entity_id in entries:
                    err("combat.invalid_owner", path, "combat requires an actor body outside entry markers")
                if entity.components.combat.projectile:
                    err("projectile.owner", path + ".projectile", "only the player can shoot")
                if not model.player_combat:
                    err("combat.missing_player", path, "declare player_combat for a world with combatants")
            if brain := entity.components.brain:
                path = f"entities[{i}].components.brain"
                if entity.components.body != "actor" or entity.entity_id in entries:
                    err("brain.invalid_owner", path, "a brain requires a mobile actor")
                if not model.navigation:
                    err("brain.navigation", path, "enable navigation for autonomous actors")
                combat = entity.components.combat
                hostile = bool(combat and model.player_combat and combat.team != model.player_combat.team)
                if brain == "enemy":
                    if not combat or not combat.melee or not hostile:
                        err("brain.enemy", path, "an enemy needs opposing melee combat")
                elif hostile or (order and entity.entity_id == order.customer_id):
                    err("brain.worker", path, "a worker cannot be hostile or the customer")
                elif entity.entity_id == cook:
                    if not station or entity.zone_id != station.zone_id:
                        err("brain.worker", path, "assign a worker in the station room")
                elif not rts or not combat or not entity.components.visible:
                    err("brain.worker", path, "an unassigned worker must be a visible RTS ally")
                else:
                    movers.add(entity.zone_id)
        if ledger := model.ledger:
            resources = collect_ids(ledger.resources, "ledger.resources", "resource_id")
            collect_ids(ledger.rewards, "ledger.rewards", "rule_id")
            collect_ids(ledger.initial, "ledger.initial", "owner_id")
            exchanges = collect_ids(ledger.exchanges, "ledger.exchanges", "entity_id")
            accounts = {model.player_id, *owners}

            def check_account(key: str, path: str) -> None:
                if key not in accounts:
                    err("ledger.unknown_account", path, f"unknown inventory owner {key!r}")

            def check_resource(key: str, path: str, kind: str | None = None) -> None:
                if key not in resources:
                    err("ledger.unknown_resource", path, f"unknown resource {key!r}")
                elif kind and ledger.resources[resources[key]].kind != kind:
                    err("ledger.resource_kind", path, f"expected {kind} for {key!r}")

            def check_bundle(bundle: ResourceBundle3D, path: str, kind: str | None = None) -> None:
                for key, index in collect_ids(bundle, path, "resource_id").items():
                    check_resource(key, f"{path}[{index}].resource_id", kind)

            if model.build:
                # A defended workshop may spend the dungeon drop directly.
                kind = "item" if model.build.requires_defeat else "currency"
                check_resource(model.build.price.resource_id, "build.price.resource_id", kind)
            for i, entity in enumerate(model.entities):
                if (rule := entity.components.interactable) and rule.token_id in resources:
                    err(
                        "ledger.token_conflict", f"entities[{i}].components.interactable.token_id",
                        f"legacy token {rule.token_id!r} cannot also be a ledger resource",
                    )
            for i, inventory in enumerate(ledger.initial):
                check_account(inventory.owner_id, f"ledger.initial[{i}].owner_id")
                check_bundle(inventory.items, f"ledger.initial[{i}].items")
            for i, exchange in enumerate(ledger.exchanges):
                path = f"ledger.exchanges[{i}]"
                owner = owners.get(exchange.entity_id)
                if owner is None or owner.components.interactable:
                    err(
                        "ledger.invalid_owner", f"{path}.entity_id",
                        f"exchange requires an unbound prop or actor, got {exchange.entity_id!r}",
                    )
                check_account(exchange.source_id, f"{path}.source_id")
                check_account(exchange.recipient_id, f"{path}.recipient_id")
                check_bundle(exchange.price, f"{path}.price")
                check_bundle(exchange.grant, f"{path}.grant")
            recipes = collect_ids(ledger.recipes, "ledger.recipes", "recipe_id")
            for i, recipe in enumerate(ledger.recipes):
                path = f"ledger.recipes[{i}]"
                check_bundle(recipe.ingredients, f"{path}.ingredients", "item")
                check_resource(recipe.product_id, f"{path}.product_id", "item")
            if order := ledger.order:
                if order.recipe_id not in recipes:
                    err("order.unknown_recipe", "ledger.order.recipe_id", f"unknown recipe {order.recipe_id!r}")
                check_resource(order.payment.resource_id, "ledger.order.payment.resource_id", "currency")
                if order.follow_up and (order.follow_up.order_id == order.order_id or order.after_visit
                                        or ledger.rewards or model.progression):
                    err("order.follow_up", "ledger.order.follow_up", "use a distinct order ID without reward chains")
                if order.after_visit and (
                    not model.build or order.after_visit not in zone_ids or order.after_visit == model.start_zone_id
                    or not station or station.zone_id != model.start_zone_id or not graph
                    or not any(edge.target.zone_id == order.after_visit
                               and isinstance(edge.condition, RuntimeFlag3D)
                               and edge.condition.flag == model.build.object_id for edge in graph.transitions)
                ):
                    err("order.after_visit", "ledger.order.after_visit", "expected a build-gated trip from the cafe")
                for field, body in (("station_id", "static"), ("customer_id", "actor")):
                    key = getattr(order, field)
                    entity = owners.get(key)
                    if (
                        entity is None
                        or (entity.components.body or "static") != body
                        or entity.components.interactable
                        or key in exchanges
                    ):
                        err("order.invalid_owner", f"ledger.order.{field}", f"expected unbound {body}, got {key!r}")
        reached: set[ModeState3D] = set()
        if graph is not None:
            collect_ids(graph.modes, "mode_graph.modes", "mode_id")
            _check_mode_references(graph, zone_ids, {e.entity_id: e.zone_id for e in model.entities}, err, warn)
            # Missing or ambiguous edges would produce misleading path errors.
            if not errors:
                reached = _check_mode_paths(graph, model.start_zone_id, err)
            if rts and not errors:
                _check_selection(model, graph, rts, reached, movers, err)
        if not errors:
            weapon = model.player_combat and model.player_combat.projectile
            shooters = [m for m in graph.modes if "shoot" in m.allowed_actions] if graph else []
            if weapon and not any(s.mode_id == m.mode_id for s in reached for m in shooters):
                err("projectile.mode", "player_combat.projectile", "enable shoot in a reachable first-person mode")
            for mode in shooters:
                if not weapon or mode.camera != "first_person" or "attack" not in mode.allowed_actions:
                    err("projectile.context", "mode_graph.modes", "shoot requires first-person combat and a projectile")
        if not errors and model.flight:
            try:
                ir3_flight.check(model)
            except ValueError as exc:
                err("flight.binding", "flight", str(exc))
        if not errors:
            _check_build(model, reached, err)
        if not errors and ledger and ledger.rewards:
            _check_rewards(model, reached, err)
        check = None
        gated = graph and any(isinstance(t.condition, ResourceAmount3D) for t in graph.transitions)
        if not errors and (model.progression or gated):
            try:
                check = check_progression(model, reached)
            except ValueError as exc:
                err("progression.binding", "progression", str(exc))
            else:
                deps = ", ".join(check.dependency_ids)
                if check.status == "deadlock":
                    err("progression.deadlock", "progression", f"No complete path. Check dependencies [{deps}]")
                elif check.runtime_check_required:
                    warn("progression.runtime_check_required", "progression",
                         f"Search limit reached. Verify dependencies [{deps}] in the worker")
        return ValidationReport(errors, warnings, check)

    entity_ids = collect_ids(model.entities, "entities")
    audio_ids = collect_ids(model.audio_requests, "audio_requests")
    dialogue_ids = collect_ids(model.dialogues, "dialogues", "dialogue_id")
    quest_ids = collect_ids(model.quests, "quests", "quest_id")
    asset_ids = collect_ids(model.asset_manifest, "asset_manifest")
    collect_ids(model.audio_map.zones, "audio_map.zones")

    bgm_ids = {a.id for a in model.audio_requests if a.type == "bgm"}
    audio_sfx_ids = {a.id for a in model.audio_requests if a.type == "sfx"}
    room_ids = {rid for rid, _ in _rooms(model)}

    # ------------------------------------------------------------------ #
    # Referential integrity: entities & their components
    # ------------------------------------------------------------------ #
    for i, ent in enumerate(model.entities):
        base = f"entities[{i}]"
        if ent.dialogue_id is not None and ent.dialogue_id not in dialogue_ids:
            err(
                "refs.missing_dialogue",
                f"{base}.dialogue_id",
                f"entity {ent.id!r} references unknown dialogue_id {ent.dialogue_id!r}",
            )
        for j, sid in enumerate(ent.sfx_ids):
            if sid not in audio_ids:
                err(
                    "refs.missing_audio",
                    f"{base}.sfx_ids[{j}]",
                    f"entity {ent.id!r} references unknown sfx/audio id {sid!r}",
                )
            elif sid not in audio_sfx_ids:
                err(
                    "refs.wrong_audio_type",
                    f"{base}.sfx_ids[{j}]",
                    f"entity {ent.id!r} sfx id {sid!r} refers to a 'bgm' AudioRequest, not 'sfx'",
                )
        comp = ent.components
        if comp.interactable is not None:
            if comp.interactable.dialogue_id and comp.interactable.dialogue_id not in dialogue_ids:
                err(
                    "refs.missing_dialogue",
                    f"{base}.components.interactable.dialogue_id",
                    f"entity {ent.id!r} interactable opens unknown dialogue "
                    f"{comp.interactable.dialogue_id!r}",
                )
        if comp.quest_giver is not None:
            for j, qid in enumerate(comp.quest_giver.quest_ids):
                if qid not in quest_ids:
                    err(
                        "refs.missing_quest",
                        f"{base}.components.quest_giver.quest_ids[{j}]",
                        f"entity {ent.id!r} gives unknown quest {qid!r}",
                    )
        if comp.sprite is not None and comp.sprite.asset_id and comp.sprite.asset_id not in asset_ids:
            err(
                "refs.missing_asset",
                f"{base}.components.sprite.asset_id",
                f"entity {ent.id!r} sprite references unknown asset id {comp.sprite.asset_id!r}",
            )

    # ------------------------------------------------------------------ #
    # Referential integrity: dialogues
    # ------------------------------------------------------------------ #
    for i, dlg in enumerate(model.dialogues):
        base = f"dialogues[{i}]"
        if dlg.npc_id not in entity_ids:
            err(
                "refs.missing_npc",
                f"{base}.npc_id",
                f"dialogue {dlg.dialogue_id!r} belongs to unknown npc_id {dlg.npc_id!r}",
            )
        node_ids = {n.id for n in dlg.nodes}
        for j, node in enumerate(dlg.nodes):
            for k, choice in enumerate(node.choices):
                nxt = choice.next
                if nxt in ("", "END", "end"):
                    continue
                if nxt not in node_ids:
                    err(
                        "refs.missing_dialogue_node",
                        f"{base}.nodes[{j}].choices[{k}].next",
                        f"dialogue {dlg.dialogue_id!r}: choice leads to unknown node {nxt!r}",
                    )

    # ------------------------------------------------------------------ #
    # Referential integrity: quests (+ npcs_involved after components pass)
    # ------------------------------------------------------------------ #
    for i, quest in enumerate(model.quests):
        base = f"quests[{i}]"
        for dep in quest.dependencies:
            if dep not in quest_ids:
                err(
                    "refs.missing_quest_dependency",
                    f"{base}.dependencies",
                    f"quest {quest.quest_id!r} depends on unknown quest {dep!r}",
                )
        for j, stage in enumerate(quest.stages):
            if stage.location and model.level_layout is not None:
                room_names = {r.room_type for r in model.level_layout.rooms}
                if stage.location not in room_names and stage.location not in room_ids:
                    warn(
                        "refs.unknown_location",
                        f"{base}.stages[{j}].location",
                        f"stage {stage.id!r} names location {stage.location!r} not found in "
                        "level rooms (by id or room_type)",
                    )
        for j, npc in enumerate(quest.npcs_involved):
            if npc not in entity_ids:
                err(
                    "refs.missing_npc",
                    f"{base}.npcs_involved[{j}]",
                    f"quest {quest.quest_id!r} involves unknown entity {npc!r}",
                )

    # Quest-giver back-references: every quest should be offered by someone.
    offered: set[str] = set()
    for ent in model.entities:
        if ent.components.quest_giver is not None:
            offered.update(ent.components.quest_giver.quest_ids)
    for i, quest in enumerate(model.quests):
        if quest.quest_id not in offered:
            warn(
                "refs.orphan_quest",
                f"quests[{i}].quest_id",
                f"quest {quest.quest_id!r} is not offered by any quest_giver entity",
            )

    # Item requirements without a matching item entity → warning (the item
    # registry lives outside the IR today; see PHASE_NOTES Phase 9).
    item_entity_ids = {e.id for e in model.entities if e.type == "item"}
    for i, quest in enumerate(model.quests):
        for j, item in enumerate(quest.items_required):
            if item not in item_entity_ids:
                warn(
                    "refs.unmodelled_item",
                    f"quests[{i}].items_required[{j}]",
                    f"quest {quest.quest_id!r} requires {item!r} which is not an "
                    "entity of type 'item' (item registry not part of the IR)",
                )

    # ------------------------------------------------------------------ #
    # Quest graph: acyclic + reachable
    # ------------------------------------------------------------------ #
    resolved_deps: dict[str, list[str]] = {}
    for quest in model.quests:
        resolved_deps[quest.quest_id] = [d for d in quest.dependencies if d in quest_ids]

    cycle = _find_cycle(resolved_deps)
    if cycle:
        err(
            "quests.cycle",
            "quests",
            "quest dependency cycle detected: " + " -> ".join([*cycle, cycle[0]]),
        )

    dependents: dict[str, list[str]] = {qid: [] for qid in quest_ids}
    for qid, deps in resolved_deps.items():
        for d in deps:
            dependents.setdefault(d, []).append(qid)

    roots = [qid for qid, deps in resolved_deps.items() if not deps]
    if quest_ids and not roots:
        err(
            "quests.no_root",
            "quests",
            "quest graph has no root quest (every quest depends on another; "
            + ("cycle above" if cycle else "unresolvable"),
        )

    reached: set[str] = set()
    dq = deque(roots)
    while dq:
        cur = dq.popleft()
        if cur in reached:
            continue
        reached.add(cur)
        dq.extend(dependents.get(cur, []))
    unreachable = sorted(set(quest_ids) - reached)
    if unreachable:
        err(
            "quests.unreachable",
            "quests",
            "quest(s) unreachable from any root: " + ", ".join(unreachable),
        )

    # ------------------------------------------------------------------ #
    # Level layout: spawns inside rooms
    # ------------------------------------------------------------------ #
    layout = model.level_layout
    if layout is not None:
        rooms = list(layout.rooms)
        for label, points in (
            ("enemy_spawn_points", layout.enemy_spawn_points),
            ("item_spawn_points", layout.item_spawn_points),
        ):
            for j, (px, py) in enumerate(points):
                if not any(_in_room(px, py, r) for r in rooms):
                    err(
                        "spawns.outside_room",
                        f"level_layout.{label}[{j}]",
                        f"spawn point ({px}, {py}) lies outside every room of the level layout",
                    )
        for i, ent in enumerate(model.entities):
            if ent.position_x is None or ent.position_y is None:
                continue
            if not any(_in_room(ent.position_x, ent.position_y, r) for r in rooms):
                err(
                    "spawns.entity_outside_room",
                    f"entities[{i}]",
                    f"entity {ent.id!r} at ({ent.position_x}, {ent.position_y}) is outside every room. "
                    "Use tile coordinates, x <= X < x+width and y <= Y < y+height, "
                    "or omit both coordinates for automatic placement.",
                )
        if layout.start_room not in room_ids:
            err(
                "level.unknown_start_room",
                "level_layout.start_room",
                f"start_room {layout.start_room!r} does not match any room id ('room_<i>' "
                "by index, or Room.id when set)",
            )
        if layout.end_room not in room_ids:
            err(
                "level.unknown_end_room",
                "level_layout.end_room",
                f"end_room {layout.end_room!r} does not match any room id",
            )

    # ------------------------------------------------------------------ #
    # Asset manifest: path syntax + on-disk existence
    # ------------------------------------------------------------------ #
    animated_player = None
    for i, entry in enumerate(model.asset_manifest):
        base = f"asset_manifest[{i}]"
        if entry.clips:
            owner = model.entities[entity_ids[entry.entity_id]] if entry.entity_id in entity_ids else None
            if (entry.kind != "sprite" or entry.slot != "player" or not owner or owner.type != "player"
                    or not owner.components.sprite or owner.components.sprite.asset_id != entry.id
                    or animated_player is not None):
                err("manifest.bad_player", base, "Animation clips must belong to the player's bound sprite")
            animated_player = entry.id
            if check_files and project_root is not None:
                for name, clip in entry.clips.items():
                    try:
                        check_atlas(Path(project_root) / clip.atlas.removeprefix("res://"), clip)
                    except (OSError, ValueError) as exc:
                        err("manifest.bad_atlas", f"{base}.clips.{name}", str(exc))
        if entry.entity_id is not None and entry.entity_id not in entity_ids:
            err(
                "refs.missing_entity",
                f"{base}.entity_id",
                f"asset {entry.id!r} references unknown entity {entry.entity_id!r}",
            )
        if entry.audio_request_id is not None and entry.audio_request_id not in audio_ids:
            err(
                "refs.missing_audio",
                f"{base}.audio_request_id",
                f"asset {entry.id!r} references unknown audio request {entry.audio_request_id!r}",
            )
        if not _PATH_RE.match(entry.path):
            err(
                "manifest.bad_path",
                f"{base}.path",
                f"asset {entry.id!r} path {entry.path!r} must be a res:// (or user://) "
                "resource path or an absolute filesystem path",
            )
            continue
        if check_files and project_root is not None and entry.path.startswith(("res://", "user://")):
            rel = entry.path.split("://", 1)[1]
            file_path = Path(project_root) / rel
            if not file_path.exists():
                err(
                    "manifest.missing_file",
                    f"{base}.path",
                    f"asset {entry.id!r} file does not exist: {file_path}",
                )

    # ------------------------------------------------------------------ #
    # Audio map references
    # ------------------------------------------------------------------ #
    for j, aid in enumerate(model.audio_map.ambient):
        if aid not in audio_ids:
            err(
                "refs.missing_audio",
                f"audio_map.ambient[{j}]",
                f"ambient layer {aid!r} is not a known AudioRequest id",
            )
    for i, zone in enumerate(model.audio_map.zones):
        base = f"audio_map.zones[{i}]"
        if zone.bgm_id is not None:
            if zone.bgm_id not in audio_ids:
                err(
                    "refs.missing_audio",
                    f"{base}.bgm_id",
                    f"zone {zone.id!r} references unknown audio id {zone.bgm_id!r}",
                )
            elif zone.bgm_id not in bgm_ids:
                err(
                    "refs.wrong_audio_type",
                    f"{base}.bgm_id",
                    f"zone {zone.id!r} bgm_id {zone.bgm_id!r} refers to an 'sfx' AudioRequest, not 'bgm'",
                )
        for j, sid in enumerate(zone.sfx_ids):
            if sid not in audio_ids:
                err(
                    "refs.missing_audio",
                    f"{base}.sfx_ids[{j}]",
                    f"zone {zone.id!r} references unknown sfx id {sid!r}",
                )

    # ------------------------------------------------------------------ #
    # Localization: every tr() key must exist for the default locale
    # ------------------------------------------------------------------ #
    table = model.localization_table
    default_locale = table.default_locale
    if not table.entries:
        # Backward compatibility (v1 IRs predate localization_table): an IR
        # without any locale data cannot be checked for tr() keys — record a
        # warning and skip the l10n section instead of failing every string.
        warn(
            "l10n.empty_locale",
            "localization_table.entries",
            f"localization table has no entries; {default_locale!r} tr() key "
            "checking skipped (v1-shaped IR?)",
        )
        return ValidationReport(errors=_dedupe(errors), warnings=_dedupe(warnings))
    if default_locale not in table.entries:
        warn(
            "l10n.empty_locale",
            "localization_table.default_locale",
            f"default locale {default_locale!r} has no entries in the localization table",
        )
    defined = table.keys_for(default_locale)

    def require_keys(keys: Iterable[tuple[str, str]], source: str) -> None:
        for path, key in keys:
            if key and key not in defined:
                err(
                    "l10n.missing_key",
                    path,
                    f"tr() key {key!r} used by {source} is not defined in "
                    f"localization_table.entries[{default_locale!r}]",
                    missing_key=key,
                )

    def condition_keys(obj: Any, path: str) -> list[tuple[str, str]]:
        """Extract tr() keys from a DialogueTree/QuestGraph ``conditions`` dict.

        Supported shapes (documented in the agent_schemas Phase 9 contract):
        ``{"text_key": ...}``, ``{"keys": [...]}`` and ``{key: display}``
        mappings whose values are plain strings.
        """
        out: list[tuple[str, str]] = []
        conds = getattr(obj, "conditions", None)
        if not isinstance(conds, dict):
            return out
        tk = conds.get("text_key")
        if isinstance(tk, str) and tk:
            out.append((f"{path}.conditions.text_key", tk))
        keys_field = conds.get("keys")
        if isinstance(keys_field, list):
            for j, k in enumerate(keys_field):
                if isinstance(k, str) and k:
                    out.append((f"{path}.conditions.keys[{j}]", k))
        for k, v in conds.items():
            if k in ("text_key", "keys"):
                continue
            if isinstance(v, str) and v:
                out.append((f"{path}.conditions", k))
        return out

    dialogue_keys: list[tuple[str, str]] = []
    for i, dlg in enumerate(model.dialogues):
        dialogue_keys.extend(condition_keys(dlg, f"dialogues[{i}]"))
        for j, node in enumerate(dlg.nodes):
            dialogue_keys.append((f"dialogues[{i}].nodes[{j}].text_key", node.text_key))
            for k, choice in enumerate(node.choices):
                dialogue_keys.append(
                    (f"dialogues[{i}].nodes[{j}].choices[{k}].text_key", choice.text_key)
                )
    require_keys(dialogue_keys, "dialogue trees")

    prompt_keys = [
        (f"entities[{i}].components.interactable.prompt_key", ent.components.interactable.prompt_key)
        for i, ent in enumerate(model.entities)
        if ent.components.interactable is not None
    ]
    require_keys(prompt_keys, "interact prompts")

    title_keys = [(f"quests[{i}].title", q.title) for i, q in enumerate(model.quests)]
    title_keys.extend(
        key for i, q in enumerate(model.quests) for key in condition_keys(q, f"quests[{i}]")
    )
    require_keys(title_keys, "quest titles and quest conditions")

    return ValidationReport(errors=_dedupe(errors), warnings=_dedupe(warnings))


# ====================================================================== #
# helpers
# ====================================================================== #


_ReportIssue = Callable[[str, str, str], None]


def _check_mode_references(
    graph: ModeGraph3D,
    zones: Collection[str],
    entity_zones: dict[str, str],
    err: _ReportIssue,
    warn: _ReportIssue,
) -> None:
    actions = {mode.mode_id: mode.allowed_actions for mode in graph.modes}
    for i, mode in enumerate(graph.modes):
        if mode.camera == "first_person" and (
            mode.controls != "character" or mode.ui != "hud" or "move" not in mode.allowed_actions
            or set(mode.allowed_actions) - {"move", "interact", "attack", "shoot"}
        ):
            err("first_person.mode", f"mode_graph.modes[{i}]", "first_person requires character, hud and movement")
    if graph.start_mode_id not in actions:
        err("refs.missing_mode", "mode_graph.start_mode_id", f"unknown start mode {graph.start_mode_id!r}")

    def check_state(state: ModeState3D | RequiredGoal3D, path: str) -> None:
        if state.zone_id not in zones:
            err("refs.missing_zone", f"{path}.zone_id", f"unknown zone {state.zone_id!r}")
        if state.mode_id is not None and state.mode_id not in actions:
            err("refs.missing_mode", f"{path}.mode_id", f"unknown mode {state.mode_id!r}")

    def check_entity(entity_id: str, zone_id: str, path: str) -> None:
        actual = entity_zones.get(entity_id)
        if actual is None:
            err("refs.missing_entity", path, f"unknown entity {entity_id!r} in zone {zone_id!r}")
        elif actual != zone_id:
            err("refs.wrong_zone", path, f"entity {entity_id!r} belongs to {actual!r}, expected {zone_id!r}")

    for i, goal in enumerate(graph.required_goals):
        check_state(goal, f"mode_graph.required_goals[{i}]")
    for i, state in enumerate(graph.terminal_states):
        check_state(state, f"mode_graph.terminal_states[{i}]")

    terminals = set(graph.terminal_states)
    triggers: dict[tuple[ModeState3D, str], str] = {}
    for i, edge in enumerate(graph.transitions):
        path = f"mode_graph.transitions[{i}]"
        source, target = edge.source, edge.target
        check_state(source, f"{path}.source")
        check_state(target, f"{path}.target")
        check_entity(edge.trigger_id, source.zone_id, f"{path}.trigger_id")
        if edge.entry_point_id is not None:
            check_entity(edge.entry_point_id, target.zone_id, f"{path}.entry_point_id")
        elif source.zone_id != target.zone_id:
            err(
                "transitions.missing_entry",
                f"{path}.entry_point_id",
                f"trigger {edge.trigger_id!r} needs an entry point in {target.zone_id!r}",
            )
        if edge.action is not None and source.mode_id in actions and edge.action not in actions[source.mode_id]:
            err(
                "transitions.forbidden_action",
                f"{path}.action",
                f"mode {source.mode_id!r} does not allow {edge.action!r}",
            )

        key = (source, edge.trigger_id)
        if key in triggers:
            err(
                "transitions.conflict",
                f"{path}.trigger_id",
                f"trigger {edge.trigger_id!r} in {source.zone_id}/{source.mode_id} also bound at {triggers[key]}",
            )
        else:
            triggers[key] = f"{path}.trigger_id"
        if source in terminals:
            err(
                "transitions.terminal_exit",
                f"{path}.source",
                f"terminal state {source.zone_id}/{source.mode_id} has trigger {edge.trigger_id!r}",
            )
        if isinstance(edge.condition, RuntimeFlag3D):
            warn(
                "transitions.runtime_check_required",
                f"{path}.condition",
                f"trigger {edge.trigger_id!r} requires runtime check of flag {edge.condition.flag!r}",
            )


def _check_mode_paths(graph: ModeGraph3D, start_zone_id: str, err: _ReportIssue) -> set[ModeState3D]:
    """Check possible routes. A runtime flag may open, a constant false never does."""
    start = ModeState3D(zone_id=start_zone_id, mode_id=graph.start_mode_id)
    forward: dict[ModeState3D, set[ModeState3D]] = defaultdict(set)
    reverse: dict[ModeState3D, set[ModeState3D]] = defaultdict(set)
    for edge in graph.transitions:
        if edge.condition is False:
            continue
        forward[edge.source].add(edge.target)
        reverse[edge.target].add(edge.source)

    def reachable(seeds: set[ModeState3D], edges: dict[ModeState3D, set[ModeState3D]]) -> set[ModeState3D]:
        seen = set(seeds)
        pending = deque(seeds)
        while pending:
            for neighbor in edges.get(pending.popleft(), ()):
                if neighbor not in seen:
                    seen.add(neighbor)
                    pending.append(neighbor)
        return seen

    reached = reachable({start}, forward)
    reached_zones = {state.zone_id for state in reached}
    for i, goal in enumerate(graph.required_goals):
        path = f"mode_graph.required_goals[{i}]"
        if goal.zone_id not in reached_zones:
            err("transitions.unreachable", f"{path}.zone_id", f"cannot reach required zone {goal.zone_id!r}")
        elif goal.mode_id is not None and ModeState3D(zone_id=goal.zone_id, mode_id=goal.mode_id) not in reached:
            err("transitions.unreachable", f"{path}.mode_id", f"cannot reach {goal.zone_id}/{goal.mode_id}")

    # Reverse traversal also catches closed cycles with no way out.
    terminals = set(graph.terminal_states)
    if not terminals and reached == {start}:
        err("transitions.dead_end", "mode_graph.start_mode_id", f"no exit from {start.zone_id}/{start.mode_id}")
        return reached
    trapped = reached - reachable(terminals or {start}, reverse)
    if not trapped:
        return reached

    # Cite the first enabled incoming edge from a reachable state in document order.
    paths = {start: "mode_graph.start_mode_id"}
    for i, edge in enumerate(graph.transitions):
        if edge.condition is not False and edge.source in reached and edge.target in trapped:
            paths.setdefault(edge.target, f"mode_graph.transitions[{i}].target")
    destination = "a terminal state" if terminals else "the start"
    for state, path in paths.items():
        if state in trapped:
            err("transitions.dead_end", path, f"no route from {state.zone_id}/{state.mode_id} to {destination}")
    return reached


def _check_build(model: GameIRV3, reached: set[ModeState3D], err: _ReportIssue) -> None:
    graph = model.mode_graph
    modes = [m for m in graph.modes if "build" in m.allowed_actions] if graph else []
    if not model.build and not modes:
        return
    if not model.build or not model.ledger or not graph or len(modes) != 1:
        err("build.binding", "build", "construction requires one catalog entry, ledger and build mode")
        return
    if target := model.build.requires_defeat:
        if not model.progression or not any(
            q.mode_id == "rts" and q.effect.event == "defeated" and q.effect.source_id == target
            for q in model.progression.quests
        ):
            err("build.defense", "build.requires_defeat", "bind a mandatory RTS defeat before construction")
    mode = modes[0]
    zone = next(z for z in model.zones if z.zone_id == model.start_zone_id)
    state = ModeState3D(zone_id=zone.zone_id, mode_id=mode.mode_id)
    if (
        mode.controls != "pointer" or mode.camera != "rts" or mode.ui != "map"
        or set(mode.allowed_actions) != {"build", "interact"}
        or (not model.progression and [m for m in graph.modes if m.camera == "rts"] != modes)
        or {s for s in reached if s.mode_id == mode.mode_id} != {state}
    ):
        err("build.mode", "mode_graph.modes", "use the starting room's top view for construction only")
    direct = {
        m.mode_id for m in graph.modes
        if m.controls == "character" and m.camera in {"overhead", "follow", "isometric", "first_person"}
        and m.ui == "hud" and {"move", "interact"} <= set(m.allowed_actions)
    }
    switches = {
        (edge.source, edge.target) for edge in graph.transitions
        if edge.action == "interact" and edge.condition is True and not edge.entry_point_id
    }
    start = ModeState3D(zone_id=zone.zone_id, mode_id=graph.start_mode_id)
    if start.mode_id not in direct or not {(start, state), (state, start)} <= switches:
        err("build.switch", "mode_graph.transitions", "construction needs a local switch and return on E")
    rot, scale, room = zone.transform.rotation_degrees, zone.transform.scale, zone.room
    if rot.x or rot.z or (scale.x, scale.y, scale.z) != (1, 1, 1):
        err("build.transform", "zones", "construction needs an upright, unit-scale room")
    if not (4 <= room.width <= 100 and 4 <= room.depth <= 100 and room.height >= 1):
        err("build.room", "zones", "allow a two-cell workbench and wall clearance on a bounded floor")


def _check_selection(
    model: GameIRV3, graph: ModeGraph3D, rts: set[str], reached: set[ModeState3D], movers: set[str], err: _ReportIssue
) -> None:
    direct = {
        m.mode_id
        for m in graph.modes
        if m.controls == "character"
        and "move" in m.allowed_actions
        and m.camera in {"overhead", "follow", "isometric", "first_person"}
        and m.ui in {"map", "hud"}
    }
    active = {state for state in reached if state.mode_id in rts}
    reachable = {state.mode_id for state in active}
    armed = {
        e.zone_id for e in model.entities
        if e.components.brain == "worker" and e.components.visible and e.components.combat and e.components.combat.melee
    }
    opponents = {
        e.zone_id for e in model.entities
        if e.components.visible and e.components.combat and model.player_combat
        and e.components.combat.team != model.player_combat.team
    }
    for i, mode in enumerate(graph.modes):
        if mode.mode_id not in rts:
            continue
        if mode.mode_id not in reachable:
            err("selection.unreachable", f"mode_graph.modes[{i}]", "RTS requires a reachable context")
        actions = set(mode.allowed_actions)
        if mode.controls != "pointer" or mode.ui != "map" or actions - {"move", "attack"} != {"select", "interact"}:
            err("selection.mode", f"mode_graph.modes[{i}]", "RTS requires pointer, map, select and interact")
        if "attack" in actions:
            zones = {s.zone_id for s in active if s.mode_id == mode.mode_id}
            if "move" not in actions or not zones <= armed & opponents:
                err("selection.mode", f"mode_graph.modes[{i}]", "RTS attack needs movement, armed workers and enemies")
    move_modes = {m.mode_id for m in graph.modes if "move" in m.allowed_actions}
    move_rooms = {s.zone_id for s in active if s.mode_id in move_modes}
    mobile = {
        e.zone_id for e in model.entities
        if e.components.brain == "worker" and e.components.visible and e.components.combat
    }
    if movers - move_rooms or move_rooms - mobile:
        err("group.worker", "mode_graph.modes", "RTS move requires a visible allied worker in each command room")
    rooms = {
        e.zone_id
        for e in model.entities
        if e.components.visible
        and e.components.combat
        and model.player_combat
        and e.components.combat.team == model.player_combat.team
    }
    exits = {
        e.source
        for e in graph.transitions
        if e.target.mode_id in direct
        and e.source.zone_id == e.target.zone_id
        and not e.entry_point_id
        and e.action == "interact"
        and e.condition is True
    }
    for state in sorted(active, key=lambda s: (s.zone_id, s.mode_id)):
        if state.zone_id not in rooms:
            err("selection.team", "entities", f"RTS needs a visible player-team actor in {state.zone_id}")
        if state not in exits:
            err("selection.exit", "mode_graph.transitions", "RTS needs a local return to character controls")


def _check_rewards(model: GameIRV3, reached: set[ModeState3D], err: _ReportIssue) -> None:
    """Check ID bindings, instant grant dependencies and the cost of one cafe round trip."""
    ledger, hero, graph = model.ledger, model.player_combat, model.mode_graph
    path = "ledger.rewards"
    if not ledger or not ledger.order or not hero or not graph:
        err("rewards.context", path, "rewards require a cafe order and combat")
        return
    order = ledger.order
    recipe = next(r for r in ledger.recipes if r.recipe_id == order.recipe_id)
    entities = {e.entity_id: e for e in model.entities}
    cafe = entities[order.station_id].zone_id
    modes = {m.mode_id: m for m in graph.modes if m.controls == "character"}
    actions = [(s.zone_id, modes[s.mode_id].allowed_actions) for s in reached if s.mode_id in modes]
    arenas = {zone for zone, allowed in actions if "attack" in allowed}
    squad_modes = {m.mode_id for m in graph.modes if m.camera == "rts" and "attack" in m.allowed_actions}
    squad_rooms = {s.zone_id for s in reached if s.mode_id in squad_modes}
    squad_drops = bool(squad_rooms) and all(
        r.when.event == "defeated" and r.then.command == "grant" for r in ledger.rewards
    )
    if not squad_drops and not hero.melee:
        err("rewards.context", path, "equipment requires player melee")
        return
    service = {zone for zone, allowed in actions if "interact" in allowed and "attack" not in allowed}
    if cafe not in service or entities[order.customer_id].zone_id not in service:
        err("rewards.service", path, "cooking and serving need reachable service modes")

    player = model.player_id
    stock = {a.resource_id: a.quantity for inv in ledger.initial if inv.owner_id == player for a in inv.items}
    items = {r.resource_id for r in ledger.resources if r.kind == "item"}
    stores = {
        e.entity_id: e
        for e in ledger.exchanges
        if e.source_id == e.recipient_id == player and entities[e.entity_id].zone_id == cafe
    }
    traded = {a.resource_id for e in ledger.exchanges if e.recipient_id == player for a in e.grant}
    spent = {a.resource_id for e in ledger.exchanges if e.source_id == player for a in e.price}
    drops: dict[str, int] = {}
    edges: dict[str, list[str]] = defaultdict(list)
    weapon = upgrade = None
    rewarded = set()
    for i, rule in enumerate(ledger.rewards):
        field = f"{path}[{i}]"
        event, source, cmd = rule.when.event, rule.when.source_id, rule.then
        if event == "defeated":
            target = entities.get(source)
            combat = target.components.combat if target else None
            if squad_drops and (not target or target.zone_id not in squad_rooms or not target.components.visible):
                err("rewards.enemy", field, "squad loot requires a visible RTS opponent")
            elif not target or target.zone_id not in arenas | squad_rooms or not combat or combat.team == hero.team:
                err("rewards.enemy", field, f"expected a reachable hostile actor, got {source!r}")
            if target and target.zone_id in squad_rooms and source in rewarded:
                err("rewards.duplicate", field, "bind at most one reward per squad target")
            rewarded.add(source)
        if cmd.command == "equip":
            store = stores.get(source)
            if event != "exchanged" or not store or weapon:
                err("rewards.purchase", field, "equip requires one player exchange in the cafe")
                continue
            weapon = store
            if (
                cmd.item_id not in items or cmd.item_id in spent
                or len(store.grant) != 1 or store.grant[0].resource_id != cmd.item_id
                or store.grant[0].quantity != 1
                or len(store.price) != 1 or store.price[0].resource_id != order.payment.resource_id
            ):
                err("rewards.weapon", field, "buy one permanent item with the order currency")
            if hero.melee.damage + cmd.damage_bonus > 2_147_483_647:
                err("rewards.overflow", field, "equipped damage exceeds the melee limit")
        elif cmd.command == "grant":
            key = cmd.resource_id
            if event == "granted":
                edges[source].append(key)
            elif event != "defeated":
                err("rewards.event", field, "loot follows a defeat or another loot grant")
            if key not in items or key in drops or key in stock or key in traded or key == recipe.product_id:
                err("rewards.loot", field, f"expected a new, dedicated loot item, got {key!r}")
            drops[key] = cmd.quantity
        else:
            if event != "granted" or upgrade or cmd.exchange_id not in stores:
                err("rewards.upgrade", field, "loot must unlock one player exchange in the cafe")
                continue
            upgrade = stores[cmd.exchange_id]
    if cycle := _find_cycle(edges):
        err("rewards.cycle", path, f"instant loot cycle: {' -> '.join(cycle)}")
    for i, rule in enumerate(ledger.rewards):
        if rule.when.event == "granted" and rule.when.source_id not in drops:
            err("rewards.unavailable", f"{path}[{i}].when", f"no grant for {rule.when.source_id!r}")
    if squad_drops:
        return
    if model.build and model.build.requires_defeat and weapon and not upgrade:
        if model.build.price.resource_id not in drops:
            err("rewards.route", path, "construction requires a dedicated drop")
        return
    if not weapon or not upgrade or weapon == upgrade:
        err("rewards.route", path, "bind distinct weapon and upgrade exchanges")
        return
    if model.progression:
        # A hybrid can fund purchases through other exchanges or a demolition.
        # The bounded search checks the actual mandatory steps in graph order.
        return

    # One order and one purchase each. Count only the resources available at that step.
    def adjust(key: str, delta: int) -> None:
        stock[key] = stock.get(key, 0) + delta
        if not 0 <= stock[key] <= 2_147_483_647:
            err("rewards.unavailable", path, f"unavailable quantity or overflow for {key!r}")

    for a in recipe.ingredients:
        adjust(a.resource_id, -a.quantity)
    adjust(recipe.product_id, 1)
    adjust(recipe.product_id, -1)
    adjust(order.payment.resource_id, order.payment.quantity)
    for store in (weapon, upgrade):
        if store is upgrade:
            stock.update(drops)
        for a in store.price:
            adjust(a.resource_id, -a.quantity)
        for a in store.grant:
            adjust(a.resource_id, a.quantity)


def _rooms(model: GameIR) -> list[tuple[str, Any]]:
    """Return [(stable room id, Room)] for the IR's level layout (empty if none)."""
    if model.level_layout is None:
        return []
    return [
        (room.id if room.id is not None else f"room_{idx}", room)
        for idx, room in enumerate(model.level_layout.rooms)
    ]


def _in_room(px: float, py: float, room: Any) -> bool:
    """Tile-space containment: room.x/y is the top-left corner, width/height span."""
    return (
        room.x <= px < room.x + room.width
        and room.y <= py < room.y + room.height
    )


def _find_cycle(deps: dict[str, list[str]]) -> Optional[list[str]]:
    """DFS over bounded dependencies. Return a cycle path if any."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {qid: WHITE for qid in deps}
    stack: list[str] = []

    def visit(node: str) -> Optional[list[str]]:
        color[node] = GRAY
        stack.append(node)
        for nxt in deps.get(node, []):
            if color.get(nxt, WHITE) == GRAY:
                start = stack.index(nxt)
                return stack[start:]
            if color.get(nxt, WHITE) == WHITE:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        color[node] = BLACK
        return None

    for qid in deps:
        if color[qid] == WHITE:
            found = visit(qid)
            if found:
                return found
    return None
