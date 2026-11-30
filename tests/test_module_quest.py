import json
from pathlib import Path

import pytest

from backend.agents.quest_designer import QuestDesignerAgent
from backend.schemas.agent_schemas import GameIR, QuestDesignerInput, QuestGraphList
from backend.services.ir_validator import validate_game_ir


FIXTURES = Path(__file__).parent / "fixtures"
BEACON = FIXTURES / "quests" / "beacon.json"


@pytest.fixture
def quests():
    return QuestGraphList.model_validate_json(BEACON.read_bytes()).quests


def test_quest_graph_is_acyclic_and_reachable(quests):
    lamp, oil, beacon = quests
    assert not lamp.dependencies and not oil.dependencies
    assert set(beacon.dependencies) == {lamp.quest_id, oil.quest_id}
    report = validate_game_ir(GameIR(quests=quests))
    assert report.ok, report.render()


def test_cycle_rejected_even_with_a_reachable_root(quests):
    lamp, _, beacon = quests
    lamp.dependencies.append(beacon.quest_id)
    report = validate_game_ir(GameIR(quests=quests))
    assert "quests.cycle" in report.error_codes


def test_disconnected_cycle_is_unreachable_from_the_remaining_root(quests):
    lamp, _, beacon = quests
    lamp.dependencies = [beacon.quest_id]
    beacon.dependencies = [lamp.quest_id]
    report = validate_game_ir(GameIR(quests=quests))
    assert report.error_codes == {"quests.cycle", "quests.unreachable"}
    unreachable = next(error for error in report.errors if error.code == "quests.unreachable")
    assert lamp.quest_id in unreachable.message and beacon.quest_id in unreachable.message


def test_unknown_prerequisite_rejected(quests):
    quests[-1].dependencies.append("missing")
    report = validate_game_ir(GameIR(quests=quests))
    assert "refs.missing_quest_dependency" in report.error_codes


@pytest.mark.asyncio
async def test_quest_designer_accepts_runtime_fixture(install_fake_llm):
    payload = BEACON.read_bytes()
    llm = install_fake_llm([json.loads(payload)])
    design = json.loads((FIXTURES / "golden_ir.json").read_bytes())["design_document"]
    result = await QuestDesignerAgent().execute(QuestDesignerInput(
        design_document=design,
        item_registry=["toolkit", "fuse", "lens", "flask", "oil"],
        location_registry=["workshop"],
    ))
    assert result == QuestGraphList.model_validate_json(payload)
    assert llm.calls[0]["response_model"] is QuestGraphList
