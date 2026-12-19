"""A structured wizard start with an API-created Lore collection, through the real graph."""
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.main import app
from backend.models.schemas import Project
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService

COLLECTIONS = "/api/v1/lore/collections"
START = "/api/v1/generation/start"


@pytest.mark.usefixtures("offline_audio")
async def test_only_visible_lore_reaches_project_and_graph(ownership_db, bearer_for, prepare_generation):
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    graph = prepare_generation(play)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=bearer_for(1)) as api:
        # Identical names must not turn a selection into a lookup by name.
        other = await api.post(COLLECTIONS, json={"name": "Harbor"}, headers=bearer_for(2))
        mine = await api.post(COLLECTIONS, json={"name": "Harbor"})
        foreign_id, selected_id = other.json()["collection_id"], mine.json()["collection_id"]
        assert type(selected_id) is int and selected_id != foreign_id
        assert [row["id"] for row in (await api.get(COLLECTIONS)).json()] == [selected_id]
        assert (await api.get(f"{COLLECTIONS}/{foreign_id}")).status_code == 404

        draft = {"genre": "puzzle", "perspective": "top_down", "art_style": "pixel_art", "setting": "fantasy",
                 "scale": "small", "text_description": "Find the beacon", "project_name": "Harbor lights"}
        denied = await api.post(START, json={**draft, "lore_collection_id": foreign_id})
        assert denied.status_code == 404
        play.assert_not_awaited()
        assert (await billing.get_balance(1))["generation"] == 2

        started = await api.post(START, json={**draft, "lore_collection_id": selected_id})
        assert started.status_code == 200, started.text
        project_id = started.json()["project_id"]

    async with ownership_db() as db:
        project = await db.get(Project, project_id)
        assert (project.user_id, project.lore_collection_id) == (1, selected_id)
    state = await graph.get_checkpoint_state("1", project_id)
    assert state["success"], state.get("error_message")
    assert state["wizard_input"].lore_collection_id == selected_id
    assert state["wizard_input"].text_description == draft["text_description"]
    play.assert_awaited_once()
