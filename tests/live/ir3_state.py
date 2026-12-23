"""Opt-in H07 acceptance. Two starts of the same v3 candidate via the isolated worker."""

import json
import os
import shutil
from pathlib import Path

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project

ACTOR, OWNER, TOKEN = "player_0", "desk-7", "ferry-ticket"
OP = "grant_token:desk-7:ferry-ticket:1"


async def run_state(tmp_path):
    payload = (paths.REPO_ROOT / "tests/fixtures/kiosk_ir_v3.json").read_bytes()
    project = Path(integrate_godot_project("kiosk", payload, workspace_path=tmp_path))
    snapshot = tmp_path / "input"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    reports = {}
    for case in ("session", "fresh"):
        output = tmp_path / case
        scenario = {"max_frames": 180, "fresh_only": case == "fresh"}
        result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario=scenario)
        logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
        assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
        (reports[case],) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H07 "))
    return reports


def check_state(reports):
    report = reports["session"]
    for key in (
        "far",
        "wrong_actor",
        "wrong_token",
        "wrong_operation",
        "replay",
        "reentrant",
        "invalid_positions",
        "isolated",
        "removed",
        "absent",
        "same_session",
    ):
        assert report[key] is True, key
    assert report["rejected_types"] == [True, True, True]
    assert report["grants"] == [[OWNER, ACTOR, "grant_token", TOKEN, OP]]
    assert report["events"] == [OWNER]
    assert report["counts"] == [0, 1, 1]
    assert report["recorded"] == [["pier", ACTOR]]
    initial, granted, replaced, reloaded = (report[key] for key in ("initial", "granted", "replaced", "reloaded"))
    assert initial["room"] == granted["room"] == replaced["room"] != reloaded["room"]
    assert initial["view"] == granted["view"]
    assert len({granted["view"], replaced["view"], reloaded["view"]}) == 3
    assert report["at_signal"] == granted["state"]
    assert replaced["state"] == reloaded["state"]
    fresh = reports["fresh"]["initial"]
    assert fresh["state"] == initial["state"]
    for stage, z, count in (
        (initial, 3.2, 0),
        (granted, 1.2, 1),
        (replaced, 1.1, 1),
        (reloaded, 1.1, 1),
        (fresh, 3.2, 0),
    ):
        state = stage["state"]
        assert stage["registered"] is True and stage["actor"] == state["player_id"] == ACTOR
        assert stage["hud"] == f"Tokens: {count}"
        assert state["version"] == 1 and state["world_id"] == "kiosk"
        assert set(state["entities"]) == {ACTOR, "player", OWNER}
        assert state["entities"][ACTOR] == {"inventory": {TOKEN: 1} if count else {}, "zone_id": "pier"}
        assert state["flags"] == ({OWNER: True} if count else {})
        record = {"owner_id": OWNER, "actor_id": ACTOR, "action": "grant_token", "token_id": TOKEN}
        assert state["applied_operations"] == ({OP: record} if count else {})
        zone = state["zone_snapshot"]
        assert zone["zone_id"] == "pier"
        assert stage["position"] == pytest.approx([0, 0, z], abs=0.002)
        assert zone["positions"][ACTOR] == pytest.approx(stage["position"], abs=0.002)


async def test_ir3_state(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    reports = await run_state(tmp_path)
    check_state(reports)
    artifacts = Path(os.getenv("IR3_STATE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-state"))
    for case, report in reports.items():
        shutil.copytree(tmp_path / case, artifacts / case, dirs_exist_ok=True)
        print("H07", case, json.dumps(report, sort_keys=True))
