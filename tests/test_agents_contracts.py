"""Offline contract tests for the agent layer (Phase 1).

Every agent must:
- take exactly ONE pydantic input model in ``execute()``;
- return a validated, schema-conformant pydantic output model;
- route LLM calls through backend.services.llm_client (no raw chat()).

All LLM/transport boundaries are mocked — no GPU, server or network needed.

The scripted payloads below are deliberately *model instances* built from
valid data: they exercise each agent's full execute() path (input contract,
client kwargs, post-processing) while the raw-text -> validate -> repair loop
inside llm_client is covered separately in tests/test_llm_client.py.
"""
from __future__ import annotations

import inspect
import json
import shutil
from typing import Any, Callable

import pytest
from pydantic import BaseModel, ValidationError

from backend.agents.architect import ArchitectAgent
from backend.agents.art_director import ArtDirectorAgent
from backend.agents.coder import CoderAgent
from backend.agents.designer import GameDesignerAgent
from backend.agents.dialogue_writer import DialogueWriterAgent
from backend.agents.level_generator import LevelGeneratorAgent
from backend.agents.localization import LocalizationManagerAgent
from backend.agents.playtester import AIPlaytesterAgent
from backend.agents.prompt_refiner import PromptRefinerAgent
from backend.agents.qa import QAAgent
from backend.agents.quest_designer import QuestDesignerAgent
from backend.schemas.agent_schemas import (
    ArchitecturePlan,
    ArchitectInput,
    ArtDirectorInput,
    AssetPrompt,
    AssetPromptsOutput,
    Corridor,
    CoderInput,
    CoderOutput,
    DialogueChoice,
    DialogueNode,
    DialogueTree,
    DialogueTreeList,
    DialogueWriterInput,
    DesignerInput,
    GameDesignDocument,
    GeneratedFile,
    LevelGeneratorInput,
    LevelLayout,
    LocalizationEntry,
    LocalizationFile,
    LocalizationInput,
    LocalizationOutput,
    PlaytestConfig,
    PlaytestReport,
    PromptRefinerInput,
    PromptUpdate,
    PromptUpdates,
    QAInput,
    QAReport,
    QuestDesignerInput,
    QuestGraph,
    QuestGraphList,
    QuestStage,
    Room,
    WizardInput,
)


# --------------------------------------------------------------------- #
# shared sample data
# --------------------------------------------------------------------- #

WIZARD = WizardInput(
    genre="action-adventure",
    perspective="top-down",
    art_style="pixel-art",
    setting="haunted forest",
    scale="small",
    controls={"move": "wasd", "interact": "e"},
    text_description="A tiny haunted-forest adventure.",
    project_name="smoke-proj",
    quest_complexity="simple",
    dialogue_depth="linear",
)

GDD = GameDesignDocument(
    title="Whispering Woods",
    genre="action-adventure",
    perspective="top-down",
    art_style="pixel-art",
    setting="haunted forest",
    scale="small",
    core_mechanics=["exploration", "light puzzles"],
    target_audience="casual",
    unique_selling_points=["atmosphere"],
    module_dependencies=["player_controller"],
    estimated_modules=["player_controller", "interaction_system"],
    quest_complexity="simple",
    dialogue_depth="linear",
)

ARCH = ArchitecturePlan(
    scene_tree={"root": "Main"},
    required_modules=[{"id": "player_controller", "purpose": "movement"}],
    signal_contracts=[{"name": "module_player_died", "publisher": "player_controller", "subscribers": ["hud"]}],
    asset_slots_needed=["player", "background"],
)

CODER_OUT = CoderOutput(
    files=[
        GeneratedFile(
            path="modules/player_controller/player.gd",
            content="extends CharacterBody2D\n\nfunc _ready() -> void:\n\tpass\n",
            file_type="gdscript",
            module_id="player_controller",
        )
    ],
    modules_created=["player_controller"],
    signals_registered=["module_player_died"],
)

QUEST_LIST = QuestGraphList(
    quests=[
        QuestGraph(
            quest_id="q1",
            title="Find the Lantern",
            description="Retrieve the lost lantern.",
            stages=[
                QuestStage(id="s1", description="Talk to the elder", type="intro"),
                QuestStage(id="s2", description="Enter the cave", type="objective"),
                QuestStage(
                    id="s3", description="Return the lantern", type="outro",
                    rewards=[{"type": "item", "id": "lantern_blessed"}],
                ),
            ],
            dependencies=[],
            npcs_involved=["elder"],
            items_required=["lantern"],
        )
    ]
)

DIALOGUE_LIST = DialogueTreeList(
    dialogues=[
        DialogueTree(
            dialogue_id="d1",
            npc_id="elder",
            trigger="approach",
            nodes=[
                DialogueNode(
                    id="n1",
                    speaker="elder",
                    text_key="d1_n1",
                    choices=[DialogueChoice(text_key="d1_n1_c1", next="n2")],
                ),
                # terminal node: no choices -> "end" (validator treats an empty
                # choice list as a valid leaf; see backend/validators)
                DialogueNode(id="n2", speaker="elder", text_key="d1_n2", choices=[]),
            ],
            conditions={},
        )
    ]
)

# The dialogue validator requires every referenced localization key to exist in
# the input registry, so the happy-path input must supply them.
DIALOGUE_LOC_KEYS = ["d1_n1", "d1_n1_c1", "d1_n2"]

ARCH_WITH_LEVEL_PARAMS = ArchitecturePlan(
    scene_tree={"root": "Main"},
    required_modules=[{"id": "level_generator", "purpose": "procedural levels"}],
    signal_contracts=[],
    asset_slots_needed=["tileset"],
    level_parameters={
        "algorithm": "bsp",
        "grid_width": 100,
        "grid_height": 100,
        "min_rooms": 4,
        "max_rooms": 8,
        "min_room_size": [5, 5],
        "max_room_size": [15, 15],
        "corridor_width": 3,
        "poi_density": 0.2,
        "enemy_density": 0.3,
        "item_density": 0.2,
    },
)

LEVEL_LAYOUT = LevelLayout(
    algorithm="bsp",
    width=100,
    height=100,
    rooms=[
        Room(id="room_0", x=0, y=0, width=10, height=10, room_type="start"),
        Room(id="room_1", x=50, y=50, width=10, height=10, room_type="end"),
    ],
    corridors=[Corridor(start=(5, 5), end=(50, 50), width=2)],
    points_of_interest=[],
    enemy_spawn_points=[(7, 7)],
    item_spawn_points=[],
    start_room="room_0",
    end_room="room_1",
)

LOCALIZATION_OUT = LocalizationOutput(
    entries=[LocalizationEntry(key="d1_n1", value="Hello, traveler.", category="dialogue")],
    localization_files=[LocalizationFile(locale="en", strings={"d1_n1": "Hello, traveler."})],
    missing_keys=[],
)


def gdd_payload() -> dict:
    return GDD.model_dump(mode="json")


def arch_payload() -> dict:
    return ARCH.model_dump(mode="json")


# --------------------------------------------------------------------- #
# happy paths (one per LLM-backed agent)
# --------------------------------------------------------------------- #


async def test_designer_happy_path(install_fake_llm):
    fake = install_fake_llm([gdd_payload()])
    out = await GameDesignerAgent().execute(DesignerInput(wizard_input=WIZARD))
    assert isinstance(out, GameDesignDocument)
    assert out.title == GDD.title
    call = fake.calls[0]
    assert call["response_model"] is GameDesignDocument
    assert call["role"] == "designer"


async def test_architect_happy_path_and_bare_gdd_compat(install_fake_llm):
    fake = install_fake_llm([arch_payload()])
    out = await ArchitectAgent().execute(ArchitectInput(design_document=GDD))
    assert isinstance(out, ArchitecturePlan)
    assert fake.calls[0]["role"] == "architect"

    # convenience: bare GameDesignDocument auto-wrapped
    fake2 = install_fake_llm([arch_payload()])
    out2 = await ArchitectAgent().execute(GDD)
    assert isinstance(out2, ArchitecturePlan)
    assert len(fake2.calls) == 1


async def test_quest_designer_happy_path_uses_wrapper(install_fake_llm):
    fake = install_fake_llm([QUEST_LIST])
    out = await QuestDesignerAgent().execute(
        QuestDesignerInput(design_document=GDD, npc_registry=["elder"], item_registry=["lantern"])
    )
    assert isinstance(out, QuestGraphList)
    assert out.quests[0].quest_id == "q1"
    assert fake.calls[0]["response_model"] is QuestGraphList  # not type(list[...])


async def test_dialogue_writer_happy_path_uses_wrapper(install_fake_llm):
    fake = install_fake_llm([DIALOGUE_LIST])
    out = await DialogueWriterAgent().execute(
        DialogueWriterInput(design_document=GDD, localization_keys=DIALOGUE_LOC_KEYS)
    )
    assert isinstance(out, DialogueTreeList)
    assert out.dialogues[0].npc_id == "elder"
    assert fake.calls[0]["response_model"] is DialogueTreeList


async def test_art_director_happy_path(install_fake_llm):
    payload = {
        "prompts": [
            {
                "slot": "player",
                "prompt": "cute pixel hero sprite",
                "negative_prompt": "blurry",
                "width": 512,
                "height": 512,
                "style": "pixel-art",
            }
        ],
        "assets": [],
    }
    fake = install_fake_llm([payload])
    out = await ArtDirectorAgent().execute(ArtDirectorInput(architecture_plan=ARCH))
    assert isinstance(out, AssetPromptsOutput)
    assert out.prompts[0].slot == "player"
    assert fake.calls[0]["role"] == "art_director"


async def test_prompt_refiner_happy_path_uses_wrapper(install_fake_llm):
    payload = {"updates": [{"agent_name": "coder", "updated_prompt": "Always type your GDScript."}]}
    fake = install_fake_llm([payload])
    out = await PromptRefinerAgent().execute(PromptRefinerInput(generation_history=[]))
    assert isinstance(out, PromptUpdates)
    assert out.updates[0].agent_name == "coder"
    assert fake.calls[0]["response_model"] is PromptUpdates


async def test_level_generator_happy_path(install_fake_llm):
    fake = install_fake_llm([LEVEL_LAYOUT])
    out = await LevelGeneratorAgent().execute(
        LevelGeneratorInput(architecture_plan=ARCH_WITH_LEVEL_PARAMS)
    )
    assert isinstance(out, LevelLayout)
    assert out.algorithm == "bsp"


async def test_localization_happy_path(install_fake_llm):
    fake = install_fake_llm([LOCALIZATION_OUT])
    out = await LocalizationManagerAgent().execute(LocalizationInput())
    assert isinstance(out, LocalizationOutput)
    assert out.entries[0].key == "d1_n1"


async def test_coder_happy_path_code_role_tokens(install_fake_llm):
    payload = CODER_OUT.model_dump(mode="json")
    fake = install_fake_llm([payload])
    out = await CoderAgent().execute(CoderInput(architecture_plan=ARCH))
    assert isinstance(out, CoderOutput)
    assert out.modules_created == ["player_controller"]
    assert fake.calls[0]["role"] == "coder"


@pytest.mark.parametrize("requirement", [
    {"required_modules": [{"id": "boss_phase"}]},
    {"signal_contracts": [{"name": "module_phase_changed"}]},
    {"save_system_required": True},
])
async def test_coder_keeps_custom_code_contract(install_fake_llm, requirement):
    arch = ArchitecturePlan.model_validate({
        "scene_tree": {}, "asset_slots_needed": [], "required_modules": [], "signal_contracts": [], **requirement,
    })
    fake = install_fake_llm([CODER_OUT.model_dump()])
    result = await CoderAgent().execute(CoderInput(architecture_plan=arch))
    assert fake.calls[0]["response_model"] is CoderOutput
    assert result == CODER_OUT


@pytest.mark.parametrize(("actor", "binding", "message"), [
    ("player", {"components": {"interactable": {"trigger": "interact"}}}, "on the target"),
    ("player", {"components": {"interactable": {"trigger": "pickup"}}}, "on the target"),
    ("player", {"components": {"quest_giver": {"quest_ids": ["q1"]}}}, "on the target"),
    ("player", {"dialogue_id": "d1"}, "on the target"),
    ("npc", {"components": {"interactable": {"trigger": "pickup"}}}, "item"),
])
async def test_builtin_plan_rejects_misbound_trigger(install_fake_llm, actor, binding, message):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"])
    install_fake_llm([{"entities": [{"id": "hero", "type": actor, **binding}, {"id": "switch"}]}])
    with pytest.raises(ValidationError, match=message):
        await CoderAgent().execute(CoderInput(architecture_plan=arch))


async def test_builtin_interaction_repair_uses_existing_llm_budget(monkeypatch):
    from unittest.mock import AsyncMock

    from backend.services import llm_client

    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"])
    player = {"id": "keeper", "type": "player"}
    target = {"id": "chime", "type": "decoration"}
    binding = {"components": {"interactable": {"trigger": "interact"}}}
    client = llm_client.LLMClient(max_repair_retries=1)
    complete = AsyncMock(side_effect=[
        json.dumps({"entities": [{**player, **binding}, target]}),
        json.dumps({"entities": [player, {**target, **binding}]}),
    ])
    monkeypatch.setattr(client, "_complete", complete)
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    out = await CoderAgent().execute(CoderInput(architecture_plan=arch, text_description="Use E at the bell (ID chime)"))
    assert complete.await_count == 2
    assert "on the target" in complete.await_args.kwargs["messages"][-1]["content"]
    assert out.entities[0].components.interactable is None
    assert out.entities[1].id == "chime" and out.entities[1].components.interactable.trigger == "interact"


async def test_builtin_targets_keep_requested_ids_and_triggers(install_fake_llm):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["item"])
    names = ["crystal_item", "lamp_NW", "lamp_NE"]
    fake = install_fake_llm([{"entities": [
        {"id": "pilot", "type": "player", "components": {"movement": {"behavior": "player", "speed": 120}}},
        {"id": names[0], "type": "item", "components": {"interactable": {"trigger": "pickup"}}},
        *[{"id": name, "type": "decoration", "components": {"interactable": {"trigger": "interact"}}}
          for name in names[1:]],
    ]}])
    result = await CoderAgent().execute(CoderInput(
        architecture_plan=arch, text_description="Подбери кристалл (ID crystal). Зажги фонари (ID NW) и (ID NE) по E.",
    ))
    assert '["crystal", "NW", "NE"]' in fake.calls[0]["prompt"]
    assert [(e.id, e.components.interactable.trigger) for e in result.entities[1:]] == [
        ("crystal", "pickup"), ("NW", "interact"), ("NE", "interact"),
    ]


@pytest.mark.parametrize("names", [
    ["knob", "blue_knob"], ["blue_knob", "green_knob"], ["doorknob"], ["knob_box"],
])
async def test_builtin_targets_do_not_guess_ambiguous_names(install_fake_llm, names):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=[])
    install_fake_llm([{"entities": [
        {"id": name, "components": {"interactable": {"trigger": "interact"}}} for name in names
    ]}])
    result = await CoderAgent().execute(CoderInput(
        architecture_plan=arch, text_description="Use the knob (ID knob) and the box (ID box).",
    ))
    assert [entity.id for entity in result.entities] == names


@pytest.mark.parametrize("content", [
    {"quest_graphs": [QUEST_LIST.quests[0].model_copy(update={"npcs_involved": ["village_elder"]})]},
    {"dialogue_trees": [DIALOGUE_LIST.dialogues[0].model_copy(update={"npc_id": "village_elder"})]},
])
async def test_builtin_targets_keep_referenced_npc_id(install_fake_llm, content):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["npc"])
    install_fake_llm([{"entities": [{"id": "village_elder", "components": {"interactable": {}}}]}])
    result = await CoderAgent().execute(CoderInput(
        architecture_plan=arch, text_description="Talk to the elder (ID elder).", **content,
    ))
    assert result.entities[0].id == "village_elder"


async def test_builtin_plan_rejects_unsolicited_controller(install_fake_llm):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"])
    fake = install_fake_llm([{
        "entities": [{"id": "player", "type": "player"}],
        "files": [{"path": "modules/input_manager.gd", "file_type": "gdscript",
                   "content": "class_name InputManager\nextends Node\n"}],
    }])
    with pytest.raises(ValidationError) as exc:
        await CoderAgent().execute(CoderInput(architecture_plan=arch))
    assert exc.value.errors()[0]["loc"] == ("files",)
    assert exc.value.errors()[0]["type"] == "extra_forbidden"
    assert "InputManager" in fake.calls[0]["system_prompt"]


# --------------------------------------------------------------------- #
# schema-repair paths (bad first response -> client repairs -> valid out)
#
# Here the *client* itself is faked: it returns a raw invalid string on the
# first generate() call and only validates the corrected second reply —
# exactly what the real LLMClient.generate does internally (covered in
# tests/test_llm_client.py against a mocked transport).
# --------------------------------------------------------------------- #


REPAIR_SAMPLE_PAYLOADS: dict[str, dict[str, Any]] = {
    "GameDesignDocument": GDD.model_dump(mode="json"),
    "ArchitecturePlan": ARCH.model_dump(mode="json"),
    "QuestGraphList": QUEST_LIST.model_dump(mode="json"),
    "DialogueTreeList": DIALOGUE_LIST.model_dump(mode="json"),
    "PromptUpdates": {"updates": [{"agent_name": "coder", "updated_prompt": "Type your GDScript."}]},
    "CoderOutput": CODER_OUT.model_dump(mode="json"),
}


def _repair_payload(model: type[BaseModel]) -> dict[str, Any]:
    """Return a valid raw dict payload for ``model`` (used by the repair test)."""
    sample = REPAIR_SAMPLE_PAYLOADS[model.__name__]
    return model.model_validate(sample).model_dump(mode="json")


REPAIR_CASES = [
    pytest.param(GameDesignerAgent, DesignerInput(wizard_input=WIZARD), GameDesignDocument, id="designer"),
    pytest.param(ArchitectAgent, ArchitectInput(design_document=GDD), ArchitecturePlan, id="architect"),
    pytest.param(
        QuestDesignerAgent,
        QuestDesignerInput(design_document=GDD, npc_registry=["elder"], item_registry=["lantern"]),
        QuestGraphList,
        id="quest_designer",
    ),
    pytest.param(
        DialogueWriterAgent,
        DialogueWriterInput(design_document=GDD, localization_keys=DIALOGUE_LOC_KEYS),
        DialogueTreeList,
        id="dialogue_writer",
    ),
    pytest.param(PromptRefinerAgent, PromptRefinerInput(generation_history=[]), PromptUpdates, id="prompt_refiner"),
    pytest.param(CoderAgent, CoderInput(architecture_plan=ARCH), CoderOutput, id="coder"),
]


@pytest.mark.parametrize("agent_cls,input_model,output_model", REPAIR_CASES)
async def test_schema_repair_second_attempt_succeeds(
    monkeypatch: pytest.MonkeyPatch, agent_cls, input_model, output_model
):
    """First raw LLM reply fails schema validation -> the real LLMClient repair
    loop feeds the validation error back -> second reply validates.

    Only the transport boundary (_complete) is faked here; generate(), the
    validate/repair cycle and the agents' execute() run for real. The repair
    loop itself is also covered against a mocked HTTP transport in
    tests/test_llm_client.py::test_schema_repair_feeds_error_back.
    """
    import backend.services.llm_client as llm_client
    from backend.services.llm_client import LLMClient

    good_text = json.dumps(_repair_payload(output_model))
    scripted = iter(["not json at all {{{", good_text])
    prompts_seen: list[str] = []

    async def fake_complete(self, *, messages, model, temperature, max_tokens, schema, schema_name=""):  # noqa: ANN001
        prompts_seen.append(messages[-1]["content"])
        return next(scripted)

    monkeypatch.setattr(LLMClient, "_complete", fake_complete)
    # the cached shared client is bound to this test's fresh event loop, so it
    # is rebuilt here with _complete already patched — no cache reset needed.

    out = await agent_cls().execute(input_model)
    assert isinstance(out, output_model)
    # the repair request must have carried the validation-error feedback text
    assert len(prompts_seen) == 2
    assert "Validation error" in prompts_seen[1] or "schema" in prompts_seen[1].lower()


# --------------------------------------------------------------------- #
# deterministic agents (no LLM call)
# --------------------------------------------------------------------- #


async def test_qa_agent_deterministic_contract():
    report = await QAAgent().execute(QAInput(coder_output=CODER_OUT))
    assert isinstance(report, QAReport)
    assert report.files_checked == 1


async def test_qa_rejects_non_model_input():
    with pytest.raises(TypeError):
        await QAAgent().execute({"coder_output": {}})  # plain dict not allowed


@pytest.mark.skipif(
    shutil.which("godot") is not None or shutil.which("godot-headless") is not None,
    reason="Godot binary present; offline no-Godot assertion would be flaky",
)
async def test_playtester_offline_no_godot(tmp_path):
    """Without Godot/project on disk the playtester returns a safe failure report."""
    report = await AIPlaytesterAgent(godot_headless_path="godot-headless-missing").execute(
        PlaytestConfig(workspace_path=str(tmp_path / "does-not-exist"))
    )
    assert isinstance(report, PlaytestReport)
    assert report.success is False
    assert report.error_message == "Project path does not exist"


# --------------------------------------------------------------------- #
# contract uniformity: exactly one positional execute() parameter
# --------------------------------------------------------------------- #

ALL_AGENTS = [
    GameDesignerAgent, ArchitectAgent, QuestDesignerAgent, DialogueWriterAgent,
    ArtDirectorAgent, PromptRefinerAgent, LevelGeneratorAgent, LocalizationManagerAgent,
    CoderAgent, QAAgent, AIPlaytesterAgent,
]


@pytest.mark.parametrize("agent_cls", ALL_AGENTS)
def test_execute_takes_exactly_one_input_model(agent_cls):
    sig = inspect.signature(agent_cls.execute)
    params = [p for p in list(sig.parameters.values())[1:]]  # drop self
    assert len(params) == 1
    assert params[0].kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


@pytest.mark.parametrize("agent_cls", ALL_AGENTS)
def test_agents_declare_roles(agent_cls):
    assert isinstance(agent_cls.role, str) and agent_cls.role


async def test_base_call_llm_kwargs(install_fake_llm):
    fake = install_fake_llm([gdd_payload()])
    agent = GameDesignerAgent()
    result = await agent._call_llm("prompt text", GameDesignDocument)
    assert isinstance(result, GameDesignDocument)
    kwargs = fake.calls[0]
    assert kwargs["system_prompt"] == agent.system_prompt
    assert kwargs["model"] == agent.model_name
    assert kwargs["temperature"] == agent.temperature
    assert kwargs["role"] == "designer"
    assert kwargs["prompt"] == "prompt text"


@pytest.mark.parametrize("requires,action,valid", [
    ("quest_stage:q1:s1", "start_quest:q1", True),
    ("quest_stage:q1:bogus", None, False), (None, "start_quest:unknown", False),
    ("has_item:", None, False), (None, "give_item", False),
    ("has_item:badge", "give_item:badge", True),
])
async def test_story_checks_known_ids_and_syntax(install_fake_llm, requires, action, valid):
    output = DIALOGUE_LIST.model_copy(deep=True)
    choice = output.dialogues[0].nodes[0].choices[0]
    choice.requires, choice.action = requires, action
    client = install_fake_llm([output])
    data = DialogueWriterInput(design_document=GDD, quest_graphs=QUEST_LIST.quests)
    if valid:
        await DialogueWriterAgent().execute(data)
        assert "q1" in client.calls[0]["prompt"] and "s1" in client.calls[0]["prompt"]
    else:
        with pytest.raises(ValueError, match="invalid"):
            await DialogueWriterAgent().execute(data)


async def test_pending_and_empty_registries_are_distinct(install_fake_llm):
    install_fake_llm([QUEST_LIST])
    data = QuestDesignerInput(design_document=GDD)
    await QuestDesignerAgent().execute(data)
    for field in ("item_registry", "npc_registry"):
        with pytest.raises(ValueError, match="unknown"):
            await QuestDesignerAgent().execute(data.model_copy(update={field: []}))
    install_fake_llm([DIALOGUE_LIST])
    with pytest.raises(ValueError, match="missing localization"):
        await DialogueWriterAgent().execute(DialogueWriterInput(design_document=GDD, localization_keys=[]))
    malformed = DIALOGUE_LIST.model_copy(deep=True)
    malformed.dialogues[0].nodes[0].choices[0].next = "missing"
    install_fake_llm([malformed])
    with pytest.raises(ValueError, match="non-existent"):
        await DialogueWriterAgent().execute(DialogueWriterInput(design_document=GDD))


@pytest.mark.parametrize("title", ["The Lost Compass", "A Song of Spring"])
async def test_literal_title_supplied_under_a_generated_key(install_fake_llm, title):
    quest = QUEST_LIST.quests[0].model_copy(update={"title": title})
    reply = LocalizationOutput(entries=[], localization_files=[
        LocalizationFile(locale="en", strings={"quest_0_title": title, "menu": "Options"}),
        LocalizationFile(locale="fr", strings={"menu": "Paramètres"}),
    ], missing_keys=[])
    install_fake_llm([reply])
    result = await LocalizationManagerAgent().execute(LocalizationInput(
        quest_graphs=[quest], required_keys=[title], missing_keys=[title],
    ))
    assert result.localization_files[0].strings == {"quest_0_title": title, "menu": "Options", title: title}
    assert result.localization_files[1].strings == {"menu": "Paramètres"}


@pytest.mark.parametrize("value", ["", "  ", "The Wrong Story"])
async def test_unconfirmed_alias_cannot_fill_a_missing_title(install_fake_llm, value):
    quest = QUEST_LIST.quests[0]
    reply = LocalizationOutput(entries=[], localization_files=[
        LocalizationFile(locale="en", strings={"quest_0_title": value}),
    ], missing_keys=[])
    install_fake_llm([reply])
    result = await LocalizationManagerAgent().execute(LocalizationInput(
        quest_graphs=[quest], required_keys=[quest.title],
    ))
    assert quest.title not in result.localization_files[0].strings


@pytest.mark.parametrize("position", [(58, 10), (12, 4), (5, 5), (9, 5), (None, None)])
async def test_component_targets_are_in_bounds_and_separate(install_fake_llm, position):
    import math
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=[])
    layout = {"start_room": "r", "rooms": [{"id": "r", "x": 0, "y": 0, "width": 12, "height": 10}]}
    install_fake_llm([{"entities": [
        {"id": "pilot", "type": "player", "position_x": 5, "position_y": 5},
        {"id": "north", "position_x": 9, "position_y": 5, "components": {"interactable": {}}},
        {"id": "south", "position_x": position[0], "position_y": position[1], "components": {"interactable": {}}},
    ]}])
    out = await CoderAgent().execute(CoderInput(architecture_plan=arch, level_layout=layout,
                                               text_description="Use E at (ID north) and (ID south)"))
    coords = [(e.position_x, e.position_y) for e in out.entities]
    assert coords[:2] == [(5, 5), (9, 5)]
    x, y = coords[2]
    assert x is not None and 0 <= x < 12 and 0 <= y < 10
    assert min(math.dist(c, (x, y)) for c in coords[:2]) >= 3


async def test_dialogue_orphan_uses_existing_schema_repair(monkeypatch):
    from unittest.mock import AsyncMock
    from backend.services import llm_client

    broken = DIALOGUE_LIST.model_copy(deep=True)
    broken.dialogues[0].nodes[0].choices = []
    client = llm_client.LLMClient(max_repair_retries=1)
    complete = AsyncMock(side_effect=[broken.model_dump_json(), DIALOGUE_LIST.model_dump_json()])
    monkeypatch.setattr(client, "_complete", complete)
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    out = await DialogueWriterAgent().execute(DialogueWriterInput(design_document=GDD))
    assert out == DIALOGUE_LIST and complete.await_count == 2
    assert "orphan nodes" in complete.await_args.kwargs["messages"][-1]["content"]
    assert "choices" in complete.await_args.kwargs["messages"][-1]["content"]


@pytest.mark.parametrize("targets", [[], [{"id": "pearl", "kind": "pickup", "subject": "white pearl", "source": "collect a pearl"}]])
async def test_component_plan_disallows_unrequested_pickups(install_fake_llm, targets):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"],
                            interaction_targets=targets)
    install_fake_llm([{"entities": [
        {"id": "captain", "type": "player", "components": {"movement": {"behavior": "player", "speed": 120}}},
        {"id": "cabin", "type": "item", "components": {"interactable": {"trigger": "pickup"}}},
    ]}])
    result = await CoderAgent().execute(CoderInput(architecture_plan=arch, text_description="Explore a ship"))
    assert [a.id for a in result.entities if a.components.interactable] == [t["id"] for t in targets]


async def test_designer_distinguishes_quest_from_item_and_deduplicates_speaker(install_fake_llm):
    def target(name, kind, quest=None):
        return dict(id=name, source="talk", kind=kind, subject=name, quest_id=quest)

    design = GameDesignDocument.model_validate({**GDD.model_dump(), "interaction_targets": [
        target("chef", "interact"), target("chef", "dialogue"), target("dinner", "pickup", "dinner"),
        dict(target("phantom", "pickup"), source="unmentioned"),
    ]})
    install_fake_llm([design])
    wizard = WIZARD.model_copy(update={"text_description": "talk to the chef (ID chef) for quest (ID dinner)"})
    result = await GameDesignerAgent().execute(DesignerInput(wizard_input=wizard))
    assert [(t.id, t.kind, t.quest_id) for t in result.interaction_targets] == [("chef", "dialogue", "dinner")]


async def test_art_director_grounds_object_sprite_in_requested_subject(install_fake_llm):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["npc"],
                            interaction_targets=[dict(source="turn the wheel", id="helm", kind="interact",
                                                       subject="wooden ship wheel")])
    install_fake_llm([AssetPromptsOutput(prompts=[AssetPrompt(slot="npc", prompt="sailor", style="pixel art")],
                                        assets=[])])
    result = await ArtDirectorAgent().execute(ArtDirectorInput(architecture_plan=arch))
    sprite, = result.prompts
    assert "wooden ship wheel" in sprite.prompt and "sailor" not in sprite.prompt
    assert sprite.width == sprite.height >= 768


async def test_component_quest_id_does_not_authorize_an_item(install_fake_llm):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"],
                            interaction_targets=[dict(id="elder", source="speak", kind="dialogue",
                                                      subject="village elder", quest_id="q1")])
    install_fake_llm([{"entities": [
        {"id": "scout", "type": "player", "components": {"movement": {"behavior": "player", "speed": 120}}},
        {"id": "q1", "type": "item"},
        {"id": "lantern", "type": "item"},
    ]}])
    result = await CoderAgent().execute(CoderInput(architecture_plan=arch, quest_graphs=QUEST_LIST.quests))
    assert [a.id for a in result.entities if a.type == "item"] == ["lantern"]


async def test_component_places_first_action_in_small_start_room(install_fake_llm):
    import math
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player"],
                            interaction_targets=[dict(id="lever", kind="interact", subject="lever",
                                                      source="use the lever in the first room")])
    layout = {"start_room": "r", "rooms": [
        {"id": "r", "x": 3, "y": 1, "width": 4, "height": 4},
        {"id": "far", "x": 52, "y": 1, "width": 4, "height": 4},
    ]}
    install_fake_llm([{"entities": [
        {"id": "pilot", "type": "player", "position_x": 5, "position_y": 3},
        {"id": "lever", "position_x": 54, "position_y": 3, "components": {"interactable": {}}},
    ]}])
    result = await CoderAgent().execute(CoderInput(architecture_plan=arch, level_layout=layout))
    _, target = result.entities
    x, y = target.position_x, target.position_y
    assert 3 <= x < 7 and 1 <= y < 5
    assert math.dist((x, y), (5, 3)) * 32 > 60


@pytest.mark.parametrize("player", [
    [], [{"id": "piper", "type": "player"}],
    [{"id": "piper", "type": "player", "components": {"movement": {"behavior": "idle", "speed": 0}}}],
    [{"id": "piper", "type": "player", "components": {"movement": {"behavior": "player", "speed": 85}}}],
])
async def test_component_plan_has_a_controller_even_when_only_the_speaker_moves(install_fake_llm, player):
    arch = ArchitecturePlan(scene_tree={}, required_modules=[], signal_contracts=[], asset_slots_needed=["player", "npc"],
                            interaction_targets=[dict(id="fiddler", source="talk", kind="dialogue", subject="fiddler")])
    install_fake_llm([{"entities": [*player, {
        "id": "fiddler", "type": "npc", "components": {"movement": {"behavior": "idle", "speed": 0}},
    }]}])
    result = await CoderAgent().execute(CoderInput(architecture_plan=arch, text_description="talk to a fiddler"))
    hero, = [e for e in result.entities if e.type == "player"]
    assert hero.id == ("piper" if player else "player")
    assert hero.components.movement.behavior == "player"
    assert hero.components.movement.speed == (player[0].get("components", {}).get("movement", {}).get("speed") or 120
                                              if player else 120)
    assert not hero.components.interactable
