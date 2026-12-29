"""Opt-in H12. Local model, Next.js rewrite to a private API on port 8000, isolated worker and Chromium."""

import asyncio
import hashlib
import json
import os
import secrets
import shutil
import socket
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

import bcrypt
import httpx
import pytest
import uvicorn
from langgraph.checkpoint.memory import MemorySaver
from PIL import Image, ImageChops
from pydantic import HttpUrl
from sqlalchemy import select

from backend.api import generation
from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger, User
from backend.services import llm_client, orchestration
from backend.services.billing_service import BillingService
from backend.services.workspace_manager import WorkspaceManager
from tests.generation.auto_web_live import web_cli  # noqa: F401 - use the real worker
from tests.generation.test_auto_web_export import EXPORT, GEN, status, unavailable
from tests.generation.test_durable_generation import assert_finished

FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
PORT = os.getenv("KOTODAMA_IR3_PLANNER_PORT")
CHROMIUM = shutil.which("chromium")
START = GEN + "/start-prompt"
CAFE = (
    "Сделай 3D-игру с двумя комнатами. Подойди к стойке в кафе, возьми один жетон по E, "
    "пройди через дверь на склад с камерой за спиной и вернись в кафе к изометрической камере. "
    "Показывай число жетонов. Второй жетон получать нельзя"
)
MUSEUM = (
    "Сделай 3D-игру из двух зон. Начни в музее (ID museum) с изометрической камерой. "
    "Справа у киоска по E получи один билет. Слева через дверь по E пройди в галерею (ID gallery) "
    "с камерой за спиной. Вернись в музей. Показывай счётчик билетов. Повторно билет не выдавай."
)
PLAYER_REQUIREMENTS = [
    pytest.mark.skipif(
        urlsplit(FRONTEND).hostname != "localhost", reason="Start Next.js and set KOTODAMA_PROMPT_UI_URL on localhost"
    ),
    pytest.mark.skipif(
        not Path(get_settings().godot_worker_socket).is_socket(),
        reason="Set GODOT_WORKER_SOCKET for a live X11 worker with Web templates",
    ),
    pytest.mark.skipif(not CHROMIUM, reason="Install Chromium on PATH for the browser round trip"),
]
pytestmark = [
    *PLAYER_REQUIREMENTS,
    pytest.mark.skipif(not PORT, reason="Set KOTODAMA_IR3_PLANNER_PORT for a local OpenAI-compatible model"),
]


def watch_renderer(page, log, errors):
    def console(message):
        line = message.text
        if any(word in line.lower() for word in ("godot engine", "opengl api", "webgl", "shader", "style3d")):
            log.append(line)
            print(line, flush=True)
            if message.type == "error" or "failed" in line.lower() or "error" in line.lower():
                errors.append(line)

    page.on("console", console)


async def renderer(frame, log):
    info = await frame.locator("canvas").evaluate("""canvas => {
        const gl = canvas.getContext("webgl2");
        const debug = gl.getExtension("WEBGL_debug_renderer_info");
        return {version: gl.getParameter(gl.VERSION), gpu: debug && gl.getParameter(debug.UNMASKED_RENDERER_WEBGL),
                pixels: [gl.drawingBufferWidth, gl.drawingBufferHeight]};
    }""")
    print(info, flush=True)
    assert info["version"].startswith("WebGL 2.")
    assert any("WebGL 2." in line and "Compatibility" in line for line in log), log
    if expected := os.getenv("IR3_WEB_GPU"):
        assert expected in info["gpu"], info
    return info


async def play(page, folder, home, away, side):
    events = []

    def console(message):
        if message.text.startswith(("Room: ", "Tokens: ", "Godot Engine")) or message.type == "error":
            print(message.text)
            events.append(message.text)

    page.on("console", console)
    await page.get_by_role("link", name="Играть", exact=True).click()
    canvas = page.frame_locator('iframe[title="Игра Godot"]').locator("canvas")
    await canvas.wait_for(timeout=30000)

    async def until(event, count=1):
        for _ in range(150):
            if events.count(event) >= count:
                return
            await page.wait_for_timeout(100)
        pytest.fail(f"Missing {event} in {events}")

    async def capture(name):
        await page.wait_for_timeout(500)
        data = await canvas.screenshot(path=folder / f"{name}.png")
        image = Image.open(BytesIO(data)).convert("RGB")
        assert image.getcolors(32) is None
        return image

    async def counter(key, name):
        await page.keyboard.down(key)
        await page.wait_for_timeout(1800)
        await page.keyboard.up(key)
        await page.wait_for_timeout(400)
        await page.keyboard.press("e", delay=150)
        return await capture(name)

    async def through_door(key, room, count=1):
        # Use the visible room change as feedback. Web frame rates vary with the renderer.
        await page.keyboard.down(key)
        try:
            for _ in range(32):
                await page.wait_for_timeout(150)
                if events.count(room) >= count:
                    return
                await page.keyboard.press("e", delay=70)
        finally:
            await page.keyboard.up(key)
        await capture("missed-door")
        pytest.fail(f"Door to {room} failed: {events}")

    toward, across = ("a", "d") if side == "left" else ("d", "a")
    start = f"Room: {home} / isometric"
    await until(start)
    await until("Tokens: 0")
    first = await capture("start")
    await canvas.click()
    paid = await counter(toward, "token")
    await until("Tokens: 1")
    await through_door(across, f"Room: {away} / follow")
    other = await capture("away")
    await through_door(toward, start, 2)
    returned = await capture("return")
    last = await counter(toward, "retry")
    assert [s for s in events if s.startswith("Tokens: ")] == ["Tokens: 0", "Tokens: 1", "Tokens: 1", "Tokens: 1"]
    # Confirm the visible counter changes once and the room view actually changes.
    hud = (0, 0, first.width // 4, first.height // 8)
    assert ImageChops.difference(first, paid).crop(hud).getbbox()
    assert not ImageChops.difference(paid, last).crop(hud).getbbox()
    assert ImageChops.difference(returned, last).getbbox()
    assert not [s for s in events if "ERROR:" in s]
    assert ImageChops.difference(paid, other).convert("L").histogram()[0] < first.width * first.height * 0.8


async def check_zip(api, page, pid, job, folder):
    async with page.expect_download(timeout=60000) as downloaded:
        await page.get_by_role("button", name="Скачать игру").click()
    download = await downloaded.value
    assert download.suggested_filename == f"{pid}_web.zip"
    path = folder / download.suggested_filename
    await download.save_as(path)
    data = path.read_bytes()
    response = await api.get(f"{GEN}/{pid}/download?format=web")
    digest = hashlib.sha256(data).hexdigest()
    assert response.status_code == 200 and digest == hashlib.sha256(response.content).hexdigest()
    with ZipFile(BytesIO(data)) as archive:
        for ext in ("html", "js", "wasm", "pck"):
            name = f"{pid}_web.{ext}"
            assert archive.read(name) == (paths.project_exports(pid, 1) / job / name).read_bytes()
    print("Web ZIP", pid, job, len(data), digest)


@asynccontextmanager
async def owner_session(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for Chromium")
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        owner = await db.get(User, 1)
        owner.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    await BillingService().change_plan(1, "premium", "signup")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path / "workspaces")
    graph = orchestration.OrchestratorService(
        workspace_manager=WorkspaceManager(),
        analyzer=object(),
        lore_rag=object(),
        art_pipeline=object(),
        checkpointer=MemorySaver(),
        progress_service=memory_progress,
    )
    monkeypatch.setattr(generation, "get_orchestrator", lambda: graph)
    if PORT:
        client = llm_client.LLMClient(
            backend="openai", openai_base_url=f"http://127.0.0.1:{int(PORT)}/v1", openai_api_key=""
        )

        async def local_client():
            return client

        monkeypatch.setattr(llm_client, "get_llm_client", local_client)
    backend = "http://localhost:8000"
    monkeypatch.setattr(get_settings(), "preview_origin", HttpUrl(backend))
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 8000))
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with (
                pw.async_playwright() as playwright,
                httpx.AsyncClient(
                    base_url=backend,
                    headers=bearer_for(1),
                    timeout=60,
                    trust_env=False,
                ) as api,
            ):
                args = ["--enable-unsafe-swiftshader"]
                if os.getenv("IR3_WEB_GPU"):
                    args = ["--use-angle=gl", "--ozone-platform=x11", "--ignore-gpu-blocklist", "--enable-gpu"]
                yield playwright.chromium, args, api, password
        finally:
            server.should_exit = True
            await task


@pytest.fixture
async def studio(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress):
    async with owner_session(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress) as session:
        chromium, args, api, password = session
        browser = await chromium.launch(executable_path=CHROMIUM, args=args)
        try:
            yield browser, api, password
        finally:
            await browser.close()


@pytest.mark.parametrize("case", ["cafe", "museum", "broken"])
async def test_ir3_web_live(case, studio, ownership_db, monkeypatch, tmp_path):
    browser, api, password = studio
    folder = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", tmp_path)) / case
    folder.mkdir(parents=True, exist_ok=True)
    if case == "broken":
        integrate = orchestration.integrate_godot_project

        def break_door(*args, **kwargs):
            project = Path(integrate(*args, **kwargs))
            path = project / "data/modes_3d.json"
            modes = json.loads(path.read_bytes())
            for room in modes["routes"].values():
                for edge in room.get("isometric", {}).values():
                    edge["condition"] = {"flag": "never_granted"}
            path.write_text(json.dumps(modes))
            return str(project)

        monkeypatch.setattr(orchestration, "integrate_godot_project", break_door)

    page = await browser.new_page(viewport={"width": 1366, "height": 900})
    calls = []
    served = {}
    page.on("request", lambda r: calls.append(urlsplit(r.url).path))
    page.on("response", lambda r: served.update({urlsplit(r.url).path: r.status}))
    await page.goto(FRONTEND + "/")
    await page.get_by_label("Электронная почта").fill("alice@example.org")
    await page.get_by_label("Пароль").fill(password)
    await page.get_by_role("button", name="Войти", exact=True).click()
    text = MUSEUM if case == "museum" else CAFE
    print(case, "Chromium", browser.version, text)
    await page.get_by_role("textbox", name="Описание игры").fill(text)
    await page.screenshot(path=folder / "prompt.png")
    async with page.expect_response("**" + START, timeout=120000) as response:
        await page.get_by_role("button", name="Создать игру").click()
    run = await (await response.value).json()
    assert "project_id" in run, run
    pid = run["project_id"]
    await page.wait_for_url(f"**/projects?project={pid}")
    async with asyncio.timeout(180):
        previous = None
        while True:
            result = await status(api, pid)
            web = result["web_export"]
            assert pid == run["run_id"] == result["run_id"] == web["run_id"]
            current = result["current_agent"], web["status"]
            if current != previous:
                print(pid, current, web["job_id"])
                previous = current
            if web["status"] in {"blocked", "ready", "failed"}:
                break
            await asyncio.sleep(1)
    assert calls.count(START) == 1 and EXPORT + "/request" not in calls
    async with ownership_db() as db:
        assert not await db.scalar(select(ProjectTokenReservation))
        job = await db.get(GenerationJob, pid)
        assert job.wizard["text_description"] == text
        plan = job.wizard["plan"]
        print(json.dumps(plan))
        if case == "broken":
            assert web["status"] == "blocked" and web["job_id"] is None
            assert "3D transition" in result["error_message"], result
            assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
            await unavailable(api, pid)
            assert (await api.post(EXPORT + "/request", json={"project_id": pid, "platform": "web"})).status_code == 409
            print(result["error_message"], "debits=0 holds=0 preview/download=501 retry=409")
            return
    assert web["status"] == "ready", result
    await assert_finished(ownership_db, pid, pid, 1)
    print("debits=1 holds=0", result["result"]["stage_seconds"])
    shutil.copyfile(paths.project_workspace(pid) / "playtests/run-1/bot.log", folder / "bot.log")
    home = plan["start_zone_id"]
    (away,) = set(plan["zones"]) - {home}
    if case == "museum":
        assert (home, away, plan["counter_side"]) == ("museum", "gallery", "right")
    else:
        assert plan["counter_side"] == "left"
    await page.get_by_role("link", name="Играть", exact=True).wait_for()
    assert result["result"]["rooms_visited"] == [home, away, home]
    await check_zip(api, page, pid, web["job_id"], folder)
    await play(page, folder, home, away, plan["counter_side"])
    for ext in ("html", "js", "wasm", "pck"):
        assert served[f"/games/{pid}/{web['job_id']}/{pid}_web.{ext}"] == 200
    print(case, "played through Играть with matching html/js/wasm/pck IDs")
