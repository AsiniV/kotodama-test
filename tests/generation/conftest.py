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

    async def start(playtest=None, *, retry=False, empty_files=False, omissions=0, player_prompt=None, prompt=None):
        from backend.services.art_pipeline import ArtPipelineService

        graph = OrchestratorService(
            workspace_manager=WorkspaceManager(), analyzer=object(), lore_rag=object(),
            art_pipeline=ArtPipelineService() if player_prompt else art,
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
        if player_prompt:
            plan["asset_slots_needed"] = ["player"]
            coder["entities"][0]["id"] = "sprout"
            responses.insert(3, {"prompts": [player_prompt], "assets": []})
        if retry:
            responses.extend(attempt("bridge", "Cross the bridge"))
        route, body = "/api/v1/generation/start", WIZARD
        if prompt is not None:
            route, body = "/api/v1/generation/start-prompt", {"text_description": prompt}
            responses.insert(0, {})
        install_fake_llm(responses)
        if playtest is not None:
            monkeypatch.setattr(graph.playtester, "execute", playtest)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=bearer_for(1)) as http:
            response = await http.post(route, json=body)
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


@pytest.fixture
async def generate_player(start_generation, monkeypatch, offline_audio):
    """Run the actual art service and /start route, recording a successful MinIO backup."""
    from backend.schemas.agent_schemas import PlaytestReport
    from backend.services import art_pipeline

    uploaded = {}

    async def upload(path, object_name):
        uploaded[object_name] = path.read_bytes()
        return f"minio://art/{object_name}"

    storage = AsyncMock()
    storage.upload_asset.side_effect = upload
    monkeypatch.setattr(art_pipeline, "get_minio_service", lambda: storage)

    async def generate(animations=("idle", "walk", "attack")):
        prompt = {
            "slot": "player", "animations": animations, "style": "pixel-art",
            "prompt": "pixel art game sprite, tiny forest courier facing right, golden hood with a green "
                      "sprout, glowing eyes, flowing turquoise scarf, brown boots, vibrant colors, crisp ink outline",
            "negative_prompt": "text, blurry, shadows, background, cropped",
            "width": 48, "height": 48,
        }
        play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
        state = await start_generation(play, player_prompt=prompt)
        assert state["success"], state.get("error_message")
        storage.download_asset.assert_not_awaited()
        return state, uploaded

    return generate
