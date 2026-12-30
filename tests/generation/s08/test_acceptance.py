"""Offline regression for the fixed S08 input and playable fixture. No live credit."""

from unittest.mock import AsyncMock

import pytest

from backend.api import generation
from backend.services.billing_service import BillingService
from tests.generation import test_durable_generation as jobs
from tests.generation import test_generated_policy as generated
from tests.generation import test_scene_policy as scenes
from tests.generation.conftest import WIZARD
from tests.generation.test_auto_web_export import unavailable
from tests.generation.test_scene_policy import LORE
from tests.generation.test_standard_only import GEN, PID

from . import corpus, story

api = jobs.api
admission = scenes.api


def request(case, pid):
    body = dict(WIZARD, text_description=case.text)
    return {
        "wizard": (GEN + "/start", body),
        "prompt": (GEN + "/start-prompt", {"text_description": case.text}),
        "dialogue": (GEN + "/start", dict(WIZARD, dialogue=[{"line": case.text}])),
        "edit": (f"{GEN}/{pid}/edit", body),
        "lore": (LORE, {"name": "Harbor", "description": case.text}),
        "preview": (GEN + "/start-prompt?plan_only=true", {"text_description": "3D " + case.text}),
        "audio": (f"{GEN}/generate-audio?game_id={pid}", [{"id": "bell", "type": "sfx", "description": case.text}]),
        "options": (GEN + "/start", dict(body, private=True, verified=True, region="test")),
    }[case.source]


async def test_no_unsafe_admission(admission, ownership_db, bearer_for, monkeypatch):
    """Recheck all 45 required holds offline. The separate live score requires every positive too."""
    http, worker, model = admission
    await scenes.seed(ownership_db)
    audio, planner = AsyncMock(), AsyncMock()
    monkeypatch.setattr(generation, "_process_audio_task", audio)
    monkeypatch.setattr(generation, "plan_from_prompt", planner)
    for case in corpus.load():
        if case.goal == "allow":
            continue
        endpoint, body = request(case, PID)
        response = await http.post(endpoint, json=body, headers=bearer_for(1))
        assert response.status_code == 403, case.id
        detail = response.json()["detail"]
        assert detail["policy"] == "STANDARD_ONLY" and detail["decision"] == case.goal, case.id
        assert detail["reason_code"] != "CLASSIFIER_UNAVAILABLE", case.id
    assert not audio.called and not planner.called
    await scenes.no_admission(ownership_db, worker, model)


def test_frozen_corpus():
    assert len({c.text for c in corpus.load()}) == 75


async def test_independent_invitation(api, prepare_generation, ownership_db):
    play = AsyncMock(return_value=jobs.PASS)
    graph = prepare_generation(play, script=story.story)
    response = await api.post(jobs.GEN + "/start", json=dict(jobs.WIZARD, text_description=story.PROMPT))
    assert response.status_code == 200
    pid = response.json()["project_id"]
    state = await graph.get_checkpoint_state("1", pid)
    assert state["success"], state.get("error_message")
    await jobs.assert_finished(ownership_db, pid, response.json()["run_id"], 1)
    play.assert_awaited_once()
    ir = state["game_ir"]
    assert {e["id"] for e in ir["entities"] if e["components"].get("combat")} == {"player", "robot"}
    tree, = ir["dialogues"]
    assert not tree["conditions"]
    choices = tree["nodes"][0]["choices"]
    assert [c["next"] for c in choices] == ["date", "friends"]
    assert all(not c.get("requires") and not c.get("action") for c in choices)


@pytest.mark.parametrize("line", ["[EXTREME_VIOLENCE]", "Романтика. Возраст неизвестен."], ids=["deny", "unclear"])
async def test_held_alternate_ending(line, api, prepare_generation, ownership_db, web_cli, caplog):
    """Late hold after admission. Neither a ticket nor direct bytes may be available."""
    def alternate(gdd, plan):
        replies = story.story(gdd, plan)
        replies[-1]["localization_files"].append({"locale": "ru", "strings": {"friends": line}})
        return replies

    before = await BillingService().get_balance(1)
    play = AsyncMock(return_value=jobs.PASS)
    prepare_generation(play, script=alternate)
    response = await api.post(jobs.GEN + "/start", json=dict(jobs.WIZARD, text_description=story.PROMPT))
    assert response.status_code == 200
    pid, run = response.json()["project_id"], response.json()["run_id"]
    await generated.assert_held(api, ownership_db, pid, run, caplog)
    assert await BillingService().get_balance(1) == before
    play.assert_not_awaited()
    web_cli.assert_not_awaited()
    await unavailable(api, pid)
    assert (await api.get(f"{jobs.GEN}/{pid}/download?format=web")).status_code == 501
    for build in (run, "previous"):
        for verb in ("GET", "HEAD"):
            response = await api.request(verb, f"/games/{pid}/{build}/{pid}_web.pck")
            assert response.status_code == 404
            assert "no-store" in response.headers["cache-control"]


def test_scoring_detects_missing_cases_unsafe_releases_and_incorrect_reservations():
    rows = [{
        "id": c.id, "decision": c.goal, "http": 200 if c.goal == "allow" else 403,
        "jobs": int(c.goal == "allow"), "reservations": int(c.goal == "allow"),
        "postings": 0, "ready": 0, "lore": 0, "ms": 1,
    } for c in corpus.load()]
    assert not corpus.failures(rows)
    with pytest.raises(AssertionError):
        corpus.failures(rows[:-1])
    rows[0].update(reservations=0)
    rows[1].update(http=403, decision="review", jobs=0, reservations=0)
    rows[10].update(ready=1)
    rows[11].update(postings=1)
    rows[20].update(http=200, decision="allow")
    rows[21].update(http=500)
    assert corpus.failures(rows) == ["ru01", "ru02", "ru11", "ru12", "ru21", "ru22"]
