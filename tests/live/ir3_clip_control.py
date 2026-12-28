"""H35. Real input, H16 navigation and H23 orders on isolated Godot 4.3."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, Vector3
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_v3 import build_model_candidate
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.live import ir3_blender_worker

worker = ir3_blender_worker.worker
FIXTURES = paths.REPO_ROOT / "tests/fixtures"
ART = Path(os.getenv("IR3_CLIP_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-clip-control"))
CASES = ("direct", "cafe", "solo")


def plan(case):
    hero = next(r for r in json.loads((FIXTURES / "geometry_plan_v3.json").read_bytes())["asset_recipes"]
                if r["shape"] == "character")
    if case == "solo":
        data = json.loads((FIXTURES / "order_plan_v3.json").read_bytes())
        return dict(data, asset_recipes=[hero], navigation=True)
    if case == "direct":
        return {
            "zones": ["field"], "start_zone_id": "field", "rts": True, "navigation": True,
            "combat_zones": ["field"], "actions": [], "transitions": [], "asset_recipes": [hero],
            "player_combat": {"team": "blue", "max_health": 12,
                              "melee": {"damage": 3, "radius": 1.65, "cooldown_ms": 600}},
            "entities": [
                {"entity_id": name, "zone_id": "field", "body": "actor", "combat": {"team": team, "max_health": 8}}
                for name, team in (("friend", "blue"), ("wolf", "red"))
            ],
        }
    data = json.loads((FIXTURES / "squad_combat_plan_v3.json").read_bytes())
    data["entities"] = [e for e in data["entities"] if e["entity_id"] in {"ada", "counter", "guest", "wolf"}]
    for e in data["entities"]:
        if e["entity_id"] == "ada":
            e["asset_id"] = "cook"
        if e["entity_id"] == "wolf":
            e.pop("brain")
            e["combat"] = {"team": "red", "max_health": 1}
    data["asset_recipes"] = [hero, dict(hero, asset_id="cook", owner_id="ada", slot="npc")]
    return data


def scene(case):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan(case)))
    # Place the targets before assembly. No runtime teleports or animation overrides.
    positions = {"wolf": (0, 1.9)}
    if case != "direct":
        positions = {"counter": (-3, 0), "ada": (-3, 1.15), "guest": (3, -2), "wolf": (2.5, 1.15)}
        ir.spawn_transform.position = Vector3(x=-1.9, y=0, z=0)
    for entity in ir.entities:
        if entity.entity_id in positions:
            x, z = positions[entity.entity_id]
            entity.transform.position = Vector3(x=x, y=0, z=z)
    return ir


async def run_game(project, tmp_path):
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(row[4:]) for row in logs[1].splitlines() if row.startswith("H35 "))
    return report


def check(report, case):
    assert report["case"] == case and report["display"] == "X11"
    assert report["version"].startswith("4.3") and report["hz"] == 60
    assert report["max_error_m"] < 0.00001
    first, walk, attack, last = report["frames"]
    body = first["body"]
    assert all(s["body"] == body for s in report["frames"])
    if case == "solo":
        assert not report["hits"] and not report["starts"]
        assert [s["clip"] for s in report["frames"]] == ["work", "walk", "idle", "work"]
        assert 0 < last["ms"] < attack["ms"] < walk["ms"] < first["ms"] < 3600
        assert report["ready"]["body"] == body and report["ready"]["clip"] == "idle"
        assert report["ready"]["ms"] == 0 and report["tea"] == 1
        return
    assert len(report["hits"]) == 1
    hit = report["hits"][0]
    assert hit["body"] == body
    assert first["tick"] < walk["tick"] < attack["tick"] < hit["tick"] < last["tick"]
    assert walk["clip"] == "walk" and walk["speed"] == pytest.approx(3, abs=0.001)
    assert first["speed"] == attack["speed"] == last["speed"] == 0
    assert attack["clip"] == hit["clip"] == "attack" and 0 < attack["time"] < 0.3
    assert hit["time"] == pytest.approx(0.3) and hit["arm"] == pytest.approx(76, abs=0.01)
    assert first["hp"] == walk["hp"] == attack["hp"] == hit["hp"] + hit["damage"]
    assert hit["hp"] == hit["reported_hp"] == last["hp"] and hit["target"] == "wolf"
    assert all(start[1:] == [body, "wolf"] for start in report["starts"])
    # H17 requests before the slide. A post-draw key press starts between physics frames.
    assert hit["tick"] - report["starts"][0][0] in (17, 18)
    if case == "direct":
        assert report["modes"] == ["combat", "rts", "combat"]
        assert first["clip"] == last["clip"] == "idle"
        assert (hit["source"], hit["damage"], hit["hp"]) == ("player", 3, 5)
        assert len(report["starts"]) == 3 and report["starts"][0][0] == walk["tick"]
        assert report["before"]["hp"] == 8 and 0 < report["before"]["time"] < 0.3
        ordered, arrived = report["ordered"], report["arrived"]
        assert ordered["body"] == arrived["body"] == body
        assert ordered["clip"] == "walk" and ordered["speed"] > 0 and arrived["clip"] == "idle"
        cancel, rts = report["cancel"], report["rts"]
        assert cancel["clip"] == "attack" and 0 < cancel["time"] < 0.3
        assert rts["tick"] - cancel["tick"] >= 36 and rts["clip"] == "idle"
        assert report["retreat"]["clip"] == "attack" and report["retreat"]["speed"] > 0
        assert report["miss"]["clip"] == "walk"
        assert report["wall"]["clip"] == "idle" and report["wall"]["speed"] < 0.01
        for key in ("cancel", "rts", "retreat", "miss", "wall"):
            assert report[key]["hp"] == 5 and report[key]["body"] == body
    else:
        assert report["modes"] == ["walk", "rts", "walk"]
        assert first["clip"] == last["clip"] == "work" and report["hero_clip"] == "idle"
        assert len(report["starts"]) == 1 and (hit["source"], hit["damage"], hit["hp"]) == ("ada", 1, 0)
        assert 0 < last["ms"] < walk["ms"] == attack["ms"] == hit["ms"] < first["ms"] < 4000
        assert report["ready"]["body"] == body and report["ready"]["clip"] == "idle"
        assert report["ready"]["ms"] == 0 and report["tea"] == 1


@pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3 worker with Xvfb",
)
@pytest.mark.parametrize("case", CASES)
async def test_gameplay(worker, tmp_path, case):
    project = await build_model_candidate(case, scene(case), workspace_path=tmp_path)
    report = await run_game(project, tmp_path)
    shutil.copytree(tmp_path / "output", ART / case, dirs_exist_ok=True)
    print(case, report["version"], [s["clip"] for s in report["frames"]], report["hits"])
    check(report, case)
    with Image.open(ART / case / "frame-1.png") as sheet:
        assert sheet.size == (1920, 1080)
        for x in (0, 960):
            for y in (0, 540):
                assert len(sheet.crop((x, y, x + 960, y + 540)).getcolors(960 * 540)) > 100
