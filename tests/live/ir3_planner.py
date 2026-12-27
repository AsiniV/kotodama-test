"""H11. Opt in with the port of a local OpenAI-compatible model. No generation worker needed."""

import json
import os
from dataclasses import dataclass

import httpx
import pytest

from backend.main import app
from backend.schemas.agent_schemas import GameIRV3, parse_game_ir
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.ir_validator import validate_game_ir

START = "/api/v1/generation/start-prompt?plan_only=true"
UNSUPPORTED = "Сделай 3D-игру с полётами на драконе и воздушным боем."


@dataclass(frozen=True)
class Case:
    text: str
    start: str
    target: str
    owner: str
    token: str
    door: str
    back: str


CASES = [
    Case(
        "  Сделай 3D-игру. Начни в кафе (ID cafe). У стойки (ID Desk-7) по E один раз получи жетон "
        "(ID pass_1). Только после этого пройди через дверь (ID hatch) в подвал (ID cellar).\n"
        "Вернись по лестнице (ID stairs).  ",
        "cafe",
        "cellar",
        "Desk-7",
        "pass_1",
        "hatch",
        "stairs",
    ),
    Case(
        "A 3D walking game. Start in the museum (ID lobby). Use the kiosk (ID Kiosk42) once for a ticket "
        "(ID Ticket-A). The lift (ID lift) to the gallery (ID gallery) needs that ticket. "
        "Walk back through the arch (ID arch).",
        "lobby",
        "gallery",
        "Kiosk42",
        "Ticket-A",
        "lift",
        "arch",
    ),
    Case(
        "Хочу трёхмерную игру. Сначала вокзал (ID station), потом платформа (ID platform). "
        "Турникет (ID Turnstile) пропустит на платформу только после получения пропуска (ID rail_card) "
        "у автомата (ID vending_3). Пропуск выдаётся однократно по E. Назад на вокзал ведёт калитка (ID exit_2).",
        "station",
        "platform",
        "vending_3",
        "rail_card",
        "Turnstile",
        "exit_2",
    ),
]


def check_plan(response: httpx.Response, case: Case) -> GameIRV3:
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "planned" and data["text_description"] == case.text
    assert "project_id" not in data and "run_id" not in data
    ir = parse_game_ir(data["game_ir"])
    assert isinstance(ir, GameIRV3) and validate_game_ir(ir).ok
    assert ir.start_zone_id == case.start and {z.zone_id for z in ir.zones} == {case.start, case.target}
    entities = {e.entity_id: e for e in ir.entities}
    assert entities[case.owner].zone_id == case.start
    rule = entities[case.owner].components.interactable
    assert rule and rule.action == "grant_token" and rule.token_id == case.token and rule.one_shot
    routes = {edge.trigger_id: edge for edge in ir.mode_graph.transitions}
    assert set(routes) == {case.door, case.back}
    for trigger, source, target in [(case.door, case.start, case.target), (case.back, case.target, case.start)]:
        edge = routes[trigger]
        assert edge.action == "interact" and entities[trigger].components.body == "trigger"
        assert edge.source.zone_id == entities[trigger].zone_id == source
        assert edge.target.zone_id == entities[edge.entry_point_id].zone_id == target
    assert routes[case.door].condition.flag == case.owner and routes[case.back].condition is True
    return ir


async def test_live_local_planner(ownership_db, bearer_for, monkeypatch):
    port = os.getenv("KOTODAMA_IR3_PLANNER_PORT")
    if not port:
        pytest.skip("Set KOTODAMA_IR3_PLANNER_PORT for an OpenAI-compatible model on 127.0.0.1")
    client = llm_client.LLMClient(
        backend="openai",
        openai_base_url=f"http://127.0.0.1:{int(port)}/v1",
        openai_api_key="",
    )

    async def local_client():
        return client

    monkeypatch.setattr(llm_client, "get_llm_client", local_client)
    await BillingService().change_plan(1, "premium", "signup")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=bearer_for(1)
    ) as api:
        plans = []
        for case in [*CASES, CASES[0]]:
            response = await api.post(START, json={"text_description": case.text})
            plans.append(check_plan(response, case))
            print(json.dumps(response.json()["plan"]))
        assert plans[0] == plans[-1]
        response = await api.post(START, json={"text_description": UNSUPPORTED})
        assert response.status_code == 422 and response.json()["detail"]["code"] == "UNSUPPORTED_3D_MECHANIC"
        print(json.dumps(response.json()["detail"]))
        assert (await BillingService().get_balance(1))["generation"] == 2
