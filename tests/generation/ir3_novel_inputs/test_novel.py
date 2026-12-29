"""Offline checks. HTTPX transports, local observations and the normal FastAPI entry point."""

import gzip
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from tests.generation import ir3_web_live as web
from tests.generation import test_ir3_planner as h11
from tests.generation.ir3_benchmark import corpus as h46
from tests.generation.ir3_benchmark.runner import Row
from tests.generation.ir3_benchmark.score import checkpoints
from tests.generation.prompt_benchmark import score as adventures

from . import corpus, runner

planner = h11.planner
CASES, PROBE = corpus.load()
ARCHIVE = corpus.ROOT.parents[1] / "live/artifacts/h47"


def test_separate_cohorts_and_player_inputs():
    controls = [*h46.load_cases(), *adventures.load_cases()]
    assert not {c.id for c in controls}.intersection(corpus.IDS)
    assert not {c.text for c in controls}.intersection({*(c.text for c in CASES), PROBE["text"]})
    for case in CASES:
        tape = h46.inputs(case.route).model_dump()
        assert list(tape) == ["route"]
        assert all(set(s) <= {"ticks", "action", "point", "end"} for s in tape["route"])
        assert all(min(state.wallet.values(), default=0) >= 0 for _, state in checkpoints(case))
    first, second = CASES[:2]
    assert first.text.replace("6 coins", "12 coins") == second.text and first.route == second.route
    assert [list(checkpoints(c))[-1][1].wallet["coins"] for c in CASES[:2]] == [11, 5]


@pytest.mark.parametrize("name", corpus.PINS)
def test_tampering_stops_before_start(name, tmp_path, monkeypatch):
    for path in corpus.PINS:
        raw = (corpus.ROOT / path).read_bytes()
        (tmp_path / path).write_bytes(raw + (b" " if path == name else b""))
    monkeypatch.setattr(corpus, "ROOT", tmp_path)
    with pytest.raises(ValueError, match=name):
        corpus.load()


async def test_price_binds_to_the_compiled_exchange(planner):
    api, calls, replies = planner
    worlds = []
    for case, price in zip(CASES[:2], (6, 12), strict=True):
        terms = {
            "cafe": "lodge",
            "dungeon": "ice",
            "ingredient": "sage",
            "drink": "infusion",
            "payment": 17,
            "weapon": "pick",
            "price": price,
            "enemy": "bear",
            "loot": "fang",
            "recipe": "balm",
        }
        replies.append({"unsupported": [], "cafe_loop": terms})
        response = await api.post(h11.START, json={"text_description": case.text})
        assert response.status_code == 200
        ir = response.json()["game_ir"]
        exchange = ir["ledger"]["exchanges"][0]
        assert exchange["grant"] == [{"resource_id": "pick", "quantity": 1}]
        assert exchange["price"] == [{"resource_id": "coins", "quantity": price}]
        exchange.pop("price")
        worlds.append(ir)
    assert worlds[0] == worlds[1]
    assert len(calls) == 2 and calls[0]["messages"][0] == calls[1]["messages"][0]


async def test_unavailable_mechanic_through_normal_start(planner):
    api, calls, replies = planner
    replies.append({"unsupported": ["jetpack_flight"]})
    result = await runner.negative(api, PROBE)
    assert result == {"status": 422, "code": PROBE["code"], "unsupported": ["jetpack_flight"]}
    assert calls[0]["messages"][-1] == {"role": "user", "content": PROBE["text"]}


@pytest.mark.parametrize("status, detail", [(200, {}), (422, []), (502, {}), (422, {"code": "OTHER"})])
async def test_generic_failure_is_not_an_honest_refusal(status, detail):
    api = AsyncMock()
    api.post.return_value = httpx.Response(status, json={"detail": detail})
    assert not (await runner.negative(api, PROBE))["unsupported"]
    api.post.assert_awaited_once_with(web.START, json={"text_description": PROBE["text"]}, timeout=180)


async def test_series_uses_only_the_current_text(planner, tmp_path):
    api, calls, replies = planner
    replies.extend([{"unsupported": ["other"]}] * 5 + [{"unsupported": ["flight"]}])
    result = await runner.run(api, tmp_path, "scripted", AsyncMock())
    assert result == json.loads((tmp_path / "summary.json").read_bytes())
    assert result["series"] == "scripted" and not result["price_pair_verified"]
    assert len(calls) == 6 and len(result["rows"]) == 5 and result["negative"]["passed"]
    assert all(r["error"] == "HTTP 422" and not r["cost"]["generation_debits"] for r in result["rows"])
    texts = [c.text for c in CASES] + [PROBE["text"]]
    for request, text in zip(calls, texts, strict=True):
        system, user = request["messages"]
        assert user == {"role": "user", "content": text}
        assert not any(t in system["content"] for t in texts)
        assert not any(c.negative in system["content"] or c.id in system["content"] for c in CASES)
    with pytest.raises(FileExistsError):
        await runner.run(api, tmp_path, "scripted", AsyncMock())


async def test_missing_and_timed_out_inputs_remain_failures(ownership_db, tmp_path):
    api = AsyncMock()
    api.post.side_effect = httpx.ReadTimeout("private response")
    report = await runner.run(api, tmp_path, "scripted", AsyncMock())
    assert api.post.await_count == 6 and all(row["timed_out"] for row in report["rows"])
    assert not report["negative"]["passed"] and not report["won"]
    assert "private response" not in (tmp_path / "summary.json").read_text()
    assert [r["failure"] for r in runner.summarize("scripted", [])["rows"]] == ["missing"] * 5


def archived(case, series="first"):
    raw = gzip.decompress((ARCHIVE / series / f"{case.id}.json.gz").read_bytes())
    return Row.model_validate_json(raw)


def test_same_demo_with_a_different_zip_fails_the_pair():
    a, b = map(archived, CASES[:2])
    assert runner.summarize("live", [a, b])["price_pair_verified"]
    # Falsify just the price in the second worker trace. Keep the correct IDs,
    # publication hashes, browser playback and an otherwise successful run.
    for sample in b.worker.trace.samples[7:]:
        sample.inventory["coins"] = 11
    report = runner.summarize("live", [a, b])
    assert report["rows"][1]["failure"] == "step 7: wallet"
    assert not report["price_pair_verified"]


def test_repeated_project_or_foreign_case_is_never_new():
    a, b = map(archived, CASES[:2])
    assert runner.summarize("live", [a, a])["rows"][0]["failure"] == "duplicate"
    b.project_id = a.project_id
    assert not runner.summarize("live", [a, b])["won"]
    with pytest.raises(ValueError, match="Mixed"):
        runner.summarize("scripted", [a])
    a.id = "hyb-01"
    with pytest.raises(ValueError, match="Mixed"):
        runner.summarize("live", [a])


def test_replay_first_observations_without_external_processes():
    report = json.loads((ARCHIVE / "first/summary.json").read_bytes())
    assert report["pins"] == corpus.PINS and report["series"] == "first"
    result = runner.summarize("live", [archived(c) for c in CASES])
    assert report["price_pair_verified"] == result["price_pair_verified"]
    assert report["won"] == result["won"]
    for row in report["rows"]:
        cost = row.pop("cost")
        assert cost["seconds"] == row["seconds"] > 0 and cost["model_calls"] >= 1
        assert bool(cost["zip_bytes"]) == row["built"]
    assert result["rows"] == report["rows"]


async def test_room_is_not_a_required_building(planner):
    api, calls, replies = planner
    case = h11.CASES[1]
    invalid = h11.proposal(case)
    invalid["plan"]["progression"] = {"final": {"phrase": "Walk back", "built": case.target}}
    replies.extend([invalid, h11.proposal(case)])
    response = await api.post(h11.START, json={"text_description": case.text})
    assert response.status_code == 200 and len(calls) == 2
    assert "unknown building" in calls[1]["messages"][-1]["content"]
    assert response.json()["plan"]["progression"] is None
    h11.check_plan(response, case)


async def test_missing_ledger_is_repaired_before_construction(planner):
    api, calls, replies = planner
    build = {"object_id": "workbench", "price": {"resource_id": "funds", "quantity": 3}}
    plan = {
        "start_zone_id": "base",
        "zones": ["base"],
        "entities": [],
        "actions": [],
        "transitions": [],
        "build": build,
    }
    wallet = {
        "resources": [{"resource_id": "funds", "kind": "currency"}],
        "initial": [{"owner_id": "player", "items": [{"resource_id": "funds", "quantity": 8}]}],
    }
    replies.extend([{"unsupported": [], "plan": plan}, {"unsupported": [], "plan": {**plan, "ledger": wallet}}])
    response = await api.post(h11.START, json={"text_description": "3D. Start with 8 coins. Build a workbench for 3."})
    assert response.status_code == 200 and len(calls) == 2
    assert "plan.ledger.initial" in calls[1]["messages"][-1]["content"]
    assert response.json()["game_ir"]["ledger"]["initial"] == wallet["initial"]


def test_repair_names_all_misquoted_trade_terms():
    from backend.services.hybrid_plan import check_quotes
    from tests.generation.test_ir3_hybrid_loop import CASES as WORKSHOPS
    from tests.generation.test_ir3_hybrid_loop import terms

    order = terms(WORKSHOPS[0])
    order.phrases.serve, order.phrases.buy = order.phrases.buy, order.phrases.serve
    with pytest.raises(ValueError, match=r"phrases.serve.*phrases.buy"):
        check_quotes(order)


def workshop(two_wings):
    plan = json.loads((corpus.ROOT.parents[1] / "fixtures/build_plan_v3.json").read_bytes())
    plan["entities"] = [entity for entity in plan["entities"] if entity["body"] == "trigger"]
    if two_wings:
        plan["zones"].append("bay")
        for key, source, target in [("bridge", "workshop", "bay"), ("path", "bay", "workshop")]:
            plan["entities"].append({"entity_id": key, "zone_id": source, "body": "trigger"})
            plan["transitions"].append({"trigger_id": key, "target_zone_id": target, "action": "interact"})
    return plan


@pytest.mark.parametrize("change", ["unfunded", "locked", "shortcut", "obstacle", "rts"])
def test_other_layouts_do_not_spend_a_token(change):
    from backend.schemas.agent_schemas import GamePlan3D
    from backend.services.ir3_planner import is_web_plan

    data = workshop(True)
    if change == "unfunded":
        data["build"]["price"]["quantity"] = 11
    elif change == "locked":
        data["transitions"][0]["requires_resource"] = data["build"]["price"]
    elif change == "shortcut":
        data["transitions"][1]["target_zone_id"] = "bay"
    elif change == "obstacle":
        data["entities"].append({"entity_id": "crate", "zone_id": "workshop", "body": "static"})
    else:
        data["rts"] = True
    assert not is_web_plan(GamePlan3D.model_validate(data))


@pytest.mark.parametrize("two_wings,wrong_charge", [(False, False), (True, False), (True, True)])
async def test_builder_start_and_settlement(
    ownership_db, bearer_for, prepare_generation, worker_socket, tmp_path, monkeypatch, two_wings, wrong_charge
):
    """Use a separate H24 control. Only the model transport and worker CLI are scripted."""
    import shutil
    from functools import partial
    from pathlib import Path

    from backend.main import app
    from backend.services import llm_client
    from backend.services.billing_service import BillingService
    from backend.services.godot_v3.route import REPORT
    from tests.generation.ir3_web_budget_live import download

    prepare_generation()
    await BillingService().change_plan(1, "premium", "new-workshop")
    balance = (await BillingService().get_balance(1))["generation"]
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages = []
    export = worker_socket.side_effect
    text = "3D workshop. Start with 10 coins, build a workbench for 5. Visit the yard and return."
    if two_wings:
        text += " Add a second round trip to the bay."

    def reply(request):
        assert json.loads(request.content)["messages"][-1]["content"] == text
        answer = {"unsupported": [], "plan": workshop(two_wings)}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def simulate(command, project, env, log):
        stages.append(log.name)
        if log.name == "export.log":
            return await export(command, project, env, log)
        if log.name == "import.log":
            log.write_text("scripted import")
            return 0
        frame = 453 if two_wings else 249
        raw = (ARCHIVE / f"controls/frame-{frame}.log").read_text().split(REPORT)[1]
        trace = json.loads(raw)
        if wrong_charge:
            trace["samples"][2]["inventory"]["coins"] -= 1
        scenario = json.loads(Path(command[-2]).read_bytes())
        assert scenario["max_frames"] == frame
        assert all(set(step) <= {"action", "ticks", "point", "end"} for step in scenario["route"])
        log.write_text(REPORT + json.dumps(trace))
        for index in (1, frame):
            shutil.copyfile(ARCHIVE.parent / "h10/loop/frame-1.png", Path(command[-1]) / f"frame-{index}.png")
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(reply)))
        response = await api.post(web.START, json={"text_description": text})
        pid = response.raise_for_status().json()["project_id"]
        status = await web.status(api, pid)
        remaining = (await BillingService().get_balance(1))["generation"]
        if wrong_charge:
            assert remaining == balance and status["web_export"]["status"] == "blocked"
            assert "payment mismatch" in status["error_message"] and "export.log" not in stages
        else:
            assert remaining == balance - 1 and status["web_export"]["status"] == "ready"
            assert stages == ["import.log", "bot.log", "import.log", "export.log"]
            info, _ = await download(api, pid, status["web_export"]["job_id"], tmp_path)
            assert info["zip_bytes"] and info["zip_sha256"]


def test_hud_does_not_grant_on_first_interaction():
    from tests.generation.ir3_benchmark import score, worker

    # Supply a scripted sequence of labels only. The door attempt precedes the grant.
    observation = worker.Observation.model_validate_json((ARCHIVE.parent / "h46/control/observed.json").read_bytes())
    samples = observation.trace.samples
    samples[1:1] = [samples[0].model_copy(deep=True) for _ in range(2)]
    observation.views[1:1] = observation.views[:2]
    assert score.media(CASES[2], observation)
    samples[2].hud = "Tokens: 1"
    assert not score.media(CASES[2], observation)
