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
def signal_scripts():
    """Two import failures observed in 41b and a Godot 4 replacement for the same module."""
    broken = '''extends Node

func _ready() -> void:
    GlobalSignalBus.connect("module_level_loaded", Callable(self, "_on_loaded"))
    SignalBus.connect("module_level_loaded", self, "_on_loaded")

func _on_loaded(level_id: String) -> void:
    print(level_id)
'''
    fixed = broken.replace("GlobalSignalBus", "SignalBus").replace(
        '    SignalBus.connect("module_level_loaded", self, "_on_loaded")\n', ""
    )
    return broken, fixed


@pytest.fixture
def prepare_generation(tmp_path, monkeypatch, memory_progress, install_fake_llm):
    """Configure the same graph for starts from either httpx or the browser."""
    root = tmp_path / "workspaces"
    monkeypatch.setattr(paths, "workspace_root", lambda: root)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    art = AsyncMock()
    art.generate_project_assets.return_value = AssetPromptsOutput(prompts=[], assets=[])

    def prepare(playtest=None, *, retry=False, empty_files=False, omissions=0, player_prompt=None,
                from_prompt=False, script_pair=None, component_only=False, script=None):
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
        if component_only:
            gdd.update(estimated_modules=[], core_mechanics=["Walk to the gate and use E"])
            plan.update(required_modules=[], scene_tree={"actors": [{"id": "player"}, {"id": "gate"}]})
            coder = {"entities": coder["entities"]}
        incomplete = {"entries": [], "localization_files": [], "missing_keys": []}
        responses = [gdd, plan, {"algorithm": "bsp"}, coder, *([incomplete] * omissions), translation]
        if player_prompt:
            plan["asset_slots_needed"] = ["player"]
            coder["entities"][0]["id"] = "sprout"
            responses.insert(3, {"prompts": [player_prompt], "assets": []})
        if script_pair:
            replacement, messages = attempt("gate", "Open the gate")
            coder["files"][0]["content"], replacement["files"][0]["content"] = script_pair
            responses.extend((replacement, messages))
        elif retry:
            responses.extend(attempt("bridge", "Cross the bridge"))
        if script:
            responses = script(gdd, plan)
        if from_prompt:
            responses.insert(0, {})
        install_fake_llm(responses)
        if playtest is not None:
            monkeypatch.setattr(graph.playtester, "execute", playtest)
        return graph

    return prepare


@pytest.fixture
async def start_generation(tmp_path, ownership_db, bearer_for, prepare_generation):
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")

    async def start(playtest=None, *, prompt=None, **options):
        graph = prepare_generation(playtest, from_prompt=prompt is not None, **options)
        route, body = "/api/v1/generation/start", WIZARD
        if prompt is not None:
            route, body = "/api/v1/generation/start-prompt", {"text_description": prompt}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=bearer_for(1)) as http:
            response = await http.post(route, json=body)
        assert response.status_code == 200, response.text
        project_id = response.json()["project_id"]
        state = await graph.get_checkpoint_state("1", project_id)
        assert state and state["workspace_path"] == str(tmp_path / "workspaces" / project_id)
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


def conversation(npc, quest=None, *, failures=0, ghost="item"):
    """Provider replies for a conversation with an optional quest and bounded repair."""
    def script(gdd, plan):
        gdd.update(dialogue_depth="linear", quest_complexity="simple" if quest else "none")
        plan.update(required_modules=[])
        actors = [
            {"id": "player", "type": "player",
             "components": {"movement": {"behavior": "player", "speed": 120}}},
            {"id": npc, "type": "npc",
             "components": {"interactable": {"trigger": "interact"}}},
        ]
        key = "dl_shipwright_dock_start"
        strings = {key: "Can I help?", "greeting_prompt": "Speak"}
        tree = {"dialogue_id": "greeting", "trigger": "interact", "npc_id": npc, "conditions": {},
                "nodes": [{"id": "start", "speaker": npc, "text_key": key, "choices": []}]}
        replies = [gdd, plan]
        for i in range(failures + 1):
            if quest:
                item = quest if i < failures and ghost in ("item", "both") else "parcel"
                giver = "village_elder" if i < failures and ghost in ("npc", "both") else npc
                replies.append({"quests": [{
                    "quest_id": quest, "title": "delivery", "description": "Deliver a parcel",
                    "stages": [{"id": "intro", "type": "intro", "description": "Start"},
                               {"id": "outro", "type": "outro", "description": "Finish",
                                "conditions": {"item": item}, "rewards": [{"xp": 1}]}],
                    "dependencies": [], "npcs_involved": [npc, giver] if giver != npc else [npc],
                    "items_required": [item],
                }]})
                strings.update(delivery="Special delivery", item="Parcel")
                strings.update({quest + "_intro": "Collect", quest + "_outro": "Deliver"})
            replies.extend([{"dialogues": [tree]}, {"algorithm": "bsp"}, {"entities": actors + [{"type": "item", "id": "parcel"}]}])
        replies.append({"entries": [], "localization_files": [{"locale": "en", "strings": strings}],
                        "missing_keys": []})
        return replies
    return script


def switches(gdd, plan):
    plan["required_modules"] = []
    actors = [{"id": "pilot", "type": "player", "components": {"movement": {"behavior": "player", "speed": 120}}}]
    for name in ("west", "east"):
        actors.append({"id": name, "type": "decoration", "position_x": 58, "position_y": 10,
                       "components": {"interactable": {"trigger": "interact"}}})
    return [gdd, plan, {"algorithm": "bsp"}, {"entities": actors},
            {"entries": [], "localization_files": [], "missing_keys": []}]
