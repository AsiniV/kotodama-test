"""Optional H51 browser run through the owner player and a real worker Web export."""

import json
import os
from pathlib import Path
from uuid import uuid4

from backend.core import paths
from backend.models.schemas import Project
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from tests.generation import ir3_web_live as web
from tests.live.ir3_projectile import arena
from tests.live.ir3_save import snapshot

studio, web_cli = web.studio, web.web_cli
pytestmark = web.PLAYER_REQUIREMENTS


async def test_owner_player(studio, ownership_db):
    browser, _, password = studio
    dest = Path(os.getenv("IR3_PROJECTILE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-projectile"))
    dest.mkdir(exist_ok=True, parents=True)
    pid, job = str(uuid4()), str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, user_id=1, name="Range", status="ready"))
    project = Path(integrate_godot_project(pid, arena(24), workspace_path=paths.project_workspace(pid)))
    html = paths.project_exports(pid, 1) / job / f"{pid}_web.html"
    from backend.services.release_policy import review
    await review(project, arena(24))
    from backend.services import delivery
    delivery.admit(pid, 1, None, project)
    result = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert result.success, result
    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    report = {"chromium": browser.version, "godot": result.godot_version, "health": {}}
    errors, log = [], []
    web.watch_renderer(page, log, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(web.FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    await page.get_by_role("textbox", name="Описание игры").wait_for()
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
        await page.goto(f"{web.FRONTEND}/preview/{pid}")
    frame = await (await page.locator('iframe[title="Игра Godot"]').element_handle()).content_frame()
    canvas = frame.locator("canvas")
    await canvas.focus()
    report["renderer"] = await web.renderer(frame, log)
    await canvas.click()
    await frame.wait_for_function("() => KotodamaPointer.state === 'locked'")
    # Observe the H19 projection after each action. Never inject data into the game.
    for label, near, far in [("capture", 5, 3), ("shoot", 3, 3), ("melee", 0, 3), ("far", 0, 1), ("finish", 0, 0)]:
        if label == "melee":
            await page.keyboard.press("Space")
        elif label != "capture":
            await page.mouse.down()
            await page.mouse.up()
        await page.wait_for_timeout(650)
        data = await snapshot(frame, pid)
        report["health"][label] = data["health"]
        print("H51 Web", label, data["health"], flush=True)
        await canvas.screenshot(path=dest / f"{label}.png")
        assert data["health"] == {
            "near": near,
            "far": far,
            "player": 10,
            "friend": 6,
            "behind": 7,
            "covered": 8,
            "late": 9,
        }
    report["journal"] = data["applied_operations"]
    assert sorted(report["journal"]) == ["defeat:far", "defeat:near"]
    await page.keyboard.press("Escape")
    await frame.wait_for_function("() => !document.pointerLockElement")
    assert not errors, errors
    (dest / "web.json").write_text(json.dumps(report, indent=2) + "\n")
    await page.close()
