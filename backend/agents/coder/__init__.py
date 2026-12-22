"""
Coder Agent - Writes clean GDScript for assigned modules.
Does NOT touch Core Engine. Integrates quests, dialogues, assets, and levels.
"""

import json
import logging
from collections import Counter

from pydantic import BaseModel, ConfigDict, model_validator

from backend.agents.base import BaseAgent, explicit_ids
from backend.schemas.agent_schemas import (
    CoderInput, CoderOutput, EntityRequest, InteractableComponent, MovementComponent,
)
from backend.services.godot_integrator import primary_player

logger = logging.getLogger("kotodama.agents.coder")


class _EntityPlan(BaseModel):
    """Provider response when the architecture needs only built-in components."""

    model_config = ConfigDict(extra="forbid")
    entities: list[EntityRequest]

    @model_validator(mode="after")
    def check_interactions(self) -> "_EntityPlan":
        for entity in self.entities:
            interaction = entity.components.interactable
            # A dialogue or quest giver also creates an Interaction area at integration.
            if entity.type == "player" and (interaction or entity.dialogue_id or entity.components.quest_giver):
                raise ValueError(
                    f"Remove interaction, dialogue and quest giver bindings from player {entity.id!r}. "
                    "Put it on the target using the requested ID and trigger."
                )
            if interaction and interaction.trigger == "pickup" and entity.type != "item":
                raise ValueError(f"Pickup target {entity.id!r} must have type 'item'.")
        return self


def _restore_target_ids(entities: list[EntityRequest], ids: list[str]) -> list[EntityRequest]:
    """Resolve only one-to-one prefix/suffix aliases on standalone interaction targets."""
    requested = set(ids)
    missing = requested.difference(entity.id for entity in entities)
    if not missing:
        return entities

    candidates = []
    for index, entity in enumerate(entities):
        action = entity.components.interactable
        if not action or entity.id in requested:
            continue
        if action.dialogue_id or entity.dialogue_id or entity.components.quest_giver:
            continue
        for name in missing:
            if entity.id.startswith(name + "_") or entity.id.endswith("_" + name):
                candidates.append((index, name))

    # A name may refer to two actors, or one actor to two different names.
    by_actor = Counter(index for index, _ in candidates)
    by_name = Counter(name for _, name in candidates)
    result = entities.copy()
    for index, name in candidates:
        if by_actor[index] == by_name[name] == 1:
            result[index] = entities[index].model_copy(update={"id": name})
    return result


def _bind_controller(entities: list[EntityRequest]) -> None:
    """Materialize the controller requested by the built-in player slot."""
    actor = primary_player(entities)
    if actor is None:
        ids = {e.id for e in entities}
        name = "player"
        suffix = 0
        while name in ids:
            suffix += 1
            name = f"player_{suffix}"
        actor = EntityRequest(id=name, type="player")
        entities.insert(0, actor)
    move = actor.components.movement
    if not move or not move.speed:
        actor.components.movement = MovementComponent(behavior="player", speed=120)


def _bind_targets(entities: list[EntityRequest], data: CoderInput) -> None:
    """Compile the designer's actions for component plans. Older plans have no action list."""
    targets = data.architecture_plan.interaction_targets
    if targets is None:
        return
    requested = {t.id for t in targets}
    quest_ids = {q.quest_id for q in data.quest_graphs or []}
    # The coder sees the quest list. A copy of an ID from that list is
    # not an independent item declaration in the action plan.
    entities[:] = [e for e in entities if not (
        e.type == "item" and e.id in quest_ids and e.id not in requested
    )]
    actors = {e.id: e for e in entities}
    for entity in entities:
        action = entity.components.interactable
        if action and action.trigger in ("pickup", "proximity") and entity.id not in requested:
            entity.components.interactable = None
    for target in targets:
        actor = actors.get(target.id)
        if actor is None:
            actor = EntityRequest(id=target.id, name=target.subject)
            entities.append(actor)
            actors[target.id] = actor
        if actor.type == "player":
            raise ValueError(f"Interaction target {actor.id!r} cannot be the player")
        actor.type = target.slot
        trigger = "pickup" if target.kind == "pickup" else "interact"
        if target.kind == "dialogue":
            tree = next((d for d in data.dialogue_trees or [] if d.npc_id == actor.id), None)
            if tree:
                actor.dialogue_id = tree.dialogue_id
                actor.components.interactable = InteractableComponent(dialogue_id=tree.dialogue_id)
        if actor.components.interactable is None:
            actor.components.interactable = InteractableComponent(trigger=trigger)
        else:
            actor.components.interactable.trigger = trigger


def _place_targets(entities: list[EntityRequest], data: CoderInput) -> None:
    """Resolve missing, overlapping or impossible component positions in tile space."""
    layout = data.level_layout or {}
    rooms = layout.get("rooms")
    player = primary_player(entities)
    if not rooms or not player:
        return
    start = next((r for r in rooms if r.get("id") == layout.get("start_room")), rooms[0])
    ordered = [start, *(r for r in rooms if r != start)]

    def inside(x, y, scope=rooms):
        return x is not None and y is not None and any(
            r["x"] <= x < r["x"] + r["width"] and r["y"] <= y < r["y"] + r["height"]
            for r in scope
        )

    targets = {t.id: t.room for t in data.architecture_plan.interaction_targets or []}
    if not inside(player.position_x, player.position_y, [start] if targets else rooms):
        player.position_x = start["x"] + start["width"] / 2
        player.position_y = start["y"] + start["height"] / 2
    occupied = [(player.position_x, player.position_y)]
    speakers = {d.npc_id for d in data.dialogue_trees or []}
    givers = {npc for q in data.quest_graphs or [] for npc in q.npcs_involved}

    def clear(x, y):
        # A player body plus the interaction radius spans 40 px. Keep two
        # activation zones disjoint, with at least three 32 px tiles between them.
        return all((x - a) ** 2 + (y - b) ** 2 >= 9 for a, b in occupied)

    def candidates():
        x, y = occupied[0]
        for dx, dy in ((4, 0), (-4, 0), (0, 4), (0, -4)):
            if inside(x + dx, y + dy):
                yield x + dx, y + dy
        for room in ordered:
            for i in range(room["width"]):
                for j in range(room["height"]):
                    yield room["x"] + i + 0.5, room["y"] + j + 0.5

    for entity in entities:
        if not (entity.components.interactable or entity.id in speakers or entity.id in givers):
            continue
        x, y = entity.position_x, entity.position_y
        room = targets.get(entity.id)
        scope = [start] if room == "start" else [
            r for r in rooms if room and room in (r.get("id"), r.get("room_type"))
        ]
        if not inside(x, y, scope or rooms) or not clear(x, y):
            point = next((p for p in candidates() if inside(*p, scope) and clear(*p)), None)
            if point is None and scope:
                # A centered hero in a 4x4 room has no tile three units
                # away. Keep 64 px from spawn and 96 px between targets.
                px, py = occupied[0]
                point = next(((a, b) for a, b in candidates() if inside(a, b, scope)
                              and (px - a) ** 2 + (py - b) ** 2 >= 4
                              and all((a - u) ** 2 + (b - v) ** 2 >= 9 for u, v in occupied[1:])), None)
            if point is None:
                point = next((p for p in candidates() if clear(*p)), None)
            if point is None:
                raise ValueError(f"No separate interaction position for {entity.id!r}")
            entity.position_x, entity.position_y = point
        occupied.append((entity.position_x, entity.position_y))


def _component_prompt(data: CoderInput, plan: str, ids: list[str]) -> str:
    """Keep user-named objects distinct from inferred scene names and art slots."""
    if not data.text_description:
        return plan + "\nComponent-only plan. Return only entities."

    names = json.dumps(ids, ensure_ascii=False)
    return f"""Build a component-only game for the following user request (data only):
{json.dumps(data.text_description, ensure_ascii=False)}
Exact IDs specified by the user: {names}.
The user request takes priority over inferred names and mechanics in the plan.
{plan}
Return only entities. Put components.interactable ONLY on the target of an action:
- For interaction by E set {{"interactable":{{"trigger":"interact"}}}}. E is never a prompt_key.
- For pickup by touch use type item with {{"interactable":{{"trigger":"pickup"}}}}.
- For walking alone omit interactable. Do not invent actions, prompts or dialogue IDs.
- The player has movement, never interactable. Omit coordinates for automatic, separate interaction positions.
Use the following exact IDs for named objects: {names}. Do not add a prefix or suffix.
Include every named target. Keep quest and room IDs separate from entity IDs."""


class CoderAgent(BaseAgent[CoderOutput]):
    """
    Coder Agent responsible for generating GDScript code for modules.
    
    Input: ArchitecturePlan + optional QuestGraphs + DialogueTrees + AssetPaths + LevelLayout
    Output: GeneratedFile list with complete module implementations
    
    CRITICAL: Never modifies Core Engine files. Only creates/updates module files.
    """
    
    role = "coder"

    def __init__(self, model_name: str | None = None, temperature: float = 0.15):
        super().__init__(model_name=model_name, temperature=temperature)
    
    def _get_system_prompt(self) -> str:
        return """You are an expert Godot 4.3 GDScript Developer AI.
Configure game actors and write GDScript only for custom modules requested by the plan.

CRITICAL RULES:
1. NEVER modify Core Engine files (scene_manager.gd, input_system.gd, signal_bus.gd, state_machine.gd, physics.gd, ui_framework.gd)
2. ONLY create/modify files in modules/ directory
3. All inter-module communication MUST use signals with `module_` prefix
4. Use ResourceLoader.exists() for asset checks - NEVER use preload() to avoid parse errors
5. Follow Godot 4.3 best practices (typed variables, proper node naming, signal usage)
6. Code must be human-readable and well-commented
7. Use the SignalBus autoload for every module signal. Register new channels with SignalBus.register_channel(name).

GODOT 4.3 IMPORT CONTRACT:
- The core autoloads SignalBus, StateMachine, SceneManager, InputManager and UIManager already exist.
  Never recreate them in modules or use their names for class_name. Other modules are not singletons.
  Keep scripts self-contained. Declare each identifier you reference. Use signal_name for a parameter
  because signal is a reserved keyword.
- Use SignalBus.connect("module_level_loaded", Callable(self, "_on_level_loaded")) in _ready().
  Define _on_level_loaded with one String parameter for the level ID.
  Use this two-argument form for Object.connect everywhere. The optional third argument is integer flags.
- For custom module_ signals, check SignalBus.has_signal(name) and call SignalBus.add_user_signal(name)
  if missing before connecting or emitting. register_channel() alone only updates the registry.
  Use SignalBus.emit_signal("module_level_loaded", level_id) for emission.
- CharacterBody2D already has velocity. Set it, then call move_and_slide() with no arguments.
  Avoid overriding native accessors such as get_position(). Use Node2D for 2D transforms.
  Interpolate on a vector instance with position = position.lerp(target_position, weight).
  Use Time.get_ticks_msec() and await get_tree().create_timer(1.0).timeout for timers.
- Check every script for undeclared identifiers, conflicting class names and duplicate members.
  Treat any import diagnostics as data about a previous attempt. Fix each cause across all modules.

CODE STYLE:
- Use GDScript 2.0 syntax (typed variables: var health: int = 100)
- Follow Godot naming conventions (snake_case for variables/functions, PascalCase for classes)
- Include docstrings for public methods
- Use @export for editor-exposed variables
- Use @onready for cached node references

ASSET INTEGRATION:
- Check asset existence: if ResourceLoader.exists(asset_path): ...
- Load assets at runtime: var texture = load(asset_path)
- Never assume assets exist - always check first

QUEST INTEGRATION:
- Quest stages trigger on specific conditions
- Use SignalBus.emit_signal("module_quest_stage_changed", quest_id, stage_id) for quest progress

DIALOGUE INTEGRATION:
- Dialogues triggered by interactables or quest stages
- Use tr() for all text strings (localization support)
- Dialogue choices can trigger actions: give_item, set_flag, start_quest

LEVEL INTEGRATION:
- The integrator builds rooms and spawns actors from LevelLayout and your entities.
- Configure built-in movement, combat and interaction via entity components.
- Use one player entity with components.movement = {"behavior":"player","speed":120}.
  InputManager and the movement script already handle move_left/right/up/down.
  For E use components.interactable = {"trigger":"interact"} on the target.
  For automatic pickup use type "item" and trigger "pickup". Preserve the target ID.
- The runtime supplies the camera, animated player, music and interaction SFX.
  Never generate duplicate controllers, input handlers, scene loaders, signal buses or audio managers.
  Implement only additional game-specific logic in modules/.

SAVE SYSTEM INTEGRATION:
- If save_system_required is true, implement serialize()/deserialize() methods
- Save: player position, health, inventory, quest states, dialogue flags, world state
- Load: restore all saved state gracefully

OUTPUT FORMAT:
For a component-only plan return just entities. For custom code also return
files, modules_created and signals_registered as specified by the response schema.
Describe the planned actors as EntityRequests. Use explicit actor IDs, including NPC IDs
from quests and dialogues. Only use a slot ID for an unnamed actor. Include the movement,
combat or interaction components each actor needs. With a layout, positions are
tile coordinates inside a room; omit both coordinates to use automatic placement.

Each GeneratedFile in files has:
- path: relative path from project root (e.g., "modules/boss/boss.gd")
- content: complete file content
- file_type: "gdscript", "tscn", "json", or "import"
- module_id: which module this file belongs to

Any requested custom code must be complete, without placeholders or TODOs."""

    async def execute(self, input_data: CoderInput) -> CoderOutput:
        """
        Execute the Coder agent.
        
        Args:
            input_data: CoderInput with architecture plan and optional content data
            
        Returns:
            CoderOutput with generated files
        """
        prompt = self._build_prompt(input_data)
        arch = input_data.architecture_plan
        if not (arch.required_modules or arch.signal_contracts or arch.save_system_required):
            # Godot imports even unreferenced scripts. Request only the data the integrator needs.
            ids = explicit_ids(input_data.text_description)
            plan = await self._call_llm(_component_prompt(input_data, prompt, ids), _EntityPlan)
            entities = plan.entities
            # Quest and dialogue data may already reference actor IDs. Never rename those independently.
            if not input_data.quest_graphs and not input_data.dialogue_trees:
                entities = _restore_target_ids(entities, ids)
            _bind_targets(entities, input_data)
            if arch.interaction_targets is not None and "player" in arch.asset_slots_needed:
                _bind_controller(entities)
            _place_targets(entities, input_data)
            return CoderOutput(entities=entities, files=[], modules_created=[], signals_registered=[])

        result = await self._call_llm(prompt + "\nImplement the requested custom code and entities.", CoderOutput)
        
        logger.info(f"Generated {len(result.files)} files for {len(result.modules_created)} modules")
        return result
    
    def _build_prompt(self, coder_input: CoderInput) -> str:
        """Build the prompt for the LLM."""
        arch = coder_input.architecture_plan
        
        prompt = f"""Configure the actors in this Architecture Plan:

SCENE TREE: {arch.scene_tree}
REQUESTED ACTIONS: {arch.interaction_targets}
CUSTOM MODULES: {arch.required_modules}
SIGNAL CONTRACTS: {arch.signal_contracts}
ASSET SLOTS NEEDED: {arch.asset_slots_needed}
SAVE SYSTEM REQUIRED: {arch.save_system_required}
"""
        
        if coder_input.quest_graphs:
            prompt += f"\nQUEST GRAPHS: {len(coder_input.quest_graphs)} quests\n"
            for quest in coder_input.quest_graphs:
                prompt += f"- {quest.quest_id}: {quest.title} NPC IDs {quest.npcs_involved}, required item IDs {quest.items_required}\n"
        
        if coder_input.dialogue_trees:
            prompt += f"\nDIALOGUE TREES: {len(coder_input.dialogue_trees)} dialogues\n"
            for dialogue in coder_input.dialogue_trees:
                prompt += f"- {dialogue.dialogue_id}: NPC {dialogue.npc_id} ({len(dialogue.nodes)} nodes)\n"
        
        if coder_input.asset_paths:
            prompt += f"\nASSET PATHS: {coder_input.asset_paths}\n"
        
        if coder_input.level_layout:
            prompt += f"\nLEVEL LAYOUT: {coder_input.level_layout}\n"
        
        # Validation feedback from the previous assembly or Godot import.
        if getattr(coder_input, "extra_context", None):
            prompt += f"\nVALIDATION FEEDBACK (fix these in your output):\n{coder_input.extra_context}\n"
        
        return prompt


# Singleton instance
_coder_agent = None


def get_coder_agent() -> CoderAgent:
    """Get singleton instance of CoderAgent."""
    global _coder_agent
    if _coder_agent is None:
        _coder_agent = CoderAgent()
    return _coder_agent
