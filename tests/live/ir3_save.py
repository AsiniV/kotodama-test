"""Opt-in H19. Real worker exports and owner previews, one Chromium user-data directory."""

import asyncio
import hashlib
import json
import os
import shutil
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from pydantic import HttpUrl

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURES = paths.REPO_ROOT / "tests/fixtures"
A, B = "a0000000-0000-4000-8000-000000000019", "b0000000-0000-4000-8000-000000000019"


@pytest.fixture
def web_cli():
    """Override the ownership fixture's offline worker."""


def key(pid):
    return "kotodama.ir3." + hashlib.sha256(pid.encode()).hexdigest()


def game_ir(pid):
    if pid == A:
        plan = GamePlan3D.model_validate_json((FIXTURES / "rewards_plan_v3.json").read_bytes())
        plan.ledger.recipes[0].duration_ms = 4800  # Leave time to interrupt the worker.
        ir = assemble_game_ir_v3(plan).model_dump_json()
    else:
        ir = (FIXTURES / "kiosk_ir_v3.json").read_bytes()
    from backend.schemas.agent_schemas import GameIRV3
    return GameIRV3.model_validate_json(ir)


def build(tmp_path, pid):
    return Path(integrate_godot_project(pid, game_ir(pid), workspace_path=tmp_path / pid))


async def export(tmp_path, pid):
    html = paths.project_exports(pid, 1) / str(uuid4()) / "index.html"
    config = ExportConfig(project_path=build(tmp_path, pid), output_path=html, platform="web", preset_name="Web")
    from backend.services.release_policy import review
    await review(config.project_path, game_ir(pid))
    from backend.services import delivery
    delivery.admit(pid, 1, None, config.project_path)
    result = await GodotExportService().export_project(config)
    assert result.success, result.error_message
    return html, result.godot_version


@asynccontextmanager
async def server(monkeypatch):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        monkeypatch.setattr(get_settings(), "preview_origin", HttpUrl(origin))
        api = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_level="warning"))
        task = asyncio.create_task(api.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not api.started:
                    await asyncio.sleep(0.01)
            yield origin
        finally:
            api.should_exit = True
            await task


async def snapshot(page, pid=A, *, revision=None):
    slot = key(pid) if revision is None else key(pid) + "." + revision
    return await page.evaluate("k => JSON.parse(JSON.parse(localStorage[k]).payload)", slot)


async def wait_state(page, condition):
    try:
        await page.wait_for_function(
            "k => { const s = JSON.parse(JSON.parse(localStorage[k]).payload); return " + condition + " }",
            arg=key(A),
            timeout=12000,
        )
    except Exception:
        print("Last checkpoint", await snapshot(page))
        raise


async def walk(page, axis, target):
    # Steer from the game's actual checkpoints. Release before polling so a slow
    # software-rendered frame cannot carry the actor through the door.
    for _ in range(10):
        point = (await snapshot(page))["zone_snapshot"]["positions"]["player"]
        distance = target - point[axis]
        if abs(distance) < 0.30:
            return
        control = ("ad" if axis == 0 else "ws")[distance > 0]
        await page.keyboard.press(control, delay=max(85, int(abs(distance) / 3 * 1000)))
        await page.wait_for_timeout(450)
    pytest.fail(f"Could not walk from {point} to {target} on axis {axis}")


async def play(browser, tmp_path, origin, bearer, artifacts):
    errors = []
    trace = {"origin": origin, "starts": [], "samples": {}}

    @asynccontextmanager
    async def launch(pid, expected, *, deny=False):
        context = await browser.launch_persistent_context(
            tmp_path / "chromium",
            executable_path=shutil.which("chromium") or browser.executable_path,
            args=["--enable-unsafe-swiftshader"],
            viewport={"width": 960, "height": 540},
        )
        try:
            page = context.pages[0]
            trace["chromium"] = context.browser.version
            response = await context.request.post(f"{origin}/api/v1/generation/{pid}/preview", headers=bearer(1))
            assert response.ok, response.status
            url = (await response.json())["preview_url"]
            assert url.startswith(f"{origin}/games/{pid}/")
            if deny:
                await page.add_init_script(
                    "Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Denied')}})"
                )
            logs = []
            page.on("console", lambda m: logs.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))
            try:
                async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=30000) as ready:
                    await page.goto(url)
                status = (await ready.value).text.split("Local save: ")[-1]
                assert status == expected, logs[-15:]
                await page.locator("canvas").focus()
                await page.wait_for_timeout(350)
                trace["starts"].append([pid, status])
                print("Chromium", trace["chromium"], pid, status, flush=True)
                yield page, logs
            except Exception:
                print("Browser diagnostics", logs[-20:], errors)
                raise
            finally:
                errors.extend(line for line in logs if "SCRIPT ERROR" in line or "ERROR:" in line)
        finally:
            await context.close()

    async def sample(page, name):
        data = await snapshot(page)
        print(name, data["mode_id"], data["order"], data["inventories"], flush=True)
        trace["samples"][name] = data
        await page.screenshot(path=artifacts / f"{name}.png")
        return data

    async with launch(A, "new") as (page, _):
        await walk(page, 0, -1.95)
        await page.keyboard.press("e")
        await wait_state(page, "s.order.status === 'cooking'")
        await walk(page, 0, 0)
        await wait_state(page, "s.order.remaining_ms < 4350")
        await page.keyboard.press("Escape")
        await wait_state(page, "s.paused")
        await sample(page, "cooking")

    async with launch(A, "loaded") as (page, _):
        await page.keyboard.press("Escape")
        await wait_state(page, "!s.paused && s.order.remaining_ms < 4100")
        await sample(page, "resumed")
        await walk(page, 2, -1.45)
        await wait_state(page, "s.order.status === 'ready'")
        await page.keyboard.press("e")
        await wait_state(page, "s.order.status === 'served'")
        await walk(page, 2, 1.45)
        await page.keyboard.press("e")
        await wait_state(page, "s.inventories.player.blade === 1")
        await walk(page, 2, 0)
        await walk(page, 0, 3)
        await walk(page, 2, 0)
        await page.keyboard.press("e")
        await wait_state(page, "s.mode_id === 'combat' && s.health.player < 12")
        await page.keyboard.press("Space")
        await wait_state(page, "s.health.wolf === 0")
        await page.keyboard.press("Escape")
        await wait_state(page, "s.paused")
        await sample(page, "won")

    async with launch(B, "new") as (page, logs):
        assert "Tokens: 0" in logs
        assert (await snapshot(page, B))["inventories"] == {"player_0": {}}
        assert (await snapshot(page))["inventories"]["player"]["fang"] == 1

    async with launch(A, "loaded") as (page, _):
        await page.keyboard.press("Escape")
        await wait_state(page, "!s.paused")
        await sample(page, "arena")
        await page.keyboard.press("Space")
        await walk(page, 0, -3)
        await walk(page, 2, 0)
        await sample(page, "reopened")
        await page.keyboard.press("e")
        await wait_state(page, "s.mode_id === 'walk'")
        await sample(page, "returned")
        await walk(page, 2, 1.45)
        await page.keyboard.press("e")
        await walk(page, 2, 0)
        previous = await page.evaluate("k => localStorage[k+'.previous']", key(A))
        await page.evaluate("k => localStorage.setItem(k, '{broken')", key(A))

    async with launch(A, "recovered") as (page, logs):
        assert "Recovered the previous save." in logs
        recovered = await sample(page, "recovered")
        assert recovered == json.loads(json.loads(previous)["payload"])
        # A valid checksum cannot turn an invented command or balance into a trusted fact.
        forged = json.loads(previous)
        data = json.loads(forged["payload"])
        data["inventories"]["player"]["coins"] = 900
        data["applied_operations"]["reward:drop"]["action"] = "run_script"
        forged["payload"] = json.dumps(data)
        forged["checksum"] = hashlib.sha256(forged["payload"].encode()).hexdigest()
        await page.evaluate("([k,v]) => localStorage.setItem(k,v)", [key(A), json.dumps(forged)])

    async with launch(A, "recovered") as (page, _):
        assert await snapshot(page) == recovered
        future = json.dumps(dict(json.loads(previous), version=99))
        await page.evaluate("([k,v]) => localStorage.setItem(k,v)", [key(A), future])

    async with launch(A, "newer") as (page, logs):
        assert any("newer game version" in line for line in logs)
        await page.keyboard.press("Escape")
        assert await page.evaluate("k => localStorage[k]", key(A)) == future
        await page.evaluate("([a,b]) => localStorage.setItem(b,localStorage[a+'.previous'])", [key(A), key(B)])

    async with launch(B, "foreign") as (page, logs):
        assert "Tokens: 0" in logs
        old = json.loads((FIXTURES / "save_h07.json").read_bytes())
        old["world_id"] = B
        await page.evaluate("([k,v]) => localStorage.setItem(k,v)", [key(B), json.dumps(old)])

    async with launch(B, "migrated") as (page, logs):
        assert "Tokens: 1" in logs
        await page.keyboard.press("e")
        trace["migrated"] = await snapshot(page, B)
        assert await page.evaluate("k => JSON.parse(localStorage[k]).version", key(B)) == 2

    async with launch(B, "loaded") as (page, logs):
        assert "Tokens: 1" in logs
        assert (await snapshot(page, B)) == trace["migrated"]

    async with launch(B, "unavailable", deny=True) as (page, logs):
        assert any("Progress will not be saved" in line for line in logs)
        assert "Tokens: 0" in logs
        await page.screenshot(path=artifacts / "unavailable.png")

    assert not errors, errors
    return trace


async def native(tmp_path):
    project = build(tmp_path, B)
    source, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, source)
    driver = source / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    shutil.copyfile(paths.template_path() / "scripts/modules/save_system.gd", driver.parent / "save_system.gd")
    result = await dispatch(source, output, timeout=60, kind="playtest", scenario={"max_frames": 60})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(row[4:]) for row in logs.splitlines() if row.startswith("H19 "))
    assert report == {
        "version": 2,
        "project": B,
        "world": B,
        "inventory": {"player_0": {}},
        "valid": True,
        "unchanged": True,
        "loaded": True,
        "health": 7,
        "position": [13, 21],
        "time": 42,
    }
    return output


async def test_native_legacy(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    output = await native(tmp_path)
    artifacts = Path(os.getenv("IR3_SAVE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-save"))
    shutil.copytree(output, artifacts / "native", dirs_exist_ok=True)


async def test_reopen(ownership_db, bearer_for, monkeypatch, tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Web templates")
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright and Chromium")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    artifacts = Path(os.getenv("IR3_SAVE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-save"))
    artifacts.mkdir(parents=True, exist_ok=True)
    async with pw.async_playwright() as playwright:
        if not (shutil.which("chromium") or Path(playwright.chromium.executable_path).is_file()):
            pytest.skip("Install Chromium or run playwright install chromium")
        async with ownership_db.begin() as db:
            for pid in (A, B):
                db.add(Project(id=pid, name="Save test", user_id=1))
                html, version = await export(tmp_path, pid)
                assert "KotodamaSave" in html.read_text()
                print("Godot", version, "exported", pid, flush=True)
        async with server(monkeypatch) as origin:
            trace = await play(playwright.chromium, tmp_path, origin, bearer_for, artifacts)
        trace["godot"] = version
        (artifacts / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")
        check_trace(trace)


def check_trace(trace):
    assert trace["starts"] == [
        [A, "new"],
        [A, "loaded"],
        [B, "new"],
        [A, "loaded"],
        [A, "recovered"],
        [A, "recovered"],
        [A, "newer"],
        [B, "foreign"],
        [B, "migrated"],
        [B, "loaded"],
        [B, "unavailable"],
    ]
    samples = trace["samples"]
    cooking, resumed = samples["cooking"], samples["resumed"]
    assert cooking["paused"] and not resumed["paused"]
    assert 0 < resumed["order"]["remaining_ms"] <= cooking["order"]["remaining_ms"] < 4800
    worker = cooking["zone_snapshot"]["positions"]["worker"]
    assert worker != [3, 0, -2.5]
    assert resumed["zone_snapshot"]["positions"]["worker"] == worker
    assert resumed["zone_snapshot"]["positions"]["player"] == cooking["zone_snapshot"]["positions"]["player"]
    for state in samples.values():
        assert state["order"]["worker_id"] == "worker"
    won = samples["won"]
    assert won["paused"] and not samples["arena"]["paused"]
    assert won["cooldowns"]["player"] > 0
    assert samples["arena"]["cooldowns"] == won["cooldowns"]
    assert samples["arena"]["zone_snapshot"] == won["zone_snapshot"]
    for name in ("won", "arena", "reopened", "returned", "recovered"):
        state = samples[name]
        away = name in ("won", "arena", "reopened")
        assert state["mode_id"] == ("combat" if away else "walk")
        assert state["zone_snapshot"]["zone_id"] == ("arena" if away else "cafe")
        cafe = state["inactive_zones"]["cafe"] if away else state["zone_snapshot"]["positions"]
        assert cafe["worker"] == worker
        assert state["order"]["status"] == "served" and state["order"]["remaining_ms"] == 0
        assert state["inventories"]["player"] == {"leaves": 0, "beans": 4, "tea": 0, "coins": 2, "blade": 1, "fang": 1}
        assert state["health"] == won["health"] and state["health"]["wolf"] == 0
        assert 0 < state["health"]["player"] < 12
        assert state["applied_operations"] == won["applied_operations"]
        assert list(state["applied_operations"]) == [
            "order:A1:cooking",
            "order:A1:ready",
            "order:A1:served",
            "exchange:outfit:1",
            "reward:arm",
            "defeat:wolf",
            "reward:drop",
            "reward:improve",
        ]
    old = json.loads((FIXTURES / "save_h07.json").read_bytes())
    for field in ("player_id", "flags", "applied_operations"):
        assert trace["migrated"][field] == old[field]
    assert trace["migrated"]["inventories"] == {"player_0": {"ferry-ticket": 1}}
    pos = trace["migrated"]["zone_snapshot"]["positions"]["player_0"]
    assert pos == pytest.approx(old["zone_snapshot"]["positions"]["player_0"], abs=0.001)
