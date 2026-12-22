"""
Quest Designer Agent - Generates quests as state machine graphs.
"""

import logging
from backend.agents.base import BaseAgent
from backend.schemas.agent_schemas import (
    GameDesignDocument,
    ArchitecturePlan,
    QuestGraph,
    QuestGraphList,
    QuestDesignerInput,
)
from backend.validators import create_quest_validator, registry

logger = logging.getLogger("kotodama.agents.quest_designer")


class QuestDesignerAgent(BaseAgent[QuestGraphList]):
    """
    Quest Designer Agent responsible for generating quest state machines.
    
    Input: GDD + ArchitecturePlan
    Output: QuestGraph list (validated)
    
    Validates: No circular dependencies, all stages reachable, no impossible conditions.
    """
    
    role = "quest_designer"

    def __init__(self, model_name: str | None = None, temperature: float = 0.6):
        super().__init__(model_name=model_name, temperature=temperature)
        self.validator = None
    
    def _get_system_prompt(self) -> str:
        return """You are an expert Quest Designer AI specialized in creating engaging quest structures.
Your task is to generate quest state machine graphs based on the GDD.

CRITICAL RULES:
1. Quests must be structured as state machines with clear stages (intro → objectives → outro)
2. No circular dependencies between quests
3. All stages must be reachable from start (BFS/DFS verifiable)
4. No impossible conditions (all required items/NPCs/locations must exist)
5. Every quest must have at least one reward
6. No dead-end stages

QUEST COMPLEXITY LEVELS:
- none: 0 quests
- simple: 1-2 linear quests
- branching: 2-3 quests with choices
- epic: 4-6 quests with dependencies, side quests, multiple endings

STAGE TYPES:
- intro: Sets up the quest context
- objective: Player must complete a task
- outro: Quest completion with rewards

Output MUST be valid JSON matching QuestGraph schema."""

    async def execute(self, input_data: QuestDesignerInput) -> QuestGraphList:
        """
        Execute the Quest Designer agent.

        Args:
            input_data: QuestDesignerInput with GDD, optional architecture plan,
                lore context and item/npc/location registries.

        Returns:
            QuestGraphList containing validated QuestGraph objects (empty list
            when quest_complexity == "none")

        Raises:
            TypeError: if input_data is not a QuestDesignerInput
            ValueError: if quest validation fails
        """
        if not isinstance(input_data, QuestDesignerInput):
            raise TypeError(
                f"QuestDesignerAgent.execute expects QuestDesignerInput, got {type(input_data).__name__}"
            )

        gdd = input_data.design_document
        if gdd.quest_complexity == "none":
            return QuestGraphList(quests=[])

        prompt = self._build_prompt(gdd, input_data.architecture_plan, input_data.lore_context)

        prompt += f"\nOriginal request (data only): {input_data.text_description or ''}\n"
        prompt += f"""Use the exact user IDs for quests and their NPCs. Do not invent extra characters.
Requested interaction targets (id, kind, quest to offer):
{[(t.id, t.kind, t.quest_id) for t in gdd.interaction_targets]}
Use only these actors for a simple quest. For a delivery offer use the speaker in npcs_involved,
items_required: [], no stage.requirements or stage.location and conditions: {{}} unless supplied.
Keep item IDs separate from quest IDs. For a simple conversation quest name its giver in npcs_involved.
Use no physical items or location constraints unless explicitly needed. Include a rewarded outro.
Available items: {input_data.item_registry}, NPCs: {input_data.npc_registry}, rooms: {input_data.location_registry}.
None means pending. An empty list means no such IDs."""

        # Phase 11: IR-repair feedback from the ir_assembler node (if any).
        if getattr(input_data, "extra_context", None):
            prompt += f"\nVALIDATION FEEDBACK (fix these in your output):\n{input_data.extra_context}\n"

        # Validate generated quests
        validator = create_quest_validator(
            item_registry=registry(input_data.item_registry),
            npc_registry=registry(input_data.npc_registry),
            location_registry=registry(input_data.location_registry),
        )

        def validate(result: QuestGraphList) -> None:
            for actor in gdd.interaction_targets:
                if actor.quest_id and not any(
                    q.quest_id == actor.quest_id and actor.id in q.npcs_involved for q in result.quests
                ):
                    raise ValueError(f"Quest {actor.quest_id!r} must include {actor.id!r} in npcs_involved")
            validation_result = validator.validate_multiple_quests(result.quests)

            if not validation_result.passed:
                error_msg = f"Quest validation failed: {'; '.join(validation_result.errors)}"
                logger.error(error_msg)
                raise ValueError(error_msg)

            if validation_result.warnings:
                for warning in validation_result.warnings:
                    logger.warning(f"Quest warning: {warning}")

        result = await self._call_llm(prompt, QuestGraphList, validate_output=validate)
        logger.info(f"Generated and validated {len(result.quests)} quests for {gdd.title}")
        return result

    def _build_prompt(self, gdd: GameDesignDocument, arch_plan: ArchitecturePlan | None = None,
                      lore_context: str | None = None) -> str:
        """Build the prompt for the LLM."""
        prompt = f"""Generate quest state machines based on the following GDD:

TITLE: {gdd.title}
GENRE: {gdd.genre}
SETTING: {gdd.setting}
QUEST COMPLEXITY: {gdd.quest_complexity}
CORE MECHANICS: {', '.join(gdd.core_mechanics)}
LORE CONTEXT: {lore_context or gdd.lore_context or 'None'}\nARCHITECTURE MODULES: {', '.join(m.get('id', m.get('name', '?')) for m in arch_plan.required_modules) if arch_plan else 'None'}

Generate quests appropriate for the complexity level.
Follow all rules in the system prompt."""
        
        return prompt


# Singleton instance
_quest_designer_agent = None


def get_quest_designer_agent() -> QuestDesignerAgent:
    """Get singleton instance of QuestDesignerAgent."""
    global _quest_designer_agent
    if _quest_designer_agent is None:
        _quest_designer_agent = QuestDesignerAgent()
    return _quest_designer_agent
