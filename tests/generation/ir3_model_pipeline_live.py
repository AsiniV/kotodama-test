"""Opt-in H31. Two real one-prompt Web games, differing only in requested table width."""

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import httpx
import numpy as np
from PIL import Image

from backend.api import generation
from backend.core import paths
from tests.generation import ir3_web_live as web
from tests.live import ir3_blender_worker
from tests.live.ir3_save import snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
worker = ir3_blender_worker.worker
PROMPT = (
    "Сделай 3D-игру в мастерской (ID loft). Поставь деревянный стол (ID desk) шириной {width} м, "
    "слева переносимый молоток (ID hammer), справа награду в подарочной коробке (ID gift). "
    "По E подбери молоток и носи его с собой. Награду можно взять один раз по E."
)


def inspect_models(project, width):
    records = {}
    for shape, owner, size in (
        ("table", "desk", [width, 0.8, 0.9]), ("tool", "hammer", [0.56, 1.05, 0.32]),
        ("reward", "gift", [0.82, 0.85, 0.82]),
    ):
        directory = project / "models" / f"{shape}_model"
        glb = directory / "model.glb"
        report = json.loads((directory / "report.json").read_bytes())
        assert report["owner_id"] == owner and report["sha256"] == hashlib.sha256(glb.read_bytes()).hexdigest()
        info = subprocess.check_output(["assimp", "info", glb], text=True, timeout=10)
        low, high = re.findall(r"^(?:Minimum|Maximum) point\s+\(([^)]+)\)", info, re.M)
        extent = np.fromstring(high, sep=" ") - np.fromstring(low, sep=" ")
        assert np.allclose(extent, size, atol=0.002)
        records[owner] = {**report, "assimp_m": extent.tolist()}
    return records


async def play(page, folder, pid, job):
    errors = []
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    states = {}

    async def open_game(reload=False):
        async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000) as ready:
            if reload:
                await page.reload()
            else:
                await page.get_by_role("link", name="Играть", exact=True).click()
        assert ("loaded" if reload else "new") in (await ready.value).text
        iframe = page.locator('iframe[title="Игра Godot"]')
        frame = await (await iframe.element_handle()).content_frame()
        assert f"/games/{pid}/{job}/" in frame.url
        await frame.locator("canvas").focus()
        return frame

    async def capture(name, expected):
        await page.wait_for_timeout(600)
        path = folder / f"{name}.png"
        await frame.locator("canvas").screenshot(path=path)
        state = await snapshot(frame, pid)
        assert state["flags"] == {key: True for key in expected}
        assert state["inventories"]["player"] == {key: 1 for key in expected}
        operations = state["applied_operations"]
        assert {k: v["owner_id"] for k, v in operations.items()} == {f"grant_token:{k}:{k}:1": k for k in expected}
        # Locate the cyan hammer head, pink parcel and wood top in the actual Web canvas.
        rgb = np.asarray(Image.open(path).convert("RGB"))
        r, g, b = rgb.transpose(2, 0, 1)
        y, x = np.indices(r.shape)
        top = (r > 200) & (g > 125) & (b < 140) & (y < len(r) * 0.45) & (x > r.shape[1] * 0.32)
        tool = (r < 135) & (g > 165) & (b > 185)
        gift = (r > 150) & (g < 110) & (b > g)
        pixels = {key: int(mask.sum()) for key, mask in (("desk", top), ("hammer", tool), ("gift", gift))}
        states[name] = {
            "pixels": pixels, "hammer_x": round(float(x[tool].mean()), 1), "flags": state["flags"],
            "operations": operations, "player": state["zone_snapshot"]["positions"]["player"],
        }
        print(name, states[name], flush=True)
        assert pixels["desk"] > 500 and pixels["hammer"] > 40
        if "gift" in expected:
            assert pixels["gift"] == 0
        else:
            assert pixels["gift"] > 150
        if name == "start":
            assert x[tool].mean() < x[top].mean() < x[gift].mean()
        elif name == "carry":
            assert states[name]["hammer_x"] > states["start"]["hammer_x"] + 30
        else:
            assert x[tool].mean() > x[top].mean()
        assert not errors

    async def walk(target):
        for _ in range(10):
            point = (await snapshot(frame, pid))["zone_snapshot"]["positions"]["player"]
            delta = target - point[0]
            if abs(delta) < 0.15:
                return
            await page.keyboard.press("d" if delta > 0 else "a", delay=max(75, int(abs(delta) * 360)))
            await page.wait_for_timeout(450)
        raise AssertionError(f"Missed {target} from {point}")

    frame = await open_game()
    await capture("start", [])
    await walk(-1.35)
    await page.keyboard.press("e", delay=120)
    await capture("carry", ["hammer"])
    await walk(1.35)
    await page.keyboard.press("e", delay=120)
    await page.keyboard.press("e", delay=120)
    await capture("reward", ["hammer", "gift"])
    frame = await open_game(reload=True)
    await capture("reload", ["hammer", "gift"])
    return states


async def test_real_model_pipeline(studio, worker, monkeypatch):
    browser, api, password = studio
    art = AsyncMock(side_effect=AssertionError("Unexpected 2D art pipeline"))
    monkeypatch.setattr(generation.get_orchestrator(), "art_pipeline", AsyncMock(generate_project_assets=art))
    send = httpx.AsyncClient.send
    requests = []

    async def local_only(client, request, **kwargs):
        if request.url.port != 8000:
            requests.append((request.url.host, request.url.port, request.url.path))
            assert requests[-1] == ("127.0.0.1", int(web.PORT), "/v1/chat/completions")
        return await send(client, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", local_only)
    results = []
    for width in (1.8, 3.2):
        folder = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-models")) / str(width)
        folder.mkdir(parents=True, exist_ok=True)
        page = await browser.new_page(viewport={"width": 1366, "height": 900})
        calls = []
        page.on("request", lambda r, log=calls: log.append(urlsplit(r.url).path))
        await page.goto(web.FRONTEND + "/")
        await page.get_by_label("Электронная почта").fill("alice@example.org")
        await page.get_by_label("Пароль").fill(password)
        await page.get_by_role("button", name="Войти", exact=True).click()
        prompt = PROMPT.format(width=width)
        await page.get_by_role("textbox", name="Описание игры").fill(prompt)
        print(prompt, flush=True)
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
                await asyncio.sleep(0.25)
        assert build["status"] == "ready", result.get("error_message")
        assert pid == run["run_id"] == result["run_id"] == build["run_id"]
        assert calls.count(web.START) == 1 and web.EXPORT + "/request" not in calls
        workspace = paths.project_workspace(pid)
        shutil.copytree(workspace / "playtests/run-1", folder / "worker", dirs_exist_ok=True)
        models = inspect_models(workspace / "godot_project", width)
        await page.get_by_role("link", name="Играть", exact=True).wait_for()
        await web.check_zip(api, page, pid, build["job_id"], folder)
        states = await play(page, folder, pid, build["job_id"])
        art.assert_not_awaited()
        archive = (folder / f"{pid}_web.zip").read_bytes()
        data = {
            "prompt": prompt, "project": pid, "web": build["job_id"], "chromium": browser.version,
            "zip_bytes": len(archive), "zip_sha256": hashlib.sha256(archive).hexdigest(), "models": models,
            "stages": result["result"]["stage_seconds"], "states": states, "art_calls": art.await_count,
        }
        (folder / "trace.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        results.append(data)
        await page.close()
    assert len(requests) >= 2
    print("Local model HTTP calls", requests, "ComfyUI calls", art.await_count)
    first, wide = results
    for owner in ("desk", "hammer", "gift"):
        changed = first["models"][owner]["sha256"] != wide["models"][owner]["sha256"]
        assert changed == (owner == "desk")
    assert wide["states"]["start"]["pixels"]["desk"] > first["states"]["start"]["pixels"]["desk"] * 1.5
