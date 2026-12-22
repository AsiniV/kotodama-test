"""
Game Designer Agent - Converts wizard input + Lore into structured GDD.
"""

import logging
from backend.agents.base import BaseAgent, explicit_ids
from backend.schemas.agent_schemas import DesignerInput, WizardInput, GameDesignDocument

logger = logging.getLogger("kotodama.agents.designer")


class GameDesignerAgent(BaseAgent[GameDesignDocument]):
    """
    Game Designer Agent responsible for creating structured Game Design Documents.

    Contract (Phase 1): execute() takes exactly ONE pydantic input model.

    Input: DesignerInput(wizard_input: WizardInput, lore_context: Optional[str])
    Output: GameDesignDocument with module dependencies and estimated modules
    """

    role = "designer"

    def __init__(self, model_name: str | None = None, temperature: float = 0.6):
        super().__init__(model_name=model_name, temperature=temperature)

    def _get_system_prompt(self) -> str:
        return """You are an expert Game Designer AI specialized in Godot 4.3 game development.
Your task is to convert user input from a 14-step wizard into a structured Game Design Document (GDD).

CRITICAL RULES:
1. NEVER suggest modifications to the Core Engine - only modules/plugins
2. All module communication must use signals with `module_` prefix
3. Respect the closed vocabulary of 10 asset slots: player, enemy, background, ui_button, tileset, item, npc, projectile, hazard, icon
4. Quest complexity levels: none, simple (1-2 quests), branching (2-3 quests), epic (4-6 quests with dependencies)
5. Dialogue depth levels: none, linear (text only), branching (2-3 choices), full_rpg (conditions, flags, quest triggers)

MODULE ARCHITECTURE:
- Core Engine is immutable (Scene Management, Input System, Global Signal Bus, State Machine, Physics, UI Framework)
- The runtime already provides player controls, movement, camera, sprite animation,
  interaction, pickups, dialogue, quests, background music and interaction sounds.
  Describe these in core_mechanics, preserving explicit actor IDs and triggers.
- Reserve module_dependencies and estimated_modules for custom logic beyond the runtime
  (e.g. a boss mechanic). Use [] for both when built-in components suffice.
- Adding/removing modules never breaks the rest of the game

Generate a comprehensive GDD that includes:
- Clear genre, perspective, art style, setting, scale
- Core mechanics (only the requested actions, targets, IDs and outcome)
- Always supply interaction_targets. List ONLY concrete action targets from the user's description.
  Walking, rooms, checkpoints, destinations, paths, scenery and the player never count.
  Use [] for travel alone. Preserve each exact user ID. Describe its visual subject in English.
  Kind "pickup" for a collectible, "interact" for an object operated by key,
  "dialogue" for an NPC spoken to. For a quest started by that conversation put the quest ID
  on the speaker as quest_id. A quest is never itself a target. Otherwise omit quest_id.
  Do not add a quest to represent a simple goal, interaction or pickup.
- Target audience description
- Unique selling points (what makes this game special)
- Custom module dependencies and estimates, if any
- quest_complexity and dialogue_depth echoed from the wizard input

Output MUST be valid JSON matching the GameDesignDocument schema."""

    async def execute(self, input_data: DesignerInput) -> GameDesignDocument:
        """
        Execute the Game Designer agent.

        Args:
            input_data: DesignerInput wrapping WizardInput (+ optional lore context)

        Returns:
            GameDesignDocument with complete game design

        Raises:
            TypeError: if input_data is not a DesignerInput
            ValueError: if the wrapped wizard input fails validation
        """
        if not isinstance(input_data, DesignerInput):
            raise TypeError(
                f"GameDesignerAgent.execute expects DesignerInput, got {type(input_data).__name__}"
            )
        if not self.validate_input(input_data.wizard_input):
            raise ValueError("Invalid wizard input")

        # Build prompt with wizard input and optional lore context
        prompt = self._build_prompt(input_data)

        # Call LLM and parse response (structured output, validated + repaired by llm_client)
        result = await self._call_llm(prompt, GameDesignDocument)

        description = input_data.wizard_input.text_description
        ids = explicit_ids(description)
        if result.interaction_targets:
            # A model may repeat the approach and the conversation, or list
            # the quest as a separate action. Neither implies a second actor.
            actors = {}
            quests = {t.quest_id for t in result.interaction_targets if t.quest_id}
            for target in result.interaction_targets:
                if target.id in quests or target.id == "player":
                    continue
                if target.id not in ids and not (target.source.strip() and target.source in (description or "")):
                    continue
                if target.id not in actors or target.kind == "dialogue":
                    actors[target.id] = target
            speakers = [t for t in actors.values() if t.kind == "dialogue"]
            if len(quests) == len(speakers) == 1:
                speakers[0].quest_id = next(iter(quests))
            result.interaction_targets = list(actors.values())
        for target in result.interaction_targets:
            if target.kind == "dialogue" and result.dialogue_depth == "none":
                result.dialogue_depth = "linear"
            if target.quest_id and result.quest_complexity == "none":
                result.quest_complexity = "simple"
        logger.info(f"Generated GDD for project: {result.title}")
        return result

    def _build_prompt(self, input_data: DesignerInput) -> str:
        """Build the prompt for the LLM."""
        wizard_input = input_data.wizard_input
        prompt = f"""Create a Game Design Document based on the following wizard input:

PROJECT NAME: {wizard_input.project_name}
GENRE: {wizard_input.genre}
PERSPECTIVE: {wizard_input.perspective}
ART STYLE: {wizard_input.art_style}
SETTING: {wizard_input.setting}
SCALE: {wizard_input.scale}
CONTROLS: {wizard_input.controls}
HAS SAVING: {wizard_input.has_saving}
MONETIZATION: {wizard_input.monetization}
QUEST COMPLEXITY: {wizard_input.quest_complexity}
DIALOGUE DEPTH: {wizard_input.dialogue_depth}
DESCRIPTION: {wizard_input.text_description}
First extract explicit actions. If the task is moving to a destination, use an EMPTY array [].
Do not invent actions at destinations. Copy the original words requesting an action, without translating them.
Include interaction_targets as a JSON list of {{"source":"exact quote","id":"...", "kind":"pickup|interact|dialogue",
"subject":"specific English visual subject", "quest_id":null}}. Only actual action targets belong here.
For exploration without actions return interaction_targets: [].
"""

        if wizard_input.lore_collection_id:
            prompt += f"\nLORE COLLECTION ID: {wizard_input.lore_collection_id}\n(Lore context will be injected from PGVector)"

        if input_data.lore_context:
            prompt += f"\nLORE CONTEXT:\n{input_data.lore_context}\n"

        # Phase 11: IR-repair feedback from the ir_assembler node (if any).
        if getattr(input_data, "extra_context", None):
            prompt += f"\nVALIDATION FEEDBACK (fix these in your output):\n{input_data.extra_context}\n"

        prompt += "\n\nThe GDD must echo quest_complexity and dialogue_depth from the wizard input."
        prompt += """
Keep the requested scope. Do not invent extra mechanics, actors, HUDs, controls or managers.
Use empty module_dependencies and estimated_modules for games built from walking,
room traversal, sprite animation, music, pickups, interaction, dialogue or quest components.
Asset slots belong to the art plan. Never list them as code modules.
For example, walking between rooms with an animated character needs
"module_dependencies": [], "estimated_modules": []. Preserve explicit IDs in core_mechanics."""

        return prompt

    def validate_input(self, input_data: WizardInput) -> bool:
        """Validate wizard input."""
        if not input_data.project_name or len(input_data.project_name) < 3:
            return False
        if not input_data.genre or not input_data.perspective:
            return False
        if not input_data.text_description or len(input_data.text_description) < 10:
            return False
        return True


# Singleton instance
_designer_agent = None


def get_designer_agent() -> GameDesignerAgent:
    """Get singleton instance of GameDesignerAgent."""
    global _designer_agent
    if _designer_agent is None:
        _designer_agent = GameDesignerAgent()
    return _designer_agent
