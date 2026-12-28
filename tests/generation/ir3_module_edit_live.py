"""Opt-in H40. Use the same browser profile and preview origin for both automatic Web releases."""

import asyncio
import hashlib
import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from backend.core import paths
from backend.models.schemas import GenerationJob, Project, ProjectTokenReservation, TokenLedger
from tests.generation import ir3_hybrid_loop_live as hybrid
from tests.generation import ir3_model_pipeline_live as h31
from tests.generation import ir3_web_live as web
from tests.live.ir3_save import key, snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
worker = h31.worker
PROMPT = "Добавь над кафе второй этаж с залом и лестницей туда и обратно. Сохрани мой верстак, деньги и состав команды"
CASE = hybrid.CASES[0]


def hashes(project):
    return {
        str(p.relative_to(project)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(project.rglob("*"))
        if p.is_file()
    }


async def debits(db, pid):
    assert await db.get(ProjectTokenReservation, pid) is None
    rows = (
        await db.execute(select(TokenLedger).where(TokenLedger.project_id == pid).order_by(TokenLedger.id))
    ).scalars()
    return [[row.user_id, row.token_type, row.ref_id, row.delta] for row in rows]


async def release(api, pid, run):
    async with asyncio.timeout(200):
        while True:
            result = await web.status(api, pid)
            build = result["web_export"]
            assert run == result["run_id"] == build["run_id"]
            if build["status"] in ("ready", "failed", "blocked"):
                assert build["status"] == "ready", result
                return build["job_id"], result["result"]["rooms_visited"]
            await asyncio.sleep(0.5)


async def open_game(page, pid, job, *, reload=False):
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000) as ready:
        if reload:
            await page.reload()
        else:
            await page.get_by_role("link", name="Играть", exact=True).click()
    message = (await ready.value).text
    print(message, flush=True)
    assert message.endswith("Local save: loaded")
    iframe = page.locator('iframe[title="Игра Godot"]')
    frame = await (await iframe.element_handle()).content_frame()
    assert f"/games/{pid}/{job}/" in frame.url
    await frame.locator("canvas").focus()
    await page.wait_for_timeout(500)
    return frame


async def revision_save(frame, pid, rid):
    return await frame.evaluate("k => JSON.parse(JSON.parse(localStorage[k]).payload)", key(pid) + "." + rid)


async def walk(page, frame, pid, rid, keys, target):
    for _ in range(12):
        pos = (await revision_save(frame, pid, rid))["zone_snapshot"]["positions"]["player"]
        delta = target - pos[0 if keys == "ad" else 2]
        if abs(delta) < 0.21:
            return
        await page.keyboard.press(keys[delta > 0], delay=max(65, int(abs(delta) / 3 * 1000)))
        await page.wait_for_timeout(400)
    raise AssertionError(f"Missed {keys} {target} from {pos}")


def check_save(old, current, zone):
    assert current["zone_snapshot"]["zone_id"] == zone
    for field in ("player_id", "inventories", "health", "flags", "applied_operations", "order", "mode_id"):
        assert old[field] == current[field], field
    assert old["player_id"] == "player" and old["inventories"]["player"]["coins"] == CASE["change"]
    assert old["inventories"]["player"][CASE["loot"]] == CASE["left"]
    assert any(v.get("object_id") == "workbench" for v in old["applied_operations"].values())
    home = current["zone_snapshot"]["positions"] if zone == "cafe" else current["inactive_zones"]["cafe"]
    for member in hybrid.crew(CASE):
        assert home[member] == old["zone_snapshot"]["positions"][member]
        assert current["health"][member] > 0


async def saved_cafe(page, api, password, ownership_db, folder):
    await page.goto(web.FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    await page.get_by_role("textbox", name="Описание игры").fill(CASE["text"])
    async with page.expect_response("**" + web.START, timeout=120000) as response:
        await page.get_by_role("button", name="Создать игру").click()
    run = await (await response.value).json()
    assert "project_id" in run, run
    pid = run["project_id"]
    project = paths.godot_project_path(pid)
    original, _ = await release(api, pid, pid)
    await web.assert_finished(ownership_db, pid, pid, 1)
    before = hashes(project)
    game = {
        "project_id": pid,
        "job_id": original,
        "starts": [],
        "events": [],
        "samples": {},
        "text": CASE["text"],
        "oracle_sha256": hashlib.sha256(hybrid.FIXTURE.read_bytes()).hexdigest(),
    }
    await hybrid.play(page, folder, CASE, game)
    hybrid.check_web(CASE, game)
    frame = await (await page.locator("iframe").element_handle()).content_frame()
    old = await snapshot(frame, pid)
    return pid, original, before, game, old


async def test_edit(studio, ownership_db, bearer_for):
    browser, api, password = studio
    folder = Path(os.getenv("IR3_EDIT_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-module-edit"))
    folder.mkdir(parents=True, exist_ok=True)
    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    calls, events, errors = [], [], []
    page.on("request", lambda r: calls.append(urlsplit(r.url).path))
    page.on("console", lambda m: events.append(m.text) if "Restored bench:" in m.text else None)
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    pid, original, before, game, old = await saved_cafe(page, api, password, ownership_db, folder)
    project = paths.godot_project_path(pid)
    await page.goto(web.FRONTEND + "/projects?project=" + pid)
    url = f"{web.GEN}/{pid}/edit"
    async with ownership_db.begin() as db:
        db.add(Project(user_id=2, name="Other project"))
    denied = await api.post(url, json={"text_description": PROMPT}, headers=bearer_for(2))
    assert denied.status_code == 404
    await page.get_by_role("textbox", name="Описание изменения").fill(PROMPT)
    async with page.expect_response("**" + url, timeout=120000) as response:
        await page.get_by_role("button", name="Изменить игру", exact=False).click()
    edit = await (await response.value).json()
    assert edit.get("project_id") == pid and edit["run_id"] != pid, edit
    rid = edit["run_id"]
    job, rooms = await release(api, pid, rid)
    assert rooms == ["cafe", "upper_hall", "cafe"] and job != original
    assert calls.count(web.START) == calls.count(url) == 1 and web.EXPORT + "/request" not in calls
    after = hashes(project)
    assert before.items() <= after.items()
    async with ownership_db() as db:
        ledger = await debits(db, pid)
        assert ledger == [[1, "generation", pid, -1], [1, "edit", rid, -1]]
        job_row = await db.get(GenerationJob, rid)
        assert job_row.status == "completed" and job_row.wizard["text_description"] == PROMPT
        addition = job_row.wizard["extension"]
    trace = {
        "chromium": browser.version,
        "renderer": game["renderer"],
        "project_id": pid,
        "first_job": original,
        "edit_job": job,
        "prompt": PROMPT,
        "addition": addition,
        "other_owner": denied.status_code,
        "ledger": ledger,
        "rooms": rooms,
        "before": before,
        "after": after,
        "saves": {"old": old},
    }
    shutil.copytree(project.parent / "playtests/run-floor", folder / "worker", dirs_exist_ok=True)
    await page.get_by_role("link", name="Играть", exact=True).wait_for()
    await web.check_zip(api, page, pid, job, folder)
    trace["zip_sha256"] = hashlib.sha256((folder / f"{pid}_web.zip").read_bytes()).hexdigest()

    async def sample(name, zone):
        for _ in range(100):
            current = await revision_save(frame, pid, rid)
            if current["zone_snapshot"]["zone_id"] == zone:
                break
            await page.wait_for_timeout(100)
        trace["saves"][name] = current
        await page.wait_for_timeout(300)
        await frame.locator("canvas").screenshot(path=folder / f"{name}.png")
        print(name, current["zone_snapshot"]["zone_id"], current["inventories"], flush=True)
        check_save(old, current, zone)
        return current

    try:
        events.clear()
        frame = await open_game(page, pid, job)
        loaded = await sample("loaded", "cafe")
        assert old["zone_snapshot"]["positions"].items() <= loaded["zone_snapshot"]["positions"].items()
        await walk(page, frame, pid, rid, "ad", -5.8)
        await walk(page, frame, pid, rid, "ws", 2.8)
        await page.keyboard.press("e")
        await sample("upstairs", "upper_hall")
        frame = await open_game(page, pid, job, reload=True)
        await sample("reopened", "upper_hall")
        await walk(page, frame, pid, rid, "ws", 2.2)
        await page.keyboard.press("e")
        await sample("returned", "cafe")
        assert len(events) == 2 and events[0] == events[1], events
        assert not errors, errors
    finally:
        trace.update(bench=events, errors=errors)
        (folder / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
    print("unchanged", len(before), "other owner", denied.status_code, "ledger", ledger)


async def test_existing_glbs(studio, worker, ownership_db):
    """H31 starts with real Blender. Even a cold cache must not trigger new GLBs on edit."""
    _, api, _ = studio
    first = (
        "Сделай 3D-игру в кафе (ID cafe). Поставь деревянный стол (ID desk) шириной 1.8 м, "
        "слева переносимый молоток (ID hammer), справа награду в подарочной коробке (ID gift). "
        "По E подбери молоток и носи его с собой. Награду можно взять один раз по E."
    )
    response = await api.post(web.START, json={"text_description": first})
    result = response.json()
    assert "project_id" in result, result
    pid = result["project_id"]
    job, _ = await release(api, pid, pid)
    project = paths.godot_project_path(pid)
    before = hashes(project)
    models = h31.inspect_models(project, 1.8)
    # The fixture owns this private temporary workspace and cache.
    cache = paths.workspace_root() / ".model-cache"
    cache.rename(cache.with_name(".cold-cache"))
    response = await api.post(f"{web.GEN}/{pid}/edit", json={"text_description": PROMPT})
    edit = response.json()
    assert edit.get("project_id") == pid, edit
    updated, rooms = await release(api, pid, edit["run_id"])
    after = hashes(project)
    assert job != updated and rooms == ["cafe", "upper_hall", "cafe"]
    assert before.items() <= after.items() and not (paths.workspace_root() / ".model-cache").exists()
    assert h31.inspect_models(project, 1.8) == models
    async with ownership_db() as db:
        ledger = await debits(db, pid)
        assert ledger == [[1, "generation", pid, -1], [1, "edit", edit["run_id"], -1]]
    folder = Path(os.getenv("IR3_EDIT_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-module-edit"))
    folder.mkdir(parents=True, exist_ok=True)
    evidence = {
        "first_job": job,
        "edit_job": updated,
        "ledger": ledger,
        "rooms": rooms,
        "before": before,
        "after": after,
        "models": models,
    }
    (folder / "models.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print("Three original GLBs stayed unchanged", {k: v["sha256"] for k, v in models.items()})
