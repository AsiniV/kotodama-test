"""Both generation starts through FastAPI, with real ownership, billing and reservations."""
import json
from functools import partial
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from sqlalchemy import select

from backend.api import generation
from backend.main import app
from backend.models.schemas import Project, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import PlaytestReport, WizardInput
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.llm_client import LLMClient, LLMError

START = "/api/v1/generation/start-prompt"
IDEA = {"text_description": "Собирай светлячков"}


@pytest.fixture
def queue(monkeypatch):
    spy = AsyncMock(wraps=generation._queue_run)
    monkeypatch.setattr(generation, "_queue_run", spy)
    return spy


@pytest.mark.usefixtures("offline_audio")
@pytest.mark.parametrize(("prompt", "genre"), [(None, "adventure"), ("Пазл", "puzzle"),
                                               ("  Хочу 2D-платформер про кота!\n", "platformer")])
async def test_one_run_through_the_graph(prompt, genre, start_generation, queue, ownership_db, monkeypatch):
    worker = AsyncMock(wraps=generation._run_and_settle)
    monkeypatch.setattr(generation, "_run_and_settle", worker)
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    state = await start_generation(play, prompt=prompt)
    assert state["success"], state.get("error_message")
    queue.assert_awaited_once()
    worker.assert_awaited_once()
    play.assert_awaited_once()
    wizard = state["wizard_input"]
    assert isinstance(wizard, WizardInput)
    assert wizard.genre == genre
    if prompt == "Пазл":
        assert wizard.text_description == "Пазл\nGenre: puzzle, view: top_down"
    else:
        assert wizard.text_description == (prompt or "Explore the forest trail")
    if genre == "platformer":
        assert wizard.perspective == "side_scroller"
    async with ownership_db() as db:
        project = (await db.scalars(select(Project))).one()
        assert project.id == wizard.project_name
        assert project.genre == genre
        assert project.description == prompt
        assert project.name == (prompt.strip() if prompt else "Forest trail")
        debit = (await db.scalars(select(TokenLedger).where(TokenLedger.project_id == project.id))).one()
        assert (debit.user_id, debit.token_type, debit.delta) == (1, "generation", -1)


@pytest.fixture
async def api(ownership_db, bearer_for, memory_progress, monkeypatch):
    await BillingService().change_plan(1, "premium", "signup")
    run = AsyncMock(return_value={"success": True, "playtest_report": PlaytestReport(success=True, stability_score=95)})
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(run_generation=run))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=bearer_for(1)) as http:
        yield http, run


async def test_unspecified_preferences_use_defaults(api, install_fake_llm):
    http, run = api
    fake = install_fake_llm([{}])
    response = await http.post(START, json=IDEA)
    assert response.status_code == 200 and response.json()["success"]
    assert len(fake.calls) == 1 and fake.calls[0]["prompt"] == IDEA["text_description"]
    project_id = response.json()["project_id"]
    run.assert_awaited_once_with(
        user_id="1", project_id=project_id,
        wizard_input=WizardInput(project_name=project_id, genre="adventure", perspective="top_down",
                                 art_style="pixel_art", setting="fantasy", scale="small", **IDEA),
    )


async def test_explicit_preferences_and_owner(api, ownership_db, install_fake_llm, bearer_for):
    http, run = api
    text = "  «Луна». Жанр: RPG. Вид сбоку, мультяшный лес, сохранения, прыжок на X.\nПростой квест.  "
    fake = install_fake_llm([{
        "genre": "puzzle", "project_name": "Луна", "setting": "лес", "perspective": "side_scroller",
        "art_style": "cartoon", "has_saving": True, "controls": {"jump": "X"}, "quest_complexity": "simple",
    }])
    response = await http.post(START, json={"text_description": text})
    assert response.status_code == 200, response.text
    project_id = response.json()["project_id"]
    assert fake.calls[0]["prompt"] == text
    wizard = run.await_args.kwargs["wizard_input"]
    assert wizard == WizardInput(
        project_name=project_id, text_description=text, genre="rpg", setting="лес", perspective="side_scroller",
        art_style="cartoon", has_saving=True, controls={"jump": "X"}, quest_complexity="simple", scale="small",
    )
    async with ownership_db() as db:
        project = await db.get(Project, project_id)
        assert (project.user_id, project.name, project.genre, project.description) == (1, "Луна", "rpg", text)
    forbidden = await http.get(f"/api/v1/generation/status/{project_id}", headers=bearer_for(2))
    assert forbidden.status_code == 404


async def test_negated_genre_is_not_a_preference(api, install_fake_llm):
    http, run = api
    install_fake_llm([{"genre": "arcade"}])
    response = await http.post(START, json={"text_description": "Нужна аркада, не хоррор"})
    assert response.status_code == 200
    assert run.await_args.kwargs["wizard_input"].genre == "arcade"


@pytest.mark.parametrize("body", [{}, {"text_description": ""}, {"text_description": " \n\t  "},
                                  {**IDEA, "user_id": 2}, {**IDEA, "lore_collection_id": 1}])
async def test_invalid_input_never_reaches_model_or_queue(body, api, queue, install_fake_llm):
    http, run = api
    fake = install_fake_llm([{}])
    response = await http.post(START, json=body)
    assert response.status_code == 422
    assert not fake.calls
    queue.assert_not_awaited()
    run.assert_not_awaited()


@pytest.mark.parametrize("reply", ["bad JSON", '{"genre":" "}', '{"scale":"unknown"}',
                                   '{"lore_collection_id":2}', '{"text_description":"overwrite"}'])
async def test_invalid_model_output_fails_before_reservation(reply, api, queue, ownership_db, monkeypatch):
    http, run = api
    transport = AsyncMock(return_value=reply)
    monkeypatch.setattr(LLMClient, "_complete", transport)
    response = await http.post(START, json=IDEA)
    assert response.status_code == 502 and reply not in response.text
    assert transport.await_count > 1  # real client's schema repair
    queue.assert_not_awaited()
    run.assert_not_awaited()
    async with ownership_db() as db:
        assert await db.scalar(select(Project)) is None
        assert await db.scalar(select(ProjectTokenReservation)) is None
    assert (await BillingService().get_balance(1))["generation"] == 2


async def test_repair_precedes_only_reservation(api, queue, ownership_db, monkeypatch):
    http, run = api
    replies = iter(["invalid", '{"setting":"лес"}'])

    async def complete(**kwargs):
        queue.assert_not_awaited()
        async with ownership_db() as db:
            assert await db.scalar(select(ProjectTokenReservation)) is None
        return next(replies)

    monkeypatch.setattr(LLMClient, "_complete", AsyncMock(side_effect=complete))
    response = await http.post(START, json={"text_description": "Собирай светлячков в лесу"})
    assert response.status_code == 200
    queue.assert_awaited_once()
    run.assert_awaited_once()
    assert run.await_args.kwargs["wizard_input"].setting == "лес"


async def test_token_spent_during_inference_cannot_be_reserved_again(api, ownership_db, monkeypatch):
    http, run = api
    billing = BillingService()
    assert await billing.consume(1, "generation", "previous", success=True)

    async def complete(**kwargs):
        assert await billing.consume(1, "generation", "concurrent", success=True)
        return "{}"

    monkeypatch.setattr(LLMClient, "_complete", AsyncMock(side_effect=complete))
    response = await http.post(START, json=IDEA)
    assert response.status_code == 402 and response.json()["detail"]["code"] == "NO_GENERATION_TOKEN"
    run.assert_not_awaited()
    async with ownership_db() as db:
        assert await db.scalar(select(Project)) is None
        assert await db.scalar(select(ProjectTokenReservation)) is None


PEG_ERROR = "The model produced output that does not match the expected peg-native format"


@pytest.fixture
def preferences_provider(monkeypatch, queue):
    """Script only the OpenAI transport. Exercise the real validation and repair loop."""
    def install(*replies, retries=3):
        calls = []

        def respond(request):
            queue.assert_not_awaited()
            calls.append(json.loads(request.content))
            reply = replies[len(calls) - 1]
            if isinstance(reply, str):
                return httpx.Response(500, json={"error": {"code": 500, "type": "server_error", "message": reply}})
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

        client = LLMClient(backend="openai", openai_base_url="http://provider/v1", max_repair_retries=retries)
        monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
        monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
        return calls

    return install


async def test_provider_format_failure_restarts_preferences_once(api, preferences_provider, queue):
    http, run = api
    # adv-02 also needed an ordinary schema repair before the provider failed.
    calls = preferences_provider({"objective": "summit"}, PEG_ERROR, {"setting": "горы"})
    body = {"text_description": "Вернуться с вершины в лагерь"}
    response = await http.post(START, json=body)
    assert response.status_code == 200
    assert len(calls) == 3
    first, repair, retry = calls
    assert len(repair["messages"]) == 4
    system, user = retry["messages"]
    assert user == first["messages"][1] == {"role": "user", "content": body["text_description"]}
    schema = first["response_format"]["json_schema"]["schema"]
    assert all(key in first["messages"][0]["content"] for key in schema["properties"])
    assert json.dumps(schema) in system["content"]
    assert system != first["messages"][0] and PEG_ERROR not in system["content"]
    assert retry == {**first, "messages": retry["messages"]}
    queue.assert_awaited_once()
    run.assert_awaited_once()
    wizard = run.await_args.kwargs["wizard_input"]
    assert wizard.setting == "горы" and wizard.text_description == body["text_description"]


@pytest.mark.parametrize(("replies", "retries", "status"), [
    (["private server error"], 3, 503),
    ([PEG_ERROR, PEG_ERROR], 3, 503),
    ([PEG_ERROR], 0, 503),
    ([PEG_ERROR, {"user_id": 2}], 1, 502),
])
async def test_provider_failure_never_bypasses_validation_or_budget(
    replies, retries, status, api, preferences_provider, queue,
):
    http, run = api
    calls = preferences_provider(*replies, retries=retries)
    response = await http.post(START, json=IDEA)
    assert response.status_code == status and replies[0] not in response.text
    assert len(calls) == len(replies)
    queue.assert_not_awaited()
    run.assert_not_awaited()


async def test_model_unavailable(api, queue, monkeypatch):
    http, run = api
    monkeypatch.setattr(LLMClient, "_complete", AsyncMock(side_effect=LLMError("private transport details")))
    response = await http.post(START, json=IDEA)
    assert response.status_code == 503 and "private" not in response.text
    queue.assert_not_awaited()
    run.assert_not_awaited()


async def test_auth_plan_and_generation_token_before_inference(api, bearer_for, install_fake_llm, queue):
    http, run = api
    fake = install_fake_llm([{}])
    denied = await http.post(START, json=IDEA, headers={"Authorization": ""})
    assert denied.status_code == 401
    denied = await http.post(START, json=IDEA, headers=bearer_for(2))
    assert denied.status_code == 402 and denied.json()["detail"]["code"] == "SUBSCRIPTION_REQUIRED"
    for key in ("first", "second"):
        assert await BillingService().consume(1, "generation", key, success=True)
    denied = await http.post(START, json=IDEA)
    assert denied.status_code == 402 and denied.json()["detail"]["code"] == "NO_GENERATION_TOKEN"
    assert not fake.calls
    queue.assert_not_awaited()
    run.assert_not_awaited()
