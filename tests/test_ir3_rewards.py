"""H18 offline. Real prompt endpoint and v3 builder, mocked model transport and worker process."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_rewards as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h18"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


@pytest.fixture
def world(plan):
    return assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()


async def test_prompt_to_rewards_and_bound_stores(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D кафе. Купи клинок (ID blade) на выручку, победи волка (ID wolf) и открой улучшение (ID improve)."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and "ledger.rewards" in system["content"]
    assert "damage_bonus" in json.dumps(request["response_format"]["json_schema"])
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(compiled)
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["order"]["worker_id"] == "worker" and seed["entities"]["wolf"]["brain"] == "enemy"
    assert seed["entities"]["outfit"]["exchange"]["requires"] == "order:A1:served"
    assert seed["entities"]["roaster"]["exchange"]["requires"] == "reward:improve"
    assert seed["rewards"] == {
        "exchanged:outfit": [{"rule_id": "arm", "command": "equip", "item_id": "blade", "damage_bonus": 4}],
        "defeated:wolf": [{"rule_id": "drop", "command": "grant", "resource_id": "fang", "quantity": 1}],
        "granted:fang": [{"rule_id": "improve", "command": "unlock", "exchange_id": "roaster"}],
    }
    for scene, prefix in (("room_3d", "Zone_cafe/"), ("zone_cafe", "")):
        nodes, _ = _tree(project, f"scenes/{scene}.tscn")
        for store in ("outfit", "roaster"):
            assert nodes[f"{prefix}Entity_{store}/Interactable"]["action"] == '"exchange"'


@pytest.mark.parametrize(
    ("field", "patch"),
    [
        ("when", {"event": "level_loaded"}),
        ("when", {"source_id": "guest"}),
        ("then", {"command": "call"}),
        ("then", {"script": "res://custom.gd"}),
        ("then", {"resource_id": "undeclared"}),
        ("then", {"operation_id": "forged"}),
    ],
)
async def test_prompt_rejects_bad_reward_after_repair(planner, plan, field, patch):
    api, calls, replies = planner
    plan["ledger"]["rewards"][1][field].update(patch)
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START.split("?")[0], json={"text_description": "3D кафе с наградой за бой"})
    assert result.status_code == 502 and len(calls) == 2


def test_price_changes_only_seed_and_order_is_irrelevant(tmp_path, world):
    first, second = (live.build(tmp_path, price) for price in live.PRICES)
    world["ledger"]["rewards"].reverse()
    world["ledger"]["exchanges"].reverse()
    reordered = Path(integrate_godot_project("cafe", world, workspace_path=tmp_path))

    def files(project):
        return {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()}

    a, b = files(first), files(second)
    assert a == files(reordered)
    left, right = (json.loads(f.pop("data/world_3d.json")) for f in (a, b))
    assert a == b
    assert left["entities"]["outfit"]["exchange"]["price"] == {"coins": 5}
    left["entities"]["outfit"]["exchange"]["price"]["coins"] = 7
    assert left == right


def test_renamed_sources_and_intermediate_loot(world, tmp_path):
    ledger = world["ledger"]
    ledger["order"]["order_id"] = "B2"
    ledger["resources"].append({"resource_id": "gem", "kind": "item"})
    equip, drop, unlock = ledger["rewards"]
    equip["then"]["damage_bonus"] = 9
    unlock["when"]["source_id"] = "gem"
    ledger["rewards"].insert(
        0,
        {
            "rule_id": "polish",
            "when": {"event": "granted", "source_id": "fang"},
            "then": {"command": "grant", "resource_id": "gem", "quantity": 2},
        },
    )
    ledger["exchanges"][1]["price"] = [{"resource_id": "gem", "quantity": 2}]
    next(e for e in world["entities"] if e["entity_id"] == "wolf")["entity_id"] = "bear"
    drop["when"]["source_id"] = "bear"
    project = Path(integrate_godot_project("test", world, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["entities"]["outfit"]["exchange"]["requires"] == "order:B2:served"
    assert seed["rewards"]["exchanged:outfit"][0]["damage_bonus"] == 9
    assert seed["rewards"]["defeated:bear"][0]["resource_id"] == "fang"
    assert seed["rewards"]["granted:fang"][0]["resource_id"] == "gem"
    assert seed["rewards"]["granted:gem"][0]["exchange_id"] == "roaster"
    assert seed["entities"]["roaster"]["exchange"]["loot_id"] == "gem"


@pytest.mark.parametrize("bad", [True, -1, 0, "4", 1.0, 0.1, 2**31])
@pytest.mark.parametrize(("index", "field"), [(0, "damage_bonus"), (1, "quantity")])
def test_strict_reward_amounts(world, index, field, bad):
    world["ledger"]["rewards"][index]["then"][field] = bad
    assert validate_game_ir(world).error_codes == {"schema.invalid"}


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("no_order", "rewards.context"),
        ("duplicate", "ids.duplicate"),
        ("limit", "schema.invalid"),
        ("overflow", "rewards.overflow"),
        ("wrong_gear", "rewards.weapon"),
        ("other_payer", "rewards.purchase"),
        ("missing_exchange", "rewards.purchase"),
        ("ally", "rewards.enemy"),
        ("no_attack", "rewards.enemy"),
        ("no_service", "rewards.service"),
        ("no_ingredients", "rewards.unavailable"),
        ("unaffordable", "rewards.unavailable"),
        ("wrong_currency", "rewards.weapon"),
        ("wrong_loot", "rewards.loot"),
        ("preissued", "rewards.loot"),
        ("wrong_event", "rewards.event"),
        ("no_producer", "rewards.unavailable"),
        ("wrong_room", "rewards.upgrade"),
        ("same_exchange", "rewards.route"),
        ("no_change", "rewards.unavailable"),
        ("self_loop", "rewards.cycle"),
        ("cycle", "rewards.cycle"),
    ],
)
def test_invalid_route_stops_before_writing(world, case, code, tmp_path):
    ledger = world["ledger"]
    weapon, upgrade = ledger["exchanges"]
    rules = ledger["rewards"]
    equip, drop, unlock = rules
    entities = {e["entity_id"]: e for e in world["entities"]}
    if case == "no_order":
        ledger["order"] = None
        entities["worker"]["components"]["brain"] = None
    elif case == "duplicate":
        unlock["rule_id"] = drop["rule_id"]
    elif case == "limit":
        rules.extend([drop] * 62)
    elif case == "overflow":
        equip["then"]["damage_bonus"] = 2**31 - 1
    elif case == "wrong_gear":
        equip["then"]["item_id"] = "tea"
    elif case == "other_payer":
        weapon["source_id"] = "guest"
    elif case == "missing_exchange":
        equip["when"]["source_id"] = "door"
    elif case == "ally":
        enemy = entities["wolf"]["components"]
        enemy["brain"] = None
        enemy["combat"]["team"] = "blue"
    elif case == "no_attack":
        for edge in world["mode_graph"]["transitions"]:
            for state in (edge["source"], edge["target"]):
                if state["zone_id"] == "arena":
                    state["mode_id"] = "walk"
    elif case == "no_service":
        next(m for m in world["mode_graph"]["modes"] if m["mode_id"] == "walk")["allowed_actions"].append("attack")
    elif case == "no_ingredients":
        ledger["initial"][0]["items"][0]["quantity"] = 1
    elif case == "unaffordable":
        weapon["price"][0]["quantity"] = 8
    elif case == "wrong_currency":
        weapon["price"][0]["resource_id"] = "beans"
    elif case == "wrong_loot":
        drop["then"]["resource_id"] = "coins"
    elif case == "preissued":
        ledger["initial"][0]["items"].append({"resource_id": "fang", "quantity": 1})
    elif case == "wrong_event":
        drop["when"]["event"] = "exchanged"
    elif case == "no_producer":
        unlock["when"]["source_id"] = "leaves"
    elif case == "wrong_room":
        entities["roaster"]["zone_id"] = "arena"
    elif case == "same_exchange":
        unlock["then"]["exchange_id"] = "outfit"
    elif case == "no_change":
        upgrade["price"] = [{"resource_id": "coins", "quantity": 3}]
    elif case == "self_loop":
        drop["when"] = {"event": "granted", "source_id": "fang"}
    else:
        ledger["resources"].append({"resource_id": "gem", "kind": "item"})
        drop["when"] = {"event": "granted", "source_id": "gem"}
        rules.append({"rule_id": "loop", "when": unlock["when"], "then": dict(drop["then"], resource_id="gem")})
    report = validate_game_ir(world)
    assert code in report.error_codes, report.render()
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("price", live.PRICES)
async def test_worker_trace_replay(tmp_path, worker_socket, price):
    async def simulate(command, project, env, log):
        driver = project / live.BOT_SCRIPT
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["entities"]["outfit"]["exchange"]["price"] == {"coins": price}
        log.write_bytes((EVIDENCE / str(price) / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_rewards(await live.run_rewards(tmp_path, price), price)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("unchanged", "poor"), False),
        (("unchanged", "forged"), False),
        (("unchanged", "callback"), False),
        (("paid", "items", "coins"), 14),
        (("armed", "damage"), 2),
        (("hits", 1, 2), 2),
        (("open", "hud"), "Locked"),
        (("views", 2, 1), True),
        (("end", "items", "fang"), 2),
        (("end", "items", "coins"), 10),
        (("operations", "reward:improve", "cause"), "defeat:wolf"),
    ],
)
def test_reject_false_evidence(path, incorrect):
    lines = (EVIDENCE / "5/bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H18 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_rewards(report, 5)
