"""H51 offline. Real prompt and builder, mocked provider and worker CLI, local traces."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_projectile as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h51"
PROMPT = "3D: тир от первого лица (ID arena). Стреляй по мишеням, сохрани ближний бой."


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


async def test_prompt_to_shooter(planner, tmp_path):
    api, calls, replies = planner
    plan = json.loads(live.FIXTURE.read_bytes())
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START, json={"text_description": PROMPT})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    system, user = calls[0]["messages"]
    assert "player_combat.projectile" in system["content"] and user["content"] == PROMPT
    ir = response.json()["game_ir"]
    typed = GamePlan3D.model_validate(plan)
    assert ir == assemble_game_ir_v3(typed).model_dump() and not is_web_plan(typed)
    project = Path(integrate_godot_project("shoot", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["modes"]["first_person"]["allowed_actions"] == ["move", "interact", "attack", "shoot"]
    world = json.loads((project / "data/world_3d.json").read_bytes())
    assert world["entities"]["player"]["combat"] == plan["player_combat"]
    assert world["sfx"]["hit"] == ["player"]
    nodes, _ = _tree(project)
    assert nodes["Projectiles"]["script"] == 'ExtResource("Projectiles")'
    assert nodes["Zone_arena/Player/Melee"]["type"] == "Area3D"
    assert nodes["HUD/Reticle"]["mouse_filter"] == "2" and "FeedbackComponent" in nodes
    name = "projectile_3d.gd"
    assert (project / "scripts/modules" / name).read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3" / name
    ).read_bytes()


async def test_unsafe_or_unbound_weapon_fails_after_one_repair(planner):
    api, calls, replies = planner
    data = json.loads(live.FIXTURE.read_bytes())
    data["player_combat"]["projectile"]["script"] = "res://custom.gd"
    replies.append({"unsupported": [], "plan": data})
    retry = json.loads(live.FIXTURE.read_bytes())
    retry.pop("first_person_zone")
    replies.append({"unsupported": [], "plan": retry})
    response = await api.post(h11.START, json={"text_description": PROMPT})
    assert response.status_code == 502 and len(calls) == 2
    assert "projectile" in calls[1]["messages"][-1]["content"]


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("speed_mps", 0),
        ("speed_mps", 1001),
        ("speed_mps", float("nan")),
        ("speed_mps", float("inf")),
        ("lifetime_ms", 0),
        ("lifetime_ms", 5001),
        ("lifetime_ms", "50"),
        ("damage", True),
        ("damage", -1),
        ("cooldown_ms", 0),
        ("pool_size", 100000),
        ("owner", "friend"),
        ("direction", [0, 0, -1]),
        ("target_id", "near"),
        ("script", "res://custom.gd"),
    ],
)
def test_bounded_data_only(key, bad):
    ir = live.arena(24).model_dump()
    ir["player_combat"]["projectile"][key] = bad
    assert validate_game_ir(ir).error_codes == {"schema.invalid"}


@pytest.mark.parametrize("case", ["npc", "no_weapon", "no_action", "no_melee", "overhead", "unreachable"])
def test_invalid_shooter_never_staged(tmp_path, case):
    ir = live.arena(24).model_dump()
    mode = ir["mode_graph"]["modes"][0]
    if case == "npc":
        ir["entities"][0]["components"]["combat"]["projectile"] = {}
    elif case == "no_weapon":
        del ir["player_combat"]["projectile"]
    elif case == "no_action":
        mode["allowed_actions"].remove("shoot")
    elif case == "no_melee":
        del ir["player_combat"]["melee"]
    elif case == "overhead":
        mode["camera"] = "overhead"
    else:
        ir["mode_graph"]["modes"].append(dict(mode, mode_id="unused"))
        mode["allowed_actions"] = ["move", "interact", "attack"]
    with pytest.raises(ValueError, match=r"projectile\.|combat.missing_melee"):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_melee_without_weapon_stays_melee(tmp_path):
    plan = GamePlan3D.model_validate_json(live.FIXTURE.read_bytes())
    plan.player_combat.projectile = None
    ir = assemble_game_ir_v3(plan)
    project = Path(integrate_godot_project("melee", ir, workspace_path=tmp_path))
    assert ir.mode_graph.modes[0].allowed_actions == ["move", "interact", "attack"]
    nodes, _ = _tree(project)
    assert "Projectiles" not in nodes and "HUD/Reticle" not in nodes
    assert "Zone_arena/Player/Melee" in nodes and not list(project.rglob("projectile_3d.gd"))


async def test_worker_replay(tmp_path, worker_socket):
    reports = {}
    for speed in live.SPEEDS:
        for hz in live.RATES:
            case = f"{speed}mps-{hz}hz"

            async def simulate(command, project, env, log, *, case=case, speed=speed, hz=hz):
                driver = project / live.BOT_SCRIPT
                assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
                seed = json.loads((project / "data/world_3d.json").read_bytes())
                profile = seed["entities"]["player"]["combat"]["projectile"]
                assert profile["speed_mps"] == speed and profile["lifetime_ms"] == live.SPEEDS[speed]
                if "--import" not in command:
                    assert command[:2] == ["xvfb-run", "-a"]
                    assert json.loads(Path(command[-2]).read_bytes())["hz"] == hz
                log.write_bytes((EVIDENCE / case / log.name).read_bytes())
                return 0

            worker_socket.side_effect = simulate
            report = await live.run_shots(tmp_path / case, speed, hz)
            live.check_shots(report, speed, hz)
            reports[speed, hz] = report
    live.compare(reports)
    assert worker_socket.await_count == 8
    assert not list(tmp_path.glob("*/candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        (("shots", "near", "damage_count"), 2),
        (("shots", "wall", "distance"), 5),
        (("shots", "far", "ticket"), 1),
        (("shots", "expiry", "distance"), 8),
        (("shots", "friendly", "owner"), False),
        (("health", "friend"), 4),
        (("receipts",), []),
        (("feedback",), []),
        (("pool", "same"), False),
        (("pool", "tickets"), 1),
        (("pool", "size"), 32),
        (("peak",), 1),
    ],
)
def test_broken_observation_fails(path, bad):
    log = (EVIDENCE / "24mps-15hz/bot.log").read_text()
    report = json.loads(log.split("H51 ")[1])
    row = report
    for part in path[:-1]:
        row = row[part]
    row[path[-1]] = bad
    with pytest.raises(AssertionError):
        live.check_shots(report, 24, 15)
