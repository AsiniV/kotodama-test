"""Opt-in H27. Exercise one automatic owner Web release per Russian prompt."""

import asyncio
import hashlib
import json
import math
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from backend.core import paths
from backend.models.schemas import GenerationJob
from tests.generation import ir3_web_live as web
from tests.live.ir3_save import snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
FIXTURE = paths.REPO_ROOT / "tests/fixtures/hybrid_loop_v3.json"
ORACLE = json.loads(FIXTURE.read_bytes())
CASES = ORACLE["cases"]


def crew(case):
    return [case.get(role, role) for role in ORACLE["crew"]]


def at_gate(case, positions):
    points = [(positions[key][0], positions[key][2]) for key in crew(case)]
    return len(set(points)) == 3 and all(math.dist(p, ORACLE["gate"]) <= 1.3 for p in points)


def check_web(case, trace):
    """Only the pre-run fixture supplies expected values. Never read a plan, IR or search witness."""
    assert trace["text"] == case["text"] and trace["starts"] == ["new", "loaded", "loaded"]
    assert trace["oracle_sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    states = trace["samples"]
    assert list(states) == [row[0] for row in ORACLE["steps"]]
    assert len(set(crew(case))) == 3
    for name, zone, mode, order, coins, loot, won, defended, benches in ORACLE["steps"]:
        state = states[name]
        assert (state["zone"], state["mode"], state["order"]) == (zone, mode, order), name
        assert state["cook"] == case["cook"] and state["player"] == "player"
        wallet = state["wallet"]
        assert wallet.get("coins", 0) == case.get(coins, coins), name
        assert wallet.get(case["loot"], 0) == case.get(loot, loot), name
        assert wallet[case["ingredient"]] == wallet["water"] == int(order == "requested")
        assert wallet.get("drink", 0) == int(order == "ready")
        assert wallet.get(case["weapon"], 0) == int(coins == "change")
        hp = state["health"]
        assert all(hp[key] > 0 for key in ["player", *crew(case)])
        assert hp[case["enemy"]] == (0 if won else 6)
        assert hp["raider"] == (0 if defended else 12)
        ops = state["operations"]
        assert ("order:cup:served" in ops) == (order == "served")
        assert ("reward:drop" in ops) == won
        if won:
            assert ops["reward:drop"]["cause"] == "defeat:" + case["enemy"]
            assert ops["defeat:" + case["enemy"]]["actor_id"] == "player"
        if defended:
            assert ops["defeat:raider"]["actor_id"] in crew(case)
        placed = [v for v in ops.values() if v["action"] in ("build", "move_build", "remove_build")]
        assert len(placed) == benches, name
        if placed:
            bench = placed[0]
            assert bench["action"] == "build" and bench["object_id"] == "workbench"
            assert [bench["x"], bench["z"]] == ORACLE["bench"] and bench["turn"] == 0
            assert bench["zone_id"] == "cafe"
    assert states["serve"] == states["serve_again"]
    assert states["attack"] == states["attack_again"]
    assert states["place"] == states["place_again"]
    assert states["early_build"]["positions"]["player"][0] == pytest.approx(3, abs=0.25)
    gate = states["move_to_gate"]
    assert at_gate(case, gate["positions"])
    assert any(gate["health"][key] < states["overview"]["health"][key] for key in crew(case))
    assert states["at_counter"] == states["reload"] == states["reopen"]
    pos = states["reopen"]["positions"]
    assert math.dist(pos[case["cook"]], pos["bar"]) <= 1.5
    assert math.dist(pos["player"], pos["bar"]) < 2.3
    events = trace["events"]
    assert "Squad: " + ",".join(sorted(crew(case))) in events
    assert "Order: completed" in events and "Order: victory" in events
    assert [s for s in events if s.startswith("Build: ")] == ["Build: blocked", "Build: placed", "Build: occupied"]
    loads = [i for i, event in enumerate(events) if event.startswith("Godot Engine")]
    assert len(loads) == 3
    for start, end in zip(loads, [*loads[1:], len(events)], strict=True):
        session = events[start:end]
        assert "On duty: " + case["cook"] in session
        assert session.count("Restored bench: " + bench["instance_id"]) == 1


async def play(page, folder, case, trace, *, revision=None, archive_url=None, observe=None):
    pid = trace["project_id"]
    events, errors = trace["events"], []
    web.watch_renderer(page, trace.setdefault("renderer_log", []), errors)

    def console(message):
        line = message.text
        if line.startswith(("Squad:", "Order:", "Build:", "On duty:", "Restored bench:", "Godot Engine")):
            events.append(line)
            print(line, flush=True)
        if "ERROR:" in line:
            errors.append(line)

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", console)

    async def open_game(name):
        async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000) as ready:
            if name == "reload":
                await page.reload()
            elif archive_url:
                await page.goto(archive_url)
            else:
                await page.get_by_role("link", name="Играть", exact=True).click()
        trace["starts"].append((await ready.value).text.split("Local save: ")[-1])
        if archive_url:
            assert page.url == archive_url
            await page.locator("canvas").focus()
            return page
        iframe = page.locator('iframe[title="Игра Godot"]')
        frame = await (await iframe.element_handle()).content_frame()
        assert f"/games/{pid}/{trace['job_id']}/" in frame.url
        await frame.locator("canvas").focus()
        return frame

    async def sample(name, condition=lambda s: True, capture=False):
        for _ in range(120):
            state = await snapshot(frame, pid, revision=revision)
            if condition(state):
                break
            await page.wait_for_timeout(100)
        else:
            await frame.locator("canvas").screenshot(path=folder / f"timeout-{name}.png")
            pytest.fail(f"{name} timeout: {state}, {errors}")
        zone = state["zone_snapshot"]
        data = {
            "zone": zone["zone_id"],
            "mode": state["mode_id"],
            "player": state["player_id"],
            "positions": zone["positions"],
            "wallet": state["inventories"]["player"],
            "cook": state["order"]["worker_id"],
            "order": state["order"]["status"],
            "operations": state["applied_operations"],
            "health": state["health"],
        }
        trace["samples"][name] = data
        print(name, data["zone"], data["mode"], data["wallet"], flush=True)
        if capture:
            # Without screenshot latency, separate the retry from Godot's double-click window.
            await page.wait_for_timeout(700 if archive_url and name == "place" else 250)
            if not archive_url:
                await frame.locator("canvas").screenshot(path=folder / f"{name}.png")

    async def walk(keys, target):
        for _ in range(10):
            pos = (await snapshot(frame, pid, revision=revision))["zone_snapshot"]["positions"]["player"]
            delta = target - pos[0 if keys == "ad" else 2]
            if abs(delta) < 0.21:
                return
            await page.keyboard.press(keys[delta > 0], delay=max(65, int(abs(delta) / 3 * 1000)))
            await page.wait_for_timeout(400)
        pytest.fail(f"Missed {keys} {target} from {pos}")

    async def point(x, z):
        canvas = await frame.locator("canvas").bounding_box()
        # Fixed 18 x 10 m orthographic room. No model geometry or injected game calls.
        scale = canvas["height"] / (1.15 * 18 * 9 / 16)
        return (canvas["x"] + canvas["width"] / 2 + x * scale, canvas["y"] + canvas["height"] / 2 + z * scale)

    press = page.keyboard.press
    start = time.perf_counter()
    frame = await open_game("open")
    await sample("open")
    trace["renderer"] = await web.renderer(frame, trace["renderer_log"])
    # Chromium frame callbacks inside the actual game frame, over the whole active play session.
    await frame.evaluate("""() => {
        window.intervals = [];
        let last;
        function tick(t) {
            if (last !== undefined) intervals.push(t - last);
            last = t;
            requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    }""")
    await page.keyboard.down("a")
    try:
        async with asyncio.timeout(5):
            while (await snapshot(frame, pid, revision=revision))["zone_snapshot"]["positions"]["player"][0] >= -4.05:
                await page.wait_for_timeout(15)
        trace["first_control_ms"] = round((time.perf_counter() - start) * 1000, 1)
    finally:
        await page.keyboard.up("a")
    await page.wait_for_timeout(350)
    await walk("ad", -5.9)
    await press("e")
    await sample("cook", lambda s: s["order"]["status"] == "cooking")
    await walk("ad", -4)
    await walk("ws", -1.4)
    await sample("wait_ready", lambda s: s["order"]["status"] == "ready")
    await press("e")
    await sample("serve", lambda s: s["order"]["status"] == "served")
    await press("e")
    await page.wait_for_timeout(400)
    await sample("serve_again")
    await walk("ws", 1.4)
    await press("e")
    await sample("buy", lambda s: "reward:equip" in s["applied_operations"], True)
    await walk("ws", 0)
    await walk("ad", -1)
    await press("e")
    await sample("hatch", lambda s: s["mode_id"] == "combat" and s["health"]["player"] < 24)
    await press("Space")
    await sample("attack", lambda s: s["health"][case["enemy"]] == 0, True)
    await press("Space")
    await page.wait_for_timeout(500)
    await sample("attack_again")
    await walk("ad", -3)
    await press("e")
    await sample("stairs", lambda s: s["mode_id"] == "walk")
    await walk("ad", 3)
    await press("e")
    await page.wait_for_timeout(450)
    await sample("early_build")
    await walk("ad", 1)
    await press("e")
    await sample("overview", lambda s: s["mode_id"] == "rts")
    await page.mouse.move(*await point(-7.4, -4.1))
    await page.mouse.down()
    await page.mouse.move(*await point(0.5, 0.3), steps=12)
    await page.mouse.up()
    await sample("drag_three", capture=True)
    await page.mouse.click(*await point(*ORACLE["gate"]), button="right")
    await sample(
        "move_to_gate", lambda s: "Order: completed" in events and at_gate(case, s["zone_snapshot"]["positions"]), True
    )
    await page.mouse.click(*await point(6, -2), button="right")
    await sample(
        "repel",
        lambda s: s["health"]["raider"] == 0
        and math.dist(s["zone_snapshot"]["positions"][case["cook"]], [-7, 0, 0]) <= 1.5,
    )
    await press("e")
    await sample("leave_overview", lambda s: s["mode_id"] == "walk")
    await walk("ad", 3)
    await press("e")
    await sample("build_mode", lambda s: s["mode_id"] == "sandbox")
    for step, location, reason in [
        ("block_entrance", (-1, 0.5), "blocked"),
        ("place", ORACLE["bench"], "placed"),
        ("place_again", ORACLE["bench"], "occupied"),
    ]:
        await page.mouse.click(*await point(*location))
        await sample(step, lambda s, reason=reason: "Build: " + reason in events, step != "place_again")
    await press("e")
    await sample("leave_build", lambda s: s["mode_id"] == "walk")
    await walk("ad", -1)
    await press("e")
    await sample("cross_entrance", lambda s: s["mode_id"] == "combat")
    await walk("ad", -3)
    await press("e")
    await sample("return", lambda s: s["mode_id"] == "walk")
    await walk("ad", -5)
    await sample("at_counter", capture=True)
    intervals = await frame.evaluate("() => intervals")
    assert len(intervals) >= 100
    trace["frames"] = len(intervals)
    trace["raf_p95_ms"] = round(sorted(intervals)[math.ceil(len(intervals) * 0.95) - 1], 2)
    samples = [round(n, 3) for n in intervals]
    if observe:
        await observe(frame, samples)
    else:
        (folder / "intervals.json").write_text(json.dumps(samples) + "\n")
    for name in ("reload", "reopen"):
        if name == "reopen" and not archive_url:
            await page.goto(web.FRONTEND + "/projects?project=" + pid)
        frame = await open_game(name)
        await page.wait_for_timeout(500)
        await sample(name, capture=True)
    assert not errors, errors


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
async def test_hybrid_loop(case, studio, ownership_db):
    browser, api, password = studio
    folder = Path(os.getenv("IR3_HYBRID_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-hybrid-loop")) / case["name"]
    folder.mkdir(parents=True, exist_ok=True)
    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    calls, served = [], {}
    page.on("request", lambda r: calls.append(urlsplit(r.url).path))
    page.on("response", lambda r: served.update({urlsplit(r.url).path: r.status}))
    await page.goto(web.FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    await page.get_by_role("textbox", name="Описание игры").fill(case["text"])
    trace = {
        "text": case["text"],
        "oracle_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "chromium": browser.version,
        "starts": [],
        "events": [],
        "samples": {},
    }
    print(case["name"], trace["oracle_sha256"], case["text"], flush=True)
    async with page.expect_response("**" + web.START, timeout=120000) as response:
        start = time.perf_counter()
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
            await asyncio.sleep(0.25)
    trace["generation_s"] = round(time.perf_counter() - start, 3)
    assert pid == run["run_id"] == result["run_id"] == build["run_id"]
    assert calls.count(web.START) == 1 and web.EXPORT + "/request" not in calls
    workspace = paths.project_workspace(pid)
    shutil.copytree(workspace / "playtests/run-1", folder / "worker", dirs_exist_ok=True)
    assert build["status"] == "ready", result.get("error_message")
    assert result["result"]["rooms_visited"] == ["cafe", "dungeon", "cafe", "dungeon", "cafe"]
    await web.assert_finished(ownership_db, pid, pid, 1)
    async with ownership_db() as db:
        job = await db.get(GenerationJob, pid)
        assert job.wizard["text_description"] == trace["text"]
        assert job.wizard["progression_check"]["status"] == "reachable"
        (folder / "plan.json").write_text(json.dumps(job.wizard["plan"], indent=2, ensure_ascii=False) + "\n")
    trace.update(project_id=pid, job_id=build["job_id"])
    await page.get_by_role("link", name="Играть", exact=True).wait_for()
    await web.check_zip(api, page, pid, build["job_id"], folder)
    data = (folder / f"{pid}_web.zip").read_bytes()
    trace.update(zip_bytes=len(data), zip_sha256=hashlib.sha256(data).hexdigest())
    try:
        await play(page, folder, case, trace)
    finally:
        (folder / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
    for ext in ("html", "js", "wasm", "pck"):
        assert served[f"/games/{pid}/{build['job_id']}/{pid}_web.{ext}"] == 200
    print({k: v for k, v in trace.items() if k not in ("text", "events", "samples")})
    check_web(case, trace)
