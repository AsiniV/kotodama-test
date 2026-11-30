import json
from pathlib import Path

import pytest

from backend.agents.dialogue_writer import DialogueWriterAgent
from backend.schemas.agent_schemas import DialogueTreeList, DialogueWriterInput


FIXTURES = Path(__file__).parent / "fixtures"
GUIDE = FIXTURES / "dialogues" / "guide.json"


def test_fixture_is_a_branching_dialogue_tree_list():
    bundle = DialogueTreeList.model_validate_json(GUIDE.read_bytes())
    (guide,) = bundle.dialogues
    opening = guide.nodes[0]
    leaves = {node.id for node in guide.nodes if not node.choices}
    assert len(leaves) == 2
    assert {choice.next for choice in opening.choices} == leaves
    assert any(choice.requires and choice.action for choice in opening.choices)
    assert any(choice.requires is None for choice in opening.choices)


@pytest.mark.asyncio
async def test_dialogue_writer_accepts_module_fixture(install_fake_llm):
    payload = GUIDE.read_text(encoding="utf-8")
    llm = install_fake_llm([payload])
    design = json.loads((FIXTURES / "golden_ir.json").read_text(encoding="utf-8"))["design_document"]
    request = DialogueWriterInput(
        design_document=design,
        localization_keys=[
            "dl_guide_greeting", "dl_guide_ask_route", "dl_guide_leave",
            "dl_guide_route", "dl_guide_farewell",
        ],
        item_registry=["map"],
    )
    result = await DialogueWriterAgent().execute(request)
    assert llm.calls[0]["response_model"] is DialogueTreeList
    assert result == DialogueTreeList.model_validate_json(payload)
