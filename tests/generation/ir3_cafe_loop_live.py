"""H20 opt-in. The H12 studio fixture starts a private API and uses only local inference and IPC."""

import asyncio
import json
import math
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select

from backend.core import paths
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import CafeLoop3D, GamePlan3D
from backend.services import orchestration
from backend.services.cafe_plan import cafe_terms
from backend.services.godot_v3 import cafe_loop, round_trip
from backend.services.godot_v3.route import RoutePlan, Step, play_route, read_trace
from tests.generation import ir3_web_live as web
from tests.live.ir3_save import snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
CASES = json.loads((paths.REPO_ROOT / "tests/fixtures/cafe_loop_v3.json").read_bytes())
LANDING = RoutePlan(route=[Step(action="move_right", ticks=60), Step(action="interact", ticks=8)])


def check_terms(case, terms):
    assert terms.payment == case["paid"] and terms.price == case["price"]
    assert case["initial"] == 0 and case["paid"] - case["price"] == case["change"]
    for field in ("drink", "enemy", "loot", "weapon", "recipe", "cafe", "dungeon"):
        if field in case:
            assert getattr(terms, field) == case[field]


def check_no_drop(trace, c):
    crossing, hit, returned, end = (trace.samples[i] for i in (10, 11, 13, 17))
    assert ["zone", c.cafe, c.dungeon, "ok"] in crossing.events
    assert ["defeat", c.enemy, "player", f"defeat:{c.enemy}"] in hit.events
    assert ["zone", c.dungeon, c.cafe, "ok"] in returned.events
    assert ["target", "menu", "player"] in end.events
    for s in (hit, returned, end):
        assert s.economy.health[c.enemy] == 0 and s.operations[-1] == f"defeat:{c.enemy}"
        assert c.loot not in s.inventory and c.recipe not in s.inventory
        assert f"Find {c.loot}" in s.hud and "Recipe unlocked" not in s.hud


def check_control(trace, c):
    hit = next(s for s in trace.samples if s.action == "attack")
    assert ["hit", c.enemy, "player", "2", "4"] in hit.events
    assert hit.economy.damage == 2 and hit.economy.health[c.enemy] == 4
    assert hit.inventory["coins"] == c.payment and c.weapon not in hit.inventory
    assert hit.operations[-1] == "order:cup:served"
    end = trace.samples[-1]
    assert end.zone == c.cafe and end.inventory == hit.inventory and end.operations == hit.operations


def check_landing(trace, c):
    landing = trace.samples[-1]
    assert landing.zone == c.dungeon
    enemy = landing.economy.bodies[c.enemy]
    assert abs(enemy[1]) < 0.02 and 2.5 < math.dist(landing.position, enemy) <= 3.01


def check_web(case, trace):
    """Independent expected balances, causes and outcomes, also applied to saved evidence offline."""
    c = CafeLoop3D.model_validate(trace["terms"])
    check_terms(case, c)
    assert trace["text"] == case["text"] and trace["starts"] == ["new", "loaded", "loaded", "loaded"]
    states = trace["samples"]
    assert list(states) == [
        "start",
        "cooking",
        "ready",
        "paid",
        "armed",
        "combat",
        "won",
        "restored_loot",
        "returned",
        "restored_cafe",
        "used",
        "retry",
        "restored_product",
    ]
    wallet = {c.ingredient: 1}
    ops = []
    order = "requested"
    defeat = f"defeat:{c.enemy}"
    for i, (name, state) in enumerate(states.items()):
        if name == "cooking":
            order = "cooking"
            wallet[c.ingredient] = 0
            ops.append("order:cup:cooking")
        if name == "ready":
            order = "ready"
            wallet[c.drink] = 1
            ops.append("order:cup:ready")
        if name == "paid":
            order = "served"
            wallet.update({c.drink: 0, "coins": case["paid"]})
            ops.append("order:cup:served")
        if name == "armed":
            wallet.update({c.weapon: 1, "coins": case["change"]})
            ops.extend(["exchange:shop:1", "reward:arm"])
        if name == "won":
            wallet[c.loot] = 1
            ops.extend([defeat, "reward:drop", "reward:learn"])
        if name == "used":
            wallet.update({c.loot: 0, c.recipe: 1})
            ops.append("exchange:menu:1")
        away = name in ("combat", "won", "restored_loot")
        assert state["zone"] == (c.dungeon if away else c.cafe)
        assert state["mode_id"] == ("combat" if away else "walk")
        assert state["order"] == order and state["inventory"] == wallet, name
        assert state["health"][c.enemy] == (6 if i < 6 else 0)
        assert 0 < state["health"]["player"] <= 24
        journal = state["applied_operations"]
        assert list(journal) == ops and all(op["actor_id"] == "player" for op in journal.values())
        for key, action, cause in (
            ("arm", "equip", "exchange:shop:1"),
            ("drop", "grant", defeat),
            ("learn", "unlock", "reward:drop"),
        ):
            if "reward:" + key in journal:
                assert journal["reward:" + key] == {"action": action, "actor_id": "player", "cause": cause}
    assert states["combat"]["health"]["player"] < 24
    for before, after in (
        ("won", "restored_loot"),
        ("returned", "restored_cafe"),
        ("used", "retry"),
        ("retry", "restored_product"),
    ):
        assert states[before] == states[after]


async def play(page, folder, pid, c, trace):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)

    async def open_game(first=False):
        async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000) as ready:
            if first:
                await page.get_by_role("link", name="Играть", exact=True).click()
            else:
                await page.reload()
        trace["starts"].append((await ready.value).text.split("Local save: ")[-1])
        iframe = page.locator('iframe[title="Игра Godot"]')
        frame = await (await iframe.element_handle()).content_frame()
        assert f"/games/{pid}/{trace['job_id']}/" in frame.url
        await frame.locator("canvas").focus()
        await page.wait_for_timeout(400)
        return frame

    async def sample(name, condition=lambda s: True, *, capture=False):
        for _ in range(120):
            state = await snapshot(frame, pid)
            if condition(state):
                break
            await page.wait_for_timeout(100)
        else:
            pytest.fail(f"{name} timeout: {state}")
        assert state["player_id"] == "player"
        sample = {
            "zone": state["zone_snapshot"]["zone_id"],
            "mode_id": state["mode_id"],
            "order": state["order"]["status"],
            "inventory": state["inventories"]["player"],
            "health": state["health"],
            "applied_operations": state["applied_operations"],
        }
        trace["samples"][name] = sample
        print(name, sample["zone"], sample["order"], sample["inventory"], sample["health"], flush=True)
        if capture:
            await page.wait_for_timeout(300)
            await frame.locator("canvas").screenshot(path=folder / f"{name}.png")

    async def walk(keys, target):
        # H19 checkpoints are read-only feedback. Project onto the fixed overhead camera axes.
        yaw = math.radians(22)
        for _ in range(10):
            x, _, z = (await snapshot(frame, pid))["zone_snapshot"]["positions"]["player"]
            right = x * math.cos(yaw) - z * math.sin(yaw)
            down = x * math.sin(yaw) + z * math.cos(yaw)
            delta = target - (right if keys == "ad" else down)
            if abs(delta) < 0.22:
                return
            await page.keyboard.press(keys[delta > 0], delay=max(75, int(abs(delta) / 3 * 1000)))
            await page.wait_for_timeout(500)
        pytest.fail(f"Missed {keys} {target} from {right}, {down}")

    press = page.keyboard.press
    frame = await open_game(first=True)
    await sample("start")
    await walk("ad", -1.95)
    await press("e")
    await sample("cooking", lambda s: s["order"]["status"] == "cooking")
    await walk("ad", 0)
    await walk("ws", -1.45)
    await sample("ready", lambda s: s["order"]["status"] == "ready")
    await press("e")
    await sample("paid", lambda s: s["order"]["status"] == "served")
    await walk("ws", 1.45)
    await press("e")
    await sample("armed", lambda s: "reward:arm" in s["applied_operations"], capture=True)
    await walk("ws", 0)
    await walk("ad", 3)
    await press("e")
    await sample("combat", lambda s: s["mode_id"] == "combat" and s["health"]["player"] < 24)
    await press("Space")
    await sample("won", lambda s: s["health"][c.enemy] == 0)
    frame = await open_game()
    await sample("restored_loot", capture=True)
    await walk("ad", -3)
    await press("e")
    await sample("returned", lambda s: s["mode_id"] == "walk")
    frame = await open_game()
    await sample("restored_cafe", capture=True)
    await walk("ad", -1.95)
    await walk("ws", -2.45)
    await press("e")
    await sample("used", lambda s: "exchange:menu:1" in s["applied_operations"])
    await press("e")
    await page.wait_for_timeout(500)
    await sample("retry")
    frame = await open_game()
    await sample("restored_product", capture=True)
    assert not errors, errors


@pytest.mark.parametrize("name", ["coffee", "tea", "missing_drop"])
async def test_cafe_loop(name, studio, ownership_db, monkeypatch, tmp_path):
    browser, api, password = studio
    case = CASES[int(name == "tea")]
    folder = Path(os.getenv("IR3_CAFE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-cafe-loop")) / name
    folder.mkdir(parents=True, exist_ok=True)
    if name == "missing_drop":
        # Fault in private assembly, never in the input driver. Keep both doors, melee and defeat intact.
        integrate = orchestration.integrate_godot_project
        replay = round_trip.play_route

        def break_drop(*args, **kwargs):
            project = Path(integrate(*args, **kwargs))
            path = project / "data/world_3d.json"
            seed = json.loads(path.read_bytes())
            del seed["rewards"]["defeated:" + case["enemy"]]
            path.write_text(json.dumps(seed))
            return str(project)

        async def record(project, output, plan):
            trace = await replay(project, output, plan)
            shutil.copytree(output, folder / "worker", dirs_exist_ok=True)
            return trace

        monkeypatch.setattr(orchestration, "integrate_godot_project", break_drop)
        monkeypatch.setattr(round_trip, "play_route", record)

    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    calls = []
    page.on("request", lambda r: calls.append(urlsplit(r.url).path))
    await page.goto(web.FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    await page.get_by_role("textbox", name="Описание игры").fill(case["text"])
    print(name, browser.version, case["text"], flush=True)
    async with page.expect_response("**" + web.START, timeout=120000) as response:
        await page.get_by_role("button", name="Создать игру").click()
    run = await (await response.value).json()
    assert "project_id" in run, run
    pid = run["project_id"]
    await page.wait_for_url(f"**/projects?project={pid}")
    async with asyncio.timeout(180):
        while True:
            result = await web.status(api, pid)
            build = result["web_export"]
            if build["status"] in ("ready", "failed", "blocked"):
                break
            await asyncio.sleep(1)
    assert pid == run["run_id"] == result["run_id"] == build["run_id"]
    assert calls.count(web.START) == 1 and web.EXPORT + "/request" not in calls
    async with ownership_db() as db:
        job = await db.get(GenerationJob, pid)
        assert job.wizard["text_description"] == case["text"]
        plan = GamePlan3D.model_validate(job.wizard["plan"])
        terms = cafe_terms(plan)
        assert terms
        check_terms(case, terms)
        print(pid, build["status"], terms, flush=True)
        if name == "missing_drop":
            assert build["status"] == "blocked" and build["job_id"] is None
            assert "loot journal" in result["error_message"], result
            assert not await db.scalar(select(ProjectTokenReservation))
            assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
            await web.unavailable(api, pid)
            check_no_drop(read_trace(folder / "worker", cafe_loop.inputs()), terms)
            print(result["error_message"], "debits=0 holds=0")
            return

    assert build["status"] == "ready", result
    await web.assert_finished(ownership_db, pid, pid, 1)
    workspace = paths.project_workspace(pid)
    shutil.copytree(workspace / "playtests/run-1", folder / "worker", dirs_exist_ok=True)
    round_trip.verify(plan, read_trace(folder / "worker", cafe_loop.inputs()))
    assert result["result"]["rooms_visited"] == [terms.cafe, terms.dungeon, terms.cafe]
    trace = {
        "text": case["text"],
        "terms": terms.model_dump(),
        "project_id": pid,
        "job_id": build["job_id"],
        "chromium": browser.version,
        "starts": [],
        "samples": {},
    }
    await play(page, folder, pid, terms, trace)
    (folder / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
    check_web(case, trace)
    if name == "coffee":
        project = workspace / paths.GODOT_PROJECT_DIR_NAME
        check_landing(await play_route(project, tmp_path / "landing", LANDING), terms)
        check_control(await play_route(project, tmp_path / "unarmed", cafe_loop.inputs(buy=False)), terms)
        for probe in ("landing", "unarmed"):
            shutil.copytree(tmp_path / probe, folder / probe, dirs_exist_ok=True)
