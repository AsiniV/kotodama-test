"""Phase 5 — offline dry-run tests for the LangGraph orchestrator wiring.

The whole graph must traverse WITHOUT GPU, Godot binary, LLM server or network:
every agent is replaced by a recording stub and the workspace/art services are
fakes. These tests assert the Phase-5 invariants:

1. ``GenerationState`` carries the new fields (asset_paths, generated_assets,
   level_layout, game_ir).
2. Every agent is called with its Phase-3 single pydantic input model.
3. Explicit error edges: a failing node routes to ``fail``/``rollback`` and no
   downstream agent receives cascaded ``None`` inputs.
4. QA and final localization precede Godot assembly and playtest on each
   attempt. The playtest gate still enforces the two-attempt rule.
"""
from __future__ import annotations

import inspect
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel

import backend.services.orchestration as orchestration
from backend.schemas.agent_schemas import (
    ArchitectInput,
    AssetPrompt,
    AssetPromptsOutput,
    CoderInput,
    CoderOutput,
    DialogueTreeList,
    DialogueWriterInput,
    DesignerInput,
    EntityRequest,
    GameDesignDocument,
    GeneratedAsset,
    GeneratedFile,
    LevelGeneratorInput,
    LevelLayout,
    LocalizationInput,
    LocalizationOutput,
    PlaytestConfig,
    PlaytestReport,
    QAInput,
    QAReport,
    QuestDesignerInput,
    QuestGraphList,
    Room,
    WizardInput,
)
from backend.services.ir_validator import validate_game_ir

AGENT_ATTRS = (
    "designer",
    "architect",
    "quest_designer",
    "dialogue_writer",
    "level_generator",
    "coder",
    "qa",
    "playtester",
    "localization_manager",
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

class RecordingAgent:
    """Stub agent that records its single input and returns/raises canned data."""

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
        return [workspace_path / ".kotodama_preserved" / "player.png"]

    async def restore_assets(self, workspace_path: Path, preserved: list[Path]) -> None:
        self.events.append("restore")

    async def clear_preserved(self, workspace_path: Path) -> None:
        self.events.append("clear_preserved")


class FakeArtPipeline:
    """Stand-in for ArtPipelineService.generate_project_assets."""

    def __init__(self, fail: bool = False, path: str = "res://assets/sprites/player.png"):
        self.fail = fail
        self.path = path
        self.calls: list[dict[str, Any]] = []

    async def generate_project_assets(self, **kwargs: Any) -> AssetPromptsOutput:
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("SD unreachable")
        prompt = AssetPrompt(
            slot="player", prompt="hero sprite", style=kwargs.get("art_style", "pixel-art")
        )
        asset = GeneratedAsset(
            path=self.path,
            slot="player",
            asset_type="sprite",
            tags=["player"],
            used_in=["module_player"],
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
        project_name="dryrun-project",
    )
    base.update(overrides)
    return WizardInput(**base)


def make_gdd(**overrides: Any) -> GameDesignDocument:
    base: dict[str, Any] = dict(
        title="Dry Run",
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


def make_coder_output(*entities: EntityRequest) -> CoderOutput:
    return CoderOutput(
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
        entities=list(entities),
    )


def make_playtest_report(score: float = 95.0, success: bool = True, crashed: bool = False) -> PlaytestReport:
    return PlaytestReport(success=success, stability_score=score, crashed=crashed)


def make_qa_report(passed: bool = True) -> QAReport:
    return QAReport(passed=passed, errors=[], warnings=[], files_checked=1, signals_verified=1)


def make_level_layout() -> LevelLayout:
    return LevelLayout(
        algorithm="bsp",
        width=64,
        height=64,
        rooms=[Room(x=0, y=0, width=10, height=10, room_type="start"),
               Room(x=40, y=40, width=10, height=10, room_type="end")],
        corridors=[],
        points_of_interest=[],
        enemy_spawn_points=[],
        item_spawn_points=[],
        start_room="r0",
        end_room="r1",
        validation_passed=True,
    )


def make_localization_output(missing: list[str] | None = None) -> LocalizationOutput:
    from backend.schemas.agent_schemas import LocalizationEntry, LocalizationFile

    return LocalizationOutput(
        entries=[LocalizationEntry(key="dlg_hello", value="Hello", category="dialogue")],
        localization_files=[LocalizationFile(locale="en", strings={"dlg_hello": "Hello"})],
        missing_keys=missing or [],
    )


@pytest.fixture
def fake_wm(tmp_path: Path) -> FakeWorkspaceManager:
    return FakeWorkspaceManager(tmp_path / "workspaces")


@pytest.fixture
def stub_agents() -> dict[str, RecordingAgent]:
    """Happy-path stub agents for every LLM/deterministic agent in the graph."""
    return {
        # Quest/dialogue agents only run when the GDD enables them; the
        # default complexity/depth is "none" (skip), so enable both here.
        "designer": RecordingAgent(make_gdd(quest_complexity="simple", dialogue_depth="linear")),
        "architect": RecordingAgent(make_plan()),
        "quest_designer": RecordingAgent(QuestGraphList(quests=[])),
        "dialogue_writer": RecordingAgent(DialogueTreeList(dialogues=[])),
        # No level_parameters in the plan => node skips; stub returns a layout anyway.
        "level_generator": RecordingAgent(make_level_layout()),
        "coder": RecordingAgent(make_coder_output()),
        "qa": RecordingAgent(make_qa_report()),
        "playtester": RecordingAgent(make_playtest_report()),
        "localization_manager": RecordingAgent(make_localization_output()),
    }


@pytest.fixture
def orchestrator(
    tmp_path: Path,
    fake_wm: FakeWorkspaceManager,
    memory_progress,
    offline_audio, offline_renderer,
    stub_agents: dict[str, RecordingAgent],
    monkeypatch: pytest.MonkeyPatch,
) -> orchestration.OrchestratorService:
    """Orchestrator with all external boundaries faked (no DB/minio/git/network)."""
    # Real agent constructors load AGENTS.md etc.; replace the class-level
    # defaults after construction with recording stubs instead.
    monkeypatch.setattr(orchestration, "get_orchestrator", lambda: None, raising=False)
    orch = orchestration.OrchestratorService.__new__(orchestration.OrchestratorService)
    # Instantiate real agents once so attribute names/types match production...
    for attr in AGENT_ATTRS:
        real_cls = getattr(orchestration, {
            "designer": "GameDesignerAgent",
            "architect": "ArchitectAgent",
            "quest_designer": "QuestDesignerAgent",
            "dialogue_writer": "DialogueWriterAgent",
            "level_generator": "LevelGeneratorAgent",
            "coder": "CoderAgent",
            "qa": "QAAgent",
            "playtester": "AIPlaytesterAgent",
            "localization_manager": "LocalizationManagerAgent",
        }[attr])
        setattr(orch, attr, real_cls())
    # ...then swap in the stubs (the graph nodes read self.<attr> at runtime).
    for attr, stub in stub_agents.items():
        setattr(orch, attr, stub)
    orch.workspace_manager = fake_wm
    orch.analyzer = None
    orch.lore_rag = None
    orch.art_pipeline = FakeArtPipeline()
    orch.progress_service = memory_progress
    orch._checkpointer_override = MemorySaver()
    orch.graph = orch._build_graph(orch._checkpointer_override)
    return orch


async def run(orch: orchestration.OrchestratorService, wizard: WizardInput | dict | None = None):
    return await orch.run_generation(
        wizard if wizard is not None else make_wizard(),
        user_id="u-test",
        project_id="proj-test",
    )


def contents(messages: list[Any]) -> list[str]:
    return [getattr(m, "content", str(m)) for m in messages]


# ---------------------------------------------------------------------------
# Task 1: state schema fields
# ---------------------------------------------------------------------------

def test_generation_state_has_phase5_fields():
    annotations = orchestration.GenerationState.__annotations__
    for field in ("asset_paths", "generated_assets", "level_layout", "game_ir"):
        assert field in annotations, f"GenerationState missing field: {field}"


# ---------------------------------------------------------------------------
# Task 2 + DONE criterion: full happy-path traversal, single-input contracts
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concurrent_projects_keep_separate_progress(orchestrator, monkeypatch):
    import asyncio

    both_started = asyncio.Barrier(2)
    design = orchestrator.designer.execute

    async def concurrent_design(request):
        await asyncio.wait_for(both_started.wait(), timeout=5)
        return await design(request)

    monkeypatch.setattr(orchestrator.designer, "execute", concurrent_design)
    await asyncio.gather(*(
        orchestrator.run_generation(make_wizard(project_name=pid), user, pid)
        for user, pid in (("1", "project-a"), ("2", "project-b"))
    ))
    for user, pid in (("1", "project-a"), ("2", "project-b")):
        progress = await orchestrator.progress_service.get_progress(pid)
        assert progress.user_id == user
        assert sum(event.stage == "designer" for event in progress.events) == 1


@pytest.mark.asyncio
async def test_happy_path_traverses_and_commits(orchestrator, stub_agents, fake_wm, tmp_path):
    result = await run(orchestrator)

    assert result["success"] is True
    assert result["error_message"] is None
    assert result["attempt_number"] == 1
    assert "commit" in fake_wm.events

    # New Phase-5 state fields populated.
    assert result["asset_paths"] == ["res://assets/sprites/player.png"]
    assert [a.slot for a in result["generated_assets"]] == ["player"]
    assert result["level_layout"] is None  # skipped: plan has no level_parameters
    assert isinstance(result["game_ir"], dict)
    assert result["game_ir"]["files"] == ["godot_project/module_player.gd"]
    assert result["entities"] == []
    player, = result["game_ir"]["entities"]
    assert (player["position_x"], player["position_y"]) == (100, 100)
    assert result["game_ir"]["genre_template_id"] == "adventure"
    assert json_roundtrips(result["game_ir"])

    # The bot must see the final localized assembly.
    msgs = contents(result["messages"])
    order = ["IR assembled", "QA:", "Localization", "Godot project assembled", "Playtest", "Committed"]
    indices = [next(i for i, m in enumerate(msgs) if stage in m) for stage in order]
    assert indices == sorted(indices)
    assert stub_agents["qa"].calls[0].coder_output == stub_agents["coder"].output

    # Phase-3 contract: each agent got EXACTLY ONE pydantic input model.
    expected_input = {
        "designer": DesignerInput,
        "architect": ArchitectInput,
        "quest_designer": QuestDesignerInput,
        "dialogue_writer": DialogueWriterInput,
        "coder": CoderInput,
        "qa": QAInput,
        "localization_manager": LocalizationInput,
    }
    for attr, model in expected_input.items():
        calls = stub_agents[attr].calls
        assert len(calls) == 1, f"{attr} called {len(calls)} times"
        assert isinstance(calls[0], model), f"{attr} got {type(calls[0]).__name__}, want {model.__name__}"

    # Playtester receives PlaytestConfig; art pipeline saw the architecture plan.
    assert isinstance(stub_agents["playtester"].calls[0], PlaytestConfig)
    assert orchestrator.art_pipeline.calls[0]["art_style"] == "pixel-art"
    assert orchestrator.art_pipeline.calls[0]["project_id"] == "proj-test"


@pytest.mark.asyncio
async def test_quest_dialogue_and_level_nodes_run_when_enabled(orchestrator, stub_agents):
    stub_agents["designer"].output = make_gdd(quest_complexity="simple", dialogue_depth="linear")
    stub_agents["architect"].output = make_plan(level_parameters={"algorithm": "bsp"})

    result = await run(orchestrator)

    assert result["success"] is True
    assert isinstance(stub_agents["quest_designer"].calls[0], QuestDesignerInput)
    assert isinstance(stub_agents["dialogue_writer"].calls[0], DialogueWriterInput)
    assert isinstance(stub_agents["level_generator"].calls[0], LevelGeneratorInput)
    assert isinstance(result["level_layout"], LevelLayout)
    # Coder received the level layout as a plain dict (CoderInput.level_layout).
    coder_input = stub_agents["coder"].calls[0]
    assert isinstance(coder_input.level_layout, dict)
    assert coder_input.level_layout["algorithm"] == "bsp"
    # Game IR picked up the layout too.
    assert result["game_ir"]["level_layout"]["algorithm"] == "bsp"


@pytest.mark.asyncio
class TestOrchestrationIR:
    @pytest.mark.parametrize(("perspective", "camera_mode", "asset_path", "hero_id"), [
        ("side_scroller", "platformer", "assets/player.png", "player"),
        ("first_person", "first_person", "minio://art/assets/player.png", "player"),
        ("top_down", "top_down", "minio://art/assets/player.png", "ranger"),
    ])
    async def test_full_v2_payload(self, orchestrator, stub_agents, perspective, camera_mode, asset_path, hero_id):
        orchestrator.art_pipeline = FakeArtPipeline(path=asset_path)
        stub_agents["architect"].output = make_plan(level_parameters={"algorithm": "bsp"})
        layout = make_level_layout()
        layout.enemy_spawn_points = [(3, 6)]
        stub_agents["level_generator"].output = layout
        guide_dialogue = Path(__file__).parent / "fixtures/dialogues/guide.json"
        stub_agents["dialogue_writer"].output = DialogueTreeList.model_validate_json(guide_dialogue.read_text())
        stub_agents["quest_designer"].output = QuestGraphList(quests=[{
            "quest_id": "find_guide", "title": "quest_find_guide", "description": "Meet the guide.",
            "npcs_involved": ["guide"], "dependencies": [], "items_required": [],
            "stages": [{"id": "meet", "description": "Speak to the guide.", "type": "objective"}],
        }])
        stub_agents["localization_manager"].output.localization_files[0].strings.update({
            "quest_find_guide": "Find your guide", "find_guide_meet": "Meet at the trailhead",
            "guide_intro_prompt": "Talk to the guide", "dl_guide_greeting": "Ready for the trail?",
            "dl_guide_ask_route": "Which path do we take?", "dl_guide_leave": "Time to go.",
            "dl_guide_route": "Follow the river.", "dl_guide_farewell": "Safe travels!",
        })
        stub_agents["coder"].output = make_coder_output(
            EntityRequest(id=hero_id, type="player", position_x=2.5, position_y=4,
                          components={"movement": {"behavior": "player", "speed": 160}}),
            EntityRequest(id="sentinel", type="enemy", components={"combat": {"damage": 7}}),
            EntityRequest(id="guide", name="Trail guide"),
            EntityRequest(id="map", type="item"),
        )

        result = await run(orchestrator, make_wizard(genre="Action RPG", perspective=perspective))

        assert result["success"], result["error_message"]
        assert result["ir_repair_attempts"] == 0
        assert result["game_ir_validation"]["ok"]
        assert result["game_ir_validation"]["errors"] == []
        assert [e.id for e in result["entities"]] == [hero_id, "sentinel", "guide", "map"]
        assert result["entities"][1].position_x is None
        ir = result["game_ir"]
        report = validate_game_ir(ir)
        assert report.ok, report.render()
        assert ir["schema_version"] == 2
        assert ir["genre_template_id"] == "action_rpg"
        assert ir["camera"]["mode"] == camera_mode
        entities = {e["id"]: e for e in ir["entities"]}
        assert set(entities) == {hero_id, "sentinel", "guide", "map"}
        player, enemy, guide = entities[hero_id], entities["sentinel"], entities["guide"]
        assert player["components"]["movement"]["speed"] == 160
        assert (player["position_x"], player["position_y"]) == (2.5, 4)
        assert enemy["components"]["combat"]["damage"] == 7
        assert (enemy["position_x"], enemy["position_y"]) == (3, 6)
        asset, = ir["asset_manifest"]
        assert asset["id"] == player["components"]["sprite"]["asset_id"]
        assert (asset["path"], asset["entity_id"]) == ("res://assets/player.png", hero_id)
        assert guide["components"]["quest_giver"]["quest_ids"] == ["find_guide"]
        assert guide["name"] == "Trail guide"
        assert guide["dialogue_id"] == "guide_intro"
        interaction = guide["components"]["interactable"]
        assert interaction["dialogue_id"] == "guide_intro"
        table = ir["localization_table"]
        assert table["default_locale"] == "en"
        assert {"quest_find_guide", "dl_guide_greeting", interaction["prompt_key"]} <= table["entries"]["en"].keys()
        start, end = ir["audio_map"]["zones"]
        assert end["rect"] == [1280, 1280, 320, 320]
        assert ir["audio_map"]["ambient"] == [start["bgm_id"]]
        audio_types = {req["id"]: req["type"] for req in ir["audio_requests"]}
        assert audio_types[start["bgm_id"]] == "bgm"
        assert [audio_types[sfx] for sfx in start["sfx_ids"]] == ["sfx"]

    async def test_entity_repair_replaces_previous_requests(self, orchestrator, stub_agents):
        stub_agents["architect"].output = make_plan(level_parameters={"algorithm": "bsp"})
        stub_agents["localization_manager"].output.localization_files[0].strings["read_sign"] = "Read the notice"
        outputs = iter([
            make_coder_output(EntityRequest(id="misplaced", position_x=20, position_y=20)),
            make_coder_output(EntityRequest(id="sign", type="decoration",
                                            components={"interactable": {"prompt_key": "read_sign"}})),
        ])
        coder = stub_agents["coder"]
        coder.output = lambda: next(outputs)

        result = await run(orchestrator)

        assert result["success"], result["error_message"]
        assert result["ir_repair_attempts"] == 1
        assert "spawns.entity_outside_room" in coder.calls[1].extra_context
        assert [e.id for e in result["entities"]] == ["sign"]
        entities = {e["id"]: e for e in result["game_ir"]["entities"]}
        assert set(entities) == {"player", "sign"}
        assert (entities["sign"]["position_x"], entities["sign"]["position_y"]) == (45, 45)
        assert entities["sign"]["components"]["interactable"]["prompt_key"] == "read_sign"
        assert "read_sign" in result["game_ir"]["localization_table"]["entries"]["en"]
        assert validate_game_ir(result["game_ir"]).ok


# ---------------------------------------------------------------------------
# Task 3: explicit error edges (no cascading None)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_early_failure_routes_to_fail_without_cascade(orchestrator, stub_agents):
    stub_agents["architect"].raises = RuntimeError("LLM down")

    result = await run(orchestrator)

    assert result["success"] is False
    assert "Architect failed" in (result["error_message"] or "")
    # Downstream agents were NEVER invoked with None inputs.
    for attr in ("quest_designer", "dialogue_writer", "level_generator", "coder",
                 "qa", "playtester", "localization_manager"):
        assert stub_agents[attr].calls == [], f"{attr} ran after architect failure"
    # Cheap abort: no rollback needed (nothing was written to the workspace).
    assert "rollback" not in fake_events(orchestrator)
    assert "commit" not in fake_events(orchestrator)
    assert any("Aborted" in m for m in contents(result["messages"]))


@pytest.mark.asyncio
async def test_post_generation_failure_routes_to_rollback(orchestrator, stub_agents):
    stub_agents["playtester"].raises = RuntimeError("godot exploded")

    result = await run(orchestrator)

    assert result["success"] is False
    assert "rollback" in fake_events(orchestrator)
    assert "commit" not in fake_events(orchestrator)
    assert len(stub_agents["localization_manager"].calls) == 1
    assert "godot exploded" in result["error_message"]
    assert "Rollback" in (result["error_message"] or "")


# ---------------------------------------------------------------------------
# Optional localization warnings when the IR has no required keys
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_localization_failure_is_non_blocking_without_required_keys(orchestrator, stub_agents):
    stub_agents["localization_manager"].raises = RuntimeError("loc model missing")

    result = await run(orchestrator)

    assert result["success"] is True  # generation still commits
    assert result["localization_output"] is None
    assert "commit" in fake_events(orchestrator)
    assert any("Localization skipped" in m for m in contents(result["messages"]))
    assert result["error_message"] is None


@pytest.mark.asyncio
async def test_localization_missing_keys_do_not_trigger_retry(orchestrator, stub_agents):
    stub_agents["localization_manager"].output = make_localization_output(missing=["dlg_missing"])

    result = await run(orchestrator)

    assert result["success"] is True
    assert result["attempt_number"] == 1  # no extra coder attempt
    assert len(stub_agents["coder"].calls) == 1
    assert len(stub_agents["localization_manager"].calls) == 1
    assert any("missing keys" in m for m in contents(result["messages"]))


@pytest.mark.asyncio
class TestLocaleOutput:
    """Run the graph with the real localizer and a scripted, offline LLM response."""

    @pytest.fixture
    def sidecars(self, fake_wm):
        return fake_wm.root / "proj-test" / "godot_project" / "assets" / "localization"

    @pytest.fixture
    def translations(self, orchestrator, install_fake_llm):
        orchestrator.localization_manager = orchestration.LocalizationManagerAgent()
        files = [
            {"locale": "en", "strings": {"greet": "Hello"}},
            {"locale": "pt_BR", "strings": {"greet": "Olá!"}},
            {"locale": "ru-RU", "strings": {"greet": "Привет!"}},
        ]
        install_fake_llm([{"entries": [], "localization_files": files, "missing_keys": []}])
        return files

    async def test_regional_names_and_utf8_json(self, orchestrator, translations, sidecars, tmp_path):
        sidecars.mkdir(parents=True)
        outside = tmp_path / "previous.json"
        outside.write_bytes(b"previous")
        (sidecars / "en.json").hardlink_to(outside)

        result = await run(orchestrator)

        assert result["success"], result["error_message"]
        assert outside.read_bytes() == b"previous"
        assert {file.name for file in sidecars.iterdir()} == {"en.json", "pt_BR.json", "ru-RU.json"}
        for expected in translations:
            locale = expected["locale"]
            assert (sidecars / f"{locale}.json").read_text(encoding="utf-8") == json.dumps(
                expected, indent=2, ensure_ascii=False
            )
            assert result["game_ir"]["localization_table"]["entries"][locale] == expected["strings"]

    @pytest.mark.parametrize("bad", [
        "", "..", "english", "en.json", "en\n", "en US", "en__US", "en/US", r"en\US", r"C:\temp\en",
        "../../../../outside", "absolute",
    ])
    async def test_invalid_last_locale_rejects_batch(
        self, orchestrator, translations, sidecars, tmp_path, bad
    ):
        sidecars.mkdir(parents=True)
        (sidecars / "en.json").write_bytes(b"previous")
        outside = tmp_path / "workspaces" / "outside.json"
        translations[-1]["locale"] = str(outside.with_suffix("")) if bad == "absolute" else bad

        result = await run(orchestrator)

        assert not outside.exists()
        assert (sidecars / "en.json").read_bytes() == b"previous"
        assert list(sidecars.iterdir()) == [sidecars / "en.json"]
        assert not result["success"]
        assert "localization" in result["error_message"].lower()
        assert "invalid locale" in result["error_message"].lower()
        assert "rollback" in fake_events(orchestrator) and "commit" not in fake_events(orchestrator)

    async def test_staging_error_preserves_old_batch(self, orchestrator, translations, sidecars, monkeypatch):
        sidecars.mkdir(parents=True)
        (sidecars / "en.json").write_bytes(b"previous")
        dump = json.dump

        def fail_last_write(payload, *args, **kwargs):
            if payload == translations[-1]:
                raise OSError("disk full")
            return dump(payload, *args, **kwargs)

        monkeypatch.setattr(json, "dump", fail_last_write)
        result = await run(orchestrator)

        assert not result["success"]
        assert "Localization failed: disk full" in result["error_message"]
        assert (sidecars / "en.json").read_bytes() == b"previous"
        assert list(sidecars.iterdir()) == [sidecars / "en.json"]

    @pytest.mark.parametrize("target", ["assets", "localization", "file", "dangling", "directory"])
    async def test_unsafe_destination_stops_before_writing(
        self, orchestrator, translations, sidecars, tmp_path, target
    ):
        outside = tmp_path / "outside"
        outside.mkdir()
        sentinel = outside / "original.json"
        sentinel.write_bytes(b"original")
        if target in ("assets", "localization"):
            link = sidecars.parent if target == "assets" else sidecars
            link.parent.mkdir(parents=True)
            link.symlink_to(outside, target_is_directory=True)
        else:
            sidecars.mkdir(parents=True)
            (sidecars / "en.json").write_bytes(b"previous")
            last = sidecars / "ru-RU.json"
            if target == "directory":
                last.mkdir()
            else:
                last.symlink_to(sentinel if target == "file" else outside / "missing.json")

        result = await run(orchestrator)

        assert list(outside.iterdir()) == [sentinel]
        assert sentinel.read_bytes() == b"original"
        if target not in ("assets", "localization"):
            assert (sidecars / "en.json").read_bytes() == b"previous"
            assert not (sidecars / "pt_BR.json").exists()
        assert not result["success"]
        assert "localization" in result["error_message"].lower()
        assert "path" in result["error_message"].lower()
        assert "rollback" in fake_events(orchestrator) and "commit" not in fake_events(orchestrator)


# ---------------------------------------------------------------------------
# Retry loop (two-attempt rule) + asset preservation round-trip
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_playtest_failure_retries_then_succeeds_with_asset_restore(orchestrator, stub_agents):
    scores = iter([10.0, 95.0])
    # success=True with a low stability score routes through the non-critical
    # retry branch; the first attempt must NOT be marked crashed (that would
    # short-circuit the router straight to rollback after MAX_ATTEMPTS).
    stub_agents["playtester"].output = lambda: make_playtest_report(score=next(scores), success=True)

    result = await run(orchestrator)

    assert result["success"] is True
    assert result["attempt_number"] == 2
    assert len(stub_agents["coder"].calls) == 2
    events = fake_events(orchestrator)
    assert "preserve" in events and "restore" in events and "clear_preserved" in events
    assert events.index("restore") < events.index("clear_preserved")
    assert "rollback" not in events


@pytest.mark.asyncio
async def test_two_playtest_failures_rollback_and_stop(orchestrator, stub_agents):
    stub_agents["playtester"].output = make_playtest_report(score=0.0, success=False, crashed=True)

    result = await run(orchestrator)

    assert result["success"] is False
    assert len(stub_agents["coder"].calls) == orchestration.MAX_ATTEMPTS  # bounded retry
    assert len(stub_agents["playtester"].calls) == orchestration.MAX_ATTEMPTS
    assert "rollback" in fake_events(orchestrator)
    assert len(stub_agents["localization_manager"].calls) == orchestration.MAX_ATTEMPTS
    assert "commit" not in fake_events(orchestrator)


# ---------------------------------------------------------------------------
# Graph shape: explicit error edges present for every production node
# ---------------------------------------------------------------------------

def test_every_production_node_has_error_edges(orchestrator):
    graph = orchestrator.graph.get_graph()
    successors = {node: set() for node in graph.nodes}
    for edge in graph.edges:
        successors.setdefault(edge.source, set()).add(edge.target)

    production_nodes = ["designer", "architect", "quest_designer", "dialogue_writer",
                        "level_generator", "art_director", "coder", "qa"]
    for node in production_nodes:
        targets = successors.get(node, set())
        assert "fail" in targets, f"{node} lacks an explicit error edge to fail"

    assert successors["qa"] == {"localization", "rollback", "fail"}
    assert successors["localization"] == {"localization", "generate_audio", "rollback", "fail"}
    assert successors["generate_audio"] == {"integrate_godot", "rollback", "fail"}
    assert successors["integrate_godot"] == {"playtest", "rollback", "fail"}
    assert successors["playtest"] == {"commit", "coder", "rollback", "playtest"}
    # Only a staged v3 correction can use the self-edge. Preserve both 2D failure routes.
    retry = {"attempt_number": 1, "v3_recheck": True}
    assert orchestration._after_playtest_router(retry) == "rollback"
    retry["playtest_report"] = make_playtest_report(success=False)
    assert orchestration._after_playtest_router(retry) == "retry"
    retry["attempt_number"] = orchestration.MAX_ATTEMPTS
    assert orchestration._after_playtest_router(retry) == "rollback"


# ---------------------------------------------------------------------------
# Contract guard: no multi-positional agent calls remain in the module source
# ---------------------------------------------------------------------------

def test_no_legacy_multi_arg_agent_calls():
    source = inspect.getsource(orchestration)
    for forbidden in (".modules}", 'state["gdd"].modules', "execute(state["):
        assert forbidden not in source


def json_roundtrips(payload: dict) -> bool:
    import json

    json.dumps(payload)
    return True


def fake_events(orch: orchestration.OrchestratorService) -> list[str]:
    return orch.workspace_manager.events
