"""Opt-in H13 worker run. Validate the observed accounts and HUD independently of the scene."""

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
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/ledger_plan_v3.json"
OP = "exchange:anvil:1"
CASES = ("player", "split", "short")


def plan(case):
    data = json.loads(FIXTURE.read_bytes())
    ledger = data["ledger"]
    if case == "short":
        ledger["initial"][0]["items"][2]["quantity"] = 1
    elif case == "split":
        ledger["exchanges"][0]["source_id"] = "anvil"
        coins, *ingredients = ledger["initial"][0]["items"]
        coins["quantity"] = 2_147_483_640
        ledger["initial"] = [{"owner_id": "anvil", "items": ingredients}, {"owner_id": "player", "items": [coins]}]
    return GamePlan3D.model_validate(data)


async def run_ledger(tmp_path, case):
    ir = assemble_game_ir_v3(plan(case))
    project = Path(integrate_godot_project("forge", ir.model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / BOT_SCRIPT
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    scenario = {"max_frames": 360, "split": case == "split"}
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario=scenario)
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H13 "))
    return report


def check_ledger(report, case):
    split = case == "split"
    short = case == "short"
    source = "anvil" if split else "player"
    initial = 2_147_483_640 if split else 10
    assert report["scene"] == "res://scenes/room_3d.tscn" and report["display"] == "X11"
    assert report["loads"] == ["forge", "yard", "forge"]
    assert report["targets"] == [["anvil", "player"]]
    assert report["unchanged_on_press"] is short
    assert report["events"] == ([] if short else [["anvil", "player", OP]])
    assert report["interactions"] == ([] if short else ["anvil"])
    assert report["tokens"] == [0] * (3 if short else 4)
    rejected = {
        "far",
        "wrong_actor",
        "wrong_owner",
        "forged",
        "negative",
        "zero",
        "float",
        "bool",
        "short_ore",
        "retry",
        "absent",
        "after_return",
    }
    if split:
        rejected.add("overflow")
    if not short:
        rejected.add("reentrant")
        assert report["at_signal"] == {key: report["after"][key] for key in ("balances", "journal")}
    assert report["checks"] == {key: {"accepted": False, "unchanged": True} for key in rejected}
    operation = {
        "action": "exchange",
        "owner_id": "anvil",
        "actor_id": "player",
        "quantity": 1,
        "source_id": source,
        "recipient_id": "player",
    }
    for stage in ("before", "after", "away", "returned"):
        sample = report[stage]
        done = int(not short and stage != "before")
        coins = initial + 4 * done
        ingredients = {"coal": 7 - 2 * done, "ore": 1 if short else 5 - 2 * done}
        balances = {"player": {"coins": coins}, "anvil": {}}
        balances[source].update(ingredients)
        if done:
            balances["player"]["ingot"] = 1
        assert sample["actor"] == "player"
        assert sample["view"] == sample["zone"] == ("yard" if stage == "away" else "forge")
        assert sample["balances"] == balances and sample["journal"] == ({OP: operation} if done else {})
        coal, ore = (0, 0) if split else (ingredients["coal"], ingredients["ore"])
        items = f"coal  {coal}    ·    ingot  {done}    ·    ore  {ore}"
        assert sample["hud"] == f"Wallet     coins  {coins}\nInventory     {items}"


@pytest.mark.parametrize("case", CASES)
async def test_ir3_ledger(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_ledger(tmp_path, case)
    print("H13", case, json.dumps(report, sort_keys=True))
    check_ledger(report, case)
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as first, Image.open(output / "frame-360.png") as last:
        assert first.size == last.size == (960, 540)
        for y in (18, 54):
            box = (24, y, 600, y + 34)
            before, after = (image.crop(box).convert("RGB") for image in (first, last))
            changed = ImageChops.difference(before, after).getbbox() is not None
            assert changed == (case != "short")
    artifacts = Path(os.getenv("IR3_LEDGER_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-ledger"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
