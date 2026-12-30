"""
Complete LangGraph orchestration for all 11 agents.

Pipeline:

START → designer → architect → quest_designer → dialogue_writer → level_generator
      → art_director → coder → persist_files → ir_assembler → qa → localization
      → generate_audio → integrate_godot → playtest → commit → END
      Validated 3D round trips enter at integrate_godot and never retry from coder.
      IR validation may retry the responsible agent. Playtest may retry from coder.
      Failures route to fail or rollback.

Wiring rules enforced here:
- Every agent is called with the Phase-3 single-input contract (one pydantic
  input model, see PHASE_NOTES §1); no positional/multi-arg calls remain.
- Explicit error edges: every production node routes through ``_failure_router``;
  a node that recorded ``error_message`` goes to ``fail`` (or ``rollback`` when
  the workspace was already generated), never cascading ``None`` into
  downstream agents.
- Each playtest uses a fresh build of the final, revalidated translations
  and IR for this coder attempt.
- Nodes must not mutate state in place (LangGraph merges returned dicts only),
  so attempt counting happens on local copies inside the coder node.
- Persistence (Phase 6): the ``persist_files`` node writes the coder's
  GeneratedFile list to disk under ``godot_project/`` right after the coder,
  and the graph is compiled WITH a checkpointer — Postgres-backed
  (langgraph-checkpoint-postgres) when the DB is reachable, MemorySaver
  fallback otherwise — so generation state survives backend restarts and can
  be resumed per thread via :meth:`OrchestratorService.resume_generation`.
- IR assembly (Phase 11): the ``ir_assembler`` node turns every agent output
  into a validated GameIR v2 (:func:`backend.services.ir_assembler.assemble_game_ir`).
  On validation failure it routes back to the *responsible* agent (per
  :func:`backend.services.ir_assembler.attribute_ir_errors`) with actionable
  error feedback injected into its input, bounded by ``MAX_IR_RETRIES``;
  exhausted retries fail/rollback.
"""

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.constants import CONFIG_KEY_CHECKPOINTER
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from backend.agents.architect import ArchitectAgent
from backend.agents.art_director import ArtDirectorAgent
from backend.agents.coder import CoderAgent
from backend.agents.designer import GameDesignerAgent
from backend.agents.dialogue_writer import DialogueWriterAgent
from backend.agents.level_generator import LevelGeneratorAgent
from backend.agents.localization import LocalizationManagerAgent
from backend.agents.playtester import AIPlaytesterAgent
from backend.agents.qa import QAAgent
from backend.agents.quest_designer import QuestDesignerAgent
from backend.core import paths
from backend.db.generation import LeaseLost, current_lease
from backend.db.session import get_db_session
from backend.models.schemas import ModuleRollback
from backend.services import generated_policy, generation_checkpoint as recovery, media_inventory, release_policy
from backend.services.audio_generator import check_project_audio, prepare_audio
from backend.services.godot_integrator import MAIN_SCENE_PATH, integrate_godot_project
from backend.services.ir_assembler import (
    MAX_IR_RETRIES,
    AssemblyResult,
    assemble_game_ir,
    finalize_localization,
)
from backend.services.locale_output import discard_sidecars, validate_locale_table, write_sidecars
from backend.services.progress_service import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RUNNING,
    ProgressEvent,
    ProgressService,
)
from backend.services.stage_eta import GRAPH_NODES, IR3_NODES
from backend.schemas.api_schemas import PlannedGame3D
from backend.services.godot_v3 import MAIN_SCENE as MAIN_SCENE_3D
from backend.services.godot_v3 import build_model_candidate, targeted_repair
from backend.services.godot_v3.module_edit import FloorEdit, install as install_floor
from backend.services.godot_v3.round_trip import BlockedEntryError, RoundTripReport, play_round_trip
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.schemas.agent_schemas import (
    ArchitectInput,
    CoderInput,
    CoderOutput,
    DialogueWriterInput,
    DesignerInput,
    EntityRequest,
    GameDesignDocument,
    GameIR,
    GameIRV3,
    GeneratedAsset,
    GeneratedFile,
    LevelGeneratorInput,
    LevelLayout,
    LocalizationFile,
    LocalizationInput,
    LocalizationOutput,
    PlaytestConfig,
    PlaytestReport,
    QAInput,
    QAReport,
    QuestDesignerInput,
    WizardInput,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from backend.services.billing_service import BillingService

# NOTE: heavy service modules (workspace_manager -> sqlalchemy stack via
# backend.db, art_pipeline -> minio) are imported LAZILY inside the factory
# functions at the bottom of this module, so ``backend.services.orchestration``
# stays importable in minimal offline environments (tests run without the DB /
# object-storage dependencies installed). Their constructor annotations below
# are therefore plain ``Any``.

logger = logging.getLogger("kotodama.services.orchestration")

# Two-attempt rule: attempt_number is incremented by the coder node; a second
# failure exhausts retries and routes to rollback.
MAX_ATTEMPTS = 2

#: Path traversal guard for LLM-supplied file paths (persist_files node).
_UNSAFE_PATH_SEGMENT_RE = re.compile(r"(^|/)(\.\.|/|\\)")


def _is_safe_relative_path(path: str) -> bool:
    """True when ``path`` is a clean relative path (no ``..``, absolute or drive)."""
    if not path or not path.strip():
        return False
    normalized = path.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        return False
    return _UNSAFE_PATH_SEGMENT_RE.search(normalized) is None


def checkpoint_postgres_dsn(database_url: str) -> str:
    """Translate the SQLAlchemy async DSN into a psycopg connection string.

    ``postgresql+asyncpg://...`` (or ``+psycopg``) becomes plain
    ``postgresql://...`` as required by langgraph-checkpoint-postgres.
    """
    return re.sub(r"^postgresql(\+[a-z0-9_]+)?", "postgresql", database_url.strip(), flags=re.IGNORECASE)


class GenerationState(TypedDict):
    """State passed through the generation pipeline."""
    messages: Annotated[list, add_messages]
    wizard_input: WizardInput | PlannedGame3D
    gdd: GameDesignDocument | None
    architecture_plan: Any | None  # ArchitecturePlan (duck-typed for stub agents)
    quest_graphs: list[Any]        # list[QuestGraph]
    dialogue_trees: list[Any]      # list[DialogueTree]
    asset_prompts: list[Any]       # list[AssetPrompt] (from the art pipeline)
    generated_assets: list[GeneratedAsset]
    asset_paths: list[str]
    level_layout: LevelLayout | dict | None
    entities: list[EntityRequest]
    game_ir: GameIR | GameIRV3 | dict | None
    #: Latest validation, including the final localization check.
    game_ir_validation: dict[str, Any] | None
    #: Phase 11: IR-repair retries consumed so far (bounded by MAX_IR_RETRIES).
    ir_repair_attempts: int
    v3_repairs: list[str]
    v3_recheck: bool
    candidate_sha256: str | None
    media_sha256: str | None
    release_sha256_v1: str | None
    #: Phase 11: agent node the last validation failure was attributed to.
    ir_repair_target: str | None
    coder_output: CoderOutput | None
    generated_files: list[GeneratedFile]
    persisted_files: list[str]
    persist_errors: list[str]
    qa_report: QAReport | None
    godot_project_path: str | None
    playtest_report: PlaytestReport | RoundTripReport | None
    localization_output: LocalizationOutput | None
    attempt_number: int
    success: bool
    error_message: str | None
    workspace_snapshot: str | None
    workspace_path: str | None
    skip_agents: list[str]


def _after_playtest_router(state: GenerationState) -> Literal["retry", "recheck", "continue", "rollback"]:
    """Apply the same playtest gate to graph routing and terminal billing."""
    report = state.get("playtest_report")
    if (isinstance(state.get("wizard_input"), PlannedGame3D) and state.get("v3_recheck")
            and not state.get("error_message") and report is None):
        return "recheck"
    if state.get("error_message") or report is None:
        return "rollback"

    if isinstance(state.get("wizard_input"), PlannedGame3D):
        return "continue" if isinstance(report, RoundTripReport) else "rollback"

    attempts_left = state.get("attempt_number", 0) < MAX_ATTEMPTS
    qa = state.get("qa_report")
    if report.success and not report.crashed and report.stability_score >= 60:
        # A QA objection uses a remaining retry, as long as the playtest passed.
        if qa is None or qa.passed or not attempts_left:
            return "continue"
    return "retry" if attempts_left else "rollback"


async def settle_run(
    result: GenerationState, billing: "BillingService", *, user_id: int,
    project_id: str, token: Literal["generation", "edit"], operation_id: str, locked_db: "AsyncSession | None" = None,
) -> bool:
    """Settle the terminal result using the reservation key shared by all attempts."""
    if result.get("success") and _after_playtest_router(result) == "continue":
        if await billing.consume(user_id, token, operation_id, project_id=project_id, success=True, locked_db=locked_db):
            return True
        raise RuntimeError(f"Could not settle reserved {token} token")

    await billing.refund_on_failed_playtest(user_id, operation_id, locked_db=locked_db)
    if result.get("success"):
        raise RuntimeError("Run completed before the playtest gate accepted it")
    return False


def _wizard_input_from_dict(wizard_input) -> WizardInput:
    """Coerce a raw wizard dict (API layer) into the validated WizardInput model.

    Maps API field names onto the agent schema; project_name falls back to the
    orchestrator's project id. Unknown keys are dropped.
    """
    if isinstance(wizard_input, WizardInput):
        return wizard_input

    data = dict(wizard_input or {})
    # Canonical model: only remap API-specific field names.
    data.setdefault("project_name", data.get("project_id") or "kotodama-project")
    if not data.get("text_description"):
        data["text_description"] = data.get("description", "")
    try:
        return WizardInput.model_validate(data)
    except Exception:
        pass

    mapped = {
        "project_name": data.get("project_name") or data.get("project_id") or "kotodama-project",
        "genre": data.get("genre", ""),
        "perspective": data.get("perspective", ""),
        "art_style": data.get("art_style", "pixel-art"),
        "setting": data.get("setting", ""),
        "scale": data.get("scale", "small"),
        "controls": data.get("controls", {}),
        "has_saving": bool(data.get("has_saving", False)),
        "monetization": data.get("monetization") or "none",
        "quest_complexity": data.get("quest_complexity", "none"),
        "dialogue_depth": data.get("dialogue_depth", "none"),
        "lore_collection_id": data.get("lore_collection_id"),
        "text_description": data.get("description") or data.get("text_description", ""),
    }
    return WizardInput.model_validate(mapped)


def _module_names(plan: Any) -> list[str]:
    """Best-effort module id/name list from an ArchitecturePlan (or stub)."""
    names: list[str] = []
    for module in getattr(plan, "required_modules", []) or []:
        if isinstance(module, dict):
            names.append(str(module.get("id") or module.get("name") or "module"))
        else:
            names.append(str(getattr(module, "id", None) or getattr(module, "name", None) or "module"))
    return names or ["unknown"]


def _level_parameters(plan: Any) -> dict | None:
    """Extract level_parameters from an ArchitecturePlan (or stub), if present."""
    params = getattr(plan, "level_parameters", None)
    if isinstance(params, dict) and params:
        return params
    if isinstance(plan, dict):
        params = plan.get("level_parameters")
        if isinstance(params, dict) and params:
            return params
    return None


#: Phase 11: agent nodes the ir_assembler retry router can route back to.
IR_REPAIR_ROUTES: tuple[str, ...] = (
    "designer",
    "architect",
    "quest_designer",
    "dialogue_writer",
    "level_generator",
    "art_director",
    "coder",
    "localization",
)

#: Phase 11: agents whose single pydantic input model carries an ``extra_context``
#: field — validation feedback is injected there so the LLM sees it on retry.
_FEEDBACK_CONTEXT_AGENTS: frozenset[str] = frozenset(
    {"designer", "quest_designer", "dialogue_writer", "coder", "localization"}
)


def _ir_repair_context(state: GenerationState) -> str:
    """Feedback text for the agent currently being repaired (empty when none).

    Both validation passes store per-agent actionable error text under
    ``game_ir_validation['agent_feedback']``; each production node calls this
    helper right before building its agent input so a retry attempt receives
    the exact GameIR problems it has to fix.
    """
    target = state.get("ir_repair_target")
    if not target:
        return ""
    validation = state.get("game_ir_validation") or {}
    feedback = validation.get("agent_feedback") or {}
    return str(feedback.get(target) or "")


def _coder_repair_context(state: GenerationState) -> str:
    """Pair Godot diagnostics with the previous coder output, never open paths from logs."""
    feedback = _ir_repair_context(state)
    report = state.get("playtest_report")
    if not report or isinstance(report, RoundTripReport) or not report.import_errors:
        return feedback

    sources = {
        file.path.removeprefix(f"{paths.GODOT_PROJECT_DIR_NAME}/"): file.content.splitlines()
        for file in state.get("generated_files", []) if file.path.endswith(".gd")
    }
    notes = [feedback, "Godot 4.3 module import errors from the previous attempt:"]
    for error in report.import_errors:
        lines = sources.get(error.file_path, [])
        number = error.line_number or 0
        notes.append(f"{error.file_path}:{number}: {error.message}")
        if 1 <= number <= len(lines):
            notes.append(f"    Rejected line: {lines[number - 1].strip()[:240]}")
    return "\n".join(notes).strip()


def _with_extra_context(model: Any, context: str) -> Any:
    """Return a copy of an agent-input model with ``extra_context`` filled in.

    ``extra_context`` is an optional prompt addendum on the LLM authoring
    inputs (Phase 11); models without the field are returned unchanged.
    """
    if not context or model is None:
        return model
    if "extra_context" not in type(model).model_fields:
        return model
    try:
        return model.model_copy(update={"extra_context": context})
    except Exception:  # pragma: no cover - defensive
        return model


# ----------------------------------------------------------------------
# Phase 7: progress-event plumbing
# ----------------------------------------------------------------------
#: Pipeline node order — the baseline for progress percentages.
#: ``persist_files`` is a sub-step of the coder stage; ``commit`` finishes at 100%.
PIPELINE_STAGES = tuple(node for node in GRAPH_NODES if node != "persist_files")

#: Node name -> canonical stage name (graph nodes vs. reported stages).
NODE_TO_STAGE: dict[str, str] = {
    **{node: node for node in PIPELINE_STAGES},
    "persist_files": "coder",
    "ir_assembler": "coder",
    "rollback": "failed",
    "fail": "failed",
}

#: Fraction of the total run completed once a stage's node has finished.
STAGE_COMPLETION_PCT: dict[str, int] = {
    "designer": 9,
    "architect": 18,
    "quest_designer": 27,
    "dialogue_writer": 36,
    "level_generator": 45,
    "art_director": 54,
    # coder + persist_files together reach 70% (persist adds 5%).
    "coder": 65,
    "qa": 75,
    "localization": 80,
    "generate_audio": 83,
    "integrate_godot": 85,
    "playtest": 95,
    "commit": 100,
}


def _attribute_grouped(result: AssemblyResult) -> dict[str, list]:
    """Group an AssemblyResult's errors by responsible agent node."""
    from backend.services.ir_assembler import attribute_ir_errors

    return attribute_ir_errors(result.report)


def _raw_state_snapshot(state: GenerationState) -> dict:
    """Best-effort JSON-safe dump of the agent-output sections of the state."""
    snapshot: dict[str, Any] = {}
    for key in ("gdd", "quest_graphs", "dialogue_trees", "level_layout", "generated_assets", "entities"):
        value = state.get(key)
        try:
            if hasattr(value, "model_dump"):
                snapshot[key] = value.model_dump(mode="json")
            elif isinstance(value, list):
                snapshot[key] = [
                    item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                    for item in value
                ]
            else:
                snapshot[key] = value
            json.dumps(snapshot[key])
        except (TypeError, ValueError):
            snapshot[key] = repr(value)
    return snapshot


def _wizard_field(state: GenerationState | dict, name: str, default: Any = None) -> Any:
    """Read a field off the state's wizard input (model or raw dict)."""
    wizard = state.get("wizard_input") if isinstance(state, dict) else None
    if wizard is None:
        return default
    if isinstance(wizard, WizardInput):
        return getattr(wizard, name, default)
    if isinstance(wizard, dict):
        return wizard.get(name, default)
    return getattr(wizard, name, default)


def _build_game_ir(state: GenerationState) -> AssemblyResult:
    """Build and validate the production IR using the wizard's stable genre ID."""
    genre = _wizard_field(state, "genre") or getattr(state.get("gdd"), "genre", "")
    template_id = re.sub(r"[^\w]+", "_", genre.casefold()).strip("_") or "custom"
    return assemble_game_ir(state, genre_template_id=template_id)


def _skipped_nodes(state: GenerationState) -> set[str]:
    """Refine the initial wizard plan once the GDD and architecture are known."""
    if isinstance(state.get("wizard_input"), PlannedGame3D):
        return set(GRAPH_NODES).difference(IR3_NODES)
    skipped = set(state.get("skip_agents") or [])
    design = state.get("gdd") or state.get("wizard_input")
    if getattr(design, "quest_complexity", "none") == "none":
        skipped.add("quest_designer")
    if getattr(design, "dialogue_depth", "none") == "none":
        skipped.add("dialogue_writer")
    plan = state.get("architecture_plan")
    if plan is not None and _level_parameters(plan) is None:
        skipped.add("level_generator")
    return skipped


def compute_progress_pct(node_name: str, state: GenerationState) -> int:
    """Real completion percentage after ``node_name`` finished running ``state``.

    Skippable stages (quests/dialogues/levels per the wizard config, art via
    ``skip_agents``) contribute 0% so optional work never inflates progress;
    terminal nodes map to their outcome (commit→100, fail/rollback→as-is).
    """
    if isinstance(state.get("wizard_input"), PlannedGame3D):
        return {"integrate_godot": 35, "playtest": 90, "commit": 100}.get(node_name, 0)
    if node_name == "persist_files":
        return STAGE_COMPLETION_PCT["coder"] + 5
    if node_name in ("fail", "rollback"):
        # Terminal failure: keep whatever real progress was reached.
        return max(0, min(STAGE_COMPLETION_PCT.get("playtest", 85) - 10, 100))
    if node_name == "commit":
        return 100

    gdd = state.get("gdd")
    quest_complexity = _wizard_field(state, "quest_complexity") or getattr(gdd, "quest_complexity", "none")
    dialogue_depth = _wizard_field(state, "dialogue_depth") or getattr(gdd, "dialogue_depth", "none")

    skip = set(state.get("skip_agents") or [])
    skipped: set[str] = {"level_generator"}
    if quest_complexity == "none":
        skipped.add("quest_designer")
    if dialogue_depth == "none":
        skipped.add("dialogue_writer")
    if "art_director" in skip:
        skipped.add("art_director")

    active = [s for s in PIPELINE_STAGES if s not in skipped]
    step = 100 // len(active)
    try:
        idx = active.index(node_name)
    except ValueError:  # unknown node → conservative fallback
        return STAGE_COMPLETION_PCT.get(node_name, 0)
    return min(step * (idx + 1), 100)


class OrchestratorService:
    """Orchestrates the multi-agent generation pipeline."""

    def __init__(
        self,
        *,
        workspace_manager: Any | None = None,
        analyzer: Any | None = None,
        lore_rag: Any | None = None,
        art_pipeline: Any | None = None,
        checkpointer: Any | None = None,
        progress_service: ProgressService | None = None,
    ):
        self.designer = GameDesignerAgent()
        self.architect = ArchitectAgent()
        self.quest_designer = QuestDesignerAgent()
        self.dialogue_writer = DialogueWriterAgent()
        self.art_director = ArtDirectorAgent()
        self.level_generator = LevelGeneratorAgent()
        self.coder = CoderAgent()
        self.qa = QAAgent()
        self.playtester = AIPlaytesterAgent()
        self.localization_manager = LocalizationManagerAgent()
        # Injectable for offline tests; default to the process-wide services.
        self.workspace_manager = workspace_manager or _default_workspace_manager()
        self.analyzer = analyzer if analyzer is not None else _default_analyzer()
        self.lore_rag = lore_rag if lore_rag is not None else _default_lore_rag()
        self.art_pipeline = art_pipeline if art_pipeline is not None else _default_art_pipeline()
        # Phase 6: Postgres-backed checkpointer (AsyncPostgresSaver) when the
        # DB is reachable; MemorySaver fallback otherwise so single-process
        # runs still checkpoint in memory.  ``None`` disables checkpointing.
        self._checkpointer_override = checkpointer
        self._checkpointer: Any | None = None
        self._checkpoint_ctx: Any | None = None
        # Phase 7: progress events (Redis + in-memory fallback); injectable for tests.
        self.progress_service = progress_service or _default_progress_service()
        self.graph = self._build_graph(self._sync_checkpointer())

    # ------------------------------------------------------------------
    # Progress events (Phase 7)
    # ------------------------------------------------------------------
    @property
    def _progress(self) -> ProgressService:
        """Progress service, lazily defaulted for ``__new__``-built instances."""
        svc = getattr(self, "progress_service", None)
        if svc is None:
            svc = _default_progress_service()
            self.progress_service = svc
        return svc

    async def _emit_progress(
        self,
        node_name: str,
        state: dict,
        update: dict | None,
        *,
        project_id: str,
        user_id: str,
        status: str = STATUS_RUNNING,
        error_message: str | None = None,
    ) -> None:
        """Best-effort progress event write; never breaks the pipeline."""
        merged = {**state, **(update or {})}
        attempt = max(1, int(merged.get("attempt_number") or 1))
        lease = current_lease.get()
        event = ProgressEvent(
            run_id=lease.operation_id if lease else None,
            stage=NODE_TO_STAGE.get(node_name, node_name),
            timestamp=self._progress.clock().isoformat(),
            progress_pct=compute_progress_pct(node_name, cast(GenerationState, merged)),
            message="; ".join(str(m) for m in (merged.get("messages") or []))[-500:],
            status=status,
            attempt_number=attempt,
            error_message=error_message,
        )
        try:
            await self._progress.record_event(project_id, event, user_id=user_id)
        except LeaseLost:
            raise
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Progress emit failed for %s@%s: %s", project_id, node_name, e)

    # ------------------------------------------------------------------
    # Checkpointer lifecycle (Phase 6)
    # ------------------------------------------------------------------
    @property
    def _cp_override(self) -> Any | None:
        """Injected checkpointer (lazily defaulted for __new__-built instances)."""
        return getattr(self, "_checkpointer_override", None)

    def _sync_checkpointer(self) -> Any:
        """Return a ready-to-use sync checkpointer (never touches the network).

        Uses an explicitly injected checkpointer when provided; otherwise
        MemorySaver.  The Postgres saver is set up asynchronously by
        :meth:`ensure_checkpointer` at run time — doing it here would require
        an event loop during construction/import.
        """
        if self._cp_override is not None:
            return self._cp_override
        return MemorySaver()

    async def ensure_checkpointer(self) -> Any:
        """Resolve the run-time checkpointer exactly once (Postgres → fallback).

        Tries ``langgraph.checkpoint.postgres.aio.AsyncPostgresSaver`` against
        the configured DSN (runs its ``setup()`` migrations); on any failure
        (DB down, driver missing) logs a warning and falls back to the
        in-memory checkpointer the graph was compiled with.
        """
        resolved = getattr(self, "_checkpointer", None)
        if resolved is not None:
            return resolved

        override = self._cp_override
        if override is None:
            from backend.core.config import get_settings

            settings = get_settings()
            if settings.checkpointer_enabled:
                dsn = settings.langgraph_checkpoint_dsn or checkpoint_postgres_dsn(settings.database_url)
                try:
                    # Imported lazily: psycopg may be absent in minimal/offline envs.
                    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

                    ctx = AsyncPostgresSaver.from_conn_string(dsn)
                    saver = await ctx.__aenter__()
                    await saver.setup()
                    self._checkpoint_ctx = ctx
                    override = saver
                    logger.info("Checkpointer: AsyncPostgresSaver active")
                except Exception as e:
                    logger.warning(
                        "Checkpointer: Postgres unavailable (%s); falling back to MemorySaver", e
                    )

        if override is None:
            override = self._sync_checkpointer()

        # Re-compile only if the resolved saver differs from the compile-time one.
        if override is not self.graph.checkpointer:
            self.graph = self._build_graph(override)
        self._checkpointer = override
        return override

    async def close(self) -> None:
        """Release the Postgres checkpoint connection (if one is open)."""
        if getattr(self, "_checkpoint_ctx", None) is not None:
            try:
                await self._checkpoint_ctx.__aexit__(None, None, None)
            except Exception:
                logger.exception("Checkpointer close failed")
            self._checkpoint_ctx = None
        self._checkpointer = None

    # ------------------------------------------------------------------
    # Graph construction
    # ------------------------------------------------------------------
    #: Nodes wrapped with progress emission (Phase 7).
    _PROGRESS_NODES = (*GRAPH_NODES, "rollback", "fail")

    def _build_graph(self, checkpointer: Any | None = None) -> StateGraph:
        """Build the LangGraph workflow with explicit error edges."""
        builder = StateGraph(GenerationState)

        # Production nodes (each wrapped so its completion emits a real
        # progress event to Redis/DB — Phase 7).
        for node_name in self._PROGRESS_NODES:
            builder.add_node(node_name, self._with_progress(node_name))

        builder.add_conditional_edges(
            START, lambda state: "integrate_godot" if isinstance(state.get("wizard_input"), PlannedGame3D) else "designer",
            ["designer", "integrate_godot"],
        )

        # Every production node gets an explicit error edge via the router:
        # error_message set -> fail/rollback, otherwise continue the pipeline.
        for node, nxt in (
            ("designer", "architect"),
            ("architect", "quest_designer"),
            ("quest_designer", "dialogue_writer"),
            ("dialogue_writer", "level_generator"),
            ("level_generator", "art_director"),
            ("art_director", "coder"),
            ("coder", "persist_files"),
            ("qa", "localization"),
            ("generate_audio", "integrate_godot"),
            ("integrate_godot", "playtest"),
        ):
            builder.add_conditional_edges(
                node,
                self._failure_router,
                {"continue": nxt, "fail": "fail", "rollback": "rollback"},
            )

        # Both validation passes draw from the same IR repair budget.
        builder.add_conditional_edges(
            "persist_files",
            self._failure_router,
            {"continue": "ir_assembler", "fail": "fail", "rollback": "rollback"},
        )
        ir_route_targets: dict[str, str] = {"continue": "qa", "fail": "fail", "rollback": "rollback"}
        for route in IR_REPAIR_ROUTES:
            # QA checks coder output independently of translations. Keep it once
            # per build, even if a key is already missing in the draft IR.
            ir_route_targets[f"repair:{route}"] = "qa" if route == "localization" else route
        builder.add_conditional_edges("ir_assembler", self._after_ir_router, ir_route_targets)
        builder.add_conditional_edges(
            "localization",
            self._after_ir_router,
            {
                "continue": "generate_audio",
                "repair:localization": "localization",
                "fail": "fail",
                "rollback": "rollback",
            },
        )

        # Only the accepted build can be committed.
        builder.add_conditional_edges(
            "playtest",
            _after_playtest_router,
            {
                "retry": "coder",
                "recheck": "playtest",
                "continue": "commit",
                "rollback": "rollback",
            },
        )

        builder.add_edge("commit", END)
        builder.add_edge("rollback", END)
        builder.add_edge("fail", END)

        # Nodes must not mutate state in place (see module docstring);
        # attempt counting uses local copies inside _run_coder.
        # Phase 6: compiled WITH a checkpointer so state survives restarts.
        # Allow one full graph walk per permitted generation or IR repair attempt.
        # LangGraph's default 25 steps can stop a successful final repair before commit.
        graph = builder.compile(checkpointer=checkpointer)
        return graph.with_config(recursion_limit=len(builder.nodes) * (MAX_ATTEMPTS + MAX_IR_RETRIES))

    def _with_progress(self, node_name: str):
        """Wrap a node callable so its completion emits a real progress event.

        The wrapper is transparent: it returns the inner node's update dict
        unchanged and never lets a progress-bookkeeping failure abort the run.
        ``project_id``/``user_id`` come from the run context set by
        :meth:`run_generation` / :meth:`resume_generation`; when absent (e.g.
        direct unit-test calls of the graph), the wizard project name is used
        as a fallback id.
        """
        inner = getattr(self, f"_run_{node_name}")

        async def wrapped(state: GenerationState, config: RunnableConfig) -> dict:
            ctx = config["configurable"]
            project_id = ctx.get("project_id") or _wizard_field(state, "project_name")
            user_id = ctx.get("user_id") or "default_user"
            try:
                attempt = int(state.get("attempt_number") or 0) + int(node_name == "coder")
                await self._progress.begin_node(project_id, node_name, attempt, _skipped_nodes(state))
            except LeaseLost:
                raise
            except Exception:
                logger.warning("Could not time %s for %s", node_name, project_id, exc_info=True)

            # Checkpoints contain stable public paths. Only this invocation
            # sees the private working tree of the current attempt.
            lease = current_lease.get()
            if lease:
                work = recovery.workspace(lease)
                state = {**state, "workspace_path": str(work)}
                if state.get("godot_project_path"):
                    state["godot_project_path"] = str(work / paths.GODOT_PROJECT_DIR_NAME)
            try:
                if node_name in {"generate_audio", "integrate_godot", "playtest", "commit"}:
                    generated_policy.check(state.get("game_ir"), final=True, plan=state.get("architecture_plan"))
                if node_name == "commit":
                    await asyncio.to_thread(media_inventory.check, Path(state["godot_project_path"]),
                                            expected=state.get("media_sha256"))
                    project = Path(state["godot_project_path"])
                    planned = state.get("wizard_input")
                    ir_type = GameIRV3 if isinstance(planned, PlannedGame3D) else GameIR
                    if not state.get("release_sha256_v1"):
                        raise generated_policy.ContentHoldError()
                    captures = [Path(p) for p in state["playtest_report"].screenshots]
                    if lease:
                        captures = [work / p.relative_to(paths.project_workspace(project_id)) for p in captures]
                    await release_policy.review(
                        project, ir_type.model_validate(state["game_ir"]), screenshots=captures,
                        plan=planned.plan if isinstance(planned, PlannedGame3D) else state.get("architecture_plan"),
                        edit=planned if isinstance(planned, FloorEdit) else None, expected=state["release_sha256_v1"],
                    )
                update = await inner(state)
                # Catch replaced agents too, before progress, checkpoint or repair.
                generated_policy.check_state(update)
            except generated_policy.ContentHoldError as exc:
                update = {"success": False, "ir_repair_target": None, "error_message": str(exc),
                          "messages": [str(exc)]}
            if lease and update.get("godot_project_path"):
                update["godot_project_path"] = str(paths.godot_project_path(project_id))
            if lease and (report := update.get("playtest_report")):
                # The worker returned artifacts to this lease. Checkpoint their paths
                # after the same publication rename as the project above.
                public = paths.project_workspace(project_id)
                update["playtest_report"] = report.model_copy(update={
                    field: [str(public / Path(path).relative_to(work)) for path in getattr(report, field)]
                    for field in ("log_paths", "screenshots")
                })
            if node_name == "commit":
                status = STATUS_COMPLETED if update.get("success") else STATUS_FAILED
            elif node_name in ("rollback", "fail"):
                status = STATUS_FAILED
            else:
                status = STATUS_RUNNING
            await self._emit_progress(
                node_name,
                state,
                update,
                project_id=project_id,
                user_id=user_id,
                status=status,
                error_message=update.get("error_message"),
            )
            if lease and node_name in {
                "art_director", "coder", "persist_files", "localization", "generate_audio",
                "integrate_godot", "playtest", "commit", "rollback",
            }:
                update["workspace_snapshot"] = await asyncio.to_thread(recovery.freeze, lease)
            return update

        return wrapped

    # ------------------------------------------------------------------
    # Routers
    # ------------------------------------------------------------------
    def _failure_router(self, state: GenerationState) -> Literal["continue", "fail", "rollback"]:
        """Route a node to ``fail``/``rollback`` when it recorded an error.

        Even an entity-only coder run can write sidecars and a partial build.
        Once a coder attempt completed, restore the baseline on failure.
        """
        if state.get("error_message"):
            if state.get("attempt_number") or state.get("generated_files"):
                return "rollback"
            return "fail"
        return "continue"

    @staticmethod
    def _repair_consumed_update(state: GenerationState) -> dict:
        """Clear the pending IR-repair target once the repaired agent re-ran.

        Returned as an update dict (never mutating state in place): the routed
        agent consumed its feedback, so downstream nodes must not inject it a
        second time.  ``game_ir_validation`` and ``ir_repair_attempts`` stay
        intact — the counter only grows on actual repair routing.
        """
        if not state.get("ir_repair_target"):
            return {}
        return {"ir_repair_target": None}

    def _after_ir_router(
        self, state: GenerationState
    ) -> Literal["continue", "fail", "rollback"] | str:
        """Advance a validated IR, dispatch the scheduled repair or stop the run."""
        if state.get("error_message"):
            return self._failure_router(state)

        validation = state.get("game_ir_validation") or {}
        if validation.get("ok"):
            return "continue"

        target = state.get("ir_repair_target")
        if target in IR_REPAIR_ROUTES:
            return f"repair:{target}"
        return "rollback" if state.get("attempt_number") or state.get("generated_files") else "fail"

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    async def run_generation(self, wizard_input: dict | WizardInput | PlannedGame3D, user_id: str, project_id: str) -> GenerationState:
        """Run the full generation pipeline (checkpointed under a stable thread id)."""
        lease = current_lease.get()
        config = self._run_config(user_id, project_id)
        if not lease or not lease.progress or lease.progress.status == STATUS_PENDING:
            await self._progress.start_run(project_id, user_id=user_id)
        guarded = recovery.GenerationSaver(await self.ensure_checkpointer(), lease)
        config["configurable"][CONFIG_KEY_CHECKPOINTER] = guarded
        planned = wizard_input if isinstance(wizard_input, PlannedGame3D) else None
        if planned:
            generated_policy.check(planned, final=True)
        if planned and (not is_web_plan(planned.plan) or assemble_game_ir_v3(planned.plan) != planned.game_ir):
            raise ValueError("Invalid 3D round trip")
        snapshot = None
        options = {"copy_template": False} if planned else {}
        if lease:
            config["configurable"].update(thread_id=self.thread_id(user_id, lease.operation_id), checkpoint_ns="")
            await guarded.restore(config)
            if lease.checkpoint and guarded.snapshot:
                await asyncio.to_thread(recovery.prepare, lease, guarded.snapshot)
                result = await self.resume_generation(user_id, project_id, config=config)
                if result is None:
                    raise RuntimeError("Missing generation checkpoint")
                await self._finalize_progress(project_id, result)
                return result
            work = await asyncio.to_thread(recovery.prepare, lease)
            await self.workspace_manager.create_workspace(project_id, user_id, workspace_path=work, **options)
            snapshot = await asyncio.to_thread(recovery.freeze, lease)
            workspace_path = paths.project_workspace(project_id)
        else:
            workspace_path = await self.workspace_manager.create_workspace(project_id, user_id, **options)

        initial_state: GenerationState = {
            "messages": [],
            # Normalize once so every node sees the canonical validated model.
            "wizard_input": planned or _wizard_input_from_dict(wizard_input),
            "gdd": None,
            "architecture_plan": None,
            "quest_graphs": [],
            "dialogue_trees": [],
            "asset_prompts": [],
            "generated_assets": [],
            "asset_paths": [],
            "level_layout": None,
            "entities": [],
            "game_ir": planned.game_ir if planned else None,
            "game_ir_validation": None,
            "ir_repair_attempts": 0,
            "v3_repairs": [],
            "v3_recheck": False,
            "candidate_sha256": None,
            "release_sha256_v1": None,
            "ir_repair_target": None,
            "coder_output": None,
            "generated_files": [],
            "persisted_files": [],
            "persist_errors": [],
            "qa_report": None,
            "godot_project_path": None,
            "playtest_report": None,
            "localization_output": None,
            "attempt_number": 1 if planned else 0,
            "success": False,
            "error_message": None,
            "workspace_path": str(workspace_path),
            "workspace_snapshot": snapshot,
            "skip_agents": [],
        }

        if lease:
            result = await self.graph.ainvoke(initial_state, config)
            await self._finalize_progress(project_id, result)
            return result

        result: dict | None = None
        try:
            result = await self.graph.ainvoke(initial_state, config)
        finally:
            # Phase 7: mirror the terminal outcome (success + final state
            # snapshot) into the progress store so /status never races the
            # node wrapper, and the DB fallback row is written even when the
            # graph raised before reaching commit/fail.
            try:
                await self._finalize_progress(project_id, result)
            except Exception as e:  # pragma: no cover - defensive
                logger.warning("Progress finalize failed for %s: %s", project_id, e)

        return result

    async def _finalize_progress(self, project_id: str, result: dict | None) -> None:
        """Write the terminal progress event from the run's final state."""
        success = bool(result.get("success")) if result else False
        error_message = (result or {}).get("error_message")
        await self._progress.finalize(
            project_id,
            success=success,
            stage="commit" if success else "failed",
            error_message=None if success else (error_message or "Generation failed"),
        )
        if result:
            progress = self._progress.current(project_id)
            if progress is not None:
                report = result.get("playtest_report")
                progress.result_snapshot = {
                    "success": bool(result.get("success")),
                    "attempt_number": int(result.get("attempt_number") or 1),
                    "error_message": result.get("error_message"),
                    "stability_score": getattr(report, "stability_score", None),
                    "playtest_timed_out": getattr(report, "timed_out", None),
                    "level_seed": getattr(result.get("level_layout"), "seed", None),
                    "art_seeds": {
                        asset.slot: str(asset.seed) for asset in result.get("generated_assets") or []
                        if getattr(asset, "seed", None) is not None
                    },
                    "requested_slots": getattr(result.get("architecture_plan"), "asset_slots_needed", []),
                    "stage_seconds": progress.timing.measured if progress.timing else {},
                    "qa_passed": getattr(result.get("qa_report"), "passed", None),
                    "generated_files": len(result.get("generated_files") or []),
                    "workspace_path": result.get("workspace_path"),
                }
                if result.get("v3_repairs"):
                    progress.result_snapshot["repairs"] = result["v3_repairs"]
                if isinstance(report, RoundTripReport):
                    progress.result_snapshot["rooms_visited"] = report.rooms_visited
                await self._progress._write_backend(progress)

    async def get_status(self, project_id: str) -> dict[str, Any] | None:
        """Real status view of one generation run (Phase 7).

        Merge order: durable Redis/DB progress record first; a live checkpoint
        read (same process, freshest) overrides it. Returns ``None`` when the
        project id is unknown to both stores — the API layer turns that into 404.
        """
        progress = await self._progress.get_progress_with_fallback(project_id)
        if progress is None:
            return None

        status = progress.status
        attempt_number = max(1, progress.attempt_number)
        error_message = progress.error_message
        result = progress.result_snapshot
        logs = [e.message for e in progress.events[-50:] if e.message]

        try:
            # A leased graph can reach END before its result is accepted.
            # Only the fenced progress row describes published job state.
            checkpoint = None if progress.durable_job else await self.get_checkpoint_state(
                progress.user_id or "default_user", project_id,
            )
        except Exception as e:  # checkpointer offline → durable record wins
            logger.debug("get_status checkpoint read failed for %s: %s", project_id, e)
            checkpoint = None

        if checkpoint and not (progress.timing and not progress.events):
            cp_success = bool(checkpoint.get("success"))
            cp_error = checkpoint.get("error_message")
            attempt_number = max(attempt_number, int(checkpoint.get("attempt_number") or 1))
            finished = cp_success or bool(cp_error)
            if cp_success:
                status = STATUS_COMPLETED
            elif cp_error:
                status = STATUS_FAILED
            elif progress.status == STATUS_PENDING:
                status = STATUS_RUNNING
            else:
                status = progress.status
            if cp_error:
                error_message = cp_error
            cp_logs = [str(m) for m in (checkpoint.get("messages") or [])][-50:]
            if cp_logs:
                logs = cp_logs
            if finished:
                result = {
                    "success": cp_success,
                    "attempt_number": attempt_number,
                    "error_message": cp_error,
                    "stability_score": getattr(checkpoint.get("playtest_report"), "stability_score", None),
                    "qa_passed": getattr(checkpoint.get("qa_report"), "passed", None),
                    "generated_files": len(checkpoint.get("generated_files") or []),
                    "workspace_path": checkpoint.get("workspace_path"),
                }

        return {
            "status": status,
            "run_id": progress.history_id,
            "progress": 100 if status == STATUS_COMPLETED else progress.progress_pct,
            "timing": progress.timing,
            "current_stage": progress.current_stage,
            "attempt_number": attempt_number,
            "logs": logs,
            "error_message": error_message,
            "result": result,
        }

    @staticmethod
    def thread_id(user_id: str, project_id: str) -> str:
        """Checkpoint thread id for one generation (stable across restarts)."""
        return f"{user_id}_{project_id}"

    def _run_config(self, user_id: str, project_id: str) -> RunnableConfig:
        return {"configurable": {
            "thread_id": self.thread_id(user_id, project_id),
            "project_id": project_id,
            "user_id": user_id,
        }}

    async def get_checkpoint_state(self, user_id: str, project_id: str) -> GenerationState | None:
        """Read the latest checkpointed state for a thread ('' thread → None).

        Lets the API layer report progress and lets :meth:`resume_generation`
        continue an interrupted run after a backend restart.
        """
        await self.ensure_checkpointer()
        config = self._run_config(user_id, project_id)
        snapshot = await self.graph.aget_state(config)
        if not snapshot.values:
            return None
        return cast(GenerationState, snapshot.values)

    async def resume_generation(
        self, user_id: str, project_id: str, *, config: RunnableConfig | None = None,
    ) -> GenerationState | None:
        """Resume the checkpointed run for this thread; None when nothing to resume.

        Passing ``None`` as input makes LangGraph continue from the last
        checkpoint (skipping already-completed nodes).  A thread that already
        reached END simply returns its final state without re-running nodes.
        """
        if config is None:
            config = self._run_config(user_id, project_id)
            config["configurable"][CONFIG_KEY_CHECKPOINTER] = recovery.GenerationSaver(await self.ensure_checkpointer())
        snapshot = await self.graph.aget_state(config)
        if not snapshot.values:
            return None
        # A pre-policy checkpoint may already be past localization or at END.
        try:
            generated_policy.check_state(snapshot.values, final=not snapshot.next or bool(
                set(snapshot.next) & {"generate_audio", "integrate_godot", "playtest", "commit"}
            ))
        except generated_policy.ContentHoldError as exc:
            return cast(GenerationState, {"success": False, "error_message": str(exc)})
        return cast(GenerationState, await self.graph.ainvoke(None, config))

    # ------------------------------------------------------------------
    # Production nodes (each calls exactly one agent with its Phase-3
    # single-input model; failures record error_message for _failure_router)
    # ------------------------------------------------------------------
    async def _run_designer(self, state: GenerationState) -> dict:
        """Run Game Designer agent."""
        try:
            wizard = _wizard_input_from_dict(state["wizard_input"])
            designer_input = _with_extra_context(
                DesignerInput(wizard_input=wizard), _ir_repair_context(state)
            )
            gdd = await self.designer.execute(designer_input)
            return {
                "gdd": gdd,
                "messages": ["✓ GDD created"],
                **self._repair_consumed_update(state),
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Designer failed")
            return {"error_message": "Designer failed"}

    async def _run_architect(self, state: GenerationState) -> dict:
        """Run Architect agent."""
        try:
            plan = await self.architect.execute(ArchitectInput(design_document=state["gdd"]))
            return {
                "architecture_plan": plan,
                "messages": [f"✓ Architecture planned: {len(_module_names(plan))} modules"],
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Architect failed")
            return {"error_message": "Architect failed"}

    async def _run_quest_designer(self, state: GenerationState) -> dict:
        """Run Quest Designer agent (skipped when complexity == none)."""
        try:
            if state["gdd"].quest_complexity == "none":
                return {"quest_graphs": [], "messages": ["⏳ Quest Designer: Skipped (complexity=none)"]}

            quests_output = await self.quest_designer.execute(
                _with_extra_context(
                    QuestDesignerInput(
                        text_description=_wizard_field(state, "text_description"),
                        design_document=state["gdd"],
                        architecture_plan=state["architecture_plan"],
                    ),
                    _ir_repair_context(state),
                )
            )
            quest_graphs = list(quests_output.quests)
            return {
                "quest_graphs": quest_graphs,
                "messages": [f"✓ Generated {len(quest_graphs)} quests"],
                **self._repair_consumed_update(state),
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Quest Designer failed")
            return {"error_message": "Quest Designer failed"}

    async def _run_dialogue_writer(self, state: GenerationState) -> dict:
        """Run Dialogue Writer agent (skipped when depth == none)."""
        try:
            if state["gdd"].dialogue_depth == "none":
                return {"dialogue_trees": [], "messages": ["⏳ Dialogue Writer: Skipped (depth=none)"]}

            dialogues_output = await self.dialogue_writer.execute(
                _with_extra_context(
                    DialogueWriterInput(
                        text_description=_wizard_field(state, "text_description"),
                        design_document=state["gdd"],
                        quest_graphs=list(state.get("quest_graphs") or []),
                    ),
                    _ir_repair_context(state),
                )
            )
            dialogue_trees = list(dialogues_output.dialogues)
            return {
                "dialogue_trees": dialogue_trees,
                "messages": [f"✓ Generated {len(dialogue_trees)} dialogue trees"],
                **self._repair_consumed_update(state),
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Dialogue Writer failed")
            return {"error_message": "Dialogue Writer failed"}

    async def _run_level_generator(self, state: GenerationState) -> dict:
        """Run Level Generator agent (only when the plan declares level_parameters)."""
        try:
            params = _level_parameters(state["architecture_plan"])
            if params is None:
                return {"level_layout": None, "messages": ["⏳ Level Generator: Skipped (no level_parameters)"]}

            layout = await self.level_generator.execute(LevelGeneratorInput(
                architecture_plan=state["architecture_plan"],
            ))
            return {
                "level_layout": layout,
                "messages": [f"✓ Level layout: {layout.algorithm} {layout.width}x{layout.height}"],
                **self._repair_consumed_update(state),
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Level Generator failed")
            return {"error_message": "Level Generator failed"}

    async def _run_art_director(self, state: GenerationState) -> dict:
        """Plan paths for the coder. No media can be generated until localization passes."""
        prompts = []
        if ("art_director" not in (state.get("skip_agents") or [])
                and hasattr(type(self.art_pipeline), "plan_project_assets")):
            try:
                prompts = await self.art_pipeline.plan_project_assets(
                    architecture_plan=state["architecture_plan"], art_style=state["wizard_input"].art_style,
                )
            except generated_policy.ContentHoldError:
                raise
            except Exception:
                logger.warning("Art planning unavailable")
        return {
            "asset_prompts": prompts, "generated_assets": [],
            "asset_paths": [f"assets/{prompt.slot}.png" for prompt in prompts],
            "messages": [f"✓ Art: {len(prompts)} prompts"],
            **self._repair_consumed_update(state),
        }

    async def _render_art(self, state: GenerationState) -> dict:
        if state.get("generated_assets") or "art_director" in (state.get("skip_agents") or []):
            return {}
        try:
            options = {}
            if hasattr(type(self.art_pipeline), "plan_project_assets"):
                options["prompts"] = state.get("asset_prompts", [])
            output = await self.art_pipeline.generate_project_assets(
                architecture_plan=state["architecture_plan"],
                art_style=state["wizard_input"].art_style,
                project_id=Path(state["workspace_path"]).name,
                workspace_path=Path(state["workspace_path"]),
                **options,
            )
            generated_policy.check(output)
            asset_paths = []
            for asset in output.assets:
                asset_paths.append(asset.project_path)
                asset_paths.extend(clip.atlas.removeprefix("res://") for clip in asset.clips.values())
            return {"asset_prompts": output.prompts, "generated_assets": output.assets, "asset_paths": asset_paths}
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.warning("Art rendering unavailable")
            return {}

    async def _run_coder(self, state: GenerationState) -> dict:
        """Run Coder agent; increments the attempt counter (two-attempt rule)."""
        try:
            attempt = state.get("attempt_number", 0) + 1

            # Keep staged and in-project assets across code retries.
            preserved: list[Path] = []
            workspace_path = state.get("workspace_path")
            if attempt > 1 and workspace_path:
                preserved = await self.workspace_manager.preserve_assets(Path(workspace_path))

            coder_output = await self.coder.execute(
                _with_extra_context(
                    CoderInput(
                        text_description=_wizard_field(state, "text_description"),
                        architecture_plan=state["architecture_plan"],
                        quest_graphs=list(state.get("quest_graphs") or []),
                        dialogue_trees=list(state.get("dialogue_trees") or []),
                        asset_paths=list(state.get("asset_paths") or []),
                        level_layout=(
                            state["level_layout"].model_dump()
                            if isinstance(state.get("level_layout"), LevelLayout)
                            else state.get("level_layout")
                        ),
                    ),
                    _coder_repair_context(state),
                )
            )
            generated_policy.check(coder_output)
            files = list(coder_output.files)

            if attempt > 1 and workspace_path:
                workspace = Path(workspace_path)
                if preserved:
                    await self.workspace_manager.restore_assets(workspace, preserved)
                    await self.workspace_manager.clear_preserved(workspace)
                try:
                    self._discard_attempt_files(state, workspace)
                except (ValueError, OSError) as exc:
                    # Only the local cleanup failure belongs in status, never a provider response.
                    return {"error_message": f"Coder failed: {exc}"}

            return {
                "coder_output": coder_output,
                "generated_files": files,
                # The assembler must not seed the next IR with the last build's strings.
                "localization_output": None,
                "godot_project_path": None,
                "playtest_report": None,
                "qa_report": None,
                "entities": coder_output.entities,
                "attempt_number": attempt,
                "messages": [f"✓ Generated {len(files)} files (Attempt {attempt})"],
                **self._repair_consumed_update(state),
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.error("Coder failed")
            return {"error_message": "Coder failed"}

    @staticmethod
    def _discard_attempt_files(state: GenerationState, workspace: Path) -> None:
        """Remove only paths actually published by the preceding coder and localizer."""
        project = workspace / paths.GODOT_PROJECT_DIR_NAME
        localization = state.get("localization_output")
        if localization and localization.localization_files:
            discard_sidecars(project, localization.localization_files)
        for name in state.get("persisted_files", []):
            target = workspace / name
            if target.resolve() != target or not target.is_relative_to(project):
                raise ValueError(f"Unsafe retry path: {target}")
            target.unlink(missing_ok=True)

    # ------------------------------------------------------------------
    # Phase 11: IR assembly + validation (runs after persist_files)
    # ------------------------------------------------------------------
    async def _run_ir_assembler(self, state: GenerationState) -> dict:
        """Assemble every agent output into a validated GameIR v2.

        Delegates mapping + semantic validation to
        :func:`backend.services.ir_assembler.assemble_game_ir`; on failure the
        first upstream owner or localization becomes ``ir_repair_target`` (with its
        actionable feedback stored in ``game_ir_validation['agent_feedback']``)
        and :meth:`_after_ir_router` loops the run back through that agent —
        bounded by ``MAX_IR_RETRIES``, after which the run fails/rolls back.
        The ``files`` key mirrors the pre-Phase-11 contract so downstream
        consumers keep finding the generated-file list inside the IR payload.
        """
        try:
            result = _build_game_ir(state)
        except Exception as e:
            logger.exception("IR assembler failed")
            return {"error_message": f"IR assembly failed: {e}"}

        payload = self._ir_payload(result, state)
        update = {"game_ir": payload, "game_ir_validation": payload["validation"]}
        if result.ok:
            warnings = len(result.report.warnings)
            update["ir_repair_target"] = None
            update["messages"] = [
                f"✓ IR assembled: schema v{payload['schema_version']}, "
                f"{len(payload['entities'])} entities, {warnings} warnings"
            ]
            return update

        # Repair upstream references first. Their replacement may change the key set.
        owners = payload["validation"]["attributed_to"]
        target = next((node for node in owners if node != "localization"), "localization")
        return {**update, **self._ir_repair_update(state, result, target)}

    @staticmethod
    def _ir_repair_update(state: GenerationState, result: AssemblyResult, target: str) -> dict:
        """Schedule one bounded retry. Only a missing translation can retry localization."""
        if target == "localization" and (result.ir is None or result.report.error_codes != {"l10n.missing_key"}):
            return {"ir_repair_target": None, "error_message": result.error_summary}
        attempts = int(state.get("ir_repair_attempts") or 0)
        if target in IR_REPAIR_ROUTES and attempts < MAX_IR_RETRIES:
            return {
                "ir_repair_attempts": attempts + 1,
                "ir_repair_target": target,
                "messages": [
                    f"⚠ IR validation failed ({len(result.report.errors)} errors) — routing repair to {target} "
                    f"(attempt {attempts + 1}/{MAX_IR_RETRIES})"
                ],
            }

        reason = "repairs exhausted" if target in IR_REPAIR_ROUTES else f"no repair route for {target}"
        return {
            "ir_repair_target": None,
            "error_message": (
                f"GameIR validation failed after {attempts} repair attempt(s):\n"
                + "\n".join(f"  - {line}" for line in result.error_summary.splitlines()[1:6])
            ),
            "messages": [f"✗ IR validation FAILED ({len(result.report.errors)} errors) — {reason}"],
        }

    @staticmethod
    def _ir_payload(result: AssemblyResult, state: GenerationState) -> dict:
        """JSON-safe GameIR dict + embedded validation summary (Phase 11).

        Built from the validated model when possible; when the payload could
        not even be loaded into GameIR (``schema.invalid``), the raw section
        dump is stored under ``partial`` so failures stay debuggable without
        risking a non-serializable object in the checkpointed state.
        """
        if result.ir is not None:
            payload = result.ir.model_dump(mode="json")
        else:
            payload = {"schema_version": 2, "partial": _raw_state_snapshot(state)}
        payload["files"] = [f.path for f in (state.get("generated_files") or [])]
        report = result.report
        payload["validation"] = {
            "ok": report.ok,
            "missing_keys": sorted(report.missing_keys),
            "errors": [{"code": e.code, "path": e.path, "message": e.message} for e in report.errors],
            "warnings": [{"code": w.code, "path": w.path, "message": w.message} for w in report.warnings],
            "attributed_to": {
                node: [{"code": e.code, "path": e.path, "message": e.message} for e in errs]
                for node, errs in sorted(
                    _attribute_grouped(result).items(), key=lambda kv: (-len(kv[1]), kv[0])
                )
            },
            "agent_feedback": dict(result.agent_feedback),
        }
        return payload

    # ------------------------------------------------------------------
    # Phase 6: disk persistence of the coder output
    # ------------------------------------------------------------------
    async def _run_persist_files(self, state: GenerationState) -> dict:
        """Write the coder's GeneratedFile list into ``godot_project/`` on disk.

        Runs right after the coder (and again on every retry).  Paths are
        resolved relative to the workspace root so both the canonical
        ``godot_project/...`` form and bare project-relative paths land inside
        the Godot project; anything that would escape the workspace (``..``,
        absolute paths) is rejected and recorded in ``persist_errors``.  A
        file that cannot be written never aborts the pipeline — QA/playtest
        still see the in-memory ``generated_files``.
        """
        files = list(state.get("generated_files") or [])
        workspace_path = state.get("workspace_path")
        if not files or not workspace_path:
            return {
                "persisted_files": [],
                "persist_errors": [],
                "messages": ["⏳ Persist: Skipped (no generated files)" if not files else "⚠ Persist: no workspace path"],
            }

        persisted: list[str] = []
        errors: list[str] = []
        for gen_file in files:
            target = self._resolve_generated_path(Path(workspace_path), gen_file.path)
            if target is None:
                errors.append(gen_file.path)
                logger.warning("Persist: rejected unsafe generated path %r", gen_file.path)
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(gen_file.content, encoding="utf-8")
                persisted.append(str(target.relative_to(Path(workspace_path))))
            except OSError as e:
                errors.append(gen_file.path)
                logger.warning("Persist: failed writing %s: %s", gen_file.path, e)

        message = f"✓ Persist: {len(persisted)} files written to godot_project/"
        if errors:
            message += f" ({len(errors)} rejected)"
        return {
            "persisted_files": persisted,
            "persist_errors": errors,
            "messages": [message],
        }

    @staticmethod
    def _resolve_generated_path(workspace: Path, rel_path: str) -> Path | None:
        """Map a GeneratedFile path onto a safe location inside the workspace.

        Returns ``None`` for traversal attempts (resolved path outside the
        workspace) or empty paths.  Bare paths (``module_player.gd``) are
        anchored at ``godot_project/`` per the canonical layout.
        """
        if not _is_safe_relative_path(rel_path):
            return None
        normalized = rel_path.replace("\\", "/").lstrip("/")
        candidate = (workspace / normalized).resolve()
        try:
            candidate.relative_to(workspace.resolve())
        except ValueError:
            return None
        if not normalized.startswith(f"{paths.GODOT_PROJECT_DIR_NAME}/"):
            candidate = (workspace / paths.GODOT_PROJECT_DIR_NAME / normalized).resolve()
            if candidate == workspace.resolve():
                return None
        return candidate

    async def _run_qa(self, state: GenerationState) -> dict:
        """Run QA agent (deterministic validation of the coder output)."""
        try:
            files = list(state.get("generated_files") or [])
            report = await self.qa.execute(QAInput(
                coder_output=state.get("coder_output") or CoderOutput(
                    files=files,
                    entities=state.get("entities", []),
                    modules_created=_module_names(state["architecture_plan"]),
                    signals_registered=[],
                ),
                asset_paths=list(state.get("asset_paths") or []),
                signal_contracts=list(getattr(state["architecture_plan"], "signal_contracts", []) or []),
            ))
            return {"qa_report": report, "messages": [f"✓ QA: {'PASSED' if report.passed else 'FAILED'} ({len(report.errors)} errors)"]}
        except Exception as e:
            logger.exception("QA failed")
            return {"error_message": f"QA failed: {e}"}

    async def _run_localization(self, state: GenerationState) -> dict:
        """Revalidate the translated IR and publish its sidecars before integration."""
        try:
            ir = GameIR.model_validate(state.get("game_ir"))
        except ValueError as e:
            return {"ir_repair_target": None, "error_message": f"Invalid GameIR before localization: {e}"}

        table = ir.localization_table
        repairing = state.get("ir_repair_target") == "localization"
        validation = state.get("game_ir_validation") or {}
        missing = validation.get("missing_keys", []) if repairing else []
        messages = []
        try:
            loc_output = await self.localization_manager.execute(LocalizationInput(
                dialogue_trees=list(state.get("dialogue_trees") or []),
                quest_graphs=list(state.get("quest_graphs") or []),
                generated_file_paths=[f.path for f in state.get("generated_files", [])],
                required_keys=sorted(table.keys_for(table.default_locale).union(missing)),
                missing_keys=missing,
                extra_context=_ir_repair_context(state) if repairing else None,
            ))
        except generated_policy.ContentHoldError:
            raise
        except Exception:
            logger.warning("Localization agent failed")
            messages.append("⚠ Localization skipped")
            loc_output = None

        generated_policy.check(loc_output)
        previous = state.get("localization_output")
        result = finalize_localization(ir, loc_output, previous)
        # Check the merged table, including translations from a saved checkpoint.
        # Keep invalid output separate from the optional agent failure above.
        if result.ir is not None:
            try:
                validate_locale_table(result.ir.localization_table)
            except ValueError as e:
                return {"ir_repair_target": None, "error_message": f"Localization failed: {e}"}
            if repairing and loc_output is None:
                loc_output = previous
            elif repairing and previous is not None:
                # A repair can return just the missing strings. Carry the entire
                # confirmed batch across retries and publish it only on success.
                loc_output = loc_output.model_copy(update={
                    "localization_files": [
                        LocalizationFile(locale=locale, strings=strings)
                        for locale, strings in result.ir.localization_table.entries.items()
                    ],
                })
        generated_policy.check(result.ir, final=True, plan=state.get("architecture_plan"))
        art = {}
        if result.ok:
            art = await self._render_art(state)
            if art.get("generated_assets"):
                # Rebind actual successful assets and validate again. Preserve
                # the checked translations, including partial repair batches.
                assembled = _build_game_ir({**state, **art})
                if assembled.ir is None or assembled.report.error_codes - {"l10n.missing_key"}:
                    return {"error_message": "Invalid IR after asset binding", "ir_repair_target": None}
                bound = result.ir.model_copy(update={
                    "entities": assembled.ir.entities, "asset_manifest": assembled.ir.asset_manifest,
                })
                result = finalize_localization(bound, loc_output, previous)
                generated_policy.check(result.ir, final=True, plan=state.get("architecture_plan"))
        payload = self._ir_payload(result, state)
        update = {
            **art,
            "localization_output": loc_output,
            "game_ir": payload,
            "game_ir_validation": payload["validation"],
            "ir_repair_target": None,
            "messages": messages,
        }
        if not result.ok:
            repair = self._ir_repair_update(state, result, "localization")
            return {**update, **repair, "messages": messages + repair.get("messages", [])}
        if loc_output is None:
            return update

        written = len(loc_output.localization_files)
        if written:
            workspace_path = state.get("workspace_path")
            if not workspace_path:
                return {**update, "error_message": "Localization failed: missing workspace path"}
            try:
                project = Path(workspace_path) / paths.GODOT_PROJECT_DIR_NAME
                write_sidecars(project, loc_output.localization_files)
            except (OSError, ValueError) as e:
                return {**update, "error_message": f"Localization failed: {e}"}
        warning = f" ⚠ {len(loc_output.missing_keys)} missing keys" if loc_output.missing_keys else ""
        messages.append(f"✓ Localization: {len(loc_output.entries)} entries, {written} files{warning}")
        return update

    async def _run_generate_audio(self, state: GenerationState) -> dict:
        """Wait for the final IR's required files on every build attempt."""
        try:
            ir = GameIR.model_validate(state["game_ir"])
            await prepare_audio(Path(state["workspace_path"]), ir.audio_requests)
            return {"messages": [f"✓ Audio ready: {len(ir.audio_requests)} files"]}
        except generated_policy.ContentHoldError:
            raise
        except Exception as e:
            logger.exception("Audio generation failed")
            return {"error_message": f"Audio generation failed: {e}"}

    async def _run_integrate_godot(self, state: GenerationState) -> dict:
        """Build the localized IR in the same workspace that will be committed."""
        repairs = targeted_repair.Repairs(state.get("v3_repairs", []), state.get("ir_repair_attempts", 0))
        try:
            workspace = Path(state["workspace_path"])
            is_3d = isinstance(state.get("wizard_input"), PlannedGame3D)
            ir = (GameIRV3 if is_3d else GameIR).model_validate(state["game_ir"])
            edit = isinstance(state.get("wizard_input"), FloorEdit)
            if edit:
                project = workspace / paths.GODOT_PROJECT_DIR_NAME
                lease = current_lease.get()
                await asyncio.to_thread(
                    install_floor, project, workspace.name, state["wizard_input"], lease.operation_id if lease else None,
                )
            elif is_3d and ir.asset_recipes:
                lease = current_lease.get()
                project = await build_model_candidate(
                    workspace.name, ir, workspace_path=workspace, account_id=lease.user_id if lease else None,
                    repair_model=repairs.model,
                )
            else:
                project = Path(await asyncio.to_thread(
                    integrate_godot_project, workspace.name, ir, workspace_path=workspace,
                ))
            if is_3d and not edit:
                # Promote only inside this lease. The shared workspace still waits for settlement.
                candidate = project.parent
                if (candidate.parent != workspace or not candidate.name.startswith("candidate-")
                        or project.name != paths.GODOT_PROJECT_DIR_NAME or project.resolve() != project):
                    raise ValueError("Unexpected 3D candidate path")
                project = project.rename(workspace / paths.GODOT_PROJECT_DIR_NAME)
                candidate.rmdir()
            if project != workspace / paths.GODOT_PROJECT_DIR_NAME or project.is_symlink():
                raise ValueError(f"Unexpected Godot project path: {project}")
            main_scene = MAIN_SCENE_3D if is_3d else MAIN_SCENE_PATH
            if not (project / "project.godot").is_file() or not (project / main_scene).is_file():
                raise ValueError(f"Incomplete Godot project: {project}")
            media = None
            if isinstance(ir, GameIR):
                await asyncio.to_thread(check_project_audio, project, ir.audio_requests)
                await asyncio.to_thread(media_inventory.check_art, project, state.get("generated_assets", []))
                media = await asyncio.to_thread(media_inventory.check, project, seal=True)
            return {
                "godot_project_path": str(project), "media_sha256": media, **repairs.update(),
                "messages": [*repairs.history, "✓ Godot project assembled"],
            }
        except generated_policy.ContentHoldError:
            raise
        except Exception as e:
            logger.exception("Godot integration failed")
            return {**repairs.update(), "error_message": f"Godot integration failed: {e}"}

    async def _playtest_v3(self, state: GenerationState, planned: PlannedGame3D) -> dict:
        project = Path(state["godot_project_path"])
        lease = current_lease.get()
        edit = isinstance(planned, FloorEdit)
        attempt = state.get("attempt_number", 1)
        repairs = targeted_repair.Repairs(state.get("v3_repairs", []), state.get("ir_repair_attempts", 0))

        def recheck() -> dict:
            # Freeze the patch and budget in the same graph step, including the failed H10 output.
            return {
                **repairs.update(), "attempt_number": attempt, "v3_recheck": True,
                "playtest_report": None, "messages": [f"3D repair: {repairs.history[-1]}"],
            }

        try:
            revision = lease.operation_id if lease else None
            if await asyncio.to_thread(targeted_repair.check_routes, project, planned, revision, repairs):
                return recheck()
            if await repairs.check_models(project, planned, lease.user_id if lease else None):
                return recheck()

            options = {}
            if edit:
                async with get_db_session() as db:
                    pin = await db.get(ModuleRollback, lease.project_id)
                    if not pin or pin.edit_id != revision:
                        raise LeaseLost(revision)
                options.update(extension=planned.extension.module_id, save_copy=pin.save_copy or "")
            media = await asyncio.to_thread(media_inventory.check, project, seal=True)
            signature = await asyncio.to_thread(targeted_repair.digest, project)
            release = await asyncio.to_thread(release_policy.snapshot, project)
            try:
                report = await play_round_trip(project, planned.plan, attempt=attempt, **options)
            except BlockedEntryError as exc:
                if attempt >= MAX_ATTEMPTS:
                    raise
                if signature != await asyncio.to_thread(targeted_repair.digest, project):
                    raise ValueError("3D candidate changed during playtest") from exc
                await asyncio.to_thread(targeted_repair.repair_entry, project, planned, exc, repairs)
                attempt += 1
                return recheck()
            if signature != await asyncio.to_thread(targeted_repair.digest, project):
                raise ValueError("3D candidate changed during playtest")
            outcome = "cafe recipe verified" if planned.plan.ledger else "one token after retry"
            if planned.plan.asset_recipes:
                outcome = "models and pickups verified"
            if edit:
                outcome = "stairs verified in both directions"
            return {
                "v3_recheck": False, "candidate_sha256": signature, "release_sha256_v1": release, "playtest_report": report,
                "media_sha256": media,
                "messages": [f"✓ 3D round trip passed, {outcome}"],
            }
        except (LeaseLost, generated_policy.ContentHoldError):
            raise
        except Exception as exc:
            logger.exception("3D playtest failed")
            return {**repairs.update(), "v3_recheck": False, "error_message": f"Playtest failed: {exc}"}

    async def _run_playtest(self, state: GenerationState) -> dict:
        """Run AI Playtester agent (Godot headless; deterministic failure offline)."""
        if isinstance(planned := state.get("wizard_input"), PlannedGame3D):
            return await self._playtest_v3(state, planned)
        media = await asyncio.to_thread(
            media_inventory.check, Path(state["godot_project_path"]), expected=state.get("media_sha256"),
        )
        try:
            config = PlaytestConfig(
                workspace_path=str(Path(state["godot_project_path"]).parent),
                max_frames=900,
                timeout_seconds=60,
            )
            release = await asyncio.to_thread(release_policy.snapshot, Path(state["godot_project_path"]))
            report = await self.playtester.execute(config)
            return {"playtest_report": report, "media_sha256": media, "release_sha256_v1": release,
                    "messages": [f"✓ Playtest: Score {report.stability_score}/100"]}
        except Exception as e:
            logger.exception("Playtest failed")
            return {"error_message": f"Playtest failed: {e}"}

    # ------------------------------------------------------------------
    # Terminal nodes
    # ------------------------------------------------------------------
    async def _run_commit(self, state: GenerationState) -> dict:
        """Commit successful generation."""
        try:
            changes = _module_names(state["architecture_plan"]) if state.get("architecture_plan") else ["unknown"]
            if isinstance(state.get("wizard_input"), PlannedGame3D):
                planned = state["wizard_input"]
                changes = [f"3D {planned.extension.module_id}"] if isinstance(planned, FloorEdit) else ["3D round trip"]
            commit_hash = await self.workspace_manager.save_result(
                Path(state["workspace_path"]),
                changes,
            )
            return {"success": True, "messages": [f"✓ Committed: {str(commit_hash)[:8]}"]}
        except Exception as e:
            logger.exception("Commit failed")
            return {"success": False, "error_message": f"Commit failed: {e}"}

    async def _run_rollback(self, state: GenerationState) -> dict:
        """Restore the baseline on build failure or after exhausted retries."""
        try:
            rolled_back = await self.workspace_manager.rollback(Path(state["workspace_path"]))
            await self.workspace_manager.clear_preserved(Path(state["workspace_path"]))
        except Exception as e:
            logger.exception("Rollback execution failed")
            return {
                "success": False,
                "error_message": f"Generation failed after {state.get('attempt_number', 0)} attempts. Rollback failed: {e}",
                "messages": [f"✗ Rollback failed (Attempt {state.get('attempt_number', 0)})"],
            }

        attempts = state.get("attempt_number", 0)
        detail = state.get("error_message") or (
            f"playtest score {state['playtest_report'].stability_score}"
            if isinstance(state.get("playtest_report"), PlaytestReport) else "quality gate failed"
        )
        return {
            "success": False,
            "error_message": (
                f"Generation failed after {attempts} attempts. Rollback "
                f"{'successful' if rolled_back else 'failed'}. Last error: {detail}"
            ),
            "messages": [f"✗ Rolled back to baseline (Attempt {attempts})"],
        }

    async def _run_fail(self, state: GenerationState) -> dict:
        """Abort cleanly before anything was generated (no workspace mutation)."""
        return {
            "success": False,
            "messages": [f"✗ Aborted: {state.get('error_message') or 'unknown error'}"],
        }


# ----------------------------------------------------------------------
# Lazy service defaults (keep this module importable without sqlalchemy/minio)
# ----------------------------------------------------------------------
def _default_workspace_manager() -> Any:
    from backend.services.workspace_manager import get_workspace_manager

    return get_workspace_manager()


def _default_analyzer() -> Any:
    from backend.services.incremental_analyzer import get_incremental_analyzer

    return get_incremental_analyzer()


def _default_lore_rag() -> Any:
    from backend.services.lore_rag_service import get_lore_rag_service

    return get_lore_rag_service()


def _default_art_pipeline() -> Any:
    from backend.services.art_pipeline import get_art_pipeline_service

    return get_art_pipeline_service()


def _default_progress_service() -> Any:
    """Lazy import keeps the progress singleton out of module import time."""
    from backend.services.progress_service import get_progress_service

    return get_progress_service()


# Singleton instance
_orchestrator: OrchestratorService | None = None


def get_orchestrator() -> OrchestratorService:
    """Get or create orchestrator singleton."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = OrchestratorService()
    return _orchestrator
