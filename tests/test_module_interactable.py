from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.schemas.agent_schemas import EntityComponents, GameIR
from backend.services.ir_validator import validate_game_ir


GOLDEN = Path(__file__).parent / "fixtures/golden_ir.json"


def test_golden_givers_resolve_dialogues_prompts_and_quests():
    ir = GameIR.model_validate_json(GOLDEN.read_bytes())
    dialogues = {tree.dialogue_id: tree.npc_id for tree in ir.dialogues}
    prompts = ir.localization_table.entries[ir.localization_table.default_locale]
    quests = {quest.quest_id for quest in ir.quests}
    givers = [entity for entity in ir.entities if entity.components.quest_giver]
    assert givers
    for entity in givers:
        interaction = entity.components.interactable
        assert interaction.trigger == "interact"
        assert dialogues[interaction.dialogue_id] == entity.id
        assert prompts[interaction.prompt_key]
        assert set(entity.components.quest_giver.quest_ids) <= quests


@pytest.mark.parametrize("trigger", ["interact", "proximity", "pickup"])
def test_interaction_without_dialogue_or_quest(trigger):
    components = EntityComponents.model_validate({"interactable": {"trigger": trigger}})
    assert components.model_dump(exclude_none=True) == {"interactable": {"trigger": trigger}}


def test_component_defaults_and_independent_quest_giver():
    assert EntityComponents(interactable={}).interactable.trigger == "interact"
    giver = {"quest_ids": ["q_find_lantern", "q_light_beacon"]}
    assert EntityComponents(quest_giver=giver).model_dump(exclude_none=True) == {"quest_giver": giver}
    assert EntityComponents().model_dump(exclude_none=True) == {}


def test_unknown_trigger_is_rejected():
    with pytest.raises(ValidationError) as error:
        EntityComponents(interactable={"trigger": "click"})
    assert error.value.errors()[0]["loc"] == ("interactable", "trigger")


def test_invalid_interaction_targets_report_component_paths():
    ir = GameIR.model_validate_json(GOLDEN.read_bytes())
    index, giver = next((i, e) for i, e in enumerate(ir.entities) if e.components.quest_giver)
    giver.components.interactable.dialogue_id = "unknown"
    giver.components.interactable.prompt_key = "untranslated"
    giver.components.quest_giver.quest_ids.append("unknown")
    base = f"entities[{index}].components"
    errors = {(e.path, e.code) for e in validate_game_ir(ir).errors}
    assert errors == {
        (f"{base}.interactable.dialogue_id", "refs.missing_dialogue"),
        (f"{base}.interactable.prompt_key", "l10n.missing_key"),
        (f"{base}.quest_giver.quest_ids[1]", "refs.missing_quest"),
    }
