"""H50 opt-in. Worker Web export in the actual Next.js owner player, with browser input only."""

import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from backend.core import paths
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import ir3_web_live as web
from tests.live.ir3_save import key, snapshot

studio, web_cli = web.studio, web.web_cli
pytestmark = web.PLAYER_REQUIREMENTS


def plan():
    return {
        **json.loads((paths.REPO_ROOT / "tests/fixtures/melee_plan_v3.json").read_bytes()),
        "first_person_zone": "arena",
    }


async def test_player(studio, ownership_db):
    browser, _, password = studio
    folder = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-first-person"))
    folder.mkdir(parents=True, exist_ok=True)
    pid, job = str(uuid4()), str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, user_id=1, name="First person", status="ready"))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan()))
    project = Path(integrate_godot_project(pid, ir, workspace_path=paths.project_workspace(pid)))
    html = paths.project_exports(pid, 1) / job / f"{pid}_web.html"
    from backend.services.release_policy import review
    await review(project, ir)
    from backend.services import delivery
    delivery.admit(pid, 1, None, project)
    result = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert result.success, result
    context = await browser.new_context(viewport={"width": 1366, "height": 900})
    page = await context.new_page()
    report = {"godot": result.godot_version, "chromium": browser.version, "samples": {}, "events": []}
    report["pck_sha256"] = hashlib.sha256(html.with_suffix(".pck").read_bytes()).hexdigest()
    try:
        await page.goto(web.FRONTEND + "/")
        await page.get_by_label("Электронная почта").fill("alice@example.org")
        await page.get_by_label("Пароль").fill(password)
        await page.get_by_role("button", name="Войти", exact=True).click()
        await page.get_by_role("textbox", name="Описание игры").wait_for()
        await play(page, folder, pid, report)
        check(report)
    finally:
        (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        await context.close()


async def play(page, folder, pid, report):
    log, errors = [], []
    web.watch_renderer(page, log, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))

    def observe(message):
        line = message.text
        if line.startswith("First person: "):
            status, angles, caption = line.removeprefix("First person: ").split(" / ")
            pitch, yaw, roll = map(float, angles.strip("()").split(","))
            report["events"].append(
                {
                    "status": status,
                    "pitch": pitch,
                    "yaw": yaw,
                    "roll": roll,
                    "caption": caption,
                }
            )
            print(line, flush=True)
        if "ERROR:" in line:
            errors.append(line)
            print(line, flush=True)

    page.on("console", observe)
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
        await page.goto(f"{web.FRONTEND}/preview/{pid}")
    iframe = page.locator('iframe[title="Игра Godot"]')
    frame = await (await iframe.element_handle()).content_frame()
    canvas = frame.locator("canvas")
    await canvas.focus()
    report["renderer"] = await web.renderer(frame, log)

    async def sample(name):
        await page.wait_for_timeout(450)
        state = await snapshot(frame, pid)
        data = await frame.evaluate("""() => ({
            lock: document.pointerLockElement === document.querySelector("canvas"),
            pointer: KotodamaPointer.state, cursor: getComputedStyle(document.querySelector("canvas")).cursor,
            visible: document.visibilityState
        })""")
        data.update(
            mode=state["mode_id"],
            zone=state["zone_snapshot"]["zone_id"],
            player=state["zone_snapshot"]["positions"]["player"],
            paused=state["paused"],
        )
        print(name, data, flush=True)
        report["samples"][name] = data
        image = await canvas.screenshot(path=folder / f"{name}.png")
        data["sha256"] = hashlib.sha256(image).hexdigest()

    # Playwright normally forces all tabs to report focus even in the background.
    cdp = await page.context.new_cdp_session(page)
    await cdp.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
    box = await canvas.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    async def enter():
        await canvas.focus()
        # H15's cafe uses a 22-degree overhead view. Approach its east door.
        await page.keyboard.press("d", delay=920)
        await page.keyboard.press("s", delay=375)
        await page.keyboard.press("e")
        await frame.wait_for_function(
            "k => JSON.parse(JSON.parse(localStorage[k]).payload).mode_id === 'first_person'",
            arg=key(pid),
            timeout=5000,
        )

    async def controls(after):
        await page.get_by_role("button", name="Управление", exact=True).click()
        await page.get_by_role("dialog").wait_for()
        await page.get_by_role("button", name="Закрыть").click()
        await page.get_by_role("dialog").wait_for(state="hidden")
        report.setdefault("controls", []).append(after)

    async def music(expected):
        await canvas.click(position={"x": box["width"] - 90, "y": 35})
        await frame.wait_for_function(
            "args => localStorage[args[0]] === args[1]", arg=[key(pid) + ".music", expected], timeout=3000
        )
        assert not await frame.evaluate("!!document.pointerLockElement")
        report.setdefault("music", []).append(expected)

    await sample("cafe")
    await enter()
    await sample("ready")
    await canvas.click()
    await sample("locked")
    await page.mouse.move(x - 393, y + 100, steps=20)
    await sample("turn")
    await page.keyboard.press("w", delay=300)
    await sample("walk")
    await page.mouse.move(x - 393, y + 520, steps=10)
    await page.keyboard.press("Escape")
    await sample("escape")
    await controls("escape")
    await music("off")
    await page.wait_for_timeout(1300)
    await canvas.click()
    await sample("again")
    await page.mouse.move(x, y - 860, steps=12)
    await page.keyboard.down("w")
    await page.wait_for_timeout(120)
    tab = await page.context.new_page()
    other = await page.context.new_cdp_session(tab)
    await other.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
    assert (await cdp.send("Browser.getWindowForTarget"))["windowId"] == (
        await other.send("Browser.getWindowForTarget")
    )["windowId"]
    await tab.bring_to_front()
    assert await tab.evaluate("document.hasFocus()")
    await page.wait_for_timeout(500)
    report["away"] = await frame.evaluate("""() => ({
        visibility: document.visibilityState, focused: document.hasFocus(),
        lock: !!document.pointerLockElement, pointer: KotodamaPointer.state
    })""")
    print("away", report["away"], flush=True)
    await page.bring_to_front()
    assert await frame.evaluate("document.hasFocus()")
    await sample("back")
    await sample("held")
    await page.keyboard.up("w")
    await tab.close()
    await controls("back")
    await music("on")
    await canvas.click()
    await sample("resumed")
    await page.mouse.move(x, y + 435, steps=12)
    state = await snapshot(frame, pid)
    distance = 3 + state["zone_snapshot"]["positions"]["player"][0]
    await page.keyboard.press("w", delay=int(distance * 1000 / 3))
    await sample("exit")
    await page.keyboard.press("e")
    await sample("returned")
    await controls("returned")

    # Real Chromium policy rejection: reload the same export without the sandbox capability.
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=30000):
        await iframe.evaluate("el => { el.sandbox.remove('allow-pointer-lock'); el.src = el.src; }")
    frame = await (await iframe.element_handle()).content_frame()
    canvas = frame.locator("canvas")
    await page.wait_for_timeout(450)
    await enter()
    await canvas.click()
    await sample("denied")
    await music("off")
    await controls("denied")
    await canvas.focus()
    await page.keyboard.press("a", delay=990)
    await page.keyboard.press("e")
    await sample("fallback")
    assert not errors, errors


def check(report):
    samples = report["samples"]
    for name in (
        "cafe",
        "ready",
        "locked",
        "turn",
        "walk",
        "escape",
        "again",
        "back",
        "held",
        "resumed",
        "exit",
        "returned",
        "denied",
        "fallback",
    ):
        row = samples[name]
        locked = name in {"locked", "turn", "walk", "again", "resumed", "exit"}
        cafe = name in {"cafe", "returned", "fallback"}
        assert (row["zone"], row["mode"]) == (("cafe", "walk") if cafe else ("arena", "first_person"))
        assert row["lock"] is locked and not row["paused"] and row["visible"] == "visible", name
        assert row["pointer"] == ("locked" if locked else "denied" if name == "denied" else "free")
        assert locked or row["cursor"] != "none"
    events = report["events"]
    pitches = [e["pitch"] for e in events]
    assert min(pitches) == pytest.approx(-80, abs=0.01)
    assert max(pitches) == pytest.approx(80, abs=0.01)
    assert all(abs(e["roll"]) < 0.01 for e in events)
    assert any(e["status"] == "free" and abs(e["yaw"] - 90) < 2 for e in events)
    assert any(e["status"] == "denied" and "Click to retry" in e["caption"] for e in events)
    assert samples["turn"]["sha256"] != samples["locked"]["sha256"]
    assert samples["ready"]["player"] == samples["turn"]["player"] == [0, 0, 0]
    x, y, z = samples["walk"]["player"]
    assert x < -0.5 and abs(y) < 0.01 and abs(z) < 0.05
    assert samples["escape"]["player"] == samples["again"]["player"] == [x, y, z]
    away = report["away"]
    assert not away["focused"] and not away["lock"] and away["pointer"] == "blurred"
    assert samples["back"]["player"] == samples["held"]["player"] == samples["resumed"]["player"]
    assert samples["exit"]["player"][0] < -2.4
    assert samples["cafe"]["sha256"] == samples["returned"]["sha256"]
    assert report["music"] == ["off", "on", "off"]
    assert report["controls"] == ["escape", "back", "returned", "denied"]
