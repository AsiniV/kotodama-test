"""H13 offline. Mock the model transport and worker CLI, keep the production API and v3 builder."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_ledger as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h13"
START = "/api/v1/generation/start-prompt"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def world():
    return assemble_game_ir_v3(live.plan("player")).model_dump()


async def test_resource_prompt_to_trusted_scene(planner, tmp_path):
    api, calls, replies = planner
    text = "3D: в кузнице (ID forge) у наковальни (ID anvil) обменяй по 2 угля и руды на слиток и 4 монеты (ID coins)."
    replies.append({"unsupported": [], "plan": json.loads(live.FIXTURE.read_bytes())})
    response = await api.post(START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert "ledger" in system["content"] and "exchanges" in system["content"] and user["content"] == text
    assert "recipient_id" in json.dumps(request["response_format"]["json_schema"])
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir == assemble_game_ir_v3(live.plan("player"))
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert nodes["HUD/Inventory"]["script"] == 'ExtResource("InventoryHUD")' and "HUD/Tokens" not in nodes
    assert nodes["Zone_forge/Entity_anvil/Interactable"]["action"] == '"exchange"'
    assert nodes["Zone_forge/Player/InteractInput"]["script"] == 'ExtResource("InteractInput")'
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["resources"] == {"coins": "currency", "coal": "item", "ore": "item", "ingot": "item"}
    assert seed["entities"]["player"]["inventory"] == {"coins": 10, "coal": 7, "ore": 5}
    assert seed["entities"]["anvil"]["exchange"] == {
        "source_id": "player",
        "recipient_id": "player",
        "price": {"coal": 2, "ore": 2},
        "grant": {"ingot": 1, "coins": 4},
    }


async def test_invalid_price_never_reaches_billing(planner):
    api, calls, replies = planner
    bad = json.loads(live.FIXTURE.read_bytes())
    bad["ledger"]["exchanges"][0]["price"][1]["quantity"] = -1
    replies.extend([{"unsupported": [], "plan": bad}] * 2)
    response = await api.post(START, json={"text_description": "3D: обмен руды на монеты"})
    assert len(calls) == 2 and response.status_code == 502
    assert response.json()["detail"] == "Invalid 3D plan from the model"


async def test_ledger_keeps_token_profile_preview_only(planner):
    # The shared H11 fixture checks no job, project, reservation or change to the website balance.
    api, _, replies = planner
    reply = h11.proposal()
    assert is_web_plan(GamePlan3D.model_validate(reply["plan"]))
    reply["plan"]["ledger"] = {"resources": [{"resource_id": "generation", "kind": "currency"}]}
    replies.append(reply)
    response = await api.post(START, json={"text_description": "3D: две комнаты, жетон и игровой кошелёк"})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    assert not is_web_plan(GamePlan3D.model_validate(response.json()["plan"]))


@pytest.mark.parametrize("bad", [-1, 0, 1.0, 0.25, "2", True, None, 2**31])
@pytest.mark.parametrize("field", ["price", "grant", "items"])
def test_strict_quantities_before_build(world, field, bad, tmp_path):
    ledger = world["ledger"]
    record = ledger["initial" if field == "items" else "exchanges"][0]
    record[field][1]["quantity"] = bad
    assert not validate_game_ir(world).ok
    with pytest.raises(ValueError, match="quantity"):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field", ["resources", "initial", "exchanges", "price", "grant", "items"])
def test_duplicate_ids_cannot_overwrite_terms(world, field):
    ledger = world["ledger"]
    items = {**ledger, **ledger["initial"][0], **ledger["exchanges"][0]}[field]
    items.append(items[0])
    assert "ids.duplicate" in validate_game_ir(world).error_codes


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("price", []),
        ("grant", []),
        ("grant", [{"resource_id": "missing", "quantity": 1}]),
        ("price", [{"resource_id": "missing", "quantity": 1}]),
        ("entity_id", "gate"),
        ("entity_id", "player"),
        ("entity_id", "unknown"),
        ("source_id", "entry_0"),
        ("recipient_id", "missing"),
        ("source_id", "other"),
        ("recipient_id", "gate"),
        ("source_id", "../scripts"),
        ("operation_id", "forged"),
        ("script", "res://bad.gd"),
    ],
)
def test_invalid_terms_fail_closed(world, field, bad, tmp_path):
    world["ledger"]["exchanges"][0][field] = bad
    assert not validate_game_ir(world).ok
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_no_legacy_token_or_action_alias(world):
    anvil = next(e for e in world["entities"] if e["entity_id"] == "anvil")
    anvil["components"]["interactable"] = {"action": "grant_token", "token_id": "coins"}
    assert validate_game_ir(world).error_codes == {"ledger.token_conflict", "ledger.invalid_owner"}


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("resources", []),
        ("resources", [{"resource_id": "coins", "kind": "subscription"}]),
        ("resources", [{"resource_id": "coins", "kind": "currency", "script": "res://bad.gd"}]),
        ("initial", [{"owner_id": "missing", "items": [{"resource_id": "coins", "quantity": 1}]}]),
        ("initial", [{"owner_id": "player", "items": [{"resource_id": "missing", "quantity": 1}]}]),
    ],
)
def test_closed_catalog_and_known_accounts(world, field, bad):
    if field == "resources" and bad:
        bad = [*bad, *world["ledger"]["resources"][1:]]
    world["ledger"][field] = bad
    assert not validate_game_ir(world).ok


def test_real_spawn_id_and_different_accounts(world, tmp_path):
    world["entities"].append({"entity_id": "player", "zone_id": "yard", "transform": world["spawn_transform"]})
    world["ledger"]["exchanges"][0].update(source_id="anvil", recipient_id="player_0")
    world["ledger"]["initial"][0]["owner_id"] = "anvil"
    project = Path(integrate_godot_project("split", world, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    anvil = seed["entities"]["anvil"]
    assert seed["player_id"] == anvil["exchange"]["recipient_id"] == "player_0"
    assert anvil["inventory"]["ore"] == 5 and "inventory" not in seed["entities"]["player"]


@pytest.mark.parametrize("case", live.CASES)
async def test_offline_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        seed = json.loads((project / "data/world_3d.json").read_bytes())
        assert seed["entities"]["anvil"]["exchange"]["source_id"] == ("anvil" if case == "split" else "player")
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
            scenario = json.loads(Path(command[-2]).read_bytes())
            assert scenario == {"max_frames": 360, "split": case == "split"}
        log.write_bytes((EVIDENCE / case / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_ledger(tmp_path, case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    live.check_ledger(report, case)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("checks", "short_ore", "unchanged"), False),
        (("checks", "negative", "accepted"), True),
        (("checks", "retry", "unchanged"), False),
        (("checks", "reentrant", "accepted"), True),
        (("at_signal", "journal"), {}),
        (("after", "balances", "player", "coal"), 3),
        (("away", "balances", "player", "coins"), 10),
        (("returned", "hud"), ""),
        (("returned", "journal"), {}),
        (("loads", 1), "forge"),
        (("events", 0, 0), "gate"),
    ],
)
def test_reject_partial_or_stale_worker_results(path, incorrect):
    lines = (EVIDENCE / "player/bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H13 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_ledger(report, "player")
