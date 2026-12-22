"""
Localization Manager Agent - Extracts text strings, generates localization files.
"""

import logging
from backend.agents.base import BaseAgent
from backend.schemas.agent_schemas import LocalizationInput, LocalizationOutput

logger = logging.getLogger("kotodama.agents.localization")


class LocalizationManagerAgent(BaseAgent):
    """
    Localization Manager Agent responsible for extracting and managing text strings.
    
    Input: GeneratedFiles + DialogueTrees
    Output: LocalizationOutput with entries and files
    
    Validates: Every tr() key exists in en.json, no hardcoded strings.
    """
    
    role = "localization"

    def __init__(self, model_name: str | None = None, temperature: float = 0.1):
        super().__init__(model_name=model_name, temperature=temperature)
    
    def _get_system_prompt(self) -> str:
        return """You are an expert Localization Manager AI specialized in game text extraction.
Your task is to extract all user-facing strings into localization files.

CRITICAL RULES:
1. Every tr() key must exist in en.json
2. No hardcoded user-facing strings in generated code
3. Treat each supplied key as an opaque string, including spaces, case and punctuation.
4. Return exactly the requested keys in localization_files with locale "en" and nonblank English values.
5. For a literal English title use the complete title as both key and value.
6. Do not invent, rename, categorize or number keys. Do not add unrequested story content.

OUTPUT FORMAT:
Return LocalizationOutput with:
- entries: list of LocalizationEntry objects
- localization_files: list of LocalizationFile objects (en.json, etc.)
- missing_keys: list of tr() calls without corresponding keys

Output MUST be valid JSON matching LocalizationOutput schema."""

    async def execute(self, input_data: LocalizationInput) -> LocalizationOutput:
        """
        Execute the Localization Manager agent.

        Args:
            input_data: LocalizationInput with dialogue trees, quest graphs and
                generated file paths to scan

        Returns:
            LocalizationOutput object

        Raises:
            TypeError: if input_data is not a LocalizationInput
        """
        if not isinstance(input_data, LocalizationInput):
            raise TypeError(
                f"LocalizationManagerAgent.execute expects LocalizationInput, got {type(input_data).__name__}"
            )

        prompt = self._build_prompt(input_data)
        result = await self._call_llm(prompt, LocalizationOutput)

        # Some providers use a generated title key despite being asked for
        # the literal. Only an independently supplied English title is evidence.
        titles = {q.title for q in input_data.quest_graphs if q.title.strip()} & set(input_data.required_keys)
        supplied = {e.key for e in result.entries if e.value.strip()}
        supplied.update(k for f in result.localization_files if f.locale == "en"
                        for k, v in f.strings.items() if v.strip())
        for file in result.localization_files:
            if file.locale != "en":
                continue
            confirmed = {v for k, v in file.strings.items() if k.startswith("quest_") and k.endswith("_title")}
            for title in sorted((titles & confirmed) - supplied):
                file.strings[title] = title
                supplied.add(title)

        logger.info(f"Extracted {len(result.entries)} localization entries")
        return result

    def _build_prompt(self, input_data: LocalizationInput) -> str:
        """Build the prompt for the LLM."""
        prompt = f"""Extract localization strings from the following content:

DIALOGUE TREES: {len(input_data.dialogue_trees)} trees
QUEST GRAPHS: {len(input_data.quest_graphs)} quests
GENERATED FILES: {len(input_data.generated_file_paths)} files
FILE PATHS: {input_data.generated_file_paths[:20]}
REQUIRED IR KEYS: {input_data.missing_keys or input_data.required_keys}

Write player-facing text for every required IR key, keeping each key verbatim.
For supplied keys use one en file. Return entries [] and missing_keys [] if complete.
Only extract additional strings when scanning generated code.
Follow all rules in the system prompt."""

        if input_data.missing_keys:
            prompt += f"\nMISSING IR KEYS: {input_data.missing_keys}\n"
            prompt += "Supply non-blank translations for these exact keys in en.json. Preserve their spelling."
        if input_data.extra_context:
            prompt += f"\nVALIDATION FEEDBACK:\n{input_data.extra_context}"
        return prompt


# Singleton instance
_localization_agent = None


def get_localization_agent() -> LocalizationManagerAgent:
    """Get singleton instance of LocalizationManagerAgent."""
    global _localization_agent
    if _localization_agent is None:
        _localization_agent = LocalizationManagerAgent()
    return _localization_agent
