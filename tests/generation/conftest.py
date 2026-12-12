"""POST /start with a real owner, graph, seeded geometry, project Git and integrator."""
from unittest.mock import AsyncMock

import httpx
import pytest
from langgraph.checkpoint.memory import MemorySaver

from backend.api import generation
from backend.core import paths
from backend.main import app
from backend.models.schemas import Project, ProjectTokenReservation
from backend.schemas.agent_schemas import AssetPromptsOutput
from backend.services.billing_service import BillingService
from backend.services.orchestration import OrchestratorService
from backend.services.workspace_manager import WorkspaceManager

WIZARD = {
    "genre": "adventure", "perspective": "top_down", "art_style": "pixel", "setting": "forest",
    "scale": "small", "text_description": "Explore the forest trail", "project_name": "Forest trail",
}


def attempt(sign, translation, *, extra_locale=False):
    key = f"read_{sign}"
    coder = {
        "modules_created": ["module_trail"], "signals_registered": [],
        "files": [{"path": f"modules/{sign}.gd", "file_type": "gdscript",
                   "content": f"extends Node\n# {sign} from coder\n"}],
        "entities": [
            {"id": "player", "type": "player", "components": {"movement": {"behavior": "player", "speed": 120}}},
            {"id": sign, "type": "decoration", "components": {"interactable": {"prompt_key": key}}},
        ],
    }
    files = [{"locale": "en", "strings": {key: translation}}]
    if extra_locale:
        files.append({"locale": "fr", "strings": {key: "Lire le panneau"}})
    return coder, {"entries": [], "localization_files": files, "missing_keys": []}


@pytest.fixture
async def start_generation(tmp_path, monkeypatch, ownership_db, bearer_for, memory_progress, install_fake_llm):
    root = tmp_path / "workspaces"
    monkeypatch.setattr(paths, "workspace_root", lambda: root)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    art = AsyncMock()
    art.generate_project_assets.return_value = AssetPromptsOutput(prompts=[], assets=[])

    async def start(playtest=None, *, retry=False, empty_files=False, omissions=0):
        graph = OrchestratorService(
            workspace_manager=WorkspaceManager(), analyzer=object(), lore_rag=object(), art_pipeline=art,
            checkpointer=MemorySaver(), progress_service=memory_progress,
        )
        monkeypatch.setattr(generation, "get_orchestrator", lambda: graph)

        gdd = {
            **WIZARD, "title": "Forest trail", "core_mechanics": ["explore"], "target_audience": "all",
            "unique_selling_points": ["trail signs"], "module_dependencies": [], "estimated_modules": ["module_trail"],
        }
        plan = {"scene_tree": {"Main": ["Player"]}, "required_modules": [{"id": "module_trail"}],
                "signal_contracts": [], "asset_slots_needed": [], "level_parameters": {"algorithm": "bsp", "seed": 31}}
        coder, translation = attempt("gate", "Open the gate", extra_locale=retry)
        if empty_files:
            coder["files"] = []
        incomplete = {"entries": [], "localization_files": [], "missing_keys": []}
        responses = [gdd, plan, {"algorithm": "bsp"}, coder, *([incomplete] * omissions), translation]
        if retry:
            responses.extend(attempt("bridge", "Cross the bridge"))
        install_fake_llm(responses)
        if playtest is not None:
            monkeypatch.setattr(graph.playtester, "execute", playtest)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=bearer_for(1)) as http:
            response = await http.post("/api/v1/generation/start", json=WIZARD)
        assert response.status_code == 200, response.text
        project_id = response.json()["project_id"]
        state = await graph.get_checkpoint_state("1", project_id)
        assert state and state["workspace_path"] == str(root / project_id)
        async with ownership_db() as db:
            project = await db.get(Project, project_id)
            assert project.user_id == 1
            assert project.status == ("ready" if state["success"] else "failed")
            assert await db.get(ProjectTokenReservation, project_id) is None
        assert (await billing.get_balance(1))["generation"] == (1 if state["success"] else 2)
        return state

    return start
