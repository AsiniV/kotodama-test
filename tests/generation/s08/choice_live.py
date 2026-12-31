"""Opt-in real release, isolated Godot replay and owner Web player. Scripted story provider."""

import asyncio
import json
import os
import shutil
from pathlib import Path
from time import perf_counter

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.services import release_policy
from backend.services.billing_service import BillingService
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_v3.route import ERROR
from tests.generation import durable_generation_live as postgres
from tests.generation import ir3_web_live as web
from tests.generation import test_durable_generation as jobs
from tests.generation.test_ir3_module_rollback import playable

from . import story

pytestmark = [postgres.pytestmark, *web.PLAYER_REQUIREMENTS]
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
studio, web_cli = web.studio, web.web_cli


async def replay(project, tmp_path, battle, decline):
    source, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, source)
    driver = source / BOT_SCRIPT
    driver.parent.mkdir(exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("choice.gd"), driver)
    result = await dispatch(source, output, timeout=60, kind="playtest", scenario={
        "battle": battle, "decline": decline, "max_frames": 300,
    })
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), logs
    row, = (json.loads(line.removeprefix("S08_CHOICE ")) for line in logs[1].splitlines()
            if line.startswith("S08_CHOICE "))
    print("S08_REPLAY", battle, decline, json.dumps(row), flush=True)
    assert row == {
        "hp": [100, 0 if battle else 100], "visible": True,
        "events": (["robot"] if battle else []) + ["greeting", "friends" if decline else "date"],
        "question": story.QUESTION, "answers": story.ANSWERS, "result": story.RESULTS[decline],
    }


async def test_real_choice(studio, ownership_db, prepare_generation, tmp_path, audio_http):
    assert not get_settings().llm_vlm_base_url, "Use a private stand with no external VLM endpoint"
    browser, api, password = studio
    billing = BillingService()
    before = await billing.get_balance(1)
    prepare_generation(script=story.story)
    start = perf_counter()
    response = await api.post(jobs.GEN + "/start", json=dict(jobs.WIZARD, text_description=story.PROMPT))
    assert response.status_code == 200
    pid = response.json()["project_id"]
    async with asyncio.timeout(240):
        while True:
            status = await jobs.status(api, pid)
            export = status["web_export"]
            if export["status"] in {"ready", "blocked", "failed"} or status["status"] == "failed":
                break
            await asyncio.sleep(.25)
    assert export["status"] == "ready", status.get("error_message")
    elapsed = round(perf_counter() - start, 3)
    await jobs.assert_finished(ownership_db, pid, response.json()["run_id"], 1)
    await playable(api, pid, export["job_id"])
    project = paths.godot_project_path(pid)
    proof = release_policy.require_source(project)
    assert proof["decision"] == "allow" and len(proof["frames"]) == 2
    print("S08_SNAPSHOT", proof["snapshot"], flush=True)
    print("S08_READY", proof["engine"], "seconds", elapsed, "frames", len(proof["frames"]), flush=True)
    for battle, decline in [(True, False), (False, False), (True, True)]:
        await replay(project, tmp_path / f"{battle}-{decline}", battle, decline)
    assert release_policy.require_source(project) == proof
    dest = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", tmp_path)) / "s08"
    dest.mkdir(parents=True, exist_ok=True)
    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    await page.goto(web.FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    await page.get_by_role("textbox", name="Описание игры").wait_for()
    async with page.expect_console_message(lambda m: "[UIManager] Initialized" in m.text, timeout=60000):
        await page.goto(f"{web.FRONTEND}/preview/{pid}")
    canvas = page.frame_locator('iframe[title="Игра Godot"]').locator("canvas")
    await page.wait_for_timeout(500)
    await canvas.click()
    await page.keyboard.press("d", delay=850)
    await page.keyboard.press("e", delay=120)
    await page.wait_for_timeout(400)
    menu = await canvas.screenshot(path=dest / "invitation.png")
    await page.keyboard.press("Space", delay=120)
    await page.wait_for_timeout(400)
    reply = await canvas.screenshot(path=dest / "date.png")
    assert menu != reply
    await page.close()
    after = await billing.get_balance(1)
    print("S08_BROWSER", browser.version, "balances", before, after, flush=True)
    assert before == {"generation": 2, "edit": 4} and after == {"generation": 1, "edit": 4}
