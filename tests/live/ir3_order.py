"""Opt-in H14. Run trusted input and command probes only in a private worker snapshot."""

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR, RoutePlan, Step, play_route
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/order_plan_v3.json"
CASES = ("tea", "mocha", "short", "overflow")
LAST_FRAME = 1200


def plan(case):
    data = json.loads(FIXTURE.read_bytes())
    ledger = data["ledger"]
    if case == "mocha":
        ledger["order"].update(order_id="B2", recipe_id="mix", payment={"resource_id": "coins", "quantity": 13})
    elif case == "stock":
        ledger["initial"][0]["items"].append({"resource_id": "tea", "quantity": 1})
        ledger["order"]["payment"]["quantity"] = 23
    elif case == "short":
        ledger["initial"][0]["items"].pop(2)  # Milk is missing after the first debit would have succeeded.
    elif case == "overflow":
        ledger["initial"][0]["items"][0]["quantity"] = 2_147_483_645
    return GamePlan3D.model_validate(data)


def build(tmp_path, case):
    ir = assemble_game_ir_v3(plan(case))
    return Path(integrate_godot_project(f"cafe-{case}", ir.model_dump_json(), workspace_path=tmp_path))


def scripts_digest(project):
    digest = hashlib.sha256()
    for path in sorted(project.rglob("*.gd")):
        digest.update(str(path.relative_to(project)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


async def run_order(tmp_path, case):
    project = build(tmp_path, case)
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / BOT_SCRIPT
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    scenario = {"max_frames": LAST_FRAME, "short": case == "short"}
    result = await dispatch(snapshot, output, timeout=90, kind="playtest", scenario=scenario)
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H14 "))
    return report, scripts_digest(project)


def check_order(report, case):
    mocha, short, overflow = case == "mocha", case == "short", case == "overflow"
    oid, recipe, product, ms, price = ("B2", "mix", "mocha", 5000, 13) if mocha else ("A1", "brew", "tea", 3600, 7)
    ingredients = {"cocoa": 1, "milk": 2} if mocha else {"leaves": 2, "milk": 1}
    initial = {"cocoa": 3, "coins": 2_147_483_645 if overflow else 4, "cookie": 1, "leaves": 4, "milk": 2}
    if short:
        del initial["milk"]
    assert report["scene"] == "res://scenes/room_3d.tscn" and report["display"] == "X11"
    assert report["speed"] == 1 and report["hz"] == 60
    assert report["ticket"] == {
        "order_id": oid,
        "recipe_id": recipe,
        "station_id": "bar",
        "customer_id": "guest",
        "product_id": product,
        "duration_ms": ms,
        "remaining_ms": ms,
        "status": "requested",
        "ingredients": ingredients,
        "payment": {"coins": price},
    }
    states = ["requested", "cooking", "ready", "served"][: 1 if short else 3 if overflow else 4]
    assert [state for state, _ in report["changes"]] == states
    assert [zone for zone, _ in report["loads"]] == ["cafe"] + ([] if short else ["yard", "cafe"] * 2)
    assert report["targets"] == [["bar", "player"]] * 2 + ([] if short else [["guest", "player"]] * 2)
    owners = [] if short else ["bar"] if overflow else ["bar", "guest"]
    assert report["interactions"] == owners
    checks = {"actor", "far", "id"} | {f"reentrant_{owner}" for owner in owners}
    if not short:
        checks.update({"wrong_product", "far_serve"})
    assert report["checks"] == {key: {"accepted": False, "unchanged": True} for key in checks}

    def sample(stage, status, items, message):
        data = report[stage]
        zone = "yard" if stage in ("away", "waited", "packed") else "cafe"
        assert data["zone"] == data["view"] == zone
        assert data["items"] == items and data["status"] == status
        assert data["operations"] == [f"order:{oid}:{s}" for s in states[1 : states.index(status) + 1]]
        assert f"Order {oid}" in data["hud"] and product in data["hud"] and f"{price} coins" in data["hud"]
        assert message in data["hud"] and f"Wallet     coins  {items['coins']}\n" in data["inventory"]
        assert f"{product}  {items.get(product, 0)}" in data["inventory"]
        if status != "cooking":
            assert data["remaining_ms"] == (ms if status == "requested" else 0)

    sample("request", "requested", initial, "E at bar")
    for key, amount in ingredients.items():
        assert f"{amount} {key}" in report["request"]["hud"]
    if short:
        for stage in ("start", "second_press"):
            sample(stage, "requested", initial, "Missing ingredients")
        assert report["events"] == []
        return

    paid = initial.copy()
    for key, amount in ingredients.items():
        paid[key] -= amount
    for stage in ("start", "second_press", "resumed"):
        sample(stage, "cooking", paid, "Cooking at bar")
    for stage in ("away", "waited"):
        sample(stage, "cooking", paid, "Paused at bar")
    remaining = report["away"]["remaining_ms"]
    assert remaining == report["waited"]["remaining_ms"]
    assert report["waited"]["tick"] - report["away"]["tick"] == 180
    assert 0 < report["resumed"]["remaining_ms"] < remaining < report["second_press"]["remaining_ms"] < ms
    elapsed = report["changes"][2][1] - report["changes"][1][1]
    away = report["loads"][2][1] - report["loads"][1][1]
    assert elapsed - away == pytest.approx(ms * report["hz"] / 1000, abs=1)

    ready = {**paid, product: 1}
    for stage in ("ready", "packed", "returned"):
        sample(stage, "ready", ready, "E at guest")
    assert report["wrong"] == ["ready", False, "Wrong item"]
    sample("rejected", "ready", ready, "Wrong item")
    served = {**ready, product: 0, "coins": initial["coins"] + price}
    for stage in ("delivery", "retry"):
        if overflow:
            sample(stage, "ready", ready, "Cannot settle order")
        else:
            sample(stage, "served", served, f"Paid    +{price} coins")
    # Callbacks must see both the committed balances and the journal entry.
    assert report["events"] == [
        [
            owner,
            "player",
            f"order:{oid}:{state}",
            state,
            items,
            {"action": state, "actor_id": "player", "owner_id": owner, "order_id": oid},
        ]
        for owner, state, items in zip(owners, ["cooking", "served"], [paid, served], strict=False)
    ]


@pytest.fixture
def artifacts():
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    return Path(os.getenv("IR3_ORDER_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-order"))


@pytest.mark.parametrize("case", CASES)
async def test_ir3_order(tmp_path, case, artifacts):
    report, digest = await run_order(tmp_path, case)
    check_order(report, case)
    assert scripts_digest(build(tmp_path, "tea")) == digest
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as first, Image.open(output / f"frame-{LAST_FRAME}.png") as last:
        assert first.size == last.size == (960, 540)
        box = (24, 410, 700, 475)
        assert ImageChops.difference(first.crop(box).convert("RGB"), last.crop(box).convert("RGB")).getbbox()
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
    print("H14", case, report["changes"], "GDScript SHA256", digest)


async def test_spare_product_cannot_bypass_cooking_or_repeat_payment(tmp_path, artifacts):
    """Use H10's independent key replay. There is matching stock even before and after the order."""
    project = build(tmp_path, "stock")
    digest = scripts_digest(project)
    assert digest == scripts_digest(build(tmp_path, "tea"))
    guest = [Step(action="move_right", ticks=13), Step(action="move_up", ticks=32)]
    back = [Step(action="move_down", ticks=32), Step(action="move_left", ticks=13)]
    bar = [Step(action="move_up", ticks=16), Step(action="move_left", ticks=39)]
    center = [Step(action="move_right", ticks=39), Step(action="move_down", ticks=16)]
    press = Step(action="interact", ticks=8)
    route = [*guest, press, *back, *bar, Step(action="interact", ticks=228), *center, *guest, press, press]
    output = tmp_path / "output"
    trace = await play_route(project, output, RoutePlan(route=route))
    assert trace.time_scales == [1]
    presses = [
        (s.areas, s.inventory["tea"], s.inventory["coins"], s.operations)
        for s in trace.samples
        if s.action == "interact"
    ]
    assert presses[0] == (["guest"], 1, 4, [])
    assert presses[1] == (["bar"], 2, 4, ["order:A1:cooking", "order:A1:ready"])
    assert presses[2] == presses[3] == (["guest"], 1, 27, ["order:A1:cooking", "order:A1:ready", "order:A1:served"])
    shutil.copytree(output, artifacts / "stock", dirs_exist_ok=True)
    print("H14 stock", presses, "GDScript SHA256", digest)
