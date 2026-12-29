"""Opt-in H45. Fault injection only at private output boundaries. Use the H44 worker and planner setup."""

import asyncio
import json
import os
import shutil
from pathlib import Path

from backend.core import paths
from backend.core.config import get_settings
from backend.services import godot_v3, orchestration
from tests.generation import ir3_model_pipeline_live as models
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_budget_live as archive
from tests.generation import ir3_web_live as web
from tests.generation import test_ir3_targeted_repair as faults

studio, web_cli, worker = web.studio, web.web_cli, models.worker
pytestmark = web.pytestmark[1:]  # H44 serves the owner's ZIP directly, without Next.js.


async def finished(api, pid, run, expected="ready"):
    async with asyncio.timeout(240):
        while True:
            result = await web.status(api, pid)
            release = result["web_export"]
            assert run == release["run_id"]
            if release["status"] in ("ready", "blocked", "failed"):
                assert release["status"] == expected, result
                return result
            await asyncio.sleep(0.5)


def evidence(name):
    folder = Path(os.getenv("IR3_REPAIR_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-targeted-repair")) / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


async def test_hybrid(studio, ownership_db, monkeypatch, tmp_path):
    browser, api, _ = studio
    folder = evidence("floor")
    response = await api.post(web.START, json={"text_description": floor.CASE["text"]}, timeout=120)
    response.raise_for_status()
    pid = response.json()["project_id"]
    initial = await finished(api, pid, pid)
    project = paths.godot_project_path(pid)
    before = floor.hashes(project)
    old, _ = await archive.download(api, pid, initial["web_export"]["job_id"], tmp_path)
    url = f"{web.GEN}/{pid}/edit"
    body = {"text_description": floor.PROMPT}
    with monkeypatch.context() as patch:
        patch.setattr(get_settings(), "godot_worker_socket", str(tmp_path / "offline.sock"))
        failed = (await api.post(url, json=body)).json()["run_id"]
        blocked = await finished(api, pid, failed, "blocked")
    assert blocked["playable"] == initial["web_export"] and "worker unavailable" in blocked["error_message"]
    assert not blocked["result"].get("repairs") and floor.hashes(project) == before
    assert (await archive.download(api, pid, old["job_id"], tmp_path))[0] == old
    async with ownership_db() as db:
        unchanged = await floor.debits(db, pid)
        assert unchanged == [[1, "generation", pid, -1]]

    install = orchestration.install_floor
    expected = []

    def damage(candidate, *args):
        install(candidate, *args)
        expected.append(floor.hashes(candidate))
        faults.break_link(candidate)
        faults.block_entry(candidate)

    monkeypatch.setattr(orchestration, "install_floor", damage)
    run = (await api.post(url, json=body)).json()["run_id"]
    success = await finished(api, pid, run)
    job = success["web_export"]["job_id"]
    info, files = await archive.download(api, pid, job, tmp_path)
    after = floor.hashes(project)
    assert expected == [after] and before.items() <= after.items()
    assert success["result"]["rooms_visited"] == ["cafe", "upper_hall", "cafe"]
    assert [r.split()[0] for r in success["result"]["repairs"]] == ["refs.missing_entity", "entry.floor"]
    async with ownership_db() as db:
        ledger = await floor.debits(db, pid)
        assert ledger == [*unchanged, [1, "edit", run, -1]]
    for name in ("run-floor", "run-floor-attempt-2"):
        shutil.copytree(project.parent / "playtests" / name, folder / name, dirs_exist_ok=True)
    rooms, errors, log = [], [], []
    async with archive.serve(files) as origin:
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        web.watch_renderer(page, log, errors)
        page.on("pageerror", lambda e: errors.append(str(e)))
        async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
            await page.goto(f"{origin}/{pid}_web.html")
        await page.locator("canvas").focus()
        await page.wait_for_timeout(600)
        renderer = await web.renderer(page, log)
        for zone, x in [("upper_hall", -5.8), ("cafe", 0)]:
            if x:
                await floor.walk(page, page, pid, run, "ad", x)
            await floor.walk(page, page, pid, run, "ws", 2.8 if x else 2.2)
            await page.keyboard.press("e", delay=100)
            async with asyncio.timeout(10):
                while (await floor.revision_save(page, pid, run))["zone_snapshot"]["zone_id"] != zone:
                    await page.wait_for_timeout(100)
            rooms.append(zone)
            await page.locator("canvas").screenshot(path=folder / f"{zone}.png")
        await page.close()
    assert not errors, errors
    trace = {
        "original": old, "unavailable_run": failed, "ledger_after_failure": unchanged, "accepted": info,
        "ledger": ledger, "repairs": success["result"]["repairs"], "worker_rooms": success["result"]["rooms_visited"],
        "unchanged_files": len(before),
        "unchanged_scenes": {k: v for k, v in before.items() if k.startswith("scenes/")},
        "chromium": browser.version, "renderer": renderer, "browser_rooms": rooms,
    }
    (folder / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")
    print(trace)


async def test_glb(studio, worker, ownership_db, monkeypatch, tmp_path):
    _, api, _ = studio
    folder = evidence("glb")
    produce = godot_v3.produce_glb
    calls = []

    async def damaged(candidate, recipe, **kwargs):
        bundle = await produce(candidate, recipe, **kwargs)
        report = json.loads((bundle / "report.json").read_bytes())
        calls.append([recipe.asset_id, report["sha256"], report.get("cache_hit", False)])
        if recipe.owner_id == "gift" and not report.get("cache_hit"):
            (bundle / "model.glb").write_bytes(b"damaged")
        return bundle

    monkeypatch.setattr(godot_v3, "produce_glb", damaged)
    response = await api.post(web.START, json={"text_description": models.PROMPT.format(width=1.8)}, timeout=120)
    response.raise_for_status()
    pid = response.json()["project_id"]
    result = await finished(api, pid, pid)
    project = paths.godot_project_path(pid)
    verified = models.inspect_models(project, 1.8)
    assert len(calls) == 4 and calls[-1] == ["reward_model", verified["gift"]["sha256"], True]
    assert len(result["result"]["repairs"]) == 1
    info, _ = await archive.download(api, pid, result["web_export"]["job_id"], tmp_path)
    async with ownership_db() as db:
        ledger = await floor.debits(db, pid)
        assert ledger == [[1, "generation", pid, -1]]
    trace = {
        "accepted": info, "ledger": ledger, "repairs": result["result"]["repairs"], "calls": calls,
        "blender": verified["gift"]["version"], "assimp_m": {k: v["assimp_m"] for k, v in verified.items()},
    }
    shutil.copytree(project.parent / "playtests/run-1", folder / "worker", dirs_exist_ok=True)
    (folder / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")
    print(trace)
