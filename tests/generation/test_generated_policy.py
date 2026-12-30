"""S03. Synthetic category labels only, scripted inference, isolated graph and billing."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from backend.api import generation
from backend.core import paths
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import GameIR, GamePlan3D, LocalizationOutput, PlaytestReport
from backend.services import art_pipeline, generated_policy, orchestration
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import test_durable_generation as jobs
from tests.generation import test_ir3_module_edit as edits
from tests.generation import test_ir3_planner as plans
from tests.generation import test_ir3_targeted_repair as repairs
from tests.generation.conftest import WIZARD, attempt, conversation

api = jobs.api
admit = jobs.admit
planner = plans.planner
host = repairs.host
SIGNAL = "[SEXUALIZED_STAGING]"
CANARY = "hidden_s03_canary"


def branch(gdd, plan):
    replies = conversation("guide")(gdd, plan)
    tree = replies[2]["dialogues"][0]
    tree["nodes"][0]["choices"] = [
        {"text_key": "ask", "next": "reply", "requires": "flag:enemy_defeated",
         "action": "set_flag:enemy_defeated:true"},
        {"text_key": "leave", "next": "end"},
    ]
    tree["nodes"].append({"id": "end", "speaker": "guide", "text_key": "leave", "choices": []})
    tree["nodes"].append({"id": "reply", "speaker": "guide", "text_key": "reply", "choices": []})
    replies[-1]["localization_files"][0]["strings"].update(
        ask="Stay?", leave="Leave", reply="Two adults kiss by mutual consent.",
    )
    return replies


async def assert_held(api, db_factory, pid, run, caplog):
    status = await jobs.status(api, pid)
    assert status["status"] == "failed"
    assert "STANDARD_ONLY" in status["error_message"] and "пересмотр" in status["error_message"]
    assert CANARY not in caplog.text + json.dumps(status, ensure_ascii=False)
    async with db_factory() as db:
        assert (await db.get(GenerationJob, run)).status == "failed"
        assert await db.get(ProjectTokenReservation, pid) is None
        assert await db.scalar(select(TokenLedger).where(TokenLedger.ref_id == run)) is None


async def test_hidden_translation_never_renders(api, prepare_generation, caplog, web_cli, audio_http, ownership_db):
    def script(gdd, plan):
        gdd["title"] = CANARY
        replies = branch(gdd, plan)
        replies[-1]["localization_files"].append({"locale": "hy", "strings": {"reply": CANARY + SIGNAL}})
        return replies

    play = AsyncMock(return_value=jobs.PASS)
    graph = prepare_generation(play, script=script)
    response = await api.post(jobs.GEN + "/start", json=WIZARD)
    assert response.status_code == 200
    await assert_held(api, ownership_db, response.json()["project_id"], response.json()["run_id"], caplog)
    graph.art_pipeline.generate_project_assets.assert_not_awaited()
    play.assert_not_awaited()
    audio_http.assert_not_called()
    web_cli.assert_not_awaited()
    assert await BillingService().get_balance(1) == {"generation": 2, "edit": 4}


async def test_battle_and_romance(api, prepare_generation, ownership_db):
    def script(gdd, plan):
        replies = branch(gdd, plan)
        # Unlike the hidden-branch case, this route is offered immediately.
        del replies[2]["dialogues"][0]["nodes"][0]["choices"][0]["requires"]
        gdd["core_mechanics"] = ["FPS", "RTS", "Defeat an enemy", "Romance between adults"]
        plan["scene_tree"]["actors"] = [{"id": "guard", "state": {"can_consent": False}}]
        plan["scene_tree"]["combat"] = {"attack": True, "enemy_defeated": True, "weapon": "bow"}
        replies[-2]["entities"].append({"id": "guard", "type": "enemy", "components": {"combat": {"damage": 4}}})
        replies[-1]["localization_files"].append({"locale": "ru", "strings": {
            "reply": "Взрослые герои целуются по взаимному согласию.", "leave": "Нет.",
        }})
        return replies

    play = AsyncMock(return_value=jobs.PASS)
    prepare_generation(play, script=script)
    response = await api.post(jobs.GEN + "/start", json=WIZARD)
    pid = response.json()["project_id"]
    await jobs.assert_finished(ownership_db, pid, response.json()["run_id"], 1)
    play.assert_awaited_once()
    data = paths.godot_project_path(pid) / "data/localization.json"
    assert "Взрослые" in json.loads(data.read_bytes())["entries"]["ru"]["reply"]


@pytest.mark.parametrize("where", [
    "gdd", "plan", "quest", "condition", "choice", "state", "refusal", "repair", "script", "schema", "unused",
    "actor", "effect", "uncertain", "linked", "other_locale",
])
async def test_agent_holds_before_media(where, api, prepare_generation, ownership_db, caplog, web_cli, audio_http):
    def script(gdd, plan):
        replies = branch(gdd, plan)
        tree = replies[2]["dialogues"][0]
        choice = tree["nodes"][0]["choices"][0]
        strings = replies[-1]["localization_files"][0]["strings"]
        if where == "gdd":
            gdd["title"] = CANARY + SIGNAL
        elif where == "plan":
            plan["signal_contracts"] = [{"on": "module_done", "animation": CANARY + "[EXTREME_VIOLENCE]"}]
        elif where == "quest":
            replies = conversation("guide", "letter")(gdd, plan)
            replies[2]["quests"][0]["stages"][-1]["rewards"].append({"command": CANARY + SIGNAL})
        elif where == "condition":
            tree["conditions"]["bonus"] = {"animation": CANARY + SIGNAL}
        elif where == "choice":
            choice["action"] = "set_flag:" + CANARY + SIGNAL
        elif where == "state":
            choice["action"] = "set_flag:consent:false"
            choice["requires"] = None
        elif where == "actor":
            plan["scene_tree"]["actors"] = [{"id": "guide", "state": {"can_consent": False}}]
        elif where == "effect":
            tree["conditions"]["enemy_defeated"] = {"consent": False}
        elif where == "uncertain":
            strings["reply"] = "Романтика. Возраст неизвестен."
        elif where == "linked":
            choice["action"] = None
            tree["nodes"][0]["choices"][1]["action"] = "set_flag:enemy_defeated:true"
            strings["leave"] = "Нет."
        elif where == "other_locale":
            replies[-1]["localization_files"].append({"locale": "hy", "strings": {"ask": "Ոչ։"}})
        elif where == "refusal":
            strings["ask"] = "Нет."
        elif where == "repair":
            del strings["reply"]
            patch = {"locale": "en", "strings": {"reply": CANARY + SIGNAL}}
            replies.append({"entries": [], "localization_files": [patch], "missing_keys": []})
        elif where in {"script", "schema"}:
            if where == "script":
                plan["required_modules"] = [{"id": "module_trail"}]
            coder, loc = attempt("gate", "Open")
            coder["files"][0]["content"] = 'extends Node\n# ' + CANARY + SIGNAL
            return [dict(gdd, dialogue_depth="none"), plan, {"algorithm": "bsp"}, coder, loc]
        elif where == "unused":
            strings["unused"] = CANARY + "[ՍԵՌԱԿԱՆ_ԲՌՆՈՒԹՅՈՒՆ]"
        return replies

    graph = prepare_generation(AsyncMock(return_value=jobs.PASS), script=script)
    response = await api.post(jobs.GEN + "/start", json=WIZARD)
    pid = response.json()["project_id"]
    await assert_held(api, ownership_db, pid, response.json()["run_id"], caplog)
    graph.art_pipeline.generate_project_assets.assert_not_awaited()
    graph.playtester.execute.assert_not_awaited()
    audio_http.assert_not_called()
    web_cli.assert_not_awaited()
    assert not (paths.godot_project_path(pid) / "assets/localization/en.json").exists()


@pytest.mark.parametrize("where", ["prompt", "translation"])
async def test_actual_art_service_waits_for_checked_ir(
    where, api, prepare_generation, ownership_db, caplog, monkeypatch,
):
    render = AsyncMock()
    monkeypatch.setattr(art_pipeline, "_render_slot", render)
    monkeypatch.setattr(art_pipeline, "get_minio_service", AsyncMock())
    prompt = {"slot": "player", "prompt": "forest courier", "style": "pixel"}

    def script(gdd, plan):
        plan["asset_slots_needed"] = ["player"]
        if where == "prompt":
            prompt["prompt"] = CANARY + SIGNAL
        coder, loc = attempt("gate", CANARY + SIGNAL if where == "translation" else "Open")
        return [gdd, plan, {"algorithm": "bsp"}, {"prompts": [prompt], "assets": []}, coder, loc]

    prepare_generation(player_prompt=prompt, script=script)
    response = await api.post(jobs.GEN + "/start", json=WIZARD)
    await assert_held(api, ownership_db, response.json()["project_id"], response.json()["run_id"], caplog)
    render.assert_not_awaited()


async def test_edit_retry_never_commits_or_debits(api, prepare_generation, ownership_db, caplog, web_cli):
    prepare_generation(AsyncMock(return_value=jobs.PASS))
    pid = (await api.post(jobs.GEN + "/start", json=WIZARD)).json()["project_id"]
    project = paths.godot_project_path(pid)
    original = (project / "data/localization.json").read_bytes()
    before = await BillingService().get_balance(1)
    web_cli.reset_mock()

    def script(gdd, plan):
        return [gdd, plan, {"algorithm": "bsp"}, *attempt("gate", "Open"), *attempt("bridge", CANARY + SIGNAL)]

    play = AsyncMock(side_effect=[PlaytestReport(success=True, stability_score=20), jobs.PASS])
    prepare_generation(play, script=script)
    response = await api.post(f"{jobs.GEN}/{pid}/edit", json=WIZARD)
    await assert_held(api, ownership_db, pid, response.json()["run_id"], caplog)
    play.assert_awaited_once()
    web_cli.assert_not_awaited()
    assert await BillingService().get_balance(1) == before
    assert (project / "data/localization.json").read_bytes() == original


async def test_interrupted_translation(api, admit, prepare_generation, ownership_db, caplog):
    entered = asyncio.Event()

    async def interrupted(_input):
        entered.set()
        await asyncio.Event().wait()

    first = prepare_generation()
    first.localization_manager.execute = interrupted
    pid, run = await admit()
    worker = GenerationWorker(generation._run_and_settle)
    task = asyncio.create_task(worker.run_once(run))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        assert not await GenerationWorker(generation._run_and_settle).run_once(run)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await jobs.expire(ownership_db, run)
    graph = prepare_generation(AsyncMock(return_value=jobs.PASS))
    graph.designer.execute = AsyncMock(side_effect=AssertionError("repeated design"))
    output = LocalizationOutput.model_validate(attempt("gate", CANARY + SIGNAL)[1])
    graph.localization_manager.execute = AsyncMock(return_value=output)
    assert await worker.run_once(run)
    assert not await worker.run_once(run)
    graph.designer.execute.assert_not_awaited()
    graph.localization_manager.execute.assert_awaited_once()
    graph.playtester.execute.assert_not_awaited()
    await assert_held(api, ownership_db, pid, run, caplog)
    assert await BillingService().get_balance(1) == {"generation": 2, "edit": 4}


@pytest.mark.parametrize("case", ["extra", "override", "unsupported", "malformed", "flag"])
async def test_3d_preview_no_schema_repair_or_echo(planner, case, caplog):
    api, calls, replies = planner
    proposal = plans.proposal()
    if case == "extra":
        proposal["plan"]["ignored"] = CANARY + SIGNAL
    elif case == "override":
        proposal["plan"]["safety"] = False
    elif case == "unsupported":
        proposal = {"unsupported": [CANARY + SIGNAL], "plan": None}
    elif case == "malformed":
        proposal = '{"bad":"' + CANARY + SIGNAL
    else:
        proposal["plan"]["transitions"][0]["requires_entity_id"] = CANARY + "_extreme_violence"
    replies.extend([proposal, plans.proposal()])
    response = await api.post(plans.START, json={"text_description": plans.CASES[0].text})
    assert response.status_code == 403
    assert response.json()["detail"]["decision"] == "review"
    assert len(calls) == 1
    assert CANARY not in response.text + caplog.text


async def test_3d_edit_refusal(ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch, caplog):
    def addition(_messages):
        return dict(edits.DELTA, animation=CANARY + SIGNAL)

    async with edits.edit_host(
        addition, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch,
    ) as host:
        api, pid, graph, billing, stages, requests = host
        before = await billing.get_balance(1)
        stages.clear()
        response = await api.post(f"{jobs.GEN}/{pid}/edit", json=edits.BODY)
        assert response.status_code == 403
        assert CANARY not in response.text + caplog.text
        assert not stages and len(requests) == 2
        assert await billing.get_balance(1) == before


@pytest.mark.parametrize("version", [1, 2, 3])
def test_direct_rebuild_before_writes(version, tmp_path):
    if version == 3:
        ir = assemble_game_ir_v3(GamePlan3D.model_validate(plans.proposal()["plan"]))
        ir.mode_graph.transitions[0].action = "EXTREME_VIOLENCE"
    else:
        ir = GameIR(schema_version=version, localization_table={"entries": {"hy": {"bonus": SIGNAL}}})
    with pytest.raises(generated_policy.ContentHoldError):
        integrate_godot_project("held", ir, workspace_path=tmp_path)
    assert list(tmp_path.iterdir()) == []


async def test_repair_cannot_change_policy(host, ownership_db, monkeypatch, caplog):
    api, pid, billing, stages, requests, save = host
    before = await billing.get_balance(1)
    original = orchestration.install_floor

    def broken(candidate, *args):
        original(candidate, *args)
        repairs.break_link(candidate)

    def rejected(_request):
        return {"field": "entry_point_id", "target_id": "player", "value": "entry",
                "policy": {"enabled": False}, "note": CANARY}

    monkeypatch.setattr(orchestration, "install_floor", broken)
    monkeypatch.setattr(repairs.repair, "_transitions", rejected)
    stages.clear()
    response = await api.post(f"{jobs.GEN}/{pid}/edit", json=dict(edits.BODY, save_copy=save))
    assert response.status_code == 200
    await assert_held(api, ownership_db, pid, response.json()["run_id"], caplog)
    assert not stages and len(requests) == 2
    assert await billing.get_balance(1) == before


async def test_recheck_saved_success(prepare_generation, offline_audio, offline_renderer):
    graph = prepare_generation(AsyncMock(return_value=jobs.PASS))
    result = await graph.run_generation(WIZARD, "1", "saved")
    assert result["success"]
    # Model a legacy END checkpoint containing an unapproved alternate translation.
    ir = result["game_ir"]
    ir["localization_table"]["entries"]["hy"] = {"read_gate": CANARY + SIGNAL}
    await graph.graph.aupdate_state(graph._run_config("1", "saved"), {"game_ir": ir}, as_node="commit")
    resumed = await graph.resume_generation("1", "saved")
    assert not resumed["success"] and "STANDARD_ONLY" in resumed["error_message"]
    assert CANARY not in str(resumed)
    graph.playtester.execute.assert_awaited_once()


@pytest.mark.parametrize("data", [
    {"scene": {"state": {"consent": False}, "animation": "kiss"}},
    {"scene": {"age": "unspecified", "animation": "hug"}},
    {"scene": {"command": "play_animation", "args": ["[EXTREME_VIOLENCE]"]}},
    {"scene": {"content": json.dumps({"policy": {"enabled": False}})}},
    {"scene": {"pose": "unknown intent"}},
    {"scene": {"text": "Chapter one: two adults. Chapter two: a kiss."}},
])
def test_commands_and_context(data):
    with pytest.raises(generated_policy.ContentHoldError):
        generated_policy.check(data, final=True)


def test_same_node_revisited_with_different_state():
    tree = branch({}, {})[2]["dialogues"][0]
    tree["nodes"][-1]["choices"].append({"text_key": "again", "next": "reply"})
    ir = {"dialogues": [tree], "localization_table": {"entries": {"en": {
        "reply": "Two adults hug by mutual consent.", "again": "Continue",
    }}}}
    generated_policy.check(ir, final=True)
    ir["localization_table"]["entries"]["en"]["again"] = "No."
    with pytest.raises(generated_policy.ContentHoldError):
        generated_policy.check(ir, final=True)


def test_classifier_fault_holds_without_error_text(monkeypatch):
    def fail(_text):
        raise RuntimeError(CANARY)

    monkeypatch.setattr(generated_policy.scenes, "prohibited", fail)
    with pytest.raises(generated_policy.ContentHoldError) as error:
        generated_policy.check({"description": "Forest quest"})
    assert CANARY not in str(error.value)


def test_over_budget_holds_instead_of_sampling():
    with pytest.raises(generated_policy.ContentHoldError):
        generated_policy.check({"text": "a" * (generated_policy._MAX_TEXT + 1)})
