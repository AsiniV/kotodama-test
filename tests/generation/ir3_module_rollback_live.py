"""Opt-in H41. Cancel after a real export, lose a lease, then deliver its result last."""

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pytest

from backend.api import generation
from backend.core import paths
from backend.models.schemas import ModuleRollback
from backend.services.export_service import get_export_service
from backend.services.generation_worker import GenerationWorker
from backend.services.web_build import complete_bundle, finish_web_build
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation.test_durable_generation import expire
from tests.live.ir3_save import key, snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
PROMPT = floor.PROMPT


async def test_interrupt(studio, ownership_db, monkeypatch, tmp_path, bearer_for):
    browser, api, password = studio
    folder = Path(os.getenv("IR3_ROLLBACK_ARTIFACTS", tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
    pid, original, before, game, old = await floor.saved_cafe(page, api, password, ownership_db, folder)
    project = paths.godot_project_path(pid)
    frame = await (await page.locator("iframe").element_handle()).content_frame()
    raw = await frame.evaluate("k => localStorage[k]", key(pid))
    trace = {"project_id": pid, "original": original, "chromium": browser.version, "renderer": game["renderer"]}
    library = web.FRONTEND + "/projects?project=" + pid
    url = f"{web.GEN}/{pid}/edit"
    await page.goto(library)

    # Submit an incompatible copy through the normal owner API. Keep the actual browser record intact.
    invalid = json.dumps(dict(json.loads(raw), version=99))
    refused = await api.post(url, json={"text_description": PROMPT, "save_copy": invalid})
    assert refused.status_code == 200, refused.text
    failed = refused.json()["run_id"]
    async with asyncio.timeout(90):
        while (result := await web.status(api, pid))["status"] != "failed":
            await asyncio.sleep(0.5)
    assert result["run_id"] == failed and result["web_export"]["status"] == "blocked"
    assert "Incompatible 3D save" in result["error_message"]
    assert result["playable"]["job_id"] == original and before == floor.hashes(project)
    trace["incompatible"] = {"run": failed, "version": 99, "reason": result["error_message"]}
    print("Rejected", trace["incompatible"])
    await page.reload()
    frame = await floor.open_game(page, pid, original)
    assert await snapshot(frame, pid) == old
    await page.goto(library)

    # Control dispatch only. The persisted claim, graph, worker and publication are production code.
    dispatched = asyncio.Event()

    async def defer(self, operation_id):
        dispatched.set()

    with monkeypatch.context() as patch:
        patch.setattr(GenerationWorker, "run_once", defer)
        await page.get_by_role("textbox", name="Описание изменения").fill(PROMPT)
        async with page.expect_response("**" + url, timeout=120000) as response:
            await page.get_by_role("button", name="Изменить игру", exact=False).click()
        run = (await (await response.value).json())["run_id"]
        await asyncio.wait_for(dispatched.wait(), 10)
    async with ownership_db() as db:
        pin = await db.get(ModuleRollback, pid)
        assert pin.job_id == original and pin.edit_id == run and pin.save_copy == raw
    worker = GenerationWorker(generation._run_and_settle)
    service = get_export_service()
    prepare = service.prepare_module
    prepared, release = asyncio.Event(), asyncio.Event()
    jobs = []

    async def suspend(job, staging):
        entry = await prepare(job, staging)
        assert complete_bundle(entry, check_magic=True) and not job.config.output_path.exists()
        jobs.append(
            {"job": job.job_id, "engine": job.result.godot_version, "bytes": entry.with_suffix(".pck").stat().st_size}
        )
        print("Prepared", jobs[-1], flush=True)
        if len(jobs) <= 2:
            prepared.set()
            await release.wait()
        return entry

    monkeypatch.setattr(service, "prepare_module", suspend)
    interrupted = asyncio.create_task(worker.run_once(run))
    await asyncio.wait_for(prepared.wait(), 120)
    interrupted.cancel()
    with pytest.raises(asyncio.CancelledError):
        await interrupted
    assert before == floor.hashes(project)
    await page.reload()
    frame = await floor.open_game(page, pid, original)
    assert await frame.evaluate("k => localStorage[k]", key(pid)) == raw
    assert not await frame.evaluate("k => localStorage[k]", key(pid) + "." + run)
    trace["after_interrupt"] = {"url": frame.url, "save": await snapshot(frame, pid)}
    await frame.locator("canvas").screenshot(path=folder / "interrupted.png")
    await page.goto(library)

    await expire(ownership_db, run)
    prepared.clear()
    late = asyncio.create_task(worker.run_once(run))
    try:
        await asyncio.wait_for(prepared.wait(), 120)
        await expire(ownership_db, run)
        assert await worker.run_once(run)
        winner, route = await floor.release(api, pid, run)
        assert winner == jobs[2]["job"]
    finally:
        release.set()
        await late
    assert not await finish_web_build(pid, failed, jobs[0]["job"], True)
    assert (await floor.release(api, pid, run))[0] == winner
    assert not await worker.run_once(run)
    async with ownership_db() as db:
        assert (await db.get(ModuleRollback, pid)).save_copy is None
        ledger = await floor.debits(db, pid)
        assert ledger == [[1, "generation", pid, -1], [1, "edit", run, -1]]
    await page.reload()
    frame = await floor.open_game(page, pid, winner)
    await page.keyboard.press("e")  # Repeat the already served order after migration.
    await page.wait_for_timeout(600)
    frame = await floor.open_game(page, pid, winner, reload=True)
    new = await floor.revision_save(frame, pid, run)
    floor.check_save(old, new, "cafe")
    assert old["zone_snapshot"]["positions"].items() <= new["zone_snapshot"]["positions"].items()
    assert await frame.evaluate("k => localStorage[k]", key(pid)) == raw
    await frame.locator("canvas").screenshot(path=folder / "updated.png")
    log = (project.parent / "playtests/run-floor/bot.log").read_text()
    proof = f"Migration3D:ok {run} {hashlib.sha256(raw.encode()).hexdigest()}"
    assert proof in log.splitlines() and not errors
    trace.update(
        prepared=jobs,
        winner=winner,
        late=jobs[1]["job"],
        route=route,
        proof=proof,
        ledger=ledger,
        original_save=old,
        reopened=new,
        errors=errors,
    )
    # A different profile can have a newer local data revision than the one preflighted.
    # This profile must land on the pinned base, leaving its unreadable slot intact.
    origin = str(api.base_url).rstrip("/")
    other = await browser.new_page(
        storage_state={
            "cookies": [],
            "origins": [
                {
                    "origin": origin,
                    "localStorage": [
                        {"name": key(pid), "value": raw},
                        {"name": key(pid) + "." + run, "value": invalid},
                    ],
                }
            ],
        }
    )
    response = await other.context.request.post(f"{origin}{web.GEN}/{pid}/preview", headers=bearer_for(1))
    preview = (await response.json())["preview_url"]
    assert winner in preview
    async with other.expect_console_message(lambda m: "Local save: loaded" in m.text, timeout=45000):
        await other.goto(preview)
    assert f"/games/{pid}/{original}/" in other.url
    assert await snapshot(other, pid) == old
    assert await other.evaluate("k => localStorage[k]", key(pid) + "." + run) == invalid
    trace["incompatible_profile_url"] = other.url
    await other.close()
    (folder / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
    print("Winner", winner, route, proof, ledger, new["inventories"], flush=True)
