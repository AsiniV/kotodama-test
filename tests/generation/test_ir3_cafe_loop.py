"""H20. Real prompt admission and worker protocol, scripted local transports."""

import json
import math
import shutil
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.main import app
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import CafeLoop3D, GamePlan3D
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.cafe_plan import expand_cafe
from backend.services.godot_v3 import cafe_loop, round_trip
from backend.services.godot_v3.route import DRIVER, read_trace
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.web_build import source_root
from tests.generation import ir3_cafe_loop_live as live
from tests.generation import test_ir3_planner as h11
from tests.generation.ir3_web_live import GEN, START, assert_finished, status, unavailable

planner = h11.planner
FIXTURES = Path(__file__).parents[1] / "fixtures"
CASES = live.CASES
EVIDENCE = FIXTURES.parent / "live/artifacts/h20"


def recorded(case):
    return json.loads((EVIDENCE / case["name"] / "trace.json").read_bytes())


def coffee():
    return CafeLoop3D.model_validate(recorded(CASES[0])["terms"])


async def test_repair_rejected_cafe_plan(planner):
    """The original Qwen reply offered a token on the ladder and equipped the crystal."""
    api, calls, replies = planner
    rejected = json.loads((FIXTURES / "cafe_loop_rejected_v3.json").read_bytes())
    replies.extend(
        [
            rejected,
            {
                "unsupported": [],
                "cafe_loop": {
                    "cafe": "cafe",
                    "dungeon": "cellar",
                    "ingredient": "beans",
                    "drink": "coffee",
                    "payment": 6,
                    "weapon": "blade",
                    "price": 4,
                    "enemy": "guard",
                    "loot": "crystal",
                    "recipe": "mocha",
                },
            },
        ]
    )
    text = CASES[0]["text"]
    result = await api.post(h11.START, json={"text_description": text})
    assert result.status_code == 200 and len(calls) == 2, result.text
    assert "cafe_loop" in calls[0]["messages"][0]["content"]
    assert calls[0]["messages"][1]["content"] == text
    plan = result.json()["plan"]
    assert not plan["actions"] and len(plan["transitions"]) == 2
    assert [r["then"]["command"] for r in plan["ledger"]["rewards"]] == ["equip", "grant", "unlock"]


def test_hatch_and_stairs_are_aligned_with_overhead_input():
    """A 3 m D press used to miss the hatch by 1.12 m along Z."""
    plan = expand_cafe(coffee())
    ir = assemble_game_ir_v3(plan)
    for name, distance in [("hatch", 3), ("stairs", -3)]:
        pos = next(e.transform.position for e in ir.entities if e.entity_id == name)
        yaw = math.radians(22)
        assert (pos.x, pos.z) == pytest.approx((distance * math.cos(yaw), -distance * math.sin(yaw)))


@pytest.mark.parametrize(
    "change",
    [
        {"price": 0},
        {"payment": False},
        {"price": 7},
        {"ingredient": "coins"},
        {"recipe": "coffee"},
        {"weapon": "../script.gd"},
        {"code": "pass"},
    ],
)
async def test_invalid_terms_never_queue(change, planner):
    api, calls, replies = planner
    replies.extend([{"unsupported": [], "cafe_loop": {**coffee().model_dump(), **change}}] * 2)
    result = await api.post(START, json={"text_description": CASES[0]["text"]})
    assert result.status_code == 502 and len(calls) == 2


def test_only_full_profile_is_playable():
    plan = expand_cafe(coffee())
    assert is_web_plan(plan)
    plan.ledger.rewards.pop()
    assert not is_web_plan(plan)


@pytest.mark.parametrize("name", ["coffee", "tea", "missing_drop"])
async def test_start_prompt_through_publication(
    name, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch
):
    case = CASES[int(name == "tea")]
    answer = {"unsupported": [], "cafe_loop": recorded(case)["terms"]}
    c = CafeLoop3D.model_validate(answer["cafe_loop"])
    live.check_terms(case, c)
    graph = prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages, requests = [], []
    export = worker_socket.side_effect
    evidence = EVIDENCE / name / "worker"

    def respond(request):
        requests.append(json.loads(request.content)["messages"][-1]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def simulate(command, project, env, log):
        stages.append(log.name)
        bot = project / "scripts/bot_player/bot_player.gd"
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["entities"]["player"]["inventory"] == {c.ingredient: 1}
        assert seed["order"]["payment"] == {"coins": case["paid"]}
        assert seed["entities"]["shop"]["exchange"]["price"] == {"coins": case["price"]}
        assert seed["entities"]["menu"]["exchange"]["recipe_id"] == c.recipe
        if log.name == "export.log":
            assert not bot.exists()
            return await export(command, project, env, log)
        if log.name == "bot.log":
            assert bot.read_bytes() == DRIVER.read_bytes()
            route = cafe_loop.inputs()
            assert json.loads(Path(command[-2]).read_bytes()) == {**route.model_dump(), "max_frames": route.max_frames}
            for png in evidence.glob("*.png"):
                shutil.copyfile(png, Path(command[-1]) / png.name)
        shutil.copyfile(evidence / log.name, log)
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        with monkeypatch.context() as patch:
            patch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
            start = await api.post(START, json={"text_description": case["text"]})
        assert start.status_code == 200 and requests == [case["text"]]
        pid = start.json()["project_id"]
        result = await status(api, pid)
        graph.art_pipeline.generate_project_assets.assert_not_awaited()
        async with ownership_db() as db:
            job = await db.get(GenerationJob, pid)
            assert job.wizard["text_description"] == case["text"]
            assert GamePlan3D.model_validate(job.wizard["plan"]) == expand_cafe(c)
            assert await db.get(ProjectTokenReservation, pid) is None
            if name == "missing_drop":
                assert stages == ["import.log", "bot.log"]
                assert "loot journal" in result["error_message"] and result["web_export"]["status"] == "blocked"
                assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
                assert not source_root(pid).exists()
                await unavailable(api, pid)
                live.check_no_drop(read_trace(evidence, cafe_loop.inputs()), c)
                return
        assert stages == ["import.log", "bot.log", "import.log", "export.log"], result
        await assert_finished(ownership_db, pid, pid, 1)
        assert result["result"]["rooms_visited"] == [c.cafe, c.dungeon, c.cafe]
        assert (await api.post(f"{GEN}/{pid}/preview")).status_code == 200
        live.check_web(case, recorded(case))


def test_coincident_door_and_enemy_do_not_launch_actor():
    terms = coffee()
    with pytest.raises(AssertionError):
        live.check_landing(read_trace(EVIDENCE / "landing-before", live.LANDING), terms)
    live.check_landing(read_trace(EVIDENCE / "coffee/landing", live.LANDING), terms)


def test_same_swing_without_purchase_is_not_lethal():
    live.check_control(read_trace(EVIDENCE / "coffee/unarmed", cafe_loop.inputs(buy=False)), coffee())


@pytest.mark.parametrize("problem", ["early", "paid", "weapon", "hit", "cause", "gate", "use", "retry"])
def test_worker_rejects_broken_economy(problem):
    c = coffee()
    trace = read_trace(EVIDENCE / "coffee/worker", cafe_loop.inputs())
    s = trace.samples
    if problem == "early":
        s[0].inventory["coins"] = 1
    elif problem == "paid":
        s[5].inventory["coins"] = 5
    elif problem == "weapon":
        s[7].economy.damage = 2
    elif problem == "hit":
        s[11].events[0][3] = "2"
    elif problem == "cause":
        s[11].economy.causes["reward:learn"] = "reward:arm"
    elif problem == "gate":
        s[13].hud = s[7].hud
    elif problem == "use":
        s[16].inventory[c.loot] = 1
    else:
        s[17].inventory[c.recipe] = 2
    with pytest.raises(ValueError):
        round_trip.verify(expand_cafe(c), trace)


@pytest.mark.parametrize("stage", ["restored_loot", "restored_cafe", "restored_product"])
def test_reloaded_snapshots_must_preserve_reward_cause(stage):
    trace = recorded(CASES[0])
    trace["samples"][stage]["applied_operations"]["reward:learn"]["cause"] = "defeat:guard"
    with pytest.raises(AssertionError):
        live.check_web(CASES[0], trace)


async def test_token_request_keeps_the_original_catalog(planner):
    """The compact cafe example made the local model mirror the H12 museum incorrectly."""
    from dataclasses import replace

    from tests.generation.ir3_web_live import MUSEUM

    api, calls, replies = planner
    answer = h11.proposal(replace(h11.CASES[1], start="museum"))
    answer["plan"]["counter_side"] = "right"
    replies.append(answer)
    response = await api.post(h11.START, json={"text_description": MUSEUM})
    assert response.json()["plan"]["counter_side"] == "right"
    assert "cafe_loop" not in calls[0]["messages"][0]["content"]
