"""Opt-in H52. One approved H40 floor, two real worker exports and a conflicting host."""

import hashlib
import json
import os
import shutil
import time
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from backend.api.generation import _zip_files
from backend.api.preview import GAME_MEDIA, PLAYBACK_HEADERS
from backend.core import paths
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.release_policy import ContentHoldError, review
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import floor_pack, floor_route, module_edit, route
from backend.services.ir3_planner import assemble_game_ir_v3
from backend.services.web_build import complete_module_bundle, save_key
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation.test_ir3_hybrid_loop import expand_hybrid, terms

ART = Path(__file__).with_name("artifacts")
HOST_CACHE = "private, max-age=3600, immutable"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def projects(tmp_path):
    case = json.loads((ART / "h40/trace.json").read_bytes())
    pid, revision = case["project_id"], case["ledger"][1][2]
    plan = expand_hybrid(terms(floor.CASE))
    ir = assemble_game_ir_v3(plan)
    base = Path(integrate_godot_project(pid, ir.model_dump_json(), workspace_path=tmp_path))
    edit = module_edit.FloorEdit(
        plan=plan, game_ir=ir, extension=case["addition"], text_description=floor.PROMPT,
        base_run_id=pid, base_sha256=module_edit.fingerprint(base, pid, ir),
    )
    candidate = tmp_path / "edited"
    copy_project(base, candidate)
    module_edit.install(candidate, pid, edit, revision)
    return base, candidate, edit, revision


def save(pid):
    # Re-envelope the original H40 progress using H19's actual schema.
    old = json.loads((ART / "h40/trace.json").read_bytes())["saves"]["old"]
    payload = json.dumps(old, separators=(",", ":"))
    raw = json.dumps({
        "version": 2, "world_id": pid, "project_id": pid, "payload": payload, "checksum": sha(payload.encode()),
    })
    return old, raw


async def export(project, name):
    html = paths.exports_dir() / name / "game.html"
    config = ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    result = await GodotExportService().export_project(config)
    assert result.success, result.error_message
    assert complete_module_bundle(html) and result.godot_version.startswith("4.3.")
    return html, result.godot_version


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


async def prepare(tmp_path, report):
    base, candidate, edit, revision = projects(tmp_path)
    pid = edit.base_run_id
    old, raw = save(pid)
    trace = await route.play_route(candidate, tmp_path / "bot", floor_route.inputs(edit.plan), save_copy=raw)
    floor_route.verify(edit.plan, trace)
    report["cache"] = {"host": HOST_CACHE, "no-store": PLAYBACK_HEADERS["Cache-Control"]}
    report["worker_route"] = [s.zone for s in trace.samples]
    report["save_sha256"] = sha(raw.encode())
    await review(base, edit.game_ir)
    await review(candidate, edit.game_ir, edit=edit)
    from backend.services import delivery
    delivery.admit(pid, 1, pid, base)
    delivery.admit(pid, 1, revision, candidate)
    host, report["godot"] = await export(base, "host")

    start = time.perf_counter()
    full, version = await export(candidate, "full")
    assert version == report["godot"]
    archive = paths.exports_dir() / "full.zip"
    _zip_files(archive, full.parent, (p for p in sorted(full.parent.iterdir()) if p.suffix in GAME_MEDIA))
    report["zip"] = {"build_ms": elapsed(start), "bytes": archive.stat().st_size, "sha256": sha(archive.read_bytes())}

    start = time.perf_counter()
    pack = floor_pack.build(base, candidate, edit, revision)
    (host.parent / pack.filename).write_bytes(pack.data)
    page = host.with_name("floor.html")
    page.write_text(pack.launch_page(host, owner=1))
    report["pack"] = {
        "build_ms": elapsed(start), "bytes": len(pack.data), "sha256": sha(pack.data),
        "html_bytes": page.stat().st_size, "prefix": f"kotodama_floor_{pack.registry}/",
    }
    report["files"] = {path: sha((candidate / path).read_bytes()) for path in sorted(floor_pack.FILES)}
    print(report, flush=True)

    # Real byte-level collision in a separate worker export, after admission.
    occupied = tmp_path / "occupied"
    copy_project(base, occupied)
    conflict = occupied / report["pack"]["prefix"] / floor_pack.MANIFEST
    conflict.parent.mkdir(parents=True)
    conflict.write_text("{}")
    # Fault injection is private to this local server. No approval or API publication.
    other = paths.exports_dir() / "conflict" / host.name
    result = await dispatch(occupied, other.parent, 120, kind="export", name=other.name, preset="Web", debug=False)
    assert result["status"] == "ok" and complete_module_bundle(other)
    with pytest.raises(ContentHoldError):
        pack.launch_page(other, owner=1)
    other.with_name("floor.html").write_bytes(page.read_bytes())
    (other.parent / pack.filename).write_bytes(pack.data)
    return pid, revision, old, raw, pack


@contextmanager
def serve():
    """Private release directories. Reuse immutable base artifacts across fresh documents."""
    requests = []

    class Handler(SimpleHTTPRequestHandler):
        def log_request(self, code, size="-"):
            requests.append([self.path, int(code)])

        def end_headers(self):
            if self.path.startswith("/no-store/"):
                for name, value in PLAYBACK_HEADERS.items():
                    self.send_header(name, value)
            elif "/game." in self.path and not self.path.endswith(".html"):
                self.send_header("Cache-Control", HOST_CACHE)
            else:
                self.send_header("Cache-Control", "no-store")
            super().end_headers()

    handler = partial(Handler, directory=str(paths.exports_dir()))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


async def play(browser, artifacts, report, pid, revision, old, raw, pack):
    key = save_key(pid)
    slot = key + "." + revision
    errors, logs = [], []
    page = await browser.new_page()
    page.on("console", lambda m: logs.append(m.text))
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text or "SCRIPT ERROR" in m.text else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    report["chromium"] = browser.browser.version
    report["sessions"] = {}
    root = paths.exports_dir()
    (root / "setup.html").write_text('<link rel="icon" href="data:,">')

    async def start(label, path, expected=""):
        logs.clear()
        requests.clear()
        before = time.perf_counter()
        async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=30000) as ready:
            await page.goto(origin + "/" + path)
        ms = elapsed(before)
        assert (await ready.value).text.endswith("Local save: loaded"), logs
        await page.locator("canvas").focus()
        await page.wait_for_timeout(450)
        messages = [line for line in logs if line.startswith("Floor pack")]
        assert messages == ([expected] if expected else []), logs
        if label != "repeat":  # The bench remains downstairs.
            assert any(line.startswith("Restored bench:") for line in logs), logs
        report["sessions"][label] = {
            "http_body_bytes": sum((root / url[1:]).stat().st_size for url, code in requests if code == 200),
            "to_loaded_ms": ms, "http": requests.copy(), "floor": messages,
            "save": (await ready.value).text,
        }
        print(label, ms, messages, requests, flush=True)

    async def checkpoint(name, zone, *, edited=True):
        source = slot if edited else key
        await page.wait_for_function(
            """([key, zone]) => localStorage[key] &&
               JSON.parse(JSON.parse(localStorage[key]).payload).zone_snapshot.zone_id === zone""",
            arg=[source, zone], timeout=7000,
        )
        current = await page.evaluate("k => JSON.parse(JSON.parse(localStorage[k]).payload)", source)
        floor.check_save(old, current, zone)
        home = current["zone_snapshot"]["positions"] if zone == "cafe" else current["inactive_zones"]["cafe"]
        assert ("m5_floor_up" in home) == edited
        report.setdefault("checkpoints", {})[name] = {
            "zone": zone, "inventory": current["inventories"]["player"], "stairs": edited,
            "operations_sha256": sha(json.dumps(current["applied_operations"], sort_keys=True).encode()),
        }
        return current

    async def seed():
        await page.goto(origin + "/setup.html")
        await page.evaluate("([k,v]) => {localStorage.clear(); localStorage.setItem(k,v)}", [key, raw])

    mounted = "Floor pack mounted: " + sha(pack.data)
    file = root / "host" / pack.filename
    with serve() as (origin, requests):
        try:
            await seed()
            download = await page.evaluate("""async () => {
                const bytes = await (await fetch('/full.zip')).arrayBuffer();
                const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
                const entry = performance.getEntriesByName(location.origin + '/full.zip')[0];
                return {size: bytes.byteLength, ms: entry.duration,
                        sha: Array.from(hash, b => b.toString(16).padStart(2, '0')).join('')};
            }""")
            assert download["sha"] == report["zip"]["sha256"] and download["size"] == report["zip"]["bytes"]
            report["zip"]["fetch_ms"] = round(download["ms"], 3)
            await start("full", "full/game.html")
            initial = await checkpoint("full", "cafe")
            assert await page.evaluate("k => localStorage[k]", key) == raw

            await seed()
            await start("base", "host/game.html")
            await checkpoint("base", "cafe", edited=False)
            await seed()
            await start("delta", "host/floor.html", mounted)
            report["renderer"] = await web.renderer(page, logs)
            assert await checkpoint("delta", "cafe") == initial
            assert requests.count(["/host/" + pack.filename, 200]) == 1
            assert not any(url.startswith("/host/game.") for url, _ in requests), requests
            report["pack"]["fetch_ms"] = round(await page.evaluate(
                "name => performance.getEntriesByName(new URL(name, location).href)[0].duration", pack.filename
            ), 3)
            await page.evaluate("() => window.startKotodamaFloor()")
            report["repeat_in_document"] = {
                "starts": logs.count("Local save: loaded"), "mounts": logs.count(mounted),
                "pack_gets": requests.count(["/host/" + pack.filename, 200]),
            }
            assert set(report["repeat_in_document"].values()) == {1}
            await floor.walk(page, page, pid, revision, "ad", -5.8)
            await floor.walk(page, page, pid, revision, "ws", 2.8)
            await page.keyboard.press("e")
            await checkpoint("upstairs", "upper_hall")
            await page.wait_for_timeout(350)
            await page.screenshot(path=artifacts / "upstairs.png")

            await start("repeat", "host/floor.html", mounted)
            await checkpoint("reopened", "upper_hall")
            await floor.walk(page, page, pid, revision, "ws", 2.2)
            await page.keyboard.press("e")
            await checkpoint("returned", "cafe")
            assert await page.evaluate("k => localStorage[k]", key) == raw
            await page.goto(origin + "/setup.html")
            fork = await page.evaluate("k => localStorage[k]", slot)
            await start("rollback", "host/game.html")
            await checkpoint("rollback", "cafe", edited=False)
            assert await page.evaluate("k => localStorage[k]", slot) == fork
            await page.screenshot(path=artifacts / "rollback.png")

            shutil.copytree(root / "host", root / "no-store")
            await seed()
            await start("no_store_base", "no-store/game.html")
            await seed()
            await start("no_store_delta", "no-store/floor.html", mounted)
            assert ["/no-store/game.wasm", 200] in requests and ["/no-store/game.pck", 200] in requests
            assert await checkpoint("no_store_delta", "cafe") == initial

            file.unlink()
            await seed()
            await start("missing", "host/floor.html", "Floor pack skipped unavailable")
            assert ["/host/" + pack.filename, 404] in requests
            await checkpoint("missing", "cafe", edited=False)
            assert not await page.evaluate("k => localStorage[k]", slot)
            file.write_bytes(b"X" + pack.data[1:])
            await seed()
            await start("tampered", "host/floor.html", "Floor pack skipped integrity")
            await checkpoint("tampered", "cafe", edited=False)
            assert not await page.evaluate("k => localStorage[k]", slot)
            file.write_bytes(pack.data)
            await seed()
            await start("conflict", "conflict/floor.html", "Floor pack rejected: occupied namespace")
            await checkpoint("conflict", "cafe", edited=False)
            assert not await page.evaluate("k => localStorage[k]", slot)
            assert not errors, errors
        except Exception:
            print("Browser diagnostics", logs[-25:], errors, flush=True)
            raise
        finally:
            await page.close()


async def test_floor_delivery(tmp_path, monkeypatch):
    worker = os.getenv("GODOT_WORKER_SOCKET")
    if not worker or not Path(worker).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET for the isolated Godot 4.3 X11 worker with Web templates")
    if not web.CHROMIUM:
        pytest.skip("Install Chromium on PATH for the local WebGL 2 round trip")
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for Chromium")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    artifacts = Path(os.getenv("IR3_PCK_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-pck"))
    artifacts.mkdir(parents=True, exist_ok=True)
    report = {}
    args = await prepare(tmp_path, report)
    async with pw.async_playwright() as runtime:
        flags = ["--enable-unsafe-swiftshader"]
        if os.getenv("IR3_WEB_GPU"):
            flags = ["--use-angle=gl", "--ozone-platform=x11", "--ignore-gpu-blocklist", "--enable-gpu"]
        browser = await runtime.chromium.launch_persistent_context(
            tmp_path / "profile", executable_path=web.CHROMIUM, args=flags, viewport={"width": 960, "height": 540},
        )
        try:
            await play(browser, artifacts, report, *args)
        finally:
            await browser.close()
    report["screenshots"] = {name: sha((artifacts / name).read_bytes()) for name in ("upstairs.png", "rollback.png")}
    (artifacts / "report.json").write_text(json.dumps(report, indent=2) + "\n")
