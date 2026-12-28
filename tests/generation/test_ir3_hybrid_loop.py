"""H27 offline. The provider and worker transports replay local data only."""

import json
import shutil
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.main import app
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import GamePlan3D, HybridLoop3D
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.godot_v3 import hybrid_loop, round_trip
from backend.services.godot_v3.route import DRIVER, read_trace
from backend.services.hybrid_plan import expand_hybrid
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import ir3_hybrid_loop_live as live
from tests.generation import ir3_web_live as web
from tests.generation import test_ir3_planner as h11

planner = h11.planner
EVIDENCE = Path(__file__).parents[1] / "live/artifacts/h27"
CASES = live.CASES


def terms(case):
    sentences = case["text"].split(". ")
    return HybridLoop3D(
        **{key: case[key] for key in ("cook", "ingredient", "weapon", "enemy", "loot", "price", "drop", "cost")},
        payment=case["paid"],
        phrases={
            "serve": sentences[2],
            "buy": sentences[3],
            "duel": sentences[4],
            "defend": sentences[6],
            "build": sentences[7],
            "wallet": sentences[9],
        },
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
async def test_goal_preview(planner, case):
    api, calls, replies = planner
    replies.append({"unsupported": [], "hybrid_loop": terms(case).model_dump()})
    result = await api.post(h11.START, json={"text_description": case["text"]})
    assert result.status_code == 200 and len(calls) == 1, result.text
    data = result.json()
    assert data["text_description"] == case["text"]
    assert data["progression_check"]["status"] == "reachable"
    plan = GamePlan3D.model_validate(data["plan"])
    assert plan == expand_hybrid(terms(case)) and is_web_plan(plan)
    assert {m["mode_id"] for m in data["game_ir"]["mode_graph"]["modes"]} == {"walk", "combat", "rts", "sandbox"}
    plan.build.requires_defeat = None
    assert not is_web_plan(plan)


@pytest.mark.parametrize(
    "change",
    [
        {"price": 5},
        {"payment": 5},
        {"cost": 1},
        {"drop": 4},
        {"ingredient": "water"},
        {"cook": "worker_a"},
        {"weapon": "../attack.gd"},
        {"code": "pass"},
        {"drop": True},
    ],
)
async def test_bad_reply_never_queues(planner, change):
    api, calls, replies = planner
    case = CASES[0]
    replies.extend([{"unsupported": [], "hybrid_loop": {**terms(case).model_dump(), **change}}] * 2)
    result = await api.post(web.START, json={"text_description": case["text"]})
    assert result.status_code == 502 and len(calls) == 2


def test_wrong_defense_and_unfunded_bench():
    ir = assemble_game_ir_v3(expand_hybrid(terms(CASES[0])))
    ir.build.requires_defeat = "guard"
    assert "build.defense" in validate_game_ir(ir).render()
    ir.build.requires_defeat = "raider"
    ir.build.price.quantity = 4
    report = validate_game_ir(ir)
    assert not report.ok and report.progression.status == "deadlock"


@pytest.mark.parametrize("name", ["lighthouse", "harbor", "absent_worker"])
async def test_admission_through_published_web(
    name, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch
):
    case = CASES[int(name == "harbor")]
    c = terms(case)
    evidence = EVIDENCE / case["name"] / "worker"
    graph = prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages, requests = [], []
    export = worker_socket.side_effect

    def respond(request):
        requests.append(json.loads(request.content)["messages"][-1]["content"])
        reply = json.dumps({"unsupported": [], "hybrid_loop": c.model_dump()})
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    async def simulate(command, project, env, log):
        stages.append(log.name)
        bot = project / "scripts/bot_player/bot_player.gd"
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["order"]["worker_id"] == case["cook"]
        assert seed["entities"]["player"]["inventory"] == {case["ingredient"]: 1, "water": 1}
        assert seed["build"]["price"] == {case["loot"]: case["cost"]}
        assert seed["build"]["requires_defeat"] == "raider"
        if log.name == "export.log":
            assert not bot.exists()
            return await export(command, project, env, log)
        shutil.copyfile(evidence / log.name, log)
        if log.name == "bot.log":
            assert bot.read_bytes() == DRIVER.read_bytes()
            route = hybrid_loop.inputs()
            assert json.loads(Path(command[-2]).read_bytes()) == {
                **route.model_dump(mode="json"),
                "max_frames": route.max_frames,
            }
            for png in evidence.glob("*.png"):
                shutil.copyfile(png, Path(command[-1]) / png.name)
            if name == "absent_worker":
                # Keep the victory and final wallet. One of the three never reached the gate.
                head, report = log.read_text().split("Route3D:report ")
                data = json.loads(report)
                data["samples"][21]["economy"]["bodies"]["worker_a"] = [-2, 0, -3.4]
                log.write_text(head + "Route3D:report " + json.dumps(data) + "\n")
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        with monkeypatch.context() as patch:
            patch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
            start = await api.post(web.START, json={"text_description": case["text"]})
        assert start.status_code == 200 and requests == [case["text"]], start.text
        pid = start.json()["project_id"]
        result = await web.status(api, pid)
        graph.art_pipeline.generate_project_assets.assert_not_awaited()
        async with ownership_db() as db:
            job = await db.get(GenerationJob, pid)
            assert job.wizard["text_description"] == case["text"]
            assert GamePlan3D.model_validate(job.wizard["plan"]) == expand_hybrid(c)
            assert await db.get(ProjectTokenReservation, pid) is None
            if name == "absent_worker":
                assert stages == ["import.log", "bot.log"]
                assert "workers at gate" in result["error_message"] and result["web_export"]["status"] == "blocked"
                assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
                await web.unavailable(api, pid)
                return
        assert stages == ["import.log", "bot.log", "import.log", "export.log"], result
        await web.assert_finished(ownership_db, pid, pid, 1)
        assert (await api.post(f"{web.GEN}/{pid}/preview")).status_code == 200
        assert (await api.get(f"{web.GEN}/{pid}/download?format=web")).status_code == 200
        live.check_web(case, json.loads((evidence.parent / "trace.json").read_bytes()))


@pytest.mark.parametrize(
    "issue", ["duplicate", "identity", "early", "selection", "gate", "battle", "placement", "work"]
)
def test_worker_rejects_bad_route(issue):
    case = CASES[0]
    trace = read_trace(EVIDENCE / case["name"] / "worker", hybrid_loop.inputs())
    samples = trace.samples
    if issue == "duplicate":
        samples[6].inventory["coins"] *= 2
    elif issue == "identity":
        samples[15].workshop.cook = "Lina"
    elif issue == "early":
        samples[17].workshop.mode = "sandbox"
    elif issue == "selection":
        samples[20].workshop.selected.pop()
    elif issue == "gate":
        bodies = samples[21].economy.bodies
        bodies["worker_a"] = bodies["worker_b"]
    elif issue == "battle":
        samples[22].events.clear()
    elif issue == "placement":
        samples[33].workshop.benches.clear()
    else:
        samples[34].workshop.working = False
    with pytest.raises(ValueError):
        round_trip.verify(expand_hybrid(terms(case)), trace)


@pytest.mark.parametrize("issue", ["balance", "identity", "reopen", "duplicate", "blocked", "gate"])
def test_independent_web_expectations(issue):
    case = CASES[0]
    trace = json.loads((EVIDENCE / case["name"] / "trace.json").read_bytes())
    states = trace["samples"]
    if issue == "balance":
        states["serve"]["wallet"]["coins"] += 1
    elif issue == "identity":
        states["repel"]["cook"] = "Lina"
    elif issue == "reopen":
        trace["starts"][-1] = "new"
    elif issue == "duplicate":
        ops = states["reopen"]["operations"]
        ops["extra"] = next(v for v in ops.values() if v["action"] == "build")
    elif issue == "blocked":
        states["cross_entrance"]["zone"] = "cafe"
    else:
        states["move_to_gate"]["positions"]["worker_b"] = [0, 0, 0]
    with pytest.raises(AssertionError):
        live.check_web(case, trace)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_profile_samples_and_published_plan(case):
    """Check the timing arithmetic and original model bindings independently of the mocked response."""
    folder = EVIDENCE / case["name"]
    trace = json.loads((folder / "trace.json").read_bytes())
    samples = json.loads((folder / "intervals.json").read_bytes())
    assert len(samples) == trace["frames"] >= 100
    assert min(samples) > 0
    assert sorted(samples)[(95 * len(samples) + 99) // 100 - 1] == pytest.approx(trace["raf_p95_ms"], abs=0.01)
    assert trace["first_control_ms"] > 0 and trace["generation_s"] > 0 and trace["zip_bytes"] > 0
    assert len(bytes.fromhex(trace["zip_sha256"])) == 32
    plan = GamePlan3D.model_validate_json((folder / "plan.json").read_bytes())
    assert is_web_plan(plan)
    assert all(step.phrase in case["text"] for step in [*plan.progression.quests, plan.progression.final])
    # The model can choose quote boundaries but cannot change the resources, actors or amounts.
    expected = expand_hybrid(terms(case))
    for target, source in zip(
        [*expected.progression.quests, expected.progression.final],
        [*plan.progression.quests, plan.progression.final],
        strict=True,
    ):
        target.phrase = source.phrase
    assert plan == expected
