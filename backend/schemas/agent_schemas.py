"""
Pydantic schemas for agent inputs and outputs.
All data exchanged between agents uses these validated models.

Single source of truth: ``backend/schemas/api_schemas.py`` re-exports
``WizardInput`` (and friends) from this module.

Phase 2 schema contract (verified by tests/test_schema_contracts.py):
- ``GameDesignDocument`` carries ``quest_complexity`` / ``dialogue_depth``
  (read by the orchestrator's skip logic and by quest/dialogue agent prompts).
- ``WizardInput`` is defined exactly once, here; ``controls`` is a dict and the
  free-text field is named ``text_description`` everywhere.
- Bare lists are not valid LLM structured-output response models, so list
  outputs are wrapped in object models: ``QuestGraphList``, ``DialogueTreeList``
  (and ``PromptUpdates``). Agents pass these wrapper *classes* to
  ``BaseAgent._call_llm(prompt, response_model)`` — never ``type(list[...])``.

Phase 9 schema contract (verified by tests/test_ir_validator.py):
- ``GameIR`` is versioned (``schema_version``, GameIR v2) and carries entity
  components (``EntityComponents``), ``camera``, ``asset_manifest``,
  ``localization_table`` and ``audio_map`` — all with backward-compatible
  defaults so previously persisted v1 IR dicts still validate.
- Localization convention: every user-visible string referenced by the IR
  (dialogue node/choice ``text_key``, interactable ``prompt_key``, quest
  ``title``, and tr()-style keys inside dialogue/quest ``conditions`` dicts)
  must exist in ``localization_table.entries[default_locale]``.
- Cross-referential consistency of a GameIR is checked by
  ``backend/services/ir_validator.py`` (not by pydantic), which reports precise
  machine-readable errors instead of raising on the first problem.

H02: ``parse_game_ir`` selects the 2D contract or the separate metric
``GameIRV3`` by version. Generation still produces v2 by default.
"""

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator
from pydantic.functional_validators import ModelWrapValidatorHandler


# ============================================================================
# Game Designer Agent Schemas
# ============================================================================

QuestLevel = Literal["none", "simple", "branching", "epic"]
DialogueLevel = Literal["none", "linear", "branching", "full_rpg"]


class WizardInput(BaseModel):
    """Input from the 14-step wizard (single source of truth for API + agents).

    Canonical shape: ``controls`` is a mapping (action -> key/button) and the
    free-text description field is named ``text_description`` on every layer
    (frontend payload, API endpoint, orchestrator state, agents).
    """
    genre: str
    perspective: str
    art_style: str
    setting: str
    scale: str
    controls: dict[str, str] = Field(default_factory=dict)
    has_saving: bool = False
    monetization: str = "none"
    quest_complexity: QuestLevel = "none"
    dialogue_depth: DialogueLevel = "none"
    lore_collection_id: Optional[int] = None
    text_description: str
    project_name: str


class DesignerInput(BaseModel):
    """Single input model for the Game Designer agent."""
    wizard_input: WizardInput
    lore_context: Optional[str] = None
    extra_context: Optional[str] = None  # Phase 11: IR-repair feedback appended to the prompt


class InteractionTarget(BaseModel):
    """An actor requested by the designer, separate from a room or quest ID."""
    source: str = Field(description="Verbatim fragment of the request that explicitly asks for this action")
    id: str = Field(min_length=1)
    kind: Literal["pickup", "interact", "dialogue"]
    subject: str = Field(min_length=1, description="Short English description of the visible object or character")
    quest_id: str | None = None
    room: str = Field(default="start", description="Requested room ID or type. Default to the start room.")

    @property
    def slot(self) -> str:
        return "item" if self.kind == "pickup" else "npc"


class GameDesignDocument(BaseModel):
    """Structured GDD output from Game Designer agent."""

    # New structured completions must declare actions. Continue accepting
    # persisted documents which predate the list.
    model_config = ConfigDict(json_schema_extra=lambda schema: schema["required"].append("interaction_targets"))
    interaction_targets: list[InteractionTarget] = Field(default_factory=list)
    title: str
    genre: str
    perspective: str
    art_style: str
    setting: str
    scale: str
    core_mechanics: list[str]
    target_audience: str
    unique_selling_points: list[str]
    module_dependencies: list[str]  # Required modules
    estimated_modules: list[str]  # Modules to generate
    quest_complexity: QuestLevel = "none"
    dialogue_depth: DialogueLevel = "none"
    lore_context: Optional[str] = None


# ============================================================================
# Audio Pipeline Schemas (ЭТАП 2 — Sound Generation)
# ============================================================================

class AudioRequest(BaseModel):
    """Структурированный запрос на генерацию звука от Showrunner/Game IR.

    Добавь поле в корневую схему GameIR / GameDesignDocument:
        audio_requests: List[AudioRequest] = Field(default_factory=list)
    """
    id: str = Field(..., description="Уникальный ID, напр. 'bgm_main_theme' или 'sfx_footstep'")
    type: Literal["bgm", "sfx"]
    description: str = Field(..., description="Смысловое описание: 'тревожный синтвейв' или 'шаги по дереву'")
    duration_sec: int = Field(default=30, ge=5, le=120)
    loop: bool = Field(default=False, description="Зацикливать ли звук (для BGM)")


# ============================================================================
# Entity Components (GameIR v2 — Phase 9)
# ============================================================================


class MovementComponent(BaseModel):
    """How an entity moves. ``behavior`` is free-form ('static', 'patrol', ...)."""

    behavior: str = "static"
    speed: float = Field(default=0.0, ge=0.0)
    patrol_radius: float = Field(default=0.0, ge=0.0)


class CombatComponent(BaseModel):
    """Damage model for hostile entities."""

    damage: int = Field(default=1, ge=0)
    attack_range: float = Field(default=32.0, ge=0.0)
    attack_cooldown_s: float = Field(default=1.0, gt=0.0)


class InteractableComponent(BaseModel):
    """Player-triggered interaction; ``dialogue_id`` must reference a DialogueTree."""

    trigger: Literal["interact", "proximity", "pickup"] = "interact"
    prompt_key: Optional[str] = Field(
        default=None, description="Localization key shown as the interaction prompt"
    )
    dialogue_id: Optional[str] = Field(
        default=None, description="ID of the DialogueTree opened by this interaction"
    )


class QuestGiverComponent(BaseModel):
    """Quests offered by this entity; IDs must reference QuestGraph.quest_id."""

    quest_ids: List[str] = Field(default_factory=list)


class SpriteComponent(BaseModel):
    """Visual representation; ``asset_id`` references AssetManifestEntry.id when set."""

    asset_id: Optional[str] = Field(
        default=None, description="Asset manifest entry id (res:// sprite asset)"
    )
    flip_h: bool = False
    z_index: int = 0


class EntityComponents(BaseModel):
    """Optional ECS-style component bundle attached to an EntityRequest (Phase 9)."""

    movement: Optional[MovementComponent] = None
    combat: Optional[CombatComponent] = None
    interactable: Optional[InteractableComponent] = None
    quest_giver: Optional[QuestGiverComponent] = None
    sprite: Optional[SpriteComponent] = None


class EntityRequest(BaseModel):
    """Сущность игрового мира (NPC, объект, враг) для Godot-интегратора.

    Интегратор превращает каждую сущность в узел Sprite2D внутри main_level.tscn,
    подставляя спрайт res://assets/sprites/<id>.png (если он существует) и
    генерируя per-entity .gd скрипт со специфичной логикой.
    """
    id: str = Field(..., description="Уникальный ID, напр. 'npc_blacksmith'")
    name: Optional[str] = Field(default=None, description="Отображаемое имя")
    type: Literal["player", "npc", "enemy", "item", "hazard", "decoration"] = "npc"
    description: str = Field(default="", description="Смысловое описание сущности")
    sprite: Optional[str] = Field(default=None, description="Имя спрайта без расширения (по умолчанию = id)")
    position_x: Optional[float] = Field(default=None, description="X-координата на уровне")
    position_y: Optional[float] = Field(default=None, description="Y-координата на уровне")
    dialogue_id: Optional[str] = Field(default=None, description="ID диалогового дерева, привязанного к сущности")
    sfx_ids: List[str] = Field(
        default_factory=list,
        description="ID звуковых эффектов из AudioRequest (type='sfx'), которые издаёт эта сущность",
    )
    components: EntityComponents = Field(
        default_factory=EntityComponents,
        description="Компоненты сущности (movement/combat/interactable/quest_giver/sprite) — GameIR v2",
    )


# ============================================================================
# Architect Agent Schemas
# ============================================================================

class ArchitecturePlan(BaseModel):
    """Scene structure and signal contract plan."""
    scene_tree: dict  # Hierarchical scene structure
    interaction_targets: list[InteractionTarget] | None = None
    required_modules: list[dict]  # Module specifications
    signal_contracts: list[dict]  # Signal definitions with module_ prefix
    asset_slots_needed: list[str]  # Which of the 10 slots are needed
    level_parameters: Optional[dict] = None  # For procedural generation
    save_system_required: bool = False


class ArchitectInput(BaseModel):
    """Single input model for the Architect agent."""
    design_document: GameDesignDocument


# ============================================================================
# Quest Designer Agent Schemas
# ============================================================================

class QuestStage(BaseModel):
    """Individual stage in a quest state machine."""
    id: str
    description: str
    type: Literal["intro", "objective", "outro"]
    requirements: Optional[list[str]] = None  # Items/flags needed
    conditions: Optional[dict] = None  # Conditions to complete
    location: Optional[str] = None
    rewards: Optional[list[dict]] = None


class QuestGraph(BaseModel):
    """Complete quest state machine graph."""
    quest_id: str
    title: str
    description: str
    stages: list[QuestStage]
    dependencies: list[str]  # Other quest IDs this depends on
    npcs_involved: list[str]
    items_required: list[str]


class QuestGraphList(BaseModel):
    """Wrapper model for the Quest Designer's list output.

    Used as the ``response_model`` passed to ``BaseAgent._call_llm`` /
    ``LLMClient.generate`` (structured-output schemas must be JSON objects,
    never bare arrays). The orchestrator reads ``.quests`` off this model.
    """
    quests: list[QuestGraph] = Field(default_factory=list)


class QuestDesignerInput(BaseModel):
    """Single input model for the Quest Designer agent."""
    # None means the producing graph node has not run. [] is authoritative.
    text_description: str | None = None
    design_document: GameDesignDocument
    architecture_plan: Optional[ArchitecturePlan] = None
    lore_context: Optional[str] = None
    extra_context: Optional[str] = None  # Phase 11: IR-repair feedback appended to the prompt
    item_registry: list[str] | None = None
    npc_registry: list[str] | None = None
    location_registry: list[str] | None = None


# ============================================================================
# Dialogue Writer Agent Schemas
# ============================================================================

class DialogueChoice(BaseModel):
    """Player choice in a dialogue node."""
    text_key: str
    next: str
    requires: Optional[str] = None  # Condition to show this choice
    action: Optional[str] = None  # Action triggered (give_item, set_flag, etc.)


class DialogueNode(BaseModel):
    """Node in a branching dialogue tree."""
    id: str
    speaker: str
    text_key: str
    choices: list[DialogueChoice]


class DialogueTree(BaseModel):
    """Complete branching dialogue tree."""
    dialogue_id: str
    npc_id: str
    trigger: str  # What triggers this dialogue
    nodes: list[DialogueNode]
    conditions: dict  # Actions and their effects


class DialogueTreeList(BaseModel):
    """Wrapper model for the Dialogue Writer's list output.

    Used as the ``response_model`` passed to ``BaseAgent._call_llm`` /
    ``LLMClient.generate`` (structured-output schemas must be JSON objects,
    never bare arrays). The orchestrator reads ``.dialogues`` off this model.
    """
    dialogues: list[DialogueTree] = Field(default_factory=list)


class DialogueWriterInput(BaseModel):
    """Single input model for the Dialogue Writer agent."""
    # None means the producing graph node has not run. [] is authoritative.
    text_description: str | None = None
    design_document: GameDesignDocument
    quest_graphs: list[QuestGraph] = Field(default_factory=list)
    lore_context: Optional[str] = None
    extra_context: Optional[str] = None  # Phase 11: IR-repair feedback appended to the prompt
    localization_keys: list[str] | None = None
    item_registry: list[str] | None = None
    flag_registry: list[str] | None = None
    quest_registry: list[str] | None = None


# ============================================================================
# Art Director Agent Schemas
# ============================================================================

AssetSlot = Literal[
    "player", "enemy", "background", "ui_button", "tileset", "item", "npc", "projectile", "hazard", "icon",
]
PlayerAnimation = Literal["idle", "walk", "attack"]


class AnimationClip(BaseModel):
    """One horizontal PNG strip. Frame i starts at (i * frame_width, 0), facing right."""

    atlas: str = Field(pattern=r"^res://assets/player_(idle|walk|attack)\.png$")
    frame_width: int = Field(gt=0)
    frame_height: int = Field(gt=0)
    frame_count: int = Field(ge=2)
    fps: float = Field(gt=0, allow_inf_nan=False)
    loop: bool


class AssetPrompt(BaseModel):
    """Prompt for generating a single asset."""
    slot: AssetSlot
    prompt: str
    negative_prompt: str = ""
    width: int = 512
    height: int = 512
    style: str
    animations: list[PlayerAnimation] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_animations(self):
        if self.animations and self.slot != "player":
            raise ValueError("Only player can request animations")
        if len(set(self.animations)) != len(self.animations):
            raise ValueError("Duplicate animation")
        return self


class _AnimatedSprite(BaseModel):
    slot: Optional[AssetSlot] = None  # absent in older manifests
    clips: dict[PlayerAnimation, AnimationClip] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_clips(self):
        for name, clip in self.clips.items():
            if self.slot != "player" or clip.atlas != f"res://assets/player_{name}.png":
                raise ValueError(f"Unexpected player atlas for {name}")
        return self


class GeneratedAsset(_AnimatedSprite):
    """Metadata for a generated asset."""
    seed: int | None = None
    path: str
    slot: AssetSlot
    asset_type: Literal["sprite", "texture", "sound", "music", "ui"]
    tags: list[str]
    dimensions: Optional[tuple[int, int]] = None
    duration_s: Optional[float] = None
    used_in: list[str]
    prompt_used: str
    provider: Literal["local", "fal", "replicate"]
    generated_at: datetime
    # Integrity only, never an authorization. Pre-S04 inputs have no expected digests.
    media_sha256_v1: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_player_sprite(self):
        for clip in self.clips.values():
            if self.asset_type != "sprite" or self.dimensions != (clip.frame_width, clip.frame_height):
                raise ValueError("Player frames must match the fallback sprite dimensions")
        return self

    @property
    def project_path(self) -> str:
        """MinIO backs up the in-project PNG. Its URI belongs to storage only."""
        return f"assets/{self.slot}.png" if self.path.startswith("minio://") else self.path


class AssetPromptsOutput(BaseModel):
    """Output from Art Director agent."""
    prompts: list[AssetPrompt]
    assets: list[GeneratedAsset]


class ArtDirectorInput(BaseModel):
    """Single input model for the Art Director agent."""
    architecture_plan: ArchitecturePlan
    lore_context: Optional[str] = None
    art_style: str = "pixel-art"


# ============================================================================
# Prompt Refiner Agent Schemas
# ============================================================================

class GenerationRecord(BaseModel):
    """One generation attempt record used by the Prompt Refiner meta-agent."""
    agent: str = "unknown"
    success: bool = False
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)


class PromptUpdate(BaseModel):
    """Updated system prompt for a single agent."""
    agent_name: str
    updated_prompt: str


class PromptUpdates(BaseModel):
    """Wrapper model for the Prompt Refiner's list output.

    Used as the ``response_model`` passed to ``BaseAgent._call_llm`` /
    ``LLMClient.generate`` (structured-output schemas must be JSON objects,
    never bare arrays).
    """
    updates: list[PromptUpdate] = Field(default_factory=list)


class PromptRefinerInput(BaseModel):
    """Single input model for the Prompt Refiner agent."""
    generation_history: list[GenerationRecord] = Field(default_factory=list)


# ============================================================================
# Coder Agent Schemas
# ============================================================================

class GeneratedFile(BaseModel):
    """A single generated file."""
    path: str
    content: str
    file_type: Literal["gdscript", "tscn", "json", "import"]
    module_id: Optional[str] = None


class CoderInput(BaseModel):
    """Input for the Coder agent."""
    architecture_plan: ArchitecturePlan
    quest_graphs: Optional[list[QuestGraph]] = None
    dialogue_trees: Optional[list[DialogueTree]] = None
    asset_paths: Optional[list[str]] = None
    level_layout: Optional[dict] = None
    text_description: Optional[str] = None  # Original actor IDs and actions before planning
    extra_context: Optional[str] = None  # GameIR or Godot import feedback


class CoderOutput(BaseModel):
    """Output from Coder agent."""
    files: list[GeneratedFile]
    modules_created: list[str]
    signals_registered: list[str]
    entities: list[EntityRequest] = Field(default_factory=list)


# ============================================================================
# QA Agent Schemas
# ============================================================================

class QAError(BaseModel):
    """Single error found by QA."""
    file_path: str
    error_type: Literal["syntax", "signal_contract", "asset_reference", "guard_violation"]
    message: str
    line_number: Optional[int] = None


class QAReport(BaseModel):
    """Quality assurance report."""
    passed: bool
    errors: list[QAError]
    warnings: list[str]
    files_checked: int
    signals_verified: int


class QAInput(BaseModel):
    """Single input model for the QA agent (deterministic code validation)."""
    coder_output: CoderOutput
    asset_paths: list[str] = Field(default_factory=list)
    signal_contracts: list[dict] = Field(default_factory=list)


# ============================================================================
# Playtest Agent Schemas
# ============================================================================

class PlaytestMetrics(BaseModel):
    """Metrics collected during playtest."""
    fps_avg: float
    fps_min: float
    engine_errors: int
    module_errors: int
    crashed: bool = False
    timed_out: bool = False
    reached_end_point: bool = False
    rooms_visited: list[str] = Field(default_factory=list)
    camera_displacement: float = Field(default=0.0, ge=0, description="Viewport center displacement in world pixels")
    items_collected: int = 0
    npcs_interacted: int = 0
    quests_started: int = 0
    quests_completed: int = 0
    dialogues_opened: int = 0
    player_deaths: int = 0
    stuck_frames: int = 0


PlaytestAction = Literal["move", "interact", "collect", "attack", "talk"]


class VisualQAVerdict(BaseModel):
    """Visual assessment of the captured frames, independent of runtime stability."""
    verdict: Literal["pass", "fail"]
    summary: str = Field(min_length=1, description="Briefly explain the verdict using visible evidence.")


class PlaytestReport(PlaytestMetrics):
    """Playtest results."""
    success: bool = False
    stability_score: float  # 0-100
    fps_avg: float = 0.0
    fps_min: float = 0.0
    engine_errors: int = 0
    module_errors: int = 0
    has_start_point: bool = False
    has_end_point: bool = False
    has_line_of_sight: bool = False
    frames_rendered: int = 0
    scene: str = ""
    actions_executed: list[PlaytestAction] = Field(default_factory=list)
    player_displacement: float = 0.0
    log_paths: list[str] = Field(default_factory=list)
    screenshots: list[str] = Field(default_factory=list)
    visual_qa: VisualQAVerdict | None = None
    log_output: str = ""
    import_errors: list[QAError] = Field(default_factory=list)
    error_message: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)


class PlaytestConfig(BaseModel):
    """Configuration for playtest run."""
    workspace_path: str
    max_frames: int = Field(default=900, gt=0)
    timeout_seconds: int = Field(default=60, gt=0)
    room_route: list[str] = Field(
        default_factory=list, description="For move actions, steer through these room IDs from spawn to exit."
    )
    scenario: list[PlaytestAction] = Field(
        default_factory=lambda: ["move", "interact", "collect", "attack", "talk"], min_length=1
    )


# ============================================================================
# Level Generator Schemas
# ============================================================================

class Room(BaseModel):
    """Room in a procedurally generated level."""
    x: int
    y: int
    width: int
    height: int
    room_type: str
    id: Optional[str] = Field(
        default=None,
        description="Стабильный идентификатор комнаты ('room_0'); "
        "если отсутствует — вычисляется как 'room_{index}' (GameIR v2, Phase 9)",
    )


class Corridor(BaseModel):
    """Corridor connecting rooms."""
    start: tuple[int, int]
    end: tuple[int, int]
    width: int


class LevelLayout(BaseModel):
    """Procedurally generated level layout.

    Phase 10: layouts are produced by the deterministic geometry engines in
    ``backend/services/levelgen`` (seeded BSP / cellular automata / WFC /
    random walk), never "imagined" by the LLM. The optional ``grid`` field
    carries the real tile map as ``height`` row-major strings of exactly
    ``width`` characters each (``'#'`` wall, ``'.'`` floor); every room,
    corridor and spawn point refers to cells of that grid, and start->end
    reachability is verified with BFS before a layout is returned.
    """
    algorithm: str
    seed: int | None = None
    width: int
    height: int
    rooms: list[Room]
    corridors: list[Corridor]
    points_of_interest: list[dict]
    enemy_spawn_points: list[tuple[int, int]]
    item_spawn_points: list[tuple[int, int]]
    start_room: str
    end_room: str
    validation_passed: bool = False
    grid: Optional[list[str]] = Field(
        default=None,
        description=(
            "Tile map rows ('#' wall, '.' floor), row-major; when present each "
            "row has exactly `width` chars and there are exactly `height` rows "
            "(Phase 10 deterministic levelgen)."
        ),
    )


class LevelGeneratorInput(BaseModel):
    """Single input model for the Level Generator agent."""
    architecture_plan: ArchitecturePlan
    max_enemy_density: float = 0.5
    max_item_density: float = 0.5


# ============================================================================
# Localization Schemas
# ============================================================================

class LocalizationEntry(BaseModel):
    """Single localization string."""
    key: str
    value: str
    category: str  # quest, dialogue, item, ui, npc


class LocalizationFile(BaseModel):
    """Complete localization file."""
    locale: str = Field(description="Language code with optional region, e.g. en, pt_BR or ru-RU. Omit .json.")
    strings: dict[str, str]  # key -> value mapping


class LocalizationOutput(BaseModel):
    """Output from Localization Manager."""
    entries: list[LocalizationEntry]
    localization_files: list[LocalizationFile]
    missing_keys: list[str]  # tr() calls without keys


class LocalizationInput(BaseModel):
    """Single input model for the Localization Manager agent."""
    dialogue_trees: list[DialogueTree] = Field(default_factory=list)
    quest_graphs: list[QuestGraph] = Field(default_factory=list)
    generated_file_paths: list[str] = Field(default_factory=list)
    required_keys: list[str] = Field(default_factory=list)
    missing_keys: list[str] = Field(default_factory=list)
    extra_context: Optional[str] = None


# ============================================================================
# Game IR — корневая схема (объявлена после всех зависимых схем)
# ============================================================================

# The default is the 2D generation format, independent of newer readers.
GAME_IR_SCHEMA_VERSION = 2
GAME_IR_V3_SCHEMA_VERSION = 3


class UnsupportedGameIRVersionError(ValueError):
    """A reader or builder cannot process the declared GameIR version."""


def _game_ir_version(data: Any) -> int:
    if isinstance(data, Mapping):
        version = data.get("schema_version", GAME_IR_SCHEMA_VERSION)
    else:
        version = getattr(data, "schema_version", GAME_IR_SCHEMA_VERSION)
    if type(version) is not int or version not in (1, GAME_IR_SCHEMA_VERSION, GAME_IR_V3_SCHEMA_VERSION):
        raise UnsupportedGameIRVersionError(f"Unsupported GameIR schema_version={version!r}")
    return version


def require_2d_ir(data: Any) -> None:
    """Check both serialized IR and agent state before dropping unknown fields."""
    if _game_ir_version(data) == GAME_IR_V3_SCHEMA_VERSION:
        raise UnsupportedGameIRVersionError("2D assembly cannot consume GameIR v3")
    # Old checkpoints include files/validation. Keep tolerating those extras
    # without silently turning an untagged 3D world into an empty 2D game.
    world_fields = {
        "zones", "start_zone_id", "spawn_transform", "mode_graph", "ledger", "player_combat", "asset_recipes",
        "material_profile",
    }
    if isinstance(data, Mapping) and world_fields.intersection(data):
        raise UnsupportedGameIRVersionError("3D world fields require schema_version 3")


class CameraConfig(BaseModel):
    """Камера игрока; значения совпадают с настройками godot_core camera controller."""

    mode: Literal["top_down", "platformer", "first_person"] = "top_down"
    follow_smoothing: float = Field(default=0.1, ge=0.0, le=1.0)
    zoom: float = Field(default=1.0, gt=0.0)
    deadzone_px: int = Field(default=48, ge=0)


class AssetManifestEntry(_AnimatedSprite):
    """Одна запись манифеста ассетов. ``path`` — res://-путь внутри Godot-проекта."""

    id: str = Field(..., description="Уникальный ID ассета")
    path: str = Field(..., description="res:// путь к файлу внутри проекта")
    kind: Literal["sprite", "audio", "music", "tileset", "ui", "font", "other"] = "sprite"
    entity_id: Optional[str] = Field(
        default=None, description="Ссылка на EntityRequest.id (для спрайтов сущностей)"
    )
    audio_request_id: Optional[str] = Field(
        default=None, description="Ссылка на AudioRequest.id (для аудио-ассетов)"
    )


class LocalizationTable(BaseModel):
    """Локализационная таблица: locale -> (ключ -> строка). Ключи используются в tr()."""

    default_locale: str = "en"
    entries: dict[str, dict[str, str]] = Field(default_factory=dict)

    def keys_for(self, locale: str) -> set[str]:
        """Return the set of tr() keys defined for *locale* (empty if unknown)."""
        return set(self.entries.get(locale, {}))


class AudioMapZone(BaseModel):
    """Звуковая зона уровня: привязка BGM/SFX к прямоугольной области."""

    id: str
    rect: tuple[float, float, float, float] = Field(
        ..., description="(x, y, width, height) в пикселях уровня"
    )
    bgm_id: Optional[str] = Field(default=None, description="AudioRequest.id (type='bgm')")
    sfx_ids: List[str] = Field(default_factory=list)


class AudioMap(BaseModel):
    """Карта звука уровня: зоны + глобальные эмбиент-слои."""

    zones: List[AudioMapZone] = Field(default_factory=list)
    ambient: List[str] = Field(
        default_factory=list, description="ID фоновых слоёв из AudioRequest (bgm или sfx)"
    )


class GameIR(BaseModel):
    """Game Intermediate Representation — корневая схема игры для пайплайна.

    Агрегирует GDD, структурированные запросы на аудио, сущности мира,
    квесты и диалоги — всё, что нужно Godot-интегратору для сборки проекта.

    GameIR v2 (Phase 9) добавляет ``schema_version``, ``genre_template_id``,
    компоненты сущностей (:class:`EntityComponents`), ``camera``,
    ``asset_manifest``, ``localization_table`` и ``audio_map`` — все новые поля
    имеют безопасные значения по умолчанию, поэтому сериализованные IR версии 1
    загружаются без изменений (backward compatibility).
    """
    schema_version: Literal[1, 2] = GAME_IR_SCHEMA_VERSION
    genre_template_id: Optional[str] = None
    design_document: Optional[GameDesignDocument] = None
    audio_requests: List[AudioRequest] = Field(default_factory=list)
    entities: List[EntityRequest] = Field(default_factory=list)
    quests: List[QuestGraph] = Field(default_factory=list)
    dialogues: List[DialogueTree] = Field(default_factory=list)
    level_layout: Optional[LevelLayout] = None
    camera: CameraConfig = Field(default_factory=CameraConfig)
    asset_manifest: List[AssetManifestEntry] = Field(default_factory=list)
    localization_table: LocalizationTable = Field(default_factory=LocalizationTable)
    audio_map: AudioMap = Field(default_factory=AudioMap)

    @model_validator(mode="before")
    @classmethod
    def check_version(cls, data: Any) -> Any:
        require_2d_ir(data)
        return data


# ============================================================================
# GameIR v3 — metric 3D data, independent of 2D pixel and tile coordinates
# ============================================================================

MAX_IR3_ZONES = 64
MAX_IR3_ENTITIES = 4096
MAX_IR3_ASSET_RECIPES = 64
MAX_IR3_MODES = 64
MAX_IR3_STATES = MAX_IR3_ZONES * MAX_IR3_MODES
MAX_IR3_TRANSITIONS = 8192
WorldId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")]


class _IR3Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, revalidate_instances="always")


class Vector3(_IR3Model):
    x: float
    y: float
    z: float


_Length = Annotated[float, Field(ge=0.001, le=100)]
_Offset = Annotated[float, Field(ge=-100, le=100)]
_Degrees = Annotated[float, Field(ge=-360, le=360)]


class AssetSize3D(Vector3):
    x: _Length
    y: _Length
    z: _Length


class AssetOffset3D(Vector3):
    x: _Offset
    y: _Offset
    z: _Offset


class AssetRotation3D(Vector3):
    """Local YXZ Euler angles in degrees, Y up, forward along -Z."""

    x: _Degrees
    y: _Degrees
    z: _Degrees


HexColor3D = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
_UnitInterval = Annotated[float, Field(ge=0, le=1)]


class Surface3D(_IR3Model):
    """Two sRGB endpoints. Noise is the modulation depth around their midpoint."""

    palette: list[HexColor3D] = Field(min_length=2, max_length=2)
    roughness: _UnitInterval
    metallic: _UnitInterval
    noise: _UnitInterval
    scale: float = Field(default=1, ge=0.25, le=4)


class RockSurface3D(_IR3Model):
    """Static boulders share the stone palette and scale (tile repeats per world metre)."""

    kind: Literal["rock"]
    quality: Literal["simple", "triplanar"] = "simple"


class NaturalMaterials3D(_IR3Model):
    name: Literal["natural"]
    seed: int = Field(default=53, ge=0, le=65535)
    bake: bool = False
    props: dict[WorldId, Literal["wood", "metal", "stone"] | RockSurface3D] = Field(
        default_factory=dict, max_length=MAX_IR3_ENTITIES,
    )
    wood: Surface3D = Surface3D(palette=["#632807", "#EFA252"], roughness=0.64, metallic=0, noise=0.93)
    metal: Surface3D = Surface3D(palette=["#165E9B", "#DDFAFF"], roughness=0.32, metallic=0.82, noise=0.90)
    stone: Surface3D = Surface3D(palette=["#403A40", "#C9BFB0"], roughness=0.94, metallic=0, noise=0.90)

    @property
    def rocks(self) -> dict[str, RockSurface3D]:
        return {key: value for key, value in self.props.items() if isinstance(value, RockSurface3D)}


MaterialProfile3D = Literal["ink"] | NaturalMaterials3D


class AssetMaterial3D(_IR3Model):
    kind: Literal["wood", "metal", "ceramic", "glass", "stone", "plastic", "rubber", "fabric"]
    color_index: int = Field(ge=0, le=7)


class AssetPart3D(_IR3Model):
    """A primitive positioned relative to its parent's center."""

    shape: Literal["box", "cylinder", "sphere", "capsule", "torus"]
    dimensions_m: AssetSize3D
    offset_m: AssetOffset3D
    rotation_degrees: AssetRotation3D
    material_index: int = Field(ge=0, le=7)


class AssetDetail3D(AssetPart3D):
    # A finite schema also bounds depth for providers that inline JSON Schema references.
    children: list[AssetPart3D] = Field(default_factory=list, max_length=4)


class AssetRecipe(_IR3Model):
    """One local model in meters. Material 0 covers the root. IDs never denote paths."""

    schema_version: Literal[1]
    asset_id: WorldId
    owner_id: WorldId
    slot: AssetSlot
    shape: Literal["table", "chair", "door", "character", "mug", "tool", "reward", "box", "cylinder", "sphere", "capsule"]
    details: list[AssetDetail3D] = Field(max_length=8)
    dimensions_m: AssetSize3D
    rotation_degrees: AssetRotation3D
    pivot: AssetOffset3D = Field(description="Origin in meters from the unrotated bounding box center.")
    palette: list[HexColor3D] = Field(min_length=1, max_length=8)
    materials: list[AssetMaterial3D] = Field(min_length=1, max_length=8)
    collision: Literal["none", "box", "capsule", "convex_hull"]
    seed: int = Field(ge=0, le=2_147_483_647)

    @field_validator("schema_version", mode="before")
    @classmethod
    def integer_version(cls, value: Any) -> Any:
        # Literal[1] alone also compares equal to True and 1.0.
        if type(value) is not int:
            raise ValueError("Expected integer asset recipe version")
        return value

    @model_validator(mode="after")
    def check_parts(self) -> "AssetRecipe":
        if any(abs(getattr(self.pivot, axis)) * 2 > getattr(self.dimensions_m, axis) for axis in "xyz"):
            raise ValueError("Pivot must lie inside the asset bounds")
        if any(m.color_index >= len(self.palette) for m in self.materials):
            raise ValueError("Unknown palette index")
        parts = [part for detail in self.details for part in (detail, *detail.children)]
        if len(parts) > 16:
            raise ValueError("At most 16 parts across both detail levels")
        if any(part.material_index >= len(self.materials) for part in parts):
            raise ValueError("Unknown material index")
        return self


AssetRecipes3D = Annotated[list[AssetRecipe], Field(max_length=MAX_IR3_ASSET_RECIPES)]


class LocalTransform3D(_IR3Model):
    """Local position in meters, Euler angles in YXZ order and dimensionless scale."""

    position: Vector3
    rotation_degrees: Vector3 = Field(default_factory=lambda: Vector3(x=0, y=0, z=0))
    scale: Vector3 = Field(default_factory=lambda: Vector3(x=1, y=1, z=1))


class Room3D(_IR3Model):
    """Interior dimensions in local meters. The floor is centered at the zone origin."""

    width: float = Field(default=10.0, gt=0)
    depth: float = Field(default=8.0, gt=0)
    height: float = Field(default=3.0, gt=0)


class Zone3D(_IR3Model):
    zone_id: WorldId
    transform: LocalTransform3D = Field(description="Relative to the world root.")
    room: Room3D = Field(default_factory=Room3D)


class Interactable3D(_IR3Model):
    """The enclosing entity owns the action. Each radius is in world meters."""

    action: Literal["grant_token"]
    token_id: WorldId
    radius: float = Field(default=1.5, gt=0)
    one_shot: bool = True


class Melee3D(_IR3Model):
    """One successful swing consumes the cooldown. Radius is in world meters."""

    damage: int = Field(ge=1, le=2_147_483_647)
    radius: float = Field(ge=0.1, le=10)
    cooldown_ms: int = Field(ge=1, le=2_147_483_647)


class Projectile3D(_IR3Model):
    """One straight shot from the player's first-person camera."""

    speed_mps: float = Field(default=32, ge=1, le=1000)
    lifetime_ms: int = Field(default=750, ge=1, le=5000)
    damage: int = Field(default=2, ge=1, le=2_147_483_647)
    cooldown_ms: int = Field(default=160, ge=1, le=60_000)


class Combat3D(_IR3Model):
    team: WorldId
    max_health: int = Field(ge=1, le=2_147_483_647)
    melee: Melee3D | None = None
    projectile: Projectile3D | None = None


Brain3D = Literal["worker", "enemy"]


class EntityComponents3D(_IR3Model):
    """Omitted bodies use graph trigger/entry bindings, otherwise a static box."""

    body: Literal["actor", "static", "rigid", "trigger"] | None = None
    asset_id: WorldId | None = None
    visible: bool = True
    interactable: Interactable3D | None = None
    combat: Combat3D | None = None
    brain: Brain3D | None = None


class Entity3D(_IR3Model):
    entity_id: WorldId = Field(description="Stable across zones and independent of list order.")
    zone_id: WorldId
    transform: LocalTransform3D = Field(description="Relative to the zone identified by zone_id.")
    components: EntityComponents3D = Field(default_factory=EntityComponents3D)


class Mode3D(_IR3Model):
    """Named control, camera and UI presets can vary independently."""

    mode_id: WorldId
    controls: WorldId
    camera: WorldId
    ui: WorldId
    allowed_actions: list[WorldId] = Field(max_length=64)


class ModeState3D(_IR3Model, frozen=True):
    """A graph node is a (zone, mode) pair. Position is independent."""

    zone_id: WorldId
    mode_id: WorldId


class RequiredGoal3D(_IR3Model):
    """Omit mode_id to accept a visit in any mode."""

    zone_id: WorldId
    mode_id: WorldId | None = None


class RuntimeFlag3D(_IR3Model):
    """A boolean game-state flag to check at runtime. No expressions or scripts."""

    flag: WorldId


class ResourceAmount3D(_IR3Model):
    resource_id: WorldId
    # Sparse balances. Keep JSON numbers exact even when Godot decodes them as doubles.
    quantity: int = Field(gt=0, le=2_147_483_647)


class Transition3D(_IR3Model):
    """A trigger has at most one destination in each source state."""

    trigger_id: WorldId = Field(description="Entity in the source zone.")
    source: ModeState3D
    target: ModeState3D
    entry_point_id: WorldId | None = Field(
        default=None, description="Target-zone entity transform. Omit only to keep position in the same zone."
    )
    action: WorldId | None = Field(default=None, description="Required player action, if any, in the source mode.")
    condition: bool | RuntimeFlag3D | ResourceAmount3D = True


class ModeGraph3D(_IR3Model):
    """Start in the world's start_zone_id. Each required goal needs a path from there.

    Every reachable state needs a path to an ending, or back to the start in
    an open-ended game. A terminal state ends play and has no outgoing triggers.
    """

    start_mode_id: WorldId
    modes: list[Mode3D] = Field(min_length=1, max_length=MAX_IR3_MODES)
    transitions: list[Transition3D] = Field(default_factory=list, max_length=MAX_IR3_TRANSITIONS)
    required_goals: list[RequiredGoal3D] = Field(default_factory=list, max_length=MAX_IR3_STATES + MAX_IR3_ZONES)
    terminal_states: list[ModeState3D] = Field(default_factory=list, max_length=MAX_IR3_STATES)


class Resource3D(_IR3Model):
    resource_id: WorldId
    kind: Literal["item", "currency"]


ResourceBundle3D = Annotated[list[ResourceAmount3D], Field(min_length=1, max_length=64)]


class Inventory3D(_IR3Model):
    owner_id: WorldId
    items: ResourceBundle3D


class Exchange3D(_IR3Model):
    """E at entity_id pays the full price from source_id and credits recipient_id."""

    entity_id: WorldId
    source_id: WorldId
    recipient_id: WorldId
    price: ResourceBundle3D
    grant: ResourceBundle3D


class Recipe3D(_IR3Model):
    """One batch consumes the ingredients and produces one item."""

    recipe_id: WorldId
    ingredients: ResourceBundle3D
    product_id: WorldId
    duration_ms: int = Field(gt=0, le=2_147_483_647)


class FollowUp3D(_IR3Model):
    """One more batch at the same station, in the same currency."""

    order_id: WorldId
    payment: int = Field(gt=0, le=2_147_483_647)


class Order3D(_IR3Model):
    """A ticket and optional follow-up. The price is in game currency."""

    order_id: WorldId
    recipe_id: WorldId
    station_id: WorldId
    customer_id: WorldId
    worker_id: WorldId | None = None
    payment: ResourceAmount3D
    follow_up: FollowUp3D | None = None
    after_visit: WorldId | None = None


class RewardCondition3D(_IR3Model):
    event: Literal["exchanged", "defeated", "granted"]
    source_id: WorldId


class Equip3D(_IR3Model):
    command: Literal["equip"]
    item_id: WorldId
    damage_bonus: int = Field(gt=0, le=2_147_483_647)


class GrantLoot3D(ResourceAmount3D):
    command: Literal["grant"]


class Unlock3D(_IR3Model):
    command: Literal["unlock"]
    exchange_id: WorldId


class RewardRule3D(_IR3Model):
    """One journaled consequence of a committed player action or loot grant."""

    rule_id: WorldId
    when: RewardCondition3D
    then: Equip3D | GrantLoot3D | Unlock3D = Field(discriminator="command")


class Ledger3D(_IR3Model):
    """Local to one game session. Omitted balances start at zero."""

    resources: list[Resource3D] = Field(min_length=1, max_length=64)
    initial: list[Inventory3D] = Field(default_factory=list, max_length=MAX_IR3_ENTITIES + 1)
    exchanges: list[Exchange3D] = Field(default_factory=list, max_length=MAX_IR3_ENTITIES)
    recipes: list[Recipe3D] = Field(default_factory=list, max_length=64)
    order: Order3D | None = None
    rewards: list[RewardRule3D] = Field(default_factory=list, max_length=64)


class Build3D(_IR3Model):
    """One catalog entry. The builder owns the footprint, zone and controls."""

    object_id: Literal["workbench"]
    price: ResourceAmount3D
    requires_defeat: WorldId | None = None


class GoalConditions3D(_IR3Model):
    """Conjunction on the current state. Resources are held, never implicitly spent."""

    at: RequiredGoal3D | None = None
    resources: list[ResourceAmount3D] = Field(default_factory=list, max_length=64)
    quests: list[WorldId] = Field(default_factory=list, max_length=64)
    workers_alive: list[WorldId] = Field(default_factory=list, max_length=64)
    built: WorldId | None = None


class QuestEffect3D(_IR3Model):
    """Observe a catalog effect by its owner. Only the catalog can change balances."""

    event: Literal["token", "exchanged", "cooked", "served", "defeated", "worker_lost", "selected", "built", "entered"]
    source_id: WorldId


GoalPhrase3D = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Quest3D(_IR3Model):
    quest_id: WorldId
    phrase: GoalPhrase3D
    mode_id: Literal["walk", "combat", "rts", "sandbox"]
    when: GoalConditions3D = Field(default_factory=GoalConditions3D)
    effect: QuestEffect3D


class FinalGoal3D(GoalConditions3D):
    phrase: GoalPhrase3D


class Progression3D(_IR3Model):
    """All quests must occur on one playthrough before the final condition holds."""

    quests: list[Quest3D] = Field(default_factory=list, max_length=64)
    final: FinalGoal3D


class ProgressionCheck3D(_IR3Model):
    """Computed by the validator, never accepted from the planner."""

    status: Literal["reachable", "deadlock", "unknown"]
    runtime_check_required: bool
    explored: int
    dependency_ids: list[WorldId]
    witness: list[str]


class Flight3D(_IR3Model):
    """Two landing pads in one metric room. Height is measured from the first pad."""

    launch_id: WorldId = "west"
    landing_id: WorldId = "east"
    max_height: float = Field(default=3.0, ge=2, le=4)
    speed: float = Field(default=5.0, ge=1, le=6)
    vertical_speed: float = Field(default=3.0, ge=1, le=3)
    fall_y: float = Field(default=-3.0, ge=-10, le=-2)


class GameIRV3(_IR3Model):
    """3D world with a required version tag and explicit, game-wide IDs."""

    schema_version: Literal[3]
    units: Literal["meters"] = "meters"
    up_axis: Literal["Y"] = "Y"
    ground_plane: Literal["XZ"] = "XZ"
    zones: list[Zone3D] = Field(min_length=1, max_length=MAX_IR3_ZONES)
    entities: list[Entity3D] = Field(default_factory=list, max_length=MAX_IR3_ENTITIES)
    asset_recipes: AssetRecipes3D = Field(default_factory=list)
    material_profile: MaterialProfile3D = "ink"
    start_zone_id: WorldId
    spawn_transform: LocalTransform3D = Field(description="Player spawn relative to start_zone_id.")
    mode_graph: ModeGraph3D | None = None
    progression: Progression3D | None = None
    ledger: Ledger3D | None = None
    build: Build3D | None = None
    player_combat: Combat3D | None = None
    player_clips: bool = False
    navigation: bool = False
    flight: Flight3D | None = None

    @property
    def player_id(self) -> str:
        """Resolve the same implicit spawn ID for validation and scene creation."""
        ids = {e.entity_id for e in self.entities}
        if "player" not in ids:
            return "player"
        return next(f"player_{i}" for i in range(len(ids) + 1) if f"player_{i}" not in ids)


# Installed separately by the trusted v3 builder. No host paths in planner or world input.
ModuleId3D = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
ModuleStateValue3D = bool | Annotated[int, Field(ge=-2_147_483_648, le=2_147_483_647)]
ModuleVersion3D = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){2}$")]


class ModulePoint3D(_IR3Model):
    """Local identity and position in a host zone. Only the builder chooses the node type."""

    entity_id: WorldId
    zone_id: WorldId
    position: AssetOffset3D


class ModuleObject3D(ModulePoint3D):
    body: Literal["static", "actor", "rigid"]
    asset_id: WorldId | None = None
    interactable: Interactable3D | None = None


class ModuleResource3D(_IR3Model):
    """H28 recipes only. The filename must also match the recipe's local asset ID."""

    path: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}\.json$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ModuleManifest3D(_IR3Model):
    module_id: ModuleId3D
    version: ModuleVersion3D
    api_version: str
    requires: dict[ModuleId3D, ModuleVersion3D] = Field(max_length=64)
    entry_points: list[ModulePoint3D] = Field(max_length=64)
    exit_points: list[ModulePoint3D] = Field(max_length=64)
    objects: list[ModuleObject3D] = Field(max_length=256)
    local_state: dict[WorldId, ModuleStateValue3D] = Field(max_length=256)
    resources: list[ModuleResource3D] = Field(max_length=MAX_IR3_ASSET_RECIPES)


# The prompt planner can name objects and describe assets. Placement, controls, resource
# paths and the player belong to the trusted builder.
class PlannedEntity3D(_IR3Model):
    entity_id: WorldId
    zone_id: WorldId
    body: Literal["static", "actor", "rigid", "trigger"]
    asset_id: WorldId | None = None
    combat: Combat3D | None = None
    brain: Brain3D | None = None


class PlannedAction3D(_IR3Model):
    action: Literal["grant_token"]
    entity_id: WorldId
    token_id: WorldId


class PlannedDoor3D(_IR3Model):
    trigger_id: WorldId
    target_zone_id: WorldId
    action: Literal["interact"]
    requires_entity_id: WorldId | None = None
    requires_resource: ResourceAmount3D | None = None


class GamePlan3D(_IR3Model):
    counter_side: Literal["left", "right"] = "left"
    start_zone_id: WorldId
    zones: list[WorldId] = Field(min_length=1, max_length=MAX_IR3_ZONES)
    entities: list[PlannedEntity3D] = Field(max_length=MAX_IR3_ENTITIES)
    asset_recipes: AssetRecipes3D = Field(default_factory=list)
    material_profile: MaterialProfile3D = "ink"
    actions: list[PlannedAction3D] = Field(max_length=MAX_IR3_ENTITIES)
    transitions: list[PlannedDoor3D] = Field(max_length=MAX_IR3_TRANSITIONS)
    ledger: Ledger3D | None = None
    player_combat: Combat3D | None = None
    combat_zones: list[WorldId] = Field(default_factory=list, max_length=MAX_IR3_ZONES)
    player_clips: bool = False
    navigation: bool = False
    flight: Flight3D | None = None
    first_person_zone: WorldId | None = None
    rts: bool = False
    build: Build3D | None = None
    progression: Progression3D | None = None

    def gameplay(self) -> "GamePlan3D":
        """Keep exact route matching independent of paint. Validate the full IR before building."""
        return self.model_copy(update={"material_profile": "ink"})


class CafeLoop3D(_IR3Model):
    """Terms of one drink, one weapon and one loot recipe. No executable fields."""

    cafe: WorldId
    dungeon: WorldId
    ingredient: WorldId
    drink: WorldId
    payment: int = Field(gt=0, le=2_147_483_647)
    weapon: WorldId
    price: int = Field(gt=0, le=2_147_483_647)
    enemy: WorldId
    loot: WorldId
    recipe: WorldId


class WorkshopGoals3D(_IR3Model):
    serve: GoalPhrase3D
    buy: GoalPhrase3D
    duel: GoalPhrase3D
    defend: GoalPhrase3D
    build: GoalPhrase3D
    wallet: GoalPhrase3D


class HybridLoop3D(_IR3Model):
    """One drink, a weapon, a dungeon drop and a defended workshop."""

    cook: WorldId
    ingredient: WorldId
    weapon: WorldId
    enemy: WorldId
    loot: WorldId
    payment: int = Field(gt=0, le=2_147_483_647)
    price: int = Field(gt=0, le=2_147_483_647)
    drop: int = Field(gt=0, le=2_147_483_647)
    cost: int = Field(gt=0, le=2_147_483_647)
    phrases: WorkshopGoals3D


class ModelSet3D(_IR3Model):
    material_profile: MaterialProfile3D = "ink"
    room: WorldId
    table: WorldId
    tool: WorldId
    reward: WorldId
    table_width_m: float = Field(default=1.8, ge=0.4, le=4)


class ModelSetReply3D(_IR3Model):
    unsupported: list[WorldId] = Field(max_length=32)
    models: ModelSet3D | None = None


class HybridReply3D(_IR3Model):
    unsupported: list[WorldId] = Field(max_length=32)
    hybrid_loop: HybridLoop3D | None = None


class PlannerReply3D(_IR3Model):
    unsupported: list[WorldId] = Field(max_length=32)
    cafe_loop: CafeLoop3D | None = None
    plan: GamePlan3D | None = None

    @model_validator(mode="wrap")
    @classmethod
    def unsupported_capabilities(cls, data: Any, handler: ModelWrapValidatorHandler) -> "PlannerReply3D":
        """Never let schema repair silently replace an unknown action or body with a supported one."""
        try:
            return handler(data)
        except ValidationError as exc:
            issues = exc.errors()
            if all(e["type"] == "literal_error" and e["loc"][-1] in {"action", "body"} for e in issues):
                return handler({"unsupported": [e["input"] for e in issues]})
            raise


def decode_model_json(data: str | bytes) -> Any:
    """Treat nesting beyond the JSON parser limit as invalid input, before Pydantic runs."""
    try:
        return json.loads(data)
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds the decoder limit") from exc


def parse_game_ir(data: dict[str, Any] | str | bytes | GameIR | GameIRV3) -> GameIR | GameIRV3:
    """Read the declared shape. Use validate_game_ir for IDs and references.

    Missing versions are historical v1-shaped 2D data with v2 defaults.
    Explicit v1 retains its tag. Never infer a version from coordinates.
    """
    if isinstance(data, str | bytes):
        data = decode_model_json(data)
    if _game_ir_version(data) == GAME_IR_V3_SCHEMA_VERSION:
        return GameIRV3.model_validate(data)
    return GameIR.model_validate(data)


# ============================================================================
# Orchestration Schemas
# ============================================================================

class GenerationRequest(BaseModel):
    """Complete generation request."""
    request_type: Literal["create", "update", "incremental"]
    wizard_input: Optional[WizardInput] = None
    project_id: Optional[int] = None
    affected_modules: Optional[list[str]] = None


class GenerationResult(BaseModel):
    """Result of a generation attempt."""
    success: bool
    attempt_number: int
    credits_charged: int
    stability_score: Optional[float] = None
    error_message: Optional[str] = None
    files_generated: int = 0
    modules_created: list[str] = []
