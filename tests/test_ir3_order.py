"""H14 offline. Keep the prompt endpoint and builder real, mock model and worker transport."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_order as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h14"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def world():
    return assemble_game_ir_v3(live.plan("tea")).model_dump()


async def test_order_prompt_to_interactions_and_hud(planner, tmp_path):
    api, calls, replies = planner
    text = "3D: в кафе заказ (ID A1) по рецепту (ID brew), чай за 7 монет у стойки (ID bar)."
    replies.append({"unsupported": [], "plan": json.loads(live.FIXTURE.read_bytes())})
    response = await api.post(h11.START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert "recipes" in system["content"] and "order_id" in system["content"] and user["content"] == text
    assert "station_id" in json.dumps(request["response_format"]["json_schema"])
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(live.plan("tea")) and not is_web_plan(live.plan("tea"))
    project = Path(integrate_godot_project("cafe", ir, workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert nodes["HUD/Order"]["script"] == 'ExtResource("OrderHUD")'
    assert "HUD/Inventory" in nodes and "HUD/Tokens" not in nodes
    assert nodes["Zone_cafe/Player/InteractInput"]["script"] == 'ExtResource("InteractInput")'
    returned, _ = _tree(project, "scenes/zone_cafe.tscn")
    for owner, action in (("bar", "cook"), ("guest", "serve")):
        for scene, prefix in ((nodes, "Zone_cafe/"), (returned, "")):
            area = scene[f"{prefix}Entity_{owner}/Interactable"]
            assert area["action"] == f'"{action}"' and area["radius"] == "1.5"
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["order"] == {
        "order_id": "A1",
        "recipe_id": "brew",
        "station_id": "bar",
        "customer_id": "guest",
        "payment": {"coins": 7},
        "product_id": "tea",
        "duration_ms": 3600,
        "ingredients": {"leaves": 2, "milk": 1},
    }


@pytest.mark.parametrize("bad", [{"recipe_id": "missing"}, {"payment": {"resource_id": "coins", "quantity": -7}}])
async def test_invalid_order_rejected_after_repair(planner, bad):
    api, calls, replies = planner
    data = json.loads(live.FIXTURE.read_bytes())
    data["ledger"]["order"].update(bad)
    replies.extend([{"unsupported": [], "plan": data}] * 2)
    response = await api.post(h11.START, json={"text_description": "3D: заказ чая в кафе"})
    assert len(calls) == 2 and response.status_code == 502
    assert response.json()["detail"] == "Invalid 3D plan from the model"


def test_recipe_and_price_are_only_data(tmp_path):
    tea, mocha = (live.build(tmp_path, case) for case in ("tea", "mocha"))
    files = {path.relative_to(tea) for path in tea.rglob("*") if path.is_file()}
    assert files == {path.relative_to(mocha) for path in mocha.rglob("*") if path.is_file()}
    assert {str(name) for name in files if (tea / name).read_bytes() != (mocha / name).read_bytes()} == {
        "data/world_3d.json"
    }
    ticket = json.loads((mocha / "data/world_3d.json").read_bytes())["order"]
    assert ticket["recipe_id"] == "mix" and ticket["product_id"] == "mocha"
    assert ticket["ingredients"] == {"cocoa": 1, "milk": 2}
    assert ticket["duration_ms"] == 5000 and ticket["payment"] == {"coins": 13}


@pytest.mark.parametrize("bad", [0, -1, 0.1, 1.0, True, None, "3", 2**31])
@pytest.mark.parametrize("field", ["duration_ms", "payment", "ingredients"])
def test_strict_order_amounts(world, field, bad):
    ledger = world["ledger"]
    if field == "payment":
        ledger["order"]["payment"]["quantity"] = bad
    elif field == "ingredients":
        ledger["recipes"][0]["ingredients"][0]["quantity"] = bad
    else:
        ledger["recipes"][0][field] = bad
    assert validate_game_ir(world).error_codes == {"schema.invalid"}


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("order_id", "../bad"),
        ("status", "served"),
        ("remaining_ms", 0),
        ("script", "res://bad.gd"),
        ("payment", {"resource_id": "tea", "quantity": 2}),
        ("payment", {"resource_id": "unknown", "quantity": 2}),
        ("recipe_id", "missing"),
        ("station_id", "player"),
        ("station_id", "entry_0"),
        ("station_id", "door"),
        ("station_id", "guest"),
        ("customer_id", "bar"),
        ("customer_id", "unknown"),
        ("product_id", "cookie"),
    ],
)
def test_bad_order_never_writes_project(tmp_path, world, field, bad):
    world["ledger"]["order"][field] = bad
    assert not validate_game_ir(world).ok
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("product_id", "coins"),
        ("product_id", "missing"),
        ("recipe_id", "brew"),
        ("ingredients", []),
        ("ingredients", [{"resource_id": "coins", "quantity": 1}]),
        ("ingredients", [{"resource_id": "unknown", "quantity": 1}]),
        ("ingredients", [{"resource_id": "milk", "quantity": 1}] * 2),
        ("script", "res://unknown.gd"),
    ],
)
def test_validate_entire_catalog_even_unused_recipes(world, field, bad):
    world["ledger"]["recipes"][1][field] = bad
    assert not validate_game_ir(world).ok


@pytest.mark.parametrize("owner", ["bar", "guest"])
def test_no_competing_interactions(world, owner):
    entity = next(e for e in world["entities"] if e["entity_id"] == owner)
    entity["components"]["interactable"] = {"action": "grant_token", "token_id": "pass"}
    assert validate_game_ir(world).error_codes == {"order.invalid_owner"}
    entity["components"]["interactable"] = None
    world["ledger"]["exchanges"].append(
        {
            "entity_id": owner,
            "source_id": "player",
            "recipient_id": "player",
            "price": [{"resource_id": "cookie", "quantity": 1}],
            "grant": [{"resource_id": "coins", "quantity": 4}],
        }
    )
    assert validate_game_ir(world).error_codes == {"order.invalid_owner"}


@pytest.mark.parametrize("case", live.CASES)
async def test_offline_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["order"]["payment"] == {"coins": 13 if case == "mocha" else 7}
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
            scenario = json.loads(Path(command[-2]).read_bytes())
            assert scenario == {"max_frames": live.LAST_FRAME, "short": case == "short"}
        log.write_bytes((EVIDENCE / case / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report, _ = await live.run_order(tmp_path, case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    live.check_order(report, case)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("start", "items", "milk"), 2),
        (("second_press", "items", "leaves"), 0),
        (("waited", "remaining_ms"), 0),
        (("changes", 2, 1), 300),
        (("packed", "items", "tea"), 0),
        (("returned", "status"), "requested"),
        (("checks", "wrong_product", "accepted"), True),
        (("rejected", "items", "coins"), 11),
        (("events", 1, 5), None),
        (("checks", "reentrant_guest", "unchanged"), False),
        (("delivery", "items", "tea"), 1),
        (("retry", "items", "coins"), 18),
        (("retry", "operations"), []),
        (("retry", "hud"), ""),
    ],
)
def test_reject_incomplete_or_incorrect_worker_evidence(path, incorrect):
    lines = (EVIDENCE / "tea/bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H14 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_order(report, "tea")
