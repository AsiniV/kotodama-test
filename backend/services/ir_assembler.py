"""GameIR v2 assembler + validation-error attribution (Phase 11).

Turns the *agent outputs* held in :class:`GenerationState` into a single
validated :class:`~backend.schemas.agent_schemas.GameIR`:

- ``assemble_game_ir(state)`` maps every upstream output (GDD, quest graphs,
  dialogue trees, level layout, art assets, localization entries) onto the IR
  fields — entities with ECS components, rooms/spawns from ``LevelLayout``,
  ``asset_manifest``, ``audio_map``, ``localization_table`` — and runs the
  deterministic Phase-9 semantic validator (:func:`validate_game_ir`) over the
  result.  It never raises on bad content: structural problems are converted
  into :class:`IRError` items so callers always receive a
  :class:`AssemblyResult` with an actionable report.
- ``attribute_ir_errors(report)`` maps each :class:`IRError` back to the agent
  node responsible for the offending IR section (e.g. ``refs.missing_dialogue``
  under ``entities[3]`` → ``dialogue_writer``, the same error under a
  ``components.interactable`` path → ``quest_designer``) and renders per-agent
  feedback text that can be injected into the retrying agent's prompt.

The orchestrator wires ``ir_assembler`` between ``persist_files`` and ``qa``:
on validation failure it routes back to the responsible agent (bounded by
``MAX_IR_RETRIES``), after which the run fails/rolls back with the assembled
error text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Union

from pydantic import ValidationError

from backend.schemas.agent_schemas import (
    GAME_IR_SCHEMA_VERSION,
    AudioMap,
    AudioMapZone,
    AudioRequest,
    CameraConfig,
    DialogueTree,
    EntityRequest,
    GameDesignDocument,
    GameIR,
    InteractableComponent,
    LevelLayout,
    LocalizationOutput,
    QuestGraph,
    QuestGiverComponent,
    SpriteComponent,
    UnsupportedGameIRVersionError,
    require_2d_ir,
)
from backend.validators import DialogueTreeValidator, QuestGraphValidator
from backend.services.godot_integrator import primary_player, room_rect_pixels
from backend.services.ir_validator import (
    IRError,
    ValidationReport,
    _dedupe,
    validate_game_ir,
)

__all__ = [
    "AssemblyResult",
    "assemble_game_ir",
    "finalize_localization",
    "attribute_ir_errors",
    "format_agent_feedback",
    "AGENT_NODE_FOR_SECTION",
    "MAX_IR_RETRIES",
]

#: Bounded retries for IR-validation feedback loops inside the graph.
MAX_IR_RETRIES = 2

#: IR top-level section (dot-path prefix) -> agent node that owns it.  Used as
#: the fallback attribution when no more specific rule matches.
AGENT_NODE_FOR_SECTION: dict[str, str] = {
    "design_document": "designer",
    "audio_requests": "showrunner",
    "entities": "coder",
    "quests": "quest_designer",
    "dialogues": "dialogue_writer",
    "level_layout": "level_generator",
    "asset_manifest": "art_director",
    "audio_map": "level_generator",
    "localization_table": "localization",
    "camera": "architect",
}

#: Error codes owned by the Localization Manager regardless of their path —
#: every tr() key referenced anywhere in the IR must exist in its table.
_LOCALIZATION_CODES = frozenset({"l10n.missing_key"})


def _section_of(path: str) -> str:
    """Top-level IR section name of a validator dot-path (``$`` → ``''``)."""
    if not path or path == "$":
        return ""
    head = path.split(".", 1)[0]
    return head.split("[", 1)[0]


def attribute_ir_errors(report: ValidationReport) -> dict[str, list[IRError]]:
    """Group validation errors by the agent node responsible for fixing them.

    Attribution rules (most specific wins):

    1. ``l10n.*`` codes → ``localization`` (the Localization Manager owns the
       tr() table, wherever the missing key is referenced);
    2. interactable and quest-giver component paths → ``quest_designer``
       (the coder mirrors quest/objective definitions into interactable
       components, so dangling interaction targets are its contract violation);
    3. any other path → :data:`AGENT_NODE_FOR_SECTION` lookup on the path's
       top-level section; unknown sections fall back to ``coder`` (it authors
       the code-side IR inputs).
    """
    grouped: dict[str, list[IRError]] = {}
    for err in report.errors:
        grouped.setdefault(_responsible_node(err), []).append(err)
    return grouped


def _responsible_node(err: IRError) -> str:
    if err.code in _LOCALIZATION_CODES or _section_of(err.path) == "localization_table":
        return "localization"
    if _section_of(err.path) == "entities" and any(
        component in err.path for component in (".components.interactable", ".components.quest_giver")
    ):
        return "quest_designer"
    return AGENT_NODE_FOR_SECTION.get(_section_of(err.path), "coder")


def format_agent_feedback(node: str, errors: Iterable[IRError]) -> str:
    """Actionable, multi-line feedback text for one agent's retry prompt."""
    lines = [f"GameIR validation failed. Fix these {node} issues and re-run:"]
    for err in errors:
        lines.append(f"- [{err.code}] {err.path}: {err.message}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Assembly helpers
# --------------------------------------------------------------------------- #


def _model(obj: Any, model_cls: type, *, strict: bool = True) -> Any:
    """Coerce a model instance / dict / None into *model_cls*.

    With ``strict=False`` invalid inputs degrade to ``None`` instead of raising
    (used for optional state fields fed by stub/partial agents).
    """
    if obj is None:
        return None
    if isinstance(obj, model_cls):
        return obj
    if isinstance(obj, Mapping):
        try:
            return model_cls.model_validate(obj)
        except ValidationError:
            if strict:
                raise
            return None
    if strict:
        return model_cls.model_validate(obj)
    return None  # pragma: no cover - defensive


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _room_id(room: Any, index: int) -> str:
    rid = getattr(room, "id", None)
    if isinstance(rid, str) and rid:
        return rid
    return f"room_{index}"


def _in_room(layout: Any, x: float, y: float) -> bool:  # pragma: no cover - parity helper
    for room in getattr(layout, "rooms", []) or []:
        rx = getattr(room, "x", 0)
        ry = getattr(room, "y", 0)
        rw = getattr(room, "width", 0)
        rh = getattr(room, "height", 0)
        if rx <= x < rx + rw and ry <= y < ry + rh:
            return True
    return False


def _first_spawn_in_room(layout: Any, points: Iterable[Any], room: Any) -> Optional[tuple[int, int]]:
    for point in points or []:
        try:
            px, py = int(point[0]), int(point[1])
        except (TypeError, ValueError, IndexError):
            continue
        if (
            getattr(room, "x", 0) <= px < getattr(room, "x", 0) + getattr(room, "width", 0)
            and getattr(room, "y", 0) <= py < getattr(room, "y", 0) + getattr(room, "height", 0)
        ):
            return (px, py)
    return None


def _slot_entity_type(slot: str) -> str:
    return {
        "player": "player",
        "npc": "npc",
        "enemy": "enemy",
        "item": "item",
        "hazard": "hazard",
    }.get(slot, "decoration")


def _default_audio_requests(wizard: Any) -> list[AudioRequest]:
    """Baseline audio budget derived from the wizard config.

    No agent currently emits :class:`AudioRequest`s (see PHASE_NOTES Phase 11
    adjacent bug #1), so the assembler seeds one looping BGM request plus one
    UI blip SFX; the API audio endpoint and the godot integrator consume them.
    """
    theme = (getattr(wizard, "setting", "") or "").strip() or (
        getattr(wizard, "genre", "") or "game"
    )
    return [
        AudioRequest(
            id="bgm_main_theme",
            type="bgm",
            description=f"Looping main theme for {theme}",
            duration_sec=60,
            loop=True,
        ),
        AudioRequest(
            id="sfx_ui_select",
            type="sfx",
            description="Short UI selection blip",
            duration_sec=5,
            loop=False,
        ),
    ]


def _collect_npc_ids(
    quests: Iterable[QuestGraph], dialogues: list[DialogueTree], explicit_entities: list[Any]
) -> list[str]:
    """Stable de-duplicated NPC ids from quests, dialogues and entities."""
    ids: list[str] = []
    for quest in quests:
        ids.extend(str(n) for n in (getattr(quest, "npcs_involved", None) or []))
    for dlg in dialogues:
        npc = getattr(dlg, "npc_id", None)
        if npc:
            ids.append(str(npc))
    for ent in explicit_entities:
        eid = getattr(ent, "id", None) or (ent.get("id") if isinstance(ent, Mapping) else None)
        etype = getattr(ent, "type", None) or (ent.get("type") if isinstance(ent, Mapping) else None)
        if eid and (etype in (None, "npc")):
            ids.append(str(eid))
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i and i not in seen:
            seen.add(i)
            out.append(i)
    return out


def _build_entities(
    assets: list[Any],
    explicit_entities: list[Any],
    layout: Any,
    dialogues: list[DialogueTree],
    quest_by_id: Mapping[str, Any],
    asset_ids: set[str],
    audio_request_ids: set[str],
    declared: set[str],
) -> tuple[list[EntityRequest], dict[str, str]]:
    """Merge slot-derived entities, quest NPCs and explicit entity requests."""
    entities: dict[str, EntityRequest] = {}
    dialogue_ids = {d.dialogue_id for d in dialogues}
    authored = [
        ent.model_copy(deep=True) for raw in explicit_entities
        if (ent := _model(raw, EntityRequest, strict=False)) is not None
    ]

    def get_or_create(eid: str, etype: str = "npc") -> EntityRequest:
        ent = entities.get(eid)
        if ent is None:
            ent = EntityRequest(id=eid, name=eid.replace("_", " ").title(), type=etype)
            entities[eid] = ent
        return ent

    # 1. Reserve the sprite slot in spawn order, using the controller's original ID.
    player = primary_player(authored)
    slot_owners: dict[str, str] = {}
    speakers = {d.npc_id for d in dialogues}
    targets = [e for e in authored if e.components.interactable or e.id in speakers]

    for asset in assets:
        if getattr(asset, "asset_type", None) != "sprite":
            continue
        slot = str(asset.slot)
        owner = player.id if slot == "player" and player is not None else slot
        if slot in ("item", "npc"):
            matching = [e for e in targets if e.type == slot]
            if slot == "npc":
                matching = [e for e in matching if e.id in speakers] or matching
            visible = [e for e in matching if e.id in declared]
            if visible:
                owner = visible[0].id
                for other in visible:
                    get_or_create(other.id, slot).components.sprite = SpriteComponent(asset_id=_asset_id(asset))
            elif len(matching) == 1 and not any(e.id == slot for e in authored):
                owner = matching[0].id
        ent = get_or_create(owner, _slot_entity_type(slot))
        slot_owners[slot] = owner
        ent.components.sprite = SpriteComponent(asset_id=_asset_id(asset))

    # 2. Quest NPCs → npc entities wired to their dialogue + given quests.
    for npc_id in _collect_npc_ids(quest_by_id.values(), dialogues, explicit_entities):
        ent = get_or_create(npc_id, "npc")
        for dlg in dialogues:
            if str(getattr(dlg, "npc_id", "")) == npc_id:
                did = str(dlg.dialogue_id)
                if did in dialogue_ids:
                    ent.dialogue_id = did
                    ent.components.interactable = InteractableComponent(
                        trigger="interact",
                        prompt_key=f"{did}_prompt",
                        dialogue_id=did,
                    )
                break
        given = [qid for qid, q in quest_by_id.items() if npc_id in [str(n) for n in (q.npcs_involved or [])]]
        if given:
            ent.components.quest_giver = QuestGiverComponent(quest_ids=given)

    # 3. Overlay coder-authored fields on the slot and NPC bindings.
    for ent in authored:
        existing = entities.get(ent.id)
        if existing is None:
            entities[ent.id] = ent
            continue
        fields = {name: getattr(ent, name) for name in ent.model_fields_set - {"components"}}
        for name in ent.components.model_fields_set:
            component = getattr(ent.components, name)
            if component is not None:
                if name == "sprite" and (ent is player or ent in targets) and existing.components.sprite:
                    # Preserve authored flip/z-order even when the coder guessed the asset ID.
                    component.asset_id = existing.components.sprite.asset_id
                if name == "interactable" and existing.dialogue_id and not component.dialogue_id:
                    component = component.model_copy(update={"dialogue_id": existing.dialogue_id})
                setattr(existing.components, name, component)
        entities[ent.id] = existing.model_copy(update=fields)

    result = list(entities.values())

    # 4. Positions: place entities inside rooms deterministically (tile space).
    if layout is not None and layout.rooms:
        rooms = list(layout.rooms)
        enemy_rooms = [r for r in rooms if getattr(r, "room_type", "") in ("enemy", "combat", "boss")] or rooms
        item_rooms = [r for r in rooms if getattr(r, "room_type", "") in ("item", "treasure")] or rooms
        enemy_i = item_i = generic_i = 0
        for ent in result:
            if ent.position_x is not None and ent.position_y is not None:
                continue
            if ent.type == "enemy":
                room = enemy_rooms[enemy_i % len(enemy_rooms)]
                enemy_i += 1
            elif ent.type == "item":
                room = item_rooms[item_i % len(item_rooms)]
                item_i += 1
            else:
                room = rooms[generic_i % len(rooms)]
                generic_i += 1
            center_x = room.x + room.width // 2
            center_y = room.y + room.height // 2
            spawn = _first_spawn_in_room(layout, layout.enemy_spawn_points, room) if ent.type == "enemy" else None
            if spawn is None:
                spawn = _first_spawn_in_room(layout, layout.item_spawn_points, room) if ent.type == "item" else None
            ent.position_x, ent.position_y = spawn if spawn is not None else (center_x, center_y)
    elif layout is None:
        # Layout-free scenes use pixel coordinates and the historical (100, 100) spawn.
        for ent in result:
            if ent.position_x is None:
                ent.position_x = 100
            if ent.position_y is None:
                ent.position_y = 100

    # 5. Reference sanitisation: keep only references that resolve inside the IR.
    for ent in result:
        if ent.dialogue_id is not None and ent.dialogue_id not in dialogue_ids:
            ent.dialogue_id = None
        ent.sfx_ids = [s for s in ent.sfx_ids if s in audio_request_ids]
        interactable = ent.components.interactable
        if interactable is not None and interactable.dialogue_id not in (None, "") \
                and interactable.dialogue_id not in dialogue_ids:
            interactable.dialogue_id = None
            if ent.components.quest_giver is None:
                ent.components.interactable = None
        giver = ent.components.quest_giver
        if giver is not None:
            giver.quest_ids = [q for q in giver.quest_ids if q in quest_by_id]
            if not giver.quest_ids:
                ent.components.quest_giver = None
        sprite = ent.components.sprite
        if sprite is not None and sprite.asset_id not in asset_ids:
            ent.components.sprite = None

    return result, slot_owners


def _translated_entries(output: LocalizationOutput | None, default_locale: str) -> dict[str, dict[str, str]]:
    table: dict[str, dict[str, str]] = {}
    if isinstance(output, Mapping):
        output = _model(output, LocalizationOutput, strict=False)
    if output is None:
        return table
    for entry in output.entries:
        if entry.value.strip():
            table.setdefault(default_locale, {})[entry.key] = entry.value
    for loc_file in output.localization_files:
        translations = {key: text for key, text in loc_file.strings.items() if text.strip()}
        table.setdefault(loc_file.locale, {}).update(translations)
    return table


def _build_localization_table(
    loc_output: Any,
    quests: list[Any],
    dialogues: list[Any],
    entities: list[EntityRequest],
    default_locale: str,
) -> dict[str, dict[str, str]]:
    """Locale map guaranteed to define every tr() key the IR references.

    Seeds from the Localization Manager's ``LocalizationOutput`` (best effort —
    it may legitimately be absent since that stage runs after assembly), then
    fills in quest titles/stages, dialogue node/choice keys and interact
    prompts with humanised placeholder strings so the validator's l10n pass is
    meaningful.  The Localization Manager refines the values later.
    """
    table = _translated_entries(loc_output, default_locale)

    def humanise(key: str) -> str:
        return key.replace("_", " ").strip().title() or key

    def put(key: str, value: Optional[str] = None) -> None:
        if not key:
            return
        bucket = table.setdefault(default_locale, {})
        bucket.setdefault(key, value if value is not None else humanise(key))

    def _put_condition_keys(emit, conditions: Any) -> None:
        """Mirror ir_validator's condition tr() extraction (keys/text_key/{k:v})."""
        if not isinstance(conditions, dict):
            return
        text_key = conditions.get("text_key")
        if isinstance(text_key, str) and text_key:
            emit(text_key)
        keys_field = conditions.get("keys")
        if isinstance(keys_field, list):
            for k in keys_field:
                if isinstance(k, str) and k:
                    emit(k)
        for k, v in conditions.items():
            if k in ("text_key", "keys"):
                continue
            if isinstance(v, str) and v:
                emit(k)

    for quest in quests:
        put(quest.title)
        for stage in quest.stages:
            put(f"{quest.quest_id}_{stage.id}")
            # QuestStage.conditions is checked by ir_validator via getattr on
            # the *stage* object (condition_keys(stage, ...)).
            _put_condition_keys(put, getattr(stage, "conditions", None))
    for dlg in dialogues:
        _put_condition_keys(put, dlg.conditions)
        for node in dlg.nodes:
            put(node.text_key)
            for choice in node.choices:
                put(choice.text_key)
    for ent in entities:
        interactable = ent.components.interactable
        if interactable is not None and interactable.prompt_key:
            put(interactable.prompt_key, f"Interact with {ent.name or ent.id}")
    return table


def _asset_id(asset: Any) -> str:
    """Stable manifest id for a GeneratedAsset (no ``id`` field on the model)."""
    explicit = getattr(asset, "id", None)
    if isinstance(explicit, str) and explicit:
        return explicit
    from pathlib import Path as _P

    stem = _P(str(asset.path)).stem
    return f"{asset.asset_type}_{stem}".replace("-", "_")


def _build_asset_manifest(assets: list[Any], slot_owners: dict[str, str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for asset in assets:
        aid = _asset_id(asset)
        if aid in seen:
            continue
        seen.add(aid)
        kind = {
            "sprite": "sprite",
            "texture": "other",
            "sound": "audio",
            "music": "music",
            "ui": "ui",
        }.get(str(getattr(asset, "asset_type", "sprite")), "other")
        path = asset.project_path
        if path.startswith("assets/"):
            path = f"res://{path}"
        entry: dict[str, Any] = {"id": aid, "path": path, "kind": kind, "slot": asset.slot, "clips": asset.clips}
        if kind == "sprite":
            entry["entity_id"] = slot_owners[str(asset.slot)]
        entries.append(entry)
    return entries


def _build_audio_map(layout: LevelLayout | None, audio_requests: list[AudioRequest]) -> AudioMap:
    """Assign tracks in request order, reusing them when there are more rooms."""
    bgm_ids = [a.id for a in audio_requests if a.type == "bgm"]
    sfx_ids = [a.id for a in audio_requests if a.type == "sfx"]
    zones = [
        AudioMapZone(
            id=f"zone_{_room_id(room, idx)}",
            rect=room_rect_pixels(room),
            bgm_id=bgm_ids[idx % len(bgm_ids)] if bgm_ids else None,
            sfx_ids=[sfx_ids[idx % len(sfx_ids)]] if sfx_ids else [],
        )
        for idx, room in enumerate(layout.rooms if layout and audio_requests else [])
    ]
    return AudioMap(zones=zones, ambient=bgm_ids[:1])


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


@dataclass
class AssemblyResult:
    """Outcome of :func:`assemble_game_ir`."""

    ir: Optional[GameIR]
    report: ValidationReport
    agent_feedback: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Use the same attribution for draft assembly and final translation checks."""
        if not self.agent_feedback:
            self.agent_feedback = {
                node: format_agent_feedback(node, errors)
                for node, errors in attribute_ir_errors(self.report).items()
            }

    @property
    def ok(self) -> bool:
        return self.report.ok

    @property
    def error_summary(self) -> str:
        return self.report.render()


def finalize_localization(
    ir: GameIR, output: LocalizationOutput | None, previous_output: LocalizationOutput | None = None,
) -> AssemblyResult:
    """Replace draft strings with agent-supplied text and validate the IR sent to the build."""
    table = ir.localization_table
    locale = table.default_locale
    # Reproduce only the assembler's provisional strings, including for old
    # checkpoints. Retain authored text and confirm any identical translations
    # from the agent output that originally supplied them.
    seeds = _build_localization_table(None, ir.quests, ir.dialogues, ir.entities, locale).get(locale, {})
    entries = {lang: strings.copy() for lang, strings in table.entries.items()}
    if seeds:
        entries[locale] = {
            key: text for key, text in entries.get(locale, {}).items() if text != seeds.get(key) and text.strip()
        }
    for source in (previous_output, output):
        for lang, strings in _translated_entries(source, locale).items():
            entries.setdefault(lang, {}).update(strings)
    localized_table = table.model_copy(update={"entries": entries})
    localized_ir = ir.model_copy(update={"localization_table": localized_table})
    report = validate_game_ir(localized_ir, check_files=False)
    # Include stage IDs in the same repair as missing dialogue, quest or prompt keys.
    for key in sorted(seeds.keys() - localized_table.keys_for(locale) - report.missing_keys):
        report.errors.append(IRError(
            "l10n.missing_key", f"localization_table.entries[{locale!r}]", f"No translation for {key!r}",
            missing_key=key,
        ))
    return AssemblyResult(ir=localized_ir, report=report)


def _check_story_references(
    quests: list[QuestGraph], dialogues: list[DialogueTree], authored: list[Any], layout: LevelLayout | None,
) -> list[IRError]:
    """Resolve pending IDs against producers, never against synthesized NPCs or slot placeholders."""
    actors = [_model(raw, EntityRequest, strict=False) for raw in authored]
    npcs = {e.id for e in actors if e and e.type == "npc"}
    items = {e.id for e in actors if e and e.type == "item"}
    rooms = {key for room in (layout.rooms if layout else []) for key in (room.id, room.room_type) if key}
    flags = {choice.action.split(":")[1] for tree in dialogues for node in tree.nodes
             for choice in node.choices if choice.action and choice.action.startswith("set_flag:")}
    stages = {q.quest_id: {stage.id for stage in q.stages} for q in quests}
    quest_check = QuestGraphValidator(items, npcs, rooms, flags)
    dialogue_check = DialogueTreeValidator(item_registry=items, flag_registry=flags, locations=rooms,
                                           quest_registry=set(stages), stages=stages)
    errors = []
    for i, quest in enumerate(quests):
        for message in quest_check.references(quest):
            errors.append(IRError("refs.quest", f"quests[{i}]", message))
    for i, tree in enumerate(dialogues):
        if tree.npc_id not in npcs:
            errors.append(IRError("refs.missing_npc", f"dialogues[{i}].npc_id", f"unknown NPC: {tree.npc_id}"))
        for message in dialogue_check.references(tree):
            errors.append(IRError("refs.dialogue", f"dialogues[{i}]", message))
    return errors


def assemble_game_ir(
    state: Union[Mapping[str, Any], Any],
    *,
    default_locale: str = "en",
    genre_template_id: Optional[str] = None,
    check_files: bool = False,
    project_root: Any = None,
) -> AssemblyResult:
    """Build a validated GameIR v2 from orchestrator ``GenerationState`` outputs.

    Accepts a mapping (state dict) or any object exposing the state keys as
    attributes.  Never raises on invalid agent content: structural failures
    become ``schema.invalid`` errors in the returned report, and semantic
    failures come from :func:`validate_game_ir` (run with ``check_files=False``
    by default — generated files may not be persisted yet at assembly time).
    """
    try:
        require_2d_ir(state)
    except UnsupportedGameIRVersionError as exc:
        error = IRError("schema.version_unsupported", "schema_version", str(exc))
        return AssemblyResult(ir=None, report=ValidationReport(errors=[error], warnings=[]))

    def get(key: str, default: Any = None) -> Any:
        if isinstance(state, Mapping):
            return state.get(key, default)
        return getattr(state, key, default)

    design_document = _model(get("gdd"), GameDesignDocument, strict=False)

    layout = _model(get("level_layout"), LevelLayout, strict=False)
    if layout is not None and getattr(layout, "rooms", None):
        # Stable room ids ('room_<i>') so start/end_room and zone refs resolve.
        for idx, room in enumerate(layout.rooms):
            if not getattr(room, "id", None):
                room.id = _room_id(room, idx)
        # Legacy agent/stub layouts may still reference rooms by the pre-v2
        # positional names ('r0', 'r1').  Remap only those exact legacy forms;
        # any other unknown start/end ref stays untouched so the validator
        # reports level.unknown_start_room / level.unknown_end_room (which the
        # orchestrator attributes to level_generator for a bounded repair).
        room_ids = {room.id for room in layout.rooms}
        positional = {f"r{idx}": room.id for idx, room in enumerate(layout.rooms)}
        for endpoint in ("start_room", "end_room"):
            current = getattr(layout, endpoint, None)
            if isinstance(current, str) and current not in room_ids:
                replacement = positional.get(current)
                if replacement is not None:
                    setattr(layout, endpoint, replacement)

    quests = [q for q in (_model(q, QuestGraph, strict=False) for q in _as_list(get("quest_graphs"))) if q is not None]
    dialogues = [d for d in (_model(d, DialogueTree) for d in _as_list(get("dialogue_trees"))) if d is not None]

    audio_raw = get("audio_requests")
    # An explicit [] is a silent game. Only seed requests when none were supplied.
    effects: dict[str, str] = {}
    if audio_raw is None:
        audio_raw = _default_audio_requests(get("wizard_input"))
        # Replace the generic room cue with a local effect for physical
        # operations. Reuse a single sound for repetitions of one object.
        sounds: dict[str, AudioRequest] = {}
        for target in design_document.interaction_targets if design_document else []:
            if target.kind != "interact":
                continue
            if target.subject not in sounds:
                sounds[target.subject] = AudioRequest(
                    id=f"sfx_action_{len(sounds)}", type="sfx",
                    description=f"single {target.subject} strike", duration_sec=5,
                )
            effects[target.id] = sounds[target.subject].id
        if sounds:
            audio_raw = [a for a in audio_raw if a.type == "bgm"] + list(sounds.values())
    audio_requests = [_model(x, AudioRequest) for x in _as_list(audio_raw) if x is not None]

    camera = _model(get("camera"), CameraConfig, strict=False) or CameraConfig()
    perspective = (getattr(get("wizard_input"), "perspective", "") or "").lower()
    if not isinstance(get("camera"), (CameraConfig, Mapping)):
        perspective = perspective.strip().replace("-", "_").replace(" ", "_")
        if perspective == "first_person":
            camera.mode = "first_person"
        elif perspective == "side_scroller" or "platform" in perspective:
            camera.mode = "platformer"

    quest_by_id = {q.quest_id: q for q in quests}

    assets = _as_list(get("generated_assets"))
    asset_ids = {_asset_id(asset) for asset in assets}
    audio_request_ids = {a.id for a in audio_requests}

    entities, slot_owners = _build_entities(
        assets, _as_list(get("entities")), layout, dialogues, quest_by_id, asset_ids, audio_request_ids,
        {t.id for t in design_document.interaction_targets} if design_document else set(),
    )

    manifest = _build_asset_manifest(assets, slot_owners)
    localization_entries = _build_localization_table(get("localization_output"), quests, dialogues, entities, default_locale)
    for actor in entities:
        if actor.id in effects:
            actor.sfx_ids = [effects[actor.id]]
    audio_map = _build_audio_map(layout, [a for a in audio_requests if a.id not in effects.values()])

    payload: dict[str, Any] = {
        "schema_version": GAME_IR_SCHEMA_VERSION,
        "genre_template_id": genre_template_id,
        "design_document": design_document,
        "audio_requests": audio_requests,
        "entities": entities,
        "quests": quests,
        "dialogues": dialogues,
        "level_layout": layout,
        "camera": camera,
        "asset_manifest": manifest,
        "localization_table": {"default_locale": default_locale, "entries": localization_entries},
        "audio_map": audio_map,
    }

    errors = _check_story_references(quests, dialogues, _as_list(get("entities")), layout)
    model: Optional[GameIR] = None
    try:
        model = GameIR.model_validate(payload)
    except ValidationError as exc:
        for issue in exc.errors():
            loc = ".".join(str(p) for p in issue["loc"]) or "$"
            errors.append(IRError(code="schema.invalid", path=loc, message=str(issue["msg"])))

    if model is not None:
        report = validate_game_ir(model, project_root=project_root, check_files=check_files)
        errors = _dedupe([*errors, *report.errors])
        warnings = report.warnings
    else:
        warnings = []

    final_report = ValidationReport(errors=errors, warnings=warnings)
    return AssemblyResult(ir=model, report=final_report)
