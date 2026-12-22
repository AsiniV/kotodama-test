"""
Art Director Agent - Generates image prompts for Stable Diffusion, manages asset metadata.
"""

import logging
from typing import List, Tuple
from backend.agents.base import BaseAgent
from backend.schemas.agent_schemas import ArtDirectorInput, ArchitecturePlan, GeneratedAsset, AssetPromptsOutput

logger = logging.getLogger("kotodama.agents.art_director")


class ArtDirectorAgent(BaseAgent):
    """
    Art Director Agent responsible for generating asset prompts and managing art pipeline.
    
    Input: ArchitecturePlan + LoreContext + ArtStyle
    Output: AssetPromptsOutput with prompts and assets
    
    CRITICAL: Uses closed vocabulary of 10 asset slots only.
    """
    
    role = "art_director"

    # Closed vocabulary of 10 asset slots (per spec Section 3.4)
    VALID_SLOTS = ["player", "enemy", "background", "ui_button", "tileset", "item", "npc", "projectile", "hazard", "icon"]
    
    def __init__(self, model_name: str | None = None, temperature: float = 0.6):
        super().__init__(model_name=model_name, temperature=temperature)
    
    def _get_system_prompt(self) -> str:
        return """You are an expert Art Director AI specialized in game asset creation for Godot 4.3.
Your task is to generate precise image generation prompts for Stable Diffusion.

CRITICAL RULES:
1. Use ONLY the closed vocabulary of 10 asset slots: player, enemy, background, ui_button, tileset, item, npc, projectile, hazard, icon
2. Each slot can be used ONCE per project
3. Prompts must be specific and include: style, colors, mood, resolution hints
4. Match the art_style from the Architecture Plan (pixel-art, hand-drawn, low-poly, etc.)
5. Include lore context when available for thematic consistency

PROMPT FORMAT:
Each prompt should be detailed and include:
- Subject description (what it is)
- Art style (pixel-art, vector, painted, etc.)
- Color palette (specific colors)
- Mood/atmosphere
- Technical hints (e.g., "sprite sheet", "transparent background", "512x512")

For the player, request "animations": ["idle", "walk", "attack"] in its single prompt.
The available 48x48 pose guides depict a right-facing sprout courier in a golden hood
and teal scarf. Describe this same hero and style once. Omit animations for a static
sprite or other slots. Return "assets": [] — the renderer supplies the actual files.

Output MUST be valid JSON matching AssetPromptsOutput schema."""

    async def execute(self, input_data: ArtDirectorInput) -> AssetPromptsOutput:
        """
        Execute the Art Director agent.

        Args:
            input_data: ArtDirectorInput with architecture plan, optional lore
                context and art style

        Returns:
            AssetPromptsOutput with prompts and assets

        Raises:
            TypeError: if input_data is not an ArtDirectorInput
        """
        if not isinstance(input_data, ArtDirectorInput):
            raise TypeError(
                f"ArtDirectorAgent.execute expects ArtDirectorInput, got {type(input_data).__name__}"
            )

        prompt = self._build_prompt(input_data.architecture_plan, input_data.lore_context, input_data.art_style)

        arch = input_data.architecture_plan

        def validate(output: AssetPromptsOutput) -> None:
            slots = [entry.slot for entry in output.prompts]
            if arch.interaction_targets is not None and sorted(slots) != sorted(arch.asset_slots_needed):
                raise ValueError(f"Supply exactly one prompt per required slot: {arch.asset_slots_needed}")

        result = await self._call_llm(prompt, AssetPromptsOutput, validate_output=validate)
        for entry in result.prompts:
            if arch.interaction_targets is None:
                continue
            if entry.slot == "player":
                entry.animations = ["idle", "walk", "attack"]
            # The slot is a storage category. It says nothing about the
            # physical appearance of the object that the player operates.
            target = next((t for t in arch.interaction_targets if t.slot == entry.slot), None)
            if target:
                entry.width = entry.height = 768
                entry.prompt = (
                    f"Single {target.subject}, detailed game icon, {input_data.art_style}, "
                    "full silhouette centered, filling the image, high contrast, warm highlights, "
                    "isolated on plain dark navy background, simple bold contours"
                )
                entry.negative_prompt = "text, border, letters, grid, collage, duplicates, scenery, cropped"
                if target.kind != "dialogue":
                    entry.negative_prompt += ", person, hands, face"

        logger.info(f"Generated {len(result.prompts)} asset prompts")
        return result

    def _build_prompt(self, arch_plan: ArchitecturePlan, lore_context: str | None, art_style: str) -> str:
        """Build the prompt for the LLM."""
        prompt = f"""Generate asset generation prompts based on the following Architecture Plan:

ART STYLE: {art_style}
REQUIRED SLOTS: {arch_plan.asset_slots_needed}
VISUAL SUBJECTS BY SLOT: {[(t.slot, t.subject) for t in arch_plan.interaction_targets or []]}
SETTING: {getattr(arch_plan, 'setting', 'generic')}
"""
        
        if lore_context:
            prompt += f"\nLORE CONTEXT:\n{lore_context}\n"
        
        prompt += """
Generate detailed Stable Diffusion prompts for each required asset slot.
Each prompt should be specific enough for consistent art generation.
Follow all rules in the system prompt."""
        
        return prompt


# Singleton instance
_art_director_agent = None


def get_art_director_agent() -> ArtDirectorAgent:
    """Get singleton instance of ArtDirectorAgent."""
    global _art_director_agent
    if _art_director_agent is None:
        _art_director_agent = ArtDirectorAgent()
    return _art_director_agent
