"""
Architect Agent - Analyzes GDD and plans Godot scene structure, modules, and signal contracts.
"""

import logging
from backend.agents.base import BaseAgent
from backend.schemas.agent_schemas import ArchitectInput, GameDesignDocument, ArchitecturePlan

logger = logging.getLogger("kotodama.agents.architect")


class ArchitectAgent(BaseAgent[ArchitecturePlan]):
    """
    Architect Agent responsible for creating architecture plans from GDDs.
    
    Contract (Phase 1): execute() takes exactly ONE pydantic input model.

    Input: ArchitectInput(design_document: GameDesignDocument)
           (a bare GameDesignDocument is also accepted and wrapped automatically)
    Output: ArchitecturePlan with scene tree, modules, signal contracts, and level parameters
    """

    role = "architect"
    
    def __init__(self, model_name: str | None = None, temperature: float = 0.15):
        super().__init__(model_name=model_name, temperature=temperature)
    
    def _get_system_prompt(self) -> str:
        return """You are an expert Godot 4.3 Architect AI specialized in modular game architecture.
Your task is to analyze a Game Design Document and create a detailed Architecture Plan.

CRITICAL RULES:
1. Core Engine is IMMUTABLE - never suggest changes to: Scene Management, Input System, Global Signal Bus, State Machine, Physics, UI Framework
2. All module communication MUST use signals with `module_` prefix (e.g., module_enemy_defeated, module_quest_completed)
3. Every signal channel must be registered via register_channel()
4. Every channel must have at least one publisher and one subscriber (QA will verify)
5. Respect the closed vocabulary of 10 asset slots: player, enemy, background, ui_button, tileset, item, npc, projectile, hazard, icon
6. If has_saving is true, include save_system_required: true

SCENE STRUCTURE:
- Use Godot 4.3 node hierarchy (Node2D/Node3D, CharacterBody2D/3D, Area2D/3D, etc.)
- Modules are isolated scenes that can be added/removed without breaking the game
- Main scene should reference custom modules through SignalBus.
- The integrator builds rooms and the camera, binds player movement and animation,
  wires interactions, pickups, dialogues and quests, and plays music and interaction SFX.
  Record these as scene_tree actors with IDs and components. Preserve requested IDs.
  InputManager already maps movement and interaction. Never plan replacement controllers,
  input handlers, scene loaders, signal buses or audio managers for these features.
- Treat GDD module lists as suggestions. required_modules lists ONLY custom logic
  beyond the built-ins. If all mechanics use the runtime, set required_modules and
  signal_contracts to [] and still specify scene_tree, asset_slots_needed and level_parameters.

SIGNAL CONTRACT FORMAT:
Each signal contract must include:
- name: string with module_ prefix
- publisher: module name that emits the signal
- subscribers: list of modules that listen to the signal
- parameters: list of parameter names and types

LEVEL PARAMETERS (for procedural generation):
If the game requires levels, include level_parameters with:
- algorithm: "bsp", "cellular_automata", "wfc", or "random_walk"
- width, height: grid dimensions
- theme: setting theme
- points_of_interest: list of important locations
- enemy_density: 0.0-1.0
- item_density: 0.0-1.0
- start_room, end_room: room identifiers

Output MUST be valid JSON matching the ArchitecturePlan schema."""

    async def execute(self, input_data):
        """
        Execute the Architect agent.

        Args:
            input_data: ArchitectInput wrapping the GDD (a bare GameDesignDocument
                is accepted for convenience and wrapped automatically)

        Returns:
            ArchitecturePlan with complete architecture specification

        Raises:
            TypeError: if input_data is neither ArchitectInput nor GameDesignDocument
        """
        if isinstance(input_data, GameDesignDocument):
            input_data = ArchitectInput(design_document=input_data)
        if not isinstance(input_data, ArchitectInput):
            raise TypeError(
                f"ArchitectAgent.execute expects ArchitectInput, got {type(input_data).__name__}"
            )

        gdd = input_data.design_document
        prompt = self._build_prompt(gdd)
        result = await self._call_llm(prompt, ArchitecturePlan)

        result.interaction_targets = gdd.interaction_targets if "interaction_targets" in gdd.model_fields_set else None
        if result.interaction_targets is not None:
            for slot in ["player", *(target.slot for target in gdd.interaction_targets)]:
                if slot not in result.asset_slots_needed:
                    result.asset_slots_needed.append(slot)
        logger.info(f"Generated Architecture Plan for: {gdd.title}")
        return result

    def _build_prompt(self, gdd: GameDesignDocument) -> str:
        """Build the prompt for the LLM."""
        prompt = f"""Create an Architecture Plan based on the following Game Design Document:

TITLE: {gdd.title}
GENRE: {gdd.genre}
PERSPECTIVE: {gdd.perspective}
ART STYLE: {gdd.art_style}
SETTING: {gdd.setting}
SCALE: {gdd.scale}
CORE MECHANICS: {', '.join(gdd.core_mechanics)}
INTERACTION TARGETS: {gdd.interaction_targets}
Use the item slot for pickups and the npc slot for other interactive actors.
Use only these actors and the player for simple exploration. Avoid unused slots.
MODULE DEPENDENCIES: {', '.join(gdd.module_dependencies)}
ESTIMATED MODULES: {', '.join(gdd.estimated_modules)}
LORE CONTEXT: {gdd.lore_context or 'None'}

Plan only the requested game. The existing runtime handles room traversal,
WASD movement, animation, pickups, E interactions, music, SFX, dialogue and quests.
For these features use the following shape, adapting actors and level parameters:
{{"scene_tree":{{"actors":[{{"id":"player","type":"player","movement":"player"}}]}},
 "required_modules":[], "signal_contracts":[], "asset_slots_needed":["player"],
 "level_parameters":{{"algorithm":"bsp","width":64,"height":48}}, "save_system_required":false}}
Put each requested actor and its trigger in scene_tree. Keep exact IDs.
Add only the art slots needed by this game. Never use slot names as module requests.
Leave both arrays required_modules and signal_contracts empty unless the GDD
requires specific logic that cannot be represented by these components."""
        
        return prompt


# Singleton instance
_architect_agent = None


def get_architect_agent() -> ArchitectAgent:
    """Get singleton instance of ArchitectAgent."""
    global _architect_agent
    if _architect_agent is None:
        _architect_agent = ArchitectAgent()
    return _architect_agent
