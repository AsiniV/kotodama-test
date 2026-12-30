"""Phase 11 — offline tests for the GameIR assembler + error attribution.

Everything runs WITHOUT GPU, Godot binary, LLM server or network: agents are
recording stubs and the workspace/art services are fakes (same pattern as
``tests/test_orchestration_dryrun.py``).

Covered contract (``backend/services/ir_assembler.py`` + the ``ir_assembler``
node in ``backend/services/orchestration.py``):

1. ``tests/fixtures/golden_ir.json`` passes the Phase-9 ``ir_validator`` with
   ``valid=True`` and zero errors (golden-fixture guard).
2. ``assemble_game_ir`` happy path: stub agent outputs assemble into a valid
   GameIR v2 (entities/components, rooms, manifest, audio map, l10n table).
3. ``attribute_ir_errors`` maps broken references / quest problems / l10n
   misses to the responsible agent node with actionable feedback text.
4. Graph-level bounded IR-retry routing: invalid IR loops back through the
   attributed agent with its feedback injected into the retry input
   (``extra_context``), and the run stops (fails/rolls back) once
   ``MAX_IR_RETRIES`` is exhausted.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from langgraph.checkpoint.memory import MemorySaver

import backend.services.ir_assembler as ir_assembler
import backend.services.orchestration as orchestration
from backend.schemas.agent_schemas import (
    AssetPrompt,
    AssetPromptsOutput,
    CoderOutput,
    DialogueChoice,
    DialogueNode,
    DialogueTree,
    DialogueTreeList,
    EntityRequest,
    GameDesignDocument,
    GameIR,
    GeneratedAsset,
    GeneratedFile,
    LevelLayout,
    LocalizationEntry,
    LocalizationFile,
    LocalizationOutput,
    PlaytestReport,
    QAReport,
    QuestGraph,
    QuestGraphList,
    QuestStage,
    Room,
    WizardInput,
)
from backend.services.ir_assembler import (
    AGENT_NODE_FOR_SECTION,
    MAX_IR_RETRIES,
    assemble_game_ir,
    attribute_ir_errors,
    format_agent_feedback,
)
from backend.services.ir_validator import IRError, ValidationReport, validate_game_ir

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "golden_ir.json"

# ---------------------------------------------------------------------------
# Stub infrastructure (mirrors tests/test_orchestration_dryrun.py)
# ---------------------------------------------------------------------------

class RecordingAgent:
    """Stub agent that records every input it receives; optional scripted outputs."""

    def __init__(self, output: Any = None, raises: Exception | None = None):
        self.output = output
        self.raises = raises
        self.calls: list[Any] = []

    async def execute(self, input_data: Any) -> Any:
        self.calls.append(input_data)
        if self.raises is not None:
            raise self.raises
        return self.output() if callable(self.output) else self.output


class FakeWorkspaceManager:
    """In-memory stand-in for WorkspaceManager (no git, no template copy)."""

    def __init__(self, root: Path):
        self.root = root
        self.events: list[str] = []

    async def create_workspace(self, project_id: str, user_id: str) -> Path:
        path = self.root / project_id
        (path / "godot_project" / "assets").mkdir(parents=True, exist_ok=True)
        self.events.append(f"create:{project_id}")
        return path

    async def save_result(self, workspace_path: Path, changes: list[str]) -> str:
        self.events.append("commit")
        return "a" * 40

    async def rollback(self, workspace_path: Path) -> bool:
        self.events.append("rollback")
        return True

    async def preserve_assets(self, workspace_path: Path) -> list[Path]:
        self.events.append("preserve")
        return []

    async def restore_assets(self, workspace_path: Path, preserved: list[Path]) -> None:
        self.events.append("restore")

    async def clear_preserved(self, workspace_path: Path) -> None:
        self.events.append("clear_preserved")


class FakeArtPipeline:
    """Deterministic sprite-only art pipeline stand-in."""

    async def generate_project_assets(self, **kwargs: Any) -> AssetPromptsOutput:
        prompt = AssetPrompt(slot="npc", prompt="village elder sprite", style="pixel-art")
        asset = GeneratedAsset(
            path="res://assets/sprites/npc.png",
            slot="npc",
            asset_type="sprite",
            tags=["npc"],
            used_in=["module_npc"],
            prompt_used=prompt.prompt,
            provider="local",
            generated_at=datetime.now(timezone.utc),
        )
        return AssetPromptsOutput(prompts=[prompt], assets=[asset])


def make_wizard(**overrides: Any) -> WizardInput:
    base: dict[str, Any] = dict(
        genre="adventure",
        perspective="top-down",
        art_style="pixel-art",
        setting="cursed forest",
        scale="small",
        text_description="a tiny exploration game",
        project_name="ir-assembler-project",
    )
    base.update(overrides)
    return WizardInput(**base)


def make_gdd(**overrides: Any) -> GameDesignDocument:
    base: dict[str, Any] = dict(
        title="IR Assembly",
        genre="adventure",
        perspective="top-down",
        art_style="pixel-art",
        setting="cursed forest",
        scale="small",
        core_mechanics=["explore"],
        target_audience="everyone",
        unique_selling_points=["tiny"],
        module_dependencies=["module_player"],
        estimated_modules=["module_player"],
        quest_complexity="simple",
        dialogue_depth="linear",
    )
    base.update(overrides)
    return GameDesignDocument(**base)


def make_plan(level_parameters: dict | None = None) -> Any:
    from backend.schemas.agent_schemas import ArchitecturePlan

    return ArchitecturePlan(
        scene_tree={"Main": ["Player"]},
        required_modules=[{"id": "module_player"}],
        signal_contracts=[{"signal": "module_player_died", "emitter": "module_player"}],
        asset_slots_needed=["player"],
        level_parameters=level_parameters,
    )


def make_coder_output() -> CoderOutput:
    return CoderOutput(
        entities=[EntityRequest(id="npc_elder")],
        files=[
            GeneratedFile(
                path="godot_project/module_player.gd",
                content="extends Node\nsignal module_player_died\n",
                file_type="gdscript",
                module_id="module_player",
            )
        ],
        modules_created=["module_player"],
        signals_registered=["module_player_died"],
    )


def make_playtest_report(score: float = 95.0, success: bool = True, crashed: bool = False) -> PlaytestReport:
    return PlaytestReport(success=success, stability_score=score, crashed=crashed)


def make_qa_report(passed: bool = True) -> QAReport:
    return QAReport(passed=passed, errors=[], warnings=[], files_checked=1, signals_verified=1)


def make_localization_output() -> LocalizationOutput:
    return LocalizationOutput(
        entries=[
            LocalizationEntry(key="dlg_elder_n0", value="Hello!", category="dialogue"),
            LocalizationEntry(key="q1_s1", value="Search the hollow.", category="quest"),
        ],
        localization_files=[
            LocalizationFile(locale="en", strings={
                "Find the lantern": "Recover the lost lantern",
                "dlg_elder_n0": "Welcome back, traveler!",
                "dlg_elder_n0_yes": "I'll look for it.",
                "dlg_elder_prompt": "Speak to the village elder",
            }),
            LocalizationFile(locale="fr", strings={"dlg_elder_n0": "Te revoilà !"}),
        ],
        missing_keys=[],
    )


def make_quest(npcs: list[str] | None = None) -> QuestGraph:
    return QuestGraph(
        quest_id="q1",
        title="Find the lantern",
        description="Recover the lost lantern from the hollow.",
        stages=[QuestStage(id="s1", description="Search the hollow", type="objective", location="room_1")],
        dependencies=[],
        npcs_involved=list(npcs or ["npc_elder"]),
        items_required=[],
    )


def make_dialogue() -> DialogueTree:
    return DialogueTree(
        dialogue_id="dlg_elder",
        npc_id="npc_elder",
        trigger="interact",
        nodes=[
            DialogueNode(
                id="n0",
                speaker="npc_elder",
                text_key="dlg_elder_n0",
                choices=[DialogueChoice(text_key="dlg_elder_n0_yes", next="END")],
            )
        ],
        conditions={},
    )


def make_layout(start_room: str = "room_0", end_room: str = "room_1") -> LevelLayout:
    return LevelLayout(
        algorithm="bsp",
        width=64,
        height=64,
        rooms=[
            Room(x=0, y=0, width=10, height=10, room_type="start"),
            Room(x=40, y=40, width=10, height=10, room_type="end"),
        ],
        corridors=[],
        points_of_interest=[],
        enemy_spawn_points=[],
        item_spawn_points=[],
        start_room=start_room,
        end_room=end_room,
        validation_passed=True,
    )


def happy_state(**overrides: Any) -> dict[str, Any]:
    """A GenerationState-shaped mapping with internally consistent stub outputs."""
    state: dict[str, Any] = {
        "wizard_input": make_wizard(),
        "gdd": make_gdd(),
        "architecture_plan": make_plan(),
        "quest_graphs": [make_quest()],
        "dialogue_trees": [make_dialogue()],
        "level_layout": make_layout(),
        "generated_assets": [],
        "asset_paths": [],
        "audio_requests": [
            {"id": "bgm_main_theme", "type": "bgm", "description": "calm forest theme"},
            {"id": "sfx_ui_select", "type": "sfx", "description": "UI blip"},
        ],
        "localization_output": None,
        "entities": [EntityRequest(id="npc_elder")],
    }
    state.update(overrides)
    return state


@pytest.fixture
def stub_agents() -> dict[str, RecordingAgent]:
    layout = make_layout()
    return {
        "designer": RecordingAgent(make_gdd()),
        "architect": RecordingAgent(make_plan(level_parameters={"algorithm": "bsp"})),
        "quest_designer": RecordingAgent(QuestGraphList(quests=[make_quest()])),
        "dialogue_writer": RecordingAgent(DialogueTreeList(dialogues=[make_dialogue()])),
        "level_generator": RecordingAgent(layout),
        "coder": RecordingAgent(make_coder_output()),
        "qa": RecordingAgent(make_qa_report()),
        "playtester": RecordingAgent(make_playtest_report()),
        "localization_manager": RecordingAgent(make_localization_output()),
    }


@pytest.fixture
def orchestrator(tmp_path, stub_agents, memory_progress, offline_audio, offline_renderer) -> orchestration.OrchestratorService:
    orch = orchestration.OrchestratorService(
        workspace_manager=FakeWorkspaceManager(tmp_path / "workspaces"),
        analyzer=object(),
        lore_rag=object(),
        art_pipeline=FakeArtPipeline(),
        checkpointer=MemorySaver(),
        progress_service=memory_progress,
    )
    for name, agent in stub_agents.items():
        setattr(orch, name, agent)
    return orch



async def run(orch: orchestration.OrchestratorService) -> dict[str, Any]:
    return await orch.run_generation(make_wizard(), user_id="u-ir", project_id="proj-ir")


def contents(messages: list[Any]) -> list[str]:
    return [getattr(m, "content", str(m)) for m in messages]


def codes(report: ValidationReport) -> set[str]:
    return {e.code for e in report.errors}


# ---------------------------------------------------------------------------
# 1. Golden fixture: tests/fixtures/golden_ir.json passes ir_validator
# ---------------------------------------------------------------------------

def test_golden_fixture_json_loads_and_validates() -> None:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    report = validate_game_ir(payload)
    assert report.ok, report.render()
    assert report.errors == []  # zero errors, not merely "few"


def test_golden_fixture_roundtrips_through_game_ir_model() -> None:
    """Model load + validator agree the golden IR is valid (valid=True)."""
    model = GameIR.model_validate_json(FIXTURE_PATH.read_text(encoding="utf-8"))
    report = validate_game_ir(model)
    assert report.ok
    assert report.error_codes == set()
    assert model.schema_version == 2


def test_golden_fixture_survives_validation_after_deepcopy() -> None:
    """Guard against accidental shared-state mutation in the validator."""
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    first = validate_game_ir(copy.deepcopy(payload))
    second = validate_game_ir(copy.deepcopy(payload))
    assert first.ok and second.ok
    assert first.errors == second.errors == []


# ---------------------------------------------------------------------------
# 2. assemble_game_ir happy path from stub agent outputs
# ---------------------------------------------------------------------------

def test_assemble_happy_path_produces_valid_ir() -> None:
    result = assemble_game_ir(happy_state())
    assert result.ok, result.error_summary
    assert result.report.errors == []
    ir = result.ir
    assert ir is not None
    assert ir.schema_version == 2
    assert ir.design_document is not None and ir.design_document.title == "IR Assembly"
    assert [q.quest_id for q in ir.quests] == ["q1"]
    assert [d.dialogue_id for d in ir.dialogues] == ["dlg_elder"]
    assert ir.level_layout is not None
    assert [r.id for r in ir.level_layout.rooms] == ["room_0", "room_1"]
    # Assembled IR re-validates cleanly on its own.
    assert validate_game_ir(ir).ok


def test_assemble_merges_npc_entities_with_components() -> None:
    result = assemble_game_ir(happy_state())
    ir = result.ir
    assert ir is not None
    npc = next(e for e in ir.entities if e.id == "npc_elder")
    assert npc.type == "npc"
    assert npc.dialogue_id == "dlg_elder"
    assert npc.components.interactable is not None
    assert npc.components.interactable.dialogue_id == "dlg_elder"
    assert npc.components.interactable.prompt_key == "dlg_elder_prompt"
    assert npc.components.quest_giver is not None
    assert npc.components.quest_giver.quest_ids == ["q1"]
    # Deterministic placement inside a room of the layout.
    assert npc.position_x is not None and npc.position_y is not None


def test_assemble_seeds_localization_table_for_every_tr_key() -> None:
    result = assemble_game_ir(happy_state())
    ir = result.ir
    assert ir is not None
    en = ir.localization_table.entries["en"]
    # quest title, dialogue node + choice keys, interact prompt all seeded.
    assert "Find the lantern" in en
    assert en["dlg_elder_n0"] == "Dlg Elder N0"  # humanised placeholder
    assert "dlg_elder_n0_yes" in en
    assert en["dlg_elder_prompt"] == "Interact with Npc Elder"


def test_assemble_derives_audio_requests_and_audio_map() -> None:
    state = happy_state(audio_requests=None)
    result = assemble_game_ir(state)
    assert result.ok, result.error_summary
    ir = result.ir
    assert ir is not None
    # No agent emits AudioRequests today → baseline BGM + SFX budget is seeded.
    ids = [a.id for a in ir.audio_requests]
    assert ids == ["bgm_main_theme", "sfx_ui_select"]
    assert [z.id for z in ir.audio_map.zones] == ["zone_room_0", "zone_room_1"]
    assert ir.audio_map.zones[0].bgm_id == "bgm_main_theme"
    assert ir.audio_map.ambient == ["bgm_main_theme"]


def test_explicit_empty_audio() -> None:
    result = assemble_game_ir(happy_state(audio_requests=[]))
    assert result.ok, result.error_summary
    assert result.ir.audio_requests == [] and result.ir.audio_map.ambient == []
    assert all(not zone.bgm_id and not zone.sfx_ids for zone in result.ir.audio_map.zones)


def test_assemble_maps_art_slots_to_entities_and_manifest() -> None:
    asset = GeneratedAsset(
        path="res://assets/sprites/npc.png",
        slot="npc",
        asset_type="sprite",
        tags=["npc"],
        used_in=["module_npc"],
        prompt_used="village elder",
        provider="local",
        generated_at=datetime.now(timezone.utc),
    )
    result = assemble_game_ir(happy_state(generated_assets=[asset]))
    assert result.ok, result.error_summary
    ir = result.ir
    assert ir is not None
    manifest_ids = {entry.id for entry in ir.asset_manifest}
    assert "sprite_npc" in manifest_ids
    npc = next(e for e in ir.entities if e.id == "npc_elder")
    assert ir.asset_manifest[0].entity_id == npc.id
    assert npc.components.sprite is not None
    assert npc.components.sprite.asset_id == "sprite_npc"


def test_assemble_accepts_attribute_style_state_object() -> None:
    """The function takes a Mapping OR any object exposing the keys as attributes."""

    class StateShim:
        def __init__(self, data: dict[str, Any]) -> None:
            self.__dict__.update(data)

    result = assemble_game_ir(StateShim(happy_state()))
    assert result.ok, result.error_summary


def test_assemble_never_raises_on_garbage_sections() -> None:
    """Invalid optional sections degrade to ``None`` instead of raising."""
    result = assemble_game_ir(happy_state(gdd={"title": 123}, level_layout="not-a-layout", quest_graphs=[]))
    assert result.ok  # strict=False coercion → broken optional sections dropped
    assert result.ir is not None and result.ir.design_document is None


def test_assemble_drops_structurally_invalid_quest_payloads() -> None:
    bad_quest = {"quest_id": "q1"}  # missing required fields
    result = assemble_game_ir(happy_state(quest_graphs=[bad_quest]))
    # Malformed optional quest records are dropped; assembly stays valid.
    assert result.ok
    assert result.ir is not None and result.ir.quests == []


# ---------------------------------------------------------------------------
# 3. attribute_ir_errors: broken refs / quests / l10n → responsible agent
# ---------------------------------------------------------------------------

def _report(*errors: IRError) -> ValidationReport:
    return ValidationReport(errors=list(errors), warnings=[])


def test_attribute_reference_errors_to_owning_agents() -> None:
    report = _report(
        IRError("refs.missing_dialogue", "entities[3].dialogue_id", "unknown dialogue"),
        IRError("refs.missing_dialogue", "entities[1].components.interactable.dialogue_id", "unknown dialogue"),
        IRError("refs.missing_asset", "entities[0].components.sprite.asset_id", "unknown asset"),
        IRError("refs.missing_npc", "dialogues[0].npc_id", "unknown npc"),
        IRError("refs.missing_audio", "audio_map.zones[0].bgm_id", "unknown bgm"),
        IRError("level.unknown_start_room", "level_layout.start_room", "unknown room"),
    )
    grouped = attribute_ir_errors(report)
    assert [e.path for e in grouped["dialogue_writer"]] == ["dialogues[0].npc_id"]
    assert [e.path for e in grouped["quest_designer"]] == [
        "entities[1].components.interactable.dialogue_id"
    ]
    assert [e.path for e in grouped["coder"]] == ["entities[3].dialogue_id", "entities[0].components.sprite.asset_id"]
    assert [e.path for e in grouped["level_generator"]] == [
        "audio_map.zones[0].bgm_id",
        "level_layout.start_room",
    ]


def test_attribute_quest_errors_to_quest_designer() -> None:
    report = _report(
        IRError("quests.cycle", "quests", "cycle detected"),
        IRError("refs.missing_quest_dependency", "quests[1].dependencies", "unknown dep"),
        IRError("refs.missing_quest", "entities[2].components.quest_giver.quest_ids[0]", "unknown quest"),
    )
    grouped = attribute_ir_errors(report)
    assert len(grouped["quest_designer"]) == 3
    assert "coder" not in grouped  # quest_giver component refs mirror quest data


def test_attribute_localization_errors_win_over_path_section() -> None:
    report = _report(
        IRError("l10n.missing_key", "dialogues[0].nodes[1].text_key", "key missing"),
        IRError("l10n.missing_key", "quests[0].title", "key missing"),
        IRError("schema.invalid", "localization_table.default_locale", "bad locale"),
    )
    grouped = attribute_ir_errors(report)
    assert len(grouped["localization"]) == 3
    assert set(grouped) == {"localization"}


def test_attribute_unknown_sections_fall_back_to_coder() -> None:
    report = _report(IRError("ids.duplicate", "brand_new_section[0].id", "dupe"))
    grouped = attribute_ir_errors(report)
    assert [e.code for e in grouped["coder"]] == ["ids.duplicate"]


def test_attribute_design_and_camera_sections() -> None:
    report = _report(
        IRError("schema.invalid", "design_document.title", "required"),
        IRError("schema.invalid", "camera.zoom", "must be positive"),
        IRError("manifest.bad_path", "asset_manifest[0].path", "not res://"),
        IRError("schema.invalid", "$", "GameIR is missing (None)"),
    )
    grouped = attribute_ir_errors(report)
    assert grouped["designer"][0].path.startswith("design_document")
    assert grouped["architect"][0].path.startswith("camera")
    assert grouped["art_director"][0].path.startswith("asset_manifest")
    assert grouped["coder"][0].path == "$"  # root-section fallback


def test_feedback_text_is_actionable_per_agent() -> None:
    quest = make_quest().model_copy(update={"dependencies": ["q_ghost"]})
    result = assemble_game_ir(happy_state(quest_graphs=[quest]))
    assert not result.ok
    assert "quest_designer" in result.agent_feedback
    feedback = result.agent_feedback["quest_designer"]
    assert feedback.startswith("GameIR validation failed. Fix these quest_designer issues")
    assert "[refs.missing_quest_dependency]" in feedback
    assert "q_ghost" in feedback
    # Grouping view matches the feedback keys.
    grouped = attribute_ir_errors(result.report)
    assert set(grouped) == set(result.agent_feedback)


def test_format_agent_feedback_lists_each_error_once() -> None:
    errs = [
        IRError("quests.cycle", "quests", "a -> b -> a"),
        IRError("refs.missing_quest_dependency", "quests[1].dependencies", "unknown dep 'x'"),
    ]
    text = format_agent_feedback("quest_designer", errs)
    lines = text.splitlines()
    assert lines[0] == "GameIR validation failed. Fix these quest_designer issues and re-run:"
    assert lines[1] == "- [quests.cycle] quests: a -> b -> a"
    assert lines[2] == "- [refs.missing_quest_dependency] quests[1].dependencies: unknown dep 'x'"


def test_attribution_table_covers_all_ir_sections() -> None:
    assert set(AGENT_NODE_FOR_SECTION) >= {
        "design_document",
        "entities",
        "quests",
        "dialogues",
        "level_layout",
        "asset_manifest",
        "audio_map",
        "localization_table",
        "camera",
    }


# ---------------------------------------------------------------------------
# 4. Graph bounded-retry routing around the ir_assembler node
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ir_assembler_node_present_between_persist_and_qa(orchestrator) -> None:
    graph = orchestrator.graph.get_graph()
    successors: dict[str, set[str]] = {}
    for edge in graph.edges:
        successors.setdefault(edge.source, set()).add(edge.target)
    assert "ir_assembler" in successors.get("persist_files", set())
    assert "qa" in successors.get("ir_assembler", set())
    assert "fail" in successors.get("ir_assembler", set())
    assert "rollback" in successors.get("ir_assembler", set())
    # Repair routes loop back through the owning agents' pipeline segments.
    for route in orchestration.IR_REPAIR_ROUTES:
        if route == "localization":
            assert route in successors["qa"]
        else:
            assert route in successors["ir_assembler"], f"missing repair route to {route}"


@pytest.mark.asyncio
async def test_invalid_ir_routes_repair_with_feedback_then_exhausts(orchestrator, stub_agents) -> None:
    """Unfixable IR → exactly MAX_IR_RETRIES repairs, feedback injected, then stop."""
    # NPCs are synthesized from quest outputs. A missing quest dependency stays invalid.
    broken_quest = make_quest().model_copy(update={"dependencies": ["q_ghost"]})
    stub_agents["quest_designer"].output = QuestGraphList(quests=[broken_quest])

    result = await run(orchestrator)

    assert result["success"] is False
    validation = result["game_ir_validation"]
    assert validation["ok"] is False
    assert "refs.missing_quest_dependency" in {e["code"] for e in validation["errors"]}
    assert "q_ghost" in validation["attributed_to"]["quest_designer"][0]["message"]

    # Bounded retries: initial pass + MAX_IR_RETRIES repair attempts.
    assert result["ir_repair_attempts"] == MAX_IR_RETRIES
    assert result["ir_repair_target"] is None
    assert len(stub_agents["quest_designer"].calls) == 1 + MAX_IR_RETRIES
    # Downstream never saw the broken IR: QA/playtest/localization/commit skipped.
    assert stub_agents["qa"].calls == []
    assert stub_agents["playtester"].calls == []
    assert stub_agents["localization_manager"].calls == []
    events = orchestrator.workspace_manager.events
    assert "commit" not in events
    assert "rollback" in events  # coder already produced files → rollback path

    msgs = contents(result["messages"])
    assert sum("routing repair to quest_designer" in m for m in msgs) == MAX_IR_RETRIES
    assert any("repairs exhausted" in m for m in msgs)
    assert "GameIR validation failed" in (result["error_message"] or "")
    assert "refs.missing_quest_dependency" in (result["error_message"] or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("failures", [1, MAX_IR_RETRIES])
async def test_repair_retry_injects_feedback_into_agent_input(orchestrator, stub_agents, failures) -> None:
    """Every repair receives the validation feedback, including the last allowed one."""
    agent = stub_agents["quest_designer"]
    broken = make_quest().model_copy(update={"dependencies": ["q_ghost"]})
    outputs = iter([QuestGraphList(quests=[broken])] * failures + [agent.output])
    agent.output = lambda: next(outputs)

    result = await run(orchestrator)

    assert result["success"] is True, result.get("error_message")
    assert result["ir_repair_attempts"] == failures
    assert result["ir_repair_target"] is None
    assert len(agent.calls) == 1 + failures
    assert agent.calls[0].extra_context in (None, "")
    for retry_input in agent.calls[1:]:
        assert "Fix these quest_designer issues" in retry_input.extra_context
        assert "refs.missing_quest_dependency" in retry_input.extra_context
        assert "q_ghost" in retry_input.extra_context
    # Feedback was consumed: later agents did not receive quest-designer text.
    assert stub_agents["coder"].calls[-1].extra_context in (None, "")


@pytest.mark.asyncio
class TestLocalizationRepair:
    async def test_missing_draft_key_reaches_manager(self, orchestrator, stub_agents, monkeypatch):
        # Simulate incomplete seeding. Both validation passes and the integrator are real.
        build_table = ir_assembler._build_localization_table

        def incomplete_table(*args, **kwargs):
            table = build_table(*args, **kwargs)
            del table["en"]["dlg_elder_n0"]
            return table

        monkeypatch.setattr(ir_assembler, "_build_localization_table", incomplete_table)
        result = await run(orchestrator)

        assert result["success"], result["error_message"]
        assert result["ir_repair_attempts"] == 1
        assert result["ir_repair_target"] is None
        request, = stub_agents["localization_manager"].calls
        assert request.missing_keys == ["dlg_elder_n0"]
        assert "dlg_elder_n0" in request.required_keys
        assert "l10n.missing_key" in request.extra_context
        assert "dialogues[0].nodes[0].text_key" in request.extra_context
        assert result["game_ir_validation"]["ok"]
        for name in ("dialogue_writer", "quest_designer", "coder", "qa", "playtester"):
            assert len(stub_agents[name].calls) == 1
        assert "commit" in orchestrator.workspace_manager.events

    @pytest.mark.parametrize("missing", [["dlg_elder_prompt"], ["dlg_elder_prompt", "q1_s1"]])
    async def test_only_missing_keys_reach_retry_and_prompt(self, orchestrator, stub_agents, install_fake_llm, missing):
        first = make_localization_output()
        strings = first.localization_files[0].strings
        del strings["dlg_elder_prompt"]
        if "q1_s1" in missing:
            first.entries.pop()
        # An agent's self-reported list is advisory. Only the validator knows what is absent.
        first.missing_keys = ["unrelated"]
        translations = {"dlg_elder_prompt": "Talk to the elder", "q1_s1": "Look inside the tree"}
        patch = LocalizationFile(locale="en", strings={key: translations[key] for key in missing})
        fake = install_fake_llm([first, LocalizationOutput(entries=[], localization_files=[patch], missing_keys=[])])
        manager = orchestration.LocalizationManagerAgent()
        manager.execute = AsyncMock(wraps=manager.execute)
        orchestrator.localization_manager = manager

        result = await run(orchestrator)

        assert result["success"], result["error_message"]
        initial, retry = [call.args[0] for call in manager.execute.await_args_list]
        assert not initial.missing_keys and not initial.extra_context
        assert retry.missing_keys == missing
        assert retry.required_keys == initial.required_keys
        assert retry.generated_file_paths == initial.generated_file_paths
        assert retry.dialogue_trees == initial.dialogue_trees and retry.quest_graphs == initial.quest_graphs
        assert "l10n.missing_key" in retry.extra_context
        assert "unrelated" not in retry.extra_context
        assert "l10n.missing_key" not in fake.calls[0]["prompt"]
        assert retry.extra_context in fake.calls[1]["prompt"]
        assert all(key in retry.extra_context for key in missing)
        assert result["ir_repair_attempts"] == 1 and result["attempt_number"] == 1
        assert result["ir_repair_target"] is None and result["game_ir_validation"]["ok"]
        assert result["game_ir"]["validation"] == result["game_ir_validation"]
        assert len(stub_agents["qa"].calls) == len(stub_agents["playtester"].calls) == 1
        project = Path(result["godot_project_path"])
        table = json.loads((project / "data/localization.json").read_bytes())
        assert table == result["game_ir"]["localization_table"]
        assert table["entries"]["en"] == {**strings, "q1_s1": "Search the hollow.", **patch.strings}
        assert table["entries"]["fr"] == first.localization_files[1].strings
        for locale, translated in table["entries"].items():
            saved = json.loads((project / f"assets/localization/{locale}.json").read_bytes())
            assert saved["strings"] == translated

    async def test_last_retry_only_requests_unresolved_keys(self, orchestrator, stub_agents):
        manager = stub_agents["localization_manager"]
        first = make_localization_output()
        strings = first.localization_files[0].strings
        del strings["Find the lantern"], strings["dlg_elder_prompt"]
        # A confirmed translation may be identical to its draft placeholder.
        strings["dlg_elder_n0_yes"] = "Dlg Elder N0 Yes"
        stub_agents["dialogue_writer"].output.dialogues[0].conditions = {"keys": ["dlg_elder_prompt"]}
        patches = [
            LocalizationOutput(entries=[], localization_files=[LocalizationFile(locale="en", strings=patch)],
                               missing_keys=[])
            for patch in ({"Find the lantern": "Find the light"}, {"dlg_elder_prompt": "Talk"})
        ]
        replies = iter([first, *patches])
        manager.output = lambda: next(replies)

        result = await run(orchestrator)

        assert result["success"], result["error_message"]
        assert [request.missing_keys for request in manager.calls] == [
            [], ["Find the lantern", "dlg_elder_prompt"], ["dlg_elder_prompt"],
        ]
        assert "Find the lantern" not in manager.calls[-1].extra_context
        assert result["ir_repair_attempts"] == MAX_IR_RETRIES
        assert result["game_ir_validation"]["missing_keys"] == []
        en = result["game_ir"]["localization_table"]["entries"]["en"]
        assert en["Find the lantern"] == "Find the light" and en["dlg_elder_prompt"] == "Talk"
        assert en["dlg_elder_n0_yes"] == "Dlg Elder N0 Yes"

    async def test_repairs_share_budget_with_other_routes(self, orchestrator, stub_agents):
        quests = stub_agents["quest_designer"]
        broken = make_quest().model_copy(update={"dependencies": ["q_ghost"]})
        outputs = iter([QuestGraphList(quests=[broken]), quests.output])
        quests.output = lambda: next(outputs)
        manager = stub_agents["localization_manager"]
        del manager.output.localization_files[0].strings["dlg_elder_prompt"]

        result = await run(orchestrator)

        assert not result["success"] and result["ir_repair_attempts"] == MAX_IR_RETRIES
        assert len(quests.calls) == 2 and "q_ghost" in quests.calls[1].extra_context
        assert len(manager.calls) == 1 + (MAX_IR_RETRIES - 1)
        assert not manager.calls[0].extra_context
        assert manager.calls[-1].missing_keys == ["dlg_elder_prompt"]
        assert "q_ghost" not in manager.calls[-1].extra_context
        assert "l10n.missing_key" in result["error_message"]
        assert not stub_agents["playtester"].calls
        assert "rollback" in orchestrator.workspace_manager.events
        assert "commit" not in orchestrator.workspace_manager.events


@pytest.mark.asyncio
async def test_valid_ir_flows_straight_to_qa(orchestrator, stub_agents) -> None:
    result = await run(orchestrator)

    assert result["success"] is True, result.get("error_message")
    assert result["ir_repair_attempts"] == 0
    assert result["ir_repair_target"] is None
    assert result["game_ir_validation"]["ok"] is True
    assert result["game_ir_validation"]["errors"] == []
    assert isinstance(result["game_ir"], dict)
    json.dumps(result["game_ir"])  # checkpoint-safe
    assert result["game_ir"]["files"] == ["godot_project/module_player.gd"]
    assert len(stub_agents["quest_designer"].calls) == 1
    assert len(stub_agents["qa"].calls) == 1
    assert "commit" in orchestrator.workspace_manager.events
    assert any("IR assembled" in m for m in contents(result["messages"]))


@pytest.mark.asyncio
class TestLocalizationMerge:
    async def test_translations_reach_ir_and_integrator(self, orchestrator, stub_agents):
        result = await run(orchestrator)
        assert result["success"], result["error_message"]
        ir = result["game_ir"]
        expected = {
            "default_locale": "en",
            "entries": {
                "en": {"Find the lantern": "Recover the lost lantern", "q1_s1": "Search the hollow.",
                       "dlg_elder_n0": "Welcome back, traveler!", "dlg_elder_n0_yes": "I'll look for it.",
                       "dlg_elder_prompt": "Speak to the village elder"},
                "fr": {"dlg_elder_n0": "Te revoilà !"},
            },
        }
        assert set(stub_agents["localization_manager"].calls[0].required_keys) == expected["entries"]["en"].keys()
        assert ir["localization_table"] == expected
        assert ir["validation"] == result["game_ir_validation"]
        assert ir["validation"]["ok"]

        project = Path(result["workspace_path"]) / "godot_project"
        assert result["godot_project_path"] == str(project)
        assert json.loads((project / "data/localization.json").read_text()) == expected

    async def test_merges_into_saved_ir_and_rechecks_its_references(self, orchestrator, stub_agents):
        ir = assemble_game_ir(happy_state()).ir.model_dump(mode="json")
        entries = ir["localization_table"]["entries"]
        entries["en"]["dlg_elder_prompt"] = "Ring the elder's bell"
        entries["de"] = {"dlg_elder_prompt": "Beim Ältesten klingeln"}
        del stub_agents["localization_manager"].output.localization_files[0].strings["dlg_elder_prompt"]
        # Simulate a stale successful report next to a now-broken dialogue reference.
        ir["entities"][0]["dialogue_id"] = "unknown_dialogue"
        state = {**happy_state(), "game_ir": ir, "game_ir_validation": {"ok": True}}

        update = await orchestrator._run_localization(state)

        merged = update["game_ir"]["localization_table"]["entries"]
        assert merged["en"]["dlg_elder_prompt"] == "Ring the elder's bell"
        assert merged["de"] == entries["de"]
        assert merged["en"]["dlg_elder_n0"] == "Welcome back, traveler!"
        assert entries["en"]["dlg_elder_n0"] == "Dlg Elder N0"
        assert not update["game_ir_validation"]["ok"]
        assert "refs.missing_dialogue" in update["error_message"]

    @pytest.mark.parametrize("response", ["partial", "blank_stage", "unavailable", "empty"])
    async def test_incomplete_default_locale_stops_before_commit(self, orchestrator, stub_agents, response):
        manager = stub_agents["localization_manager"]
        key = "dlg_elder_prompt"
        if response == "partial":
            del manager.output.localization_files[0].strings[key]
            manager.output.localization_files[1].strings[key] = "Parler au doyen"
        elif response == "blank_stage":
            key = "q1_s1"
            manager.output.entries[1].value = "  "
        elif response == "unavailable":
            manager.raises = RuntimeError("localizer offline")
        else:
            manager.output = LocalizationOutput(entries=[], localization_files=[], missing_keys=[])

        result = await run(orchestrator)

        assert not result["success"]
        ir = result["game_ir"]
        assert key not in ir["localization_table"]["entries"]["en"]
        assert ir["validation"] == result["game_ir_validation"]
        assert not ir["validation"]["ok"]
        assert any(e["code"] == "l10n.missing_key" and key in e["message"] for e in ir["validation"]["errors"])
        assert result["ir_repair_attempts"] == MAX_IR_RETRIES
        assert result["ir_repair_target"] is None
        assert len(manager.calls) == 1 + MAX_IR_RETRIES
        assert "localization" in ir["validation"]["attributed_to"]
        assert all(key in request.missing_keys for request in manager.calls[1:])
        assert "l10n.missing_key" in result["error_message"]
        assert not stub_agents["playtester"].calls
        assert not (Path(result["workspace_path"]) / "godot_project/scenes/levels/main_level.tscn").exists()
        assert "commit" not in orchestrator.workspace_manager.events
        assert "rollback" in orchestrator.workspace_manager.events


@pytest.mark.parametrize("kind", ["item", "npc", "room", "flag", "action"])
def test_empty_final_registry_cannot_authorize_story_reference(kind):
    state = happy_state()
    stage = state["quest_graphs"][0].stages[0]
    choice = state["dialogue_trees"][0].nodes[0].choices[0]
    if kind == "item":
        stage.conditions = {"items": ["q1"]}
    elif kind == "npc":
        state["entities"] = []
    elif kind == "room":
        state["level_layout"] = None
    elif kind == "flag":
        choice.requires = "flag:lost"
    else:
        choice.action = "give_item:q1"
    result = assemble_game_ir(state)
    assert not result.ok
    owner = "dialogue_writer" if kind in {"flag", "action"} else "quest_designer"
    assert owner in result.agent_feedback


@pytest.mark.parametrize("slot,actor,trigger", [
    ("item", "amber", "pickup"), ("item", "compass", "pickup"), ("item", "opal", "pickup"),
    ("npc", "bell", "interact"), ("npc", "finch", "interact"),
])
def test_interaction_owns_its_slot(slot, actor, trigger):
    asset = GeneratedAsset(path=f"assets/{slot}.png", slot=slot, asset_type="sprite",
                           tags=[], used_in=[], prompt_used="object", provider="local",
                           generated_at=datetime.now(timezone.utc))
    entity = EntityRequest(id=actor, type=slot, components={"interactable": {"trigger": trigger}})
    result = assemble_game_ir(happy_state(generated_assets=[asset], entities=[entity],
                                          quest_graphs=[], dialogue_trees=[]))
    assert result.ok
    manifest, = result.ir.asset_manifest
    assert manifest.entity_id == actor
    owner, = result.ir.entities
    assert owner.id == actor and owner.components.sprite.asset_id == manifest.id


def test_player_is_not_an_npc_declaration():
    result = assemble_game_ir(happy_state(entities=[EntityRequest(id="npc_elder", type="player")]))
    assert not result.ok and "unknown NPC" in result.agent_feedback["quest_designer"]


def test_multiple_explicit_targets_share_one_object_slot():
    asset = GeneratedAsset(path="assets/npc.png", slot="npc", asset_type="sprite",
                           tags=[], used_in=[], prompt_used="lantern", provider="local",
                           generated_at=datetime.now(timezone.utc))
    actors = [EntityRequest(id=name, type="npc", components={"interactable": {}}) for name in ("red", "blue")]
    state = happy_state(generated_assets=[asset], entities=actors, quest_graphs=[], dialogue_trees=[])
    from backend.schemas.agent_schemas import InteractionTarget
    state["gdd"].interaction_targets = [InteractionTarget(id=e.id, source="light", kind="interact",
                                                          subject="lantern") for e in actors]
    result = assemble_game_ir(state)
    assert result.ok
    manifest, = result.ir.asset_manifest
    assert manifest.entity_id == "red"
    assert [(e.id, e.components.sprite.asset_id) for e in result.ir.entities] == [
        ("red", manifest.id), ("blue", manifest.id)]


def test_action_sound_is_bound_to_the_source_not_the_room():
    from backend.schemas.agent_schemas import InteractionTarget
    state = happy_state(entities=[EntityRequest(id="gong", components={"interactable": {}})],
                        quest_graphs=[], dialogue_trees=[], audio_requests=None)
    state["gdd"].interaction_targets = [InteractionTarget(id="gong", kind="interact", subject="bronze gong",
                                                           source="hit the gong")]
    result = assemble_game_ir(state)
    assert result.ok
    bgm, sfx = result.ir.audio_requests
    assert bgm.type == "bgm" and sfx.description == "single bronze gong strike"
    assert result.ir.entities[0].sfx_ids == [sfx.id]
    assert all(not zone.sfx_ids for zone in result.ir.audio_map.zones)
    state["audio_requests"] = []
    assert not assemble_game_ir(state).ir.audio_requests
