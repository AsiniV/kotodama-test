"""H26. Real planner, validator and v3 builder, with only the model transport mocked."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import ir3_progression
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_progression as live
from tests.test_ir3_scene import _tree

planner = h11.planner
START = "/api/v1/generation/start-prompt"
FIXTURE = live.FIXTURE


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def renamed(path, names):
    # Rename exact IDs across definitions and references, keeping the natural-language phrases.
    data = path.read_text()
    for old, new in names.items():
        data = data.replace(json.dumps(old), json.dumps(new))
    return json.loads(data)


@pytest.fixture(params=[{}, {
    "Quay": "Base-2", "Rift": "Crater", "Bridge": "LockX", "Amber": "Seal_0", "Atelier": "Shop",
    "Shell": "Cash", "Nell": "B3", "Echo": "Boss", "Wasp": "Z9", "Key-9": "entryQuest",
}], ids=["harbor", "crater"])
def plan(request):
    return renamed(FIXTURE, request.param)


def prompt(plan):
    quests = plan["progression"]["quests"]
    steps = ". ".join(f"{q['phrase']} (ID {q['quest_id']})" for q in quests)
    return f"3D RTS и песочница. Квесты. {steps}. Финал. {plan['progression']['final']['phrase']}."


def assemble(data):
    return assemble_game_ir_v3(GamePlan3D.model_validate_json(json.dumps(data)))


async def test_four_modes_from_prompt_to_builder(planner, plan, tmp_path):
    api, calls, replies = planner
    text = prompt(plan)
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(START, json={"text_description": text})
    assert response.status_code == 200
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and text not in system["content"]
    for binding in ("progression", "requires_resource", "worker_lost", "squad combat", "workbench"):
        assert binding in system["content"]
    result = PlannedGame3D.model_validate_json(response.content)
    assert not is_web_plan(result.plan)
    assert result.plan == GamePlan3D.model_validate(plan)
    ir = parse_game_ir(result.game_ir.model_dump_json())
    assert ir == assemble(plan) and ir.progression == result.plan.progression
    assert ir.build.price.quantity == 4 and ir.ledger.exchanges[0].price[0].quantity == 3
    assert ir.progression.final.quests == ["Home"] and ir.progression.final.built == "workbench"
    assert ir.progression.final.resources[0] == plan_guard(ir)
    report = validate_game_ir(ir)
    assert report.ok and result.progression_check == report.progression
    check = report.progression
    assert check.status == "reachable" and not check.runtime_check_required and not check.dependency_ids
    assert [s.split(":")[:2] for s in check.witness if ":entered:" not in s] == [
        ["walk", "exchanged"], ["rts", "defeated"], ["combat", "defeated"], ["sandbox", "built"],
    ]
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    manifest = json.loads((project / "data/progression_3d.json").read_bytes())
    assert manifest == {"progression": ir.progression.model_dump(), "check": check.model_dump()}
    routes = json.loads((project / "data/modes_3d.json").read_bytes())["routes"][ir.start_zone_id]
    door = plan["transitions"][0]
    assert routes["walk"][door["trigger_id"]]["condition"] == door["requires_resource"]
    nodes, _ = _tree(project)
    assert nodes["HUD/Selection"]["script"] == 'ExtResource("Selection")'
    assert nodes["HUD/Construction"]["script"] == 'ExtResource("Build")'
    assert json.loads(nodes["Zone_" + ir.start_zone_id]["metadata/build_exits"]) == [door["trigger_id"]]


def plan_guard(ir):
    return next(t.condition for t in ir.mode_graph.transitions if t.source.zone_id != t.target.zone_id
                and t.source.zone_id == ir.start_zone_id)


async def test_key_behind_own_door_reports_both_ids_in_repair(planner, plan):
    api, calls, replies = planner
    cycle = deepcopy(plan)
    cycle["entities"][0]["zone_id"] = cycle["zones"][1]
    cycle["progression"]["quests"][0]["mode_id"] = "combat"
    replies.extend({"unsupported": [], "plan": data} for data in [cycle, plan])
    response = await api.post(START, json={"text_description": prompt(plan)})
    assert response.status_code == 200 and len(calls) == 2
    issue = calls[1]["messages"][-1]["content"]
    door = plan["transitions"][0]
    assert "progression.deadlock" in issue
    assert door["trigger_id"] in issue and door["requires_resource"]["resource_id"] in issue
    assert response.json()["progression_check"]["status"] == "reachable"


@pytest.mark.parametrize("shortage", ["wallet", "other_account", "larger_price", "final_stock"])
def test_insufficient_funds_or_missing_mandatory_item(plan, shortage, tmp_path):
    ir = assemble(plan)
    wallet = ir.ledger.initial[0]
    if shortage == "wallet":
        wallet.items[0].quantity -= 1
    elif shortage == "other_account":
        wallet.owner_id = ir.ledger.exchanges[0].entity_id
    elif shortage == "larger_price":
        ir.build.price.quantity += 1
    else:
        ir.progression.final.resources[0].quantity += 1
    report = validate_game_ir(ir.model_dump_json())
    assert report.error_codes == {"progression.deadlock"}
    assert report.progression.status == "deadlock" and not report.progression.runtime_check_required
    assert ir.build.price.resource_id in report.progression.dependency_ids
    with pytest.raises(ValueError, match="progression.deadlock"):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("names", [{}, {"ada": "Cook8", "wolf": "Ram", "A1": "ticket-2"}])
def test_loss_of_only_worker_cannot_be_repaired_by_reentering_rts(names):
    data = renamed(FIXTURE.with_name("squad_combat_plan_v3.json"), names)
    data["entities"] = [e for e in data["entities"] if e["entity_id"] not in ("ben", "cam")]
    order = data["ledger"]["order"]
    cook = order["worker_id"]
    data["progression"] = {
        "quests": [
            {"quest_id": "loss", "phrase": "lose the cook", "mode_id": "rts",
             "effect": {"event": "worker_lost", "source_id": cook}},
            {"quest_id": "cup", "phrase": "then cook", "mode_id": "walk", "when": {"quests": ["loss"]},
             "effect": {"event": "cooked", "source_id": order["order_id"]}},
        ],
        "final": {"phrase": "finish the cup", "quests": ["cup"]},
    }
    with pytest.raises(ValueError, match="progression.deadlock") as exc:
        assemble(data)
    assert cook in str(exc.value) and order["order_id"] in str(exc.value)
    # A ready cup can still be handed over after the cook dies, per H23.
    loss, cup = data["progression"]["quests"]
    cup.pop("when")
    loss["when"] = {"quests": ["cup"]}
    data["progression"]["final"]["resources"] = [order["payment"]]
    report = validate_game_ir(assemble(data))
    assert report.progression.status == "reachable"
    assert f"walk:served:{order['order_id']}" in report.progression.witness


@pytest.mark.parametrize("limit", ["MAX_STATES", "MAX_STEPS"])
async def test_limit_demands_worker_and_never_queues(planner, plan, monkeypatch, tmp_path, limit):
    monkeypatch.setattr(ir3_progression, limit, 1)
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(START, json={"text_description": prompt(plan)})
    assert response.status_code == 200 and len(calls) == 1
    result = PlannedGame3D.model_validate(response.json())
    check = result.progression_check
    assert check.status == "unknown" and check.runtime_check_required and not check.witness
    assert "Home" in check.dependency_ids and not is_web_plan(result.plan)
    report = validate_game_ir(result.game_ir)
    assert report.ok and "progression.runtime_check_required" in {w.code for w in report.warnings}
    project = Path(integrate_godot_project("trial", result.game_ir, workspace_path=tmp_path))
    assert json.loads((project / "data/progression_3d.json").read_bytes())["check"] == check.model_dump()


def test_real_h18_order_equipment_and_one_shot_loot():
    data = renamed(FIXTURE.with_name("rewards_plan_v3.json"), {
        "A1": "Table9", "wolf": "Moth", "fang": "Dust", "blade": "Spear", "door": "Hatch",
    })
    data["transitions"][0]["requires_resource"] = {"resource_id": "Spear", "quantity": 1}
    data["progression"] = {
        "quests": [{"quest_id": "bonus", "phrase": "upgrade", "mode_id": "walk",
                    "effect": {"event": "exchanged", "source_id": "roaster"}}],
        "final": {"phrase": "keep the dust and change", "resources": [
            {"resource_id": "Dust", "quantity": 1}, {"resource_id": "coins", "quantity": 6},
        ]},
    }
    ir = assemble(data)
    assert validate_game_ir(ir).progression.witness == [
        "walk:cooked:Table9", "walk:served:Table9", "walk:exchanged:outfit", "walk:entered:Hatch",
        "combat:defeated:Moth", "combat:entered:arch", "walk:exchanged:roaster",
    ]
    for item in ir.progression.final.resources:
        item.quantity += 1
        check = validate_game_ir(ir).progression
        assert check.status == "deadlock" and item.resource_id in check.dependency_ids
        item.quantity -= 1


def test_demolition_refunds_only_owned_benches():
    data = json.loads(FIXTURE.with_name("build_plan_v3.json").read_bytes())
    data["progression"] = {
        "quests": [{"quest_id": "trial", "phrase": "build once", "mode_id": "sandbox",
                    "effect": {"event": "built", "source_id": "workbench"}}],
        "final": {"phrase": "recover the budget", "resources": [{"resource_id": "coins", "quantity": 10}]},
    }
    ir = assemble(data)
    assert "sandbox:removed:workbench" in validate_game_ir(ir).progression.witness
    ir.progression.final.built = "workbench"
    assert validate_game_ir(ir).progression.status == "deadlock"


def test_door_guard_alone_and_repeated_exchange():
    data = json.loads(FIXTURE.with_name("ledger_plan_v3.json").read_bytes())
    data["transitions"][0]["requires_resource"] = {"resource_id": "ingot", "quantity": 2}
    ir = assemble(data)
    check = validate_game_ir(ir).progression
    assert check.witness == ["walk:exchanged:anvil"] * 2 + ["walk:entered:gate"]
    plan_guard(ir).quantity = 3
    assert validate_game_ir(ir).progression.status == "deadlock"


def test_one_shot_token_cannot_bootstrap_its_own_door():
    data = h11.proposal()["plan"]
    token = data["actions"][0]
    data["progression"] = {"final": {"phrase": "have a pass", "resources": [
        {"resource_id": token["token_id"], "quantity": 1},
    ]}}
    ir = assemble(data)
    assert validate_game_ir(ir).progression.status == "reachable"
    ir.progression.final.resources[0].quantity = 2
    assert validate_game_ir(ir).progression.status == "deadlock"
    data["entities"][0]["zone_id"] = data["transitions"][0]["target_zone_id"]
    with pytest.raises(ValueError, match="progression.deadlock") as exc:
        assemble(data)
    assert token["entity_id"] in str(exc.value) and data["transitions"][0]["trigger_id"] in str(exc.value)


@pytest.mark.parametrize("bad", ["phrase", "source", "quest", "resource", "worker", "mode", "script", "omitted"])
async def test_bad_binding_cannot_enter_plan_even_after_repair(planner, bad):
    api, calls, replies = planner
    data = json.loads(FIXTURE.read_bytes())
    text = prompt(data)
    q = data["progression"]["quests"][1]
    if bad == "phrase":
        q["phrase"] = "Never asked for this"
    elif bad == "source":
        q["effect"]["source_id"] = "fake"
    elif bad == "quest":
        q["when"]["quests"] = ["missing"]
    elif bad == "resource":
        data["transitions"][0]["requires_resource"]["resource_id"] = "lost"
    elif bad == "worker":
        q["when"]["workers_alive"] = ["Wasp"]
    elif bad == "mode":
        q["mode_id"] = "sandbox"
    elif bad == "omitted":
        del data["progression"]
    else:
        q["effect"]["script"] = "res://custom.gd"
    replies.extend([{"unsupported": [], "plan": data}] * 2)
    result = await api.post(START, json={"text_description": text})
    assert result.status_code == 502 and len(calls) == 2


async def test_quoted_final_balance_is_checked_against_real_cost(planner):
    api, calls, replies = planner
    plan = json.loads(FIXTURE.with_name("build_plan_v3.json").read_bytes())
    phrase = "осталось 6 монет"
    plan["progression"] = {"final": {"phrase": phrase, "built": "workbench"}}
    short = deepcopy(plan)
    plan["ledger"]["initial"][0]["items"][0]["quantity"] = 11
    replies.extend({"unsupported": [], "plan": data} for data in [short, plan])
    text = f"3D. Верстак стоит 5 монет. Начни с 11. Финал — {phrase}"
    result = await api.post(START, json={"text_description": text})
    assert result.status_code == 200 and len(calls) == 2
    assert "coins" in calls[1]["messages"][-1]["content"]
    assert result.json()["plan"]["progression"]["final"]["resources"] == [{"resource_id": "coins", "quantity": 6}]


def test_real_limit_does_not_prove_a_long_exchange_path_impossible():
    data = json.loads(FIXTURE.with_name("ledger_plan_v3.json").read_bytes())
    # One more coin per interaction. No truncation or assumption that repeated trades are one-shot.
    exchange = data["ledger"]["exchanges"][0]
    exchange["price"] = [{"resource_id": "coins", "quantity": 1}]
    exchange["grant"] = [{"resource_id": "coins", "quantity": 2}]
    data["transitions"][0]["requires_resource"] = {"resource_id": "coins", "quantity": 10_000}
    check = validate_game_ir(assemble(data)).progression
    assert check.explored == ir3_progression.MAX_STATES
    assert check.status == "unknown" and check.runtime_check_required
    assert {"gate", "coins"} <= set(check.dependency_ids)


def test_known_witness_at_budget_boundary_wins(monkeypatch):
    data = json.loads(FIXTURE.with_name("ledger_plan_v3.json").read_bytes())
    data["transitions"][0]["requires_resource"] = {"resource_id": "coins", "quantity": 10}
    monkeypatch.setattr(ir3_progression, "MAX_STATES", 2)
    assert validate_game_ir(assemble(data)).progression.witness == ["walk:entered:gate"]


def test_exchange_cannot_take_the_only_ready_cup():
    data = json.loads(FIXTURE.with_name("rewards_plan_v3.json").read_bytes())
    data["ledger"]["rewards"] = []
    data["ledger"]["exchanges"] = [{
        "entity_id": "outfit", "source_id": "player", "recipient_id": "player",
        "price": [{"resource_id": "tea", "quantity": 1}], "grant": [{"resource_id": "coins", "quantity": 9}],
    }]
    data["progression"] = {"final": {"phrase": "earn nine", "resources": [{"resource_id": "coins", "quantity": 9}]}}
    with pytest.raises(ValueError, match="progression.deadlock"):
        assemble(data)
    data["ledger"]["initial"][0]["items"].append({"resource_id": "tea", "quantity": 1})
    assert validate_game_ir(assemble(data)).progression.status == "reachable"


async def test_worker_replay_and_rejection_of_an_early_passage(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        manifest = json.loads((project / "data/progression_3d.json").read_bytes())
        assert manifest["check"]["status"] == "reachable"
        log.write_bytes((Path(live.__file__).parent / "artifacts/h26" / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    trace = await live.run_gate(tmp_path, tmp_path / "output")
    assert worker_socket.await_count == 2
    locked, _, opened = live.check_gate(trace)
    locked.zone = locked.state_zone = opened.zone
    with pytest.raises(AssertionError):
        live.check_gate(trace)
