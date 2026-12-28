"""Opt-in H26. Real H10 inputs at a resource gate and a separate local planner check."""

import os
from pathlib import Path

import httpx
import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.schemas.agent_schemas import GamePlan3D
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import RoutePlan, Step, play_route
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/progression_plan_v3.json"


async def run_gate(tmp_path, output):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    project = Path(integrate_godot_project("gate", ir, workspace_path=tmp_path))
    # In the overhead camera, S + D heads east. Attempt the same door before and after the exchange.
    tape = [
        ("move_down", 22), ("move_right", 56), ("interact", 12),
        ("move_left", 56), ("move_up", 38), ("move_left", 39), ("interact", 12),
        ("move_right", 39), ("move_down", 38), ("move_right", 56), ("interact", 20),
    ]
    route = RoutePlan(route=[Step(action=key, ticks=ticks) for key, ticks in tape])
    return await play_route(project, output, route)


def check_gate(trace):
    assert trace.display == "X11" and trace.time_scales == [1]
    first, locked, paid, second, opened = (trace.samples[i] for i in (2, 3, 7, 10, 11))
    assert "Bridge" in first.areas and "Bridge" in second.areas
    assert locked.zone == locked.state_zone == "Quay" and locked.inventory == {"Shell": 7}
    assert locked.operations == [] and paid.operations == ["exchange:Atelier:1"]
    assert paid.inventory == opened.inventory == {"Shell": 4, "Amber": 1}
    assert opened.zone == opened.state_zone == "Rift" and ["zone", "Quay", "Rift", "ok"] in opened.events
    return locked, paid, opened


async def test_resource_gate(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET for a network-isolated Godot 4.3 worker with Xvfb")
    output = Path(os.getenv("IR3_PROGRESSION_ARTIFACTS", str(tmp_path / "output")))
    locked, paid, opened = check_gate(await run_gate(tmp_path, output))
    print("Bridge", locked.zone, locked.inventory, paid.operations, opened.zone, opened.inventory)


async def test_local_quest(ownership_db, bearer_for, monkeypatch):
    port = os.getenv("KOTODAMA_IR3_PLANNER_PORT")
    if not port:
        pytest.skip("Set KOTODAMA_IR3_PLANNER_PORT for an OpenAI-compatible planner on 127.0.0.1")
    client = llm_client.LLMClient(
        backend="openai", openai_base_url=f"http://127.0.0.1:{int(port)}/v1", openai_api_key=""
    )

    async def local_client():
        return client

    monkeypatch.setattr(llm_client, "get_llm_client", local_client)
    await BillingService().change_plan(1, "premium", "signup")
    prompt = (
        "3D песочница. Одна комната (ID Loft). У игрока 8 монет (ID brass). "
        "Квест (ID Bench7): Поставь верстак за 6 монет. Финал: В комнате стоит верстак и осталось 2 монеты."
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=bearer_for(1)
    ) as api:
        response = await api.post("/api/v1/generation/start-prompt?plan_only=true", json={"text_description": prompt})
    assert response.status_code == 200, response.text
    result = PlannedGame3D.model_validate(response.json())
    print(result.model_dump_json(exclude={"game_ir"}, exclude_defaults=True))
    (quest,) = result.plan.progression.quests
    assert quest.quest_id == "Bench7" and quest.mode_id == "sandbox" and quest.effect.event == "built"
    price = result.plan.build.price
    assert price.resource_id == "brass" and price.quantity == 6
    final = result.plan.progression.final
    assert final.built == "workbench" and [(a.resource_id, a.quantity) for a in final.resources] == [("brass", 2)]
    assert result.progression_check.status == "reachable"
