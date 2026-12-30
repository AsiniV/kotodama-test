"""S05. Real isolated renderer, owner playback and combat. Only the plan and Studio shell are fixtures."""
import asyncio
import os
import shutil
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from backend.api import generation
from backend.core.config import get_settings
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import release_policy as policy
from backend.services.billing_service import BillingService
from backend.services.cafe_plan import expand_cafe
from backend.services.ir3_planner import assemble_game_ir_v3
from backend.services.web_build import source_root, web_entry
from tests.generation import ir3_cafe_loop_live as cafe
from tests.generation import test_ir3_cafe_loop as control
from tests.generation.live import web_cli as web_cli
from tests.live.ir3_save import server


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket() or not shutil.which("chromium"),
                    reason="Requires isolated X11 Godot worker with Web templates and Chromium")
async def test_release_battle(ownership_db, bearer_for, prepare_generation, monkeypatch, tmp_path):
    pw = pytest.importorskip("playwright.async_api")
    prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    case, terms = cafe.CASES[0], control.coffee()
    plan = expand_cafe(terms)
    approved_plan = PlannedGame3D(text_description=case["text"], plan=plan, game_ir=assemble_game_ir_v3(plan))
    monkeypatch.setattr(generation, "plan_from_prompt", AsyncMock(return_value=approved_plan))
    folder = Path(os.getenv("S05_ARTIFACTS", tmp_path / "evidence"))
    folder.mkdir(parents=True, exist_ok=True)
    async with server(monkeypatch) as origin, httpx.AsyncClient(
        base_url=origin, headers=bearer_for(1), trust_env=False, timeout=180,
    ) as api:
        start = await api.post(control.START, json={"text_description": case["text"]})
        assert start.status_code == 200
        pid = start.json()["project_id"]
        # The response may precede the background task. Use the existing owner status contract.
        async with asyncio.timeout(180):
            while True:
                result = await control.status(api, pid)
                status = result["web_export"]
                if status["status"] in ("ready", "blocked", "failed"):
                    break
                await asyncio.sleep(0.25)
        assert status["status"] == "ready", result.get("error_message")
        job = status["job_id"]
        source = source_root(pid) / pid
        report = policy.require_source(source)
        assert len(report["route"]) == len(report["frames"]) == 2
        html = web_entry(pid, 1, job)
        pck = html.with_suffix(".pck")
        download = f"{control.GEN}/{pid}/download?format=web"
        preview = f"{control.GEN}/{pid}/preview"
        with ZipFile(BytesIO((await api.get(download)).content)) as archive:
            archived = {name: archive.read(name) for name in archive.namelist()}
            assert archived == policy.verified_files(html, everything=True)
        print("Godot", report["engine"], "source", report["snapshot"], "frames", report["frames"],
              "PCK", policy.sha(pck.read_bytes()), flush=True)
        async with pw.async_playwright() as runtime:
            browser = await runtime.chromium.launch(executable_path=shutil.which("chromium"),
                                                    args=["--enable-unsafe-swiftshader"])
            page = await browser.new_page(viewport={"width": 1280, "height": 800})
            ticket = await page.request.post(origin + preview, headers=bearer_for(1))
            url = (await ticket.json())["preview_url"]
            print("Chromium", browser.version, flush=True)
            # Tiny local harness in place of Next. The iframe and all game bytes come from the owner API.
            async def shell(route):
                html = ('<a href="/play">Играть</a>' if route.request.url.endswith("/start") else
                        f'<iframe width="960" height="540" title="Игра Godot" src="{url}"></iframe>')
                await route.fulfill(content_type="text/html; charset=utf-8", body=html)

            await page.route(origin + "/start", shell)
            await page.route(origin + "/play", shell)
            await page.goto(origin + "/start")
            trace = {"starts": [], "samples": {}, "job_id": job, "text": case["text"], "terms": terms.model_dump()}
            await cafe.play(page, folder, pid, terms, trace)
            cafe.check_web(case, trace)
            await browser.close()

        for file in (pck, html.with_suffix(".js"), source / "project.godot", policy._private() / report["snapshot"]):
            before = file.read_bytes()
            if file.parent == policy._private():
                file.unlink()
            else:
                file.write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
            assert (await api.post(preview)).status_code == 501
            assert (await api.get(url)).status_code == (await api.head(url)).status_code == 404
            assert (await api.get(download)).status_code == 501
            file.write_bytes(before)
            assert (await api.head(url)).status_code == 200
        assert (await api.post(preview)).status_code == 200
        print("Restored byte-identical release after four independent holds")
