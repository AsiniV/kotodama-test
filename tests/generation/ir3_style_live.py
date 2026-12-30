"""Opt-in H33. Two H31 props, two rooms and the real H21 wheel in the published owner player."""

import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from PIL import Image

from backend.core import paths
from backend.models.schemas import Project
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_v3 import build_model_candidate
from tests.fixtures.style_v3 import rooms
from tests.generation import ir3_web_live as web
from tests.live import ir3_blender_worker
from tests.live.ir3_save import snapshot
from tests.live.ir3_style_metrics import composition

studio, web_cli, worker = web.studio, web.web_cli, ir3_blender_worker.worker
pytestmark = [
    *web.PLAYER_REQUIREMENTS,
    pytest.mark.skipif(not os.getenv("IR3_WEB_GPU"), reason="Set IR3_WEB_GPU to the expected GPU (e.g. 8060S)"),
]


async def observe(page, folder, pid, job, effect):
    log, errors, views = [], [], {}
    web.watch_renderer(page, log, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
        await page.goto(f"{web.FRONTEND}/preview/{pid}")
    iframe = page.locator('iframe[title="Игра Godot"]')
    frame = await (await iframe.element_handle()).content_frame()
    assert f"/games/{pid}/{job}/" in frame.url
    canvas = frame.locator("canvas")
    await canvas.focus()
    info = await web.renderer(frame, log)

    async def capture(zone, mode, name):
        await page.wait_for_timeout(450)
        state = await snapshot(frame, pid)
        assert (state["zone_snapshot"]["zone_id"], state["mode_id"]) == (zone, mode)
        path = folder / f"{name}.png"
        await canvas.screenshot(path=path)
        views[name] = {"zone": zone, "mode": mode, "player": state["zone_snapshot"]["positions"]["player"]}
        if mode == "rts":
            with Image.open(path) as image:
                views[name].update(composition(np.asarray(image.convert("RGB")), zone, name.split("-")[-1]))
            intervals = await frame.evaluate("""() => new Promise(resolve => {
                const times = [];
                function sample(now) {
                    times.push(now);
                    if (times.length === 91) resolve(times.slice(1).map((t, i) => t - times[i]));
                    else requestAnimationFrame(sample);
                }
                requestAnimationFrame(sample);
            })""")
            views[name].update(frames=len(intervals), raf_p95_ms=round(sorted(intervals)[85], 2))
            print(name, views[name], flush=True)

    for zone, mode in (("cafe", "walk"), ("dungeon", "combat")):
        await capture(zone, mode, f"{effect}-{zone}")
        await page.keyboard.press("e", delay=100)
        await capture(zone, "rts", f"{effect}-{zone}-far")
        await canvas.hover()
        for _ in range(2):
            await page.mouse.wheel(0, -100)
            await page.wait_for_timeout(150)
        await capture(zone, "rts", f"{effect}-{zone}-near")
        await page.keyboard.press("e", delay=100)
        await page.wait_for_timeout(300)
        if zone == "cafe":
            await page.keyboard.press("d", delay=860)
        else:
            await page.keyboard.press("a", delay=430)
        await page.wait_for_timeout(350)
        await page.keyboard.press("e", delay=100)
    await capture("dungeon", "combat", f"{effect}-prize")
    wallet = (await snapshot(frame, pid))["inventories"]["player"]
    assert wallet == {"prize_dungeon": 1}
    assert f"Style3D: {effect}" in log, log
    assert not errors, errors
    return {"renderer": info, "log": log, "errors": errors, "views": views, "inventory": wallet}


@pytest.mark.parametrize("missing", [False, True], ids=["published", "missing-effect"])
async def test_style_player(studio, ownership_db, worker, missing):
    browser, _, password = studio
    folder = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-style"))
    if missing:
        folder /= "missing"
    folder.mkdir(parents=True, exist_ok=True)
    pid, job = str(uuid4()), str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, user_id=1, name="Style", status="ready"))
    project = await build_model_candidate(pid, rooms(), workspace_path=paths.project_workspace(pid), account_id=1)
    from backend.services.release_policy import review
    await review(project, rooms())
    from backend.services import delivery
    delivery.admit(pid, 1, None, project)
    if missing:
        # Fault injection in this private candidate only. No high-contrast preference on this run.
        (project / "scripts/modules/ink.gdshader").unlink()
    html = paths.project_exports(pid, 1) / job / f"{pid}_web.html"
    result = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    if missing:
        assert not result.success and "STANDARD_ONLY" in result.error_message and not html.exists()
        return
    assert result.success and result.godot_version.startswith("4.3."), result
    preset = (project / "export_presets.cfg").read_text()
    assert 'name="Web"' in preset and "variant/thread_support=false" in preset
    report = {
        "godot": result.godot_version,
        "chromium": browser.version,
        "project": pid,
        "job": job,
        "missing_shader": missing,
        "preset": preset.split("html/head_include=")[0],
        "pck_sha256": hashlib.sha256(html.with_suffix(".pck").read_bytes()).hexdigest(),
        "models": {p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in project.rglob("*.glb")},
    }
    assert len(report["models"]) == 2
    effects = ("basic",) if missing else ("ink", "basic")
    for effect in effects:
        page = await browser.new_page(viewport={"width": 1366, "height": 900})
        if effect == "basic" and not missing:
            await page.emulate_media(contrast="more")
        await page.goto(web.FRONTEND + "/")
        await page.get_by_label("Электронная почта").fill("alice@example.org")
        await page.get_by_label("Пароль").fill(password)
        await page.get_by_role("button", name="Войти", exact=True).click()
        await page.get_by_role("textbox", name="Описание игры").wait_for()
        report[effect] = await observe(page, folder, pid, job, effect)
        await page.close()
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
