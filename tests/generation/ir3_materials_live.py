"""Opt-in H53 and H54. Render actual worker ZIPs locally, using H44's WebGL draw counter."""

import asyncio
import gzip
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.api.generation import _zip_files
from backend.api.preview import GAME_MEDIA
from backend.core import paths
from backend.services import release_policy
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.generated_policy import ContentHoldError
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import build_model_candidate, module_edit
from tests.fixtures.style_v3 import material_rooms, natural, rock_room
from tests.generation import ir3_web_budget as budget
from tests.generation import ir3_web_budget_live as live
from tests.generation import ir3_web_live as web
from tests.live import ir3_blender_worker, ir3_save
from tests.live.ir3_style_metrics import check_rocks, check_surfaces, material_patches, parameter_deltas, rock_metrics

worker = ir3_blender_worker.worker
PROFILE = budget.PROFILE
WEB_ARGS = ["--use-angle=gl", "--ozone-platform=x11", "--ignore-gpu-blocklist", "--enable-gpu"]
PID = "a0000000-0000-4000-8000-000000000053"
ROCK_FOLDER = Path(os.getenv("IR3_ROCK_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-rocks"))
pytestmark = [
    *web.PLAYER_REQUIREMENTS[1:],
    pytest.mark.skipif(os.getenv("IR3_WEB_GPU") != PROFILE["gpu"], reason="Set IR3_WEB_GPU=8060S for hardware WebGL 2"),
    pytest.mark.skipif(not Path("/etc/fedora-release").exists() or not os.getenv("DISPLAY"),
                       reason="Material timing requires Fedora and an X11 display for hardware Chromium"),
]


def profiles():
    yield "ink", "ink"
    yield "procedural", natural()
    yield "baked", natural(bake=True)
    # Change just one input per visible patch, leaving the other shader inputs fixed.
    control = material_rooms(natural()).material_profile.model_dump()
    yield "surface", natural(
        wood=dict(control["wood"], noise=0),
        metal=dict(control["metal"], roughness=0.93),
        stone=dict(control["stone"], metallic=0.9),
    )
    yield "detail", natural(
        wood=dict(control["wood"], scale=0.5),
        metal=dict(control["metal"], palette=["#5D2918", "#FFC498"]),
    )
    yield "seed", natural(seed=134)


async def package(root, name, profile):
    ir = material_rooms(profile)
    project = await build_model_candidate(PID, ir, workspace_path=root / PID)
    return await export(root, name, project, ir)


async def export(root, name, project, ir):
    html = paths.exports_dir() / name / "game.html"
    await release_policy.review(project, ir)
    result = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert result.success and result.godot_version.startswith("4.3."), result
    archive = root / f"{name}.zip"
    _zip_files(archive, html.parent, (p for p in sorted(html.parent.iterdir()) if p.suffix in GAME_MEDIA))
    data = archive.read_bytes()
    files = budget.archive_files(data, html)
    info = {
        "godot": result.godot_version, "profile": ir.model_dump()["material_profile"],
        "zip_bytes": len(data), "zip_sha256": budget.sha(data), "pck_bytes": len(files["game.pck"]),
        "pck_sha256": budget.sha(files["game.pck"]),
        "models": {p.parent.name: budget.sha(p.read_bytes()) for p in sorted(project.rglob("*.glb"))},
        "resources": {p.name: p.stat().st_size for p in sorted(project.rglob("*")) if p.name in {
            "ink.gdshader", "style_3d.gd", "materials_3d.json", "natural_3d.gd", "natural.gdshader", "grain.png",
            "rock.gdshader", "rock_3d.gd", "rock.png",
        }},
    }
    print(name, info, flush=True)
    return info, files


def patches(folder, name, mode):
    with Image.open(folder / f"{name}-{mode}.png") as image:
        return material_patches(np.asarray(image.convert("RGB")), mode)


async def intervals(page, folder, name):
    count = PROFILE["warmups"] + PROFILE["measurements"]
    start = await page.evaluate("h44Read().frames.length")
    await page.wait_for_function("n => h44Read().frames.length >= n", arg=start + count * 120 + 1)
    frames = await page.evaluate("i => h44Read().frames.slice(i[0], i[1])", [start, start + count * 120 + 1])
    with gzip.open(folder / f"{name}.json.gz", "wt") as stream:
        json.dump(frames, stream)
    times = budget.frame_times({"frames": frames})
    runs = [budget.distribution(times[i:i + 120]) for i in range(0, len(times), 120)]
    return {"warmup_ms": runs[0], "runs_ms": runs[1:], "frame_ms": budget.distribution(times[120:])}


async def open_game(page, url, info):
    errors, log = [], []
    web.watch_renderer(page, log, errors)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
    await page.add_init_script("window.h44Key = " + json.dumps(ir3_save.key(PID)))
    await page.add_init_script(path=Path(live.__file__).with_suffix(".js"))
    async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
        await page.goto(url)
    canvas = page.locator("canvas")
    await canvas.focus()
    renderer = await web.renderer(page, log)
    assert PROFILE["gpu"] in renderer["gpu"] and renderer["pixels"] == PROFILE["viewport"]
    info.update(renderer=renderer, log=log, views={})
    # A arms the H44 observer. The short tap stays on the E switch.
    await page.keyboard.press("a", delay=35)

    return canvas, log, errors


async def observe(page, url, folder, name, info):
    measure = name in ("ink", "procedural", "baked")
    canvas, log, errors = await open_game(page, url, info)

    async def capture(zone, mode):
        await page.wait_for_timeout(450)
        state = await ir3_save.snapshot(page, PID)
        assert (state["zone_snapshot"]["zone_id"], state["mode_id"]) == (zone, mode), (state, errors)
        view = info["views"][mode] = {"zone": zone}
        png = await canvas.screenshot(path=folder / f"{name}-{mode}.png")
        view["sha256"] = budget.sha(png)
        sample = patches(folder, name, mode)
        if measure:
            view.update(check_surfaces(sample, name))
            view.update(await intervals(page, folder, f"{name}-{mode}"))
        else:
            view["delta_rgb"] = parameter_deltas(patches(folder, "procedural", mode), sample, name)
        print(name, mode, view, flush=True)
        assert not errors, errors

    await capture("cafe", "walk")
    await page.keyboard.press("e", delay=100)
    await capture("cafe", "rts")
    if measure:
        await page.keyboard.press("e", delay=100)
        await page.wait_for_timeout(350)
        await page.keyboard.press("d", delay=900)
        await page.wait_for_timeout(300)
        await page.keyboard.press("e", delay=100)
        await capture("dungeon", "combat")
    trace = await page.evaluate("h44Read()")
    assert trace["dpr"] == PROFILE["device_scale_factor"] and trace["viewport"] == PROFILE["viewport"]
    assert "Style3D: ink" in log
    if name != "ink":
        assert "Style3D: natural " + ("baked" if info["profile"]["bake"] else "procedural") in log, log


async def test_materials(worker, tmp_path, monkeypatch):
    # Prime H32 once so all compared ZIPs include cache-hit reports.
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    await build_model_candidate(PID, material_rooms(), workspace_path=tmp_path / PID)
    folder = Path(os.getenv("IR3_MATERIAL_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-materials"))
    await compare(tmp_path, folder, profiles(), package, observe)


async def compare(tmp_path, folder, variants, build, observe_case):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for Chromium")
    folder.mkdir(parents=True, exist_ok=True)
    report = {
        "started": datetime.now().astimezone().isoformat(timespec="seconds"),
        "os": Path("/etc/fedora-release").read_text().strip(),
        "cpu": next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")),
        "chromium": PROFILE["chromium"], "limits": {k: PROFILE["limits"][k] for k in ("frame_p95_ms", "zip_bytes")},
        "cases": {},
    }
    async with pw.async_playwright() as runtime:
        browser = await runtime.chromium.launch(executable_path=web.CHROMIUM, args=WEB_ARGS)
        assert browser.version == PROFILE["chromium"]
        try:
            for name, profile in variants:
                info, files = await build(tmp_path, name, profile)
                report["cases"][name] = info
                async with live.serve(files) as origin:
                    page = await browser.new_page(viewport={"width": 1280, "height": 720})
                    try:
                        await observe_case(page, origin + "/game.html", folder, name, info)
                    finally:
                        await page.close()
                        (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        finally:
            await browser.close()
    cases = report["cases"]
    for info in cases.values():
        assert info["models"] == next(iter(cases.values()))["models"]
        assert info["zip_bytes"] <= PROFILE["limits"]["zip_bytes"]
        for view in info["views"].values():
            assert all(run["p95"] <= PROFILE["limits"]["frame_p95_ms"] for run in view.get("runs_ms", []))
    return report


async def check_missing_shader(root, project, ir):
    # Change only a private copy of the exact source that just passed review and export.
    approved = release_policy.require_source(project)
    damaged = shutil.copytree(project, root / "damaged")
    shader = "scripts/modules/rock.gdshader"
    (damaged / shader).unlink()
    expected = approved["files"].copy()
    removed = expected.pop(shader)
    assert module_edit.file_hashes(damaged) == expected
    with pytest.raises(ContentHoldError, match=r"^STANDARD_ONLY\. Генерация остановлена\.") as exc:
        await export(root, "missing", damaged, ir)
    assert str(exc.value) == str(ContentHoldError())
    assert not (paths.exports_dir() / "missing").exists()
    assert not (root / "missing.zip").exists()
    release_policy.require_source(project, approved["snapshot"])
    return {"removed": shader, "sha256": removed, "stage": "review", "error": type(exc.value).__name__,
            "message": str(exc.value), "exported": False}


async def rock_package(root, name, ir):
    project = Path(integrate_godot_project(PID, ir, workspace_path=root / PID))
    info, files = await export(root, name, project, ir)
    if name == "triplanar":
        info["missing"] = await check_missing_shader(root, project, ir)
    assert release_policy.verified_files(paths.exports_dir() / name / "game.html", everything=True) == files
    tile = (project / "data/rock.png").read_bytes()
    info["tile_sha256"] = budget.sha(tile)
    if name == "simple":
        (ROCK_FOLDER / "rock.png").write_bytes(tile)
    return info, files


async def rock_view(page, url, info):
    canvas, log, errors = await open_game(page, url, info)
    await page.wait_for_timeout(400)
    await page.keyboard.press("e", delay=100)
    await page.wait_for_timeout(400)
    assert (await ir3_save.snapshot(page, PID))["mode_id"] == "rts", (log, errors)
    await canvas.hover()
    for _ in range(2):
        await page.mouse.wheel(0, -100)
        await page.wait_for_timeout(200)
    return canvas, log, errors


async def capture_rocks(page, url, folder, name, info, density):
    canvas, log, errors = await rock_view(page, url, info)
    png = await canvas.screenshot(path=folder / f"{name}.png")
    view = info["views"]["rts"] = {"sha256": budget.sha(png)}
    with Image.open(folder / f"{name}.png") as image, Image.open(folder / "rock.png") as tile:
        view.update(rock_metrics(np.asarray(image.convert("RGB")), np.asarray(tile), density))
    expected = "triplanar" if name in ("triplanar", "double") else "simple"
    assert [line for line in log if line.startswith("Style3D: rock ")] == [f"Style3D: rock {expected}"]
    if name in ("simple", "triplanar"):
        view.update(await intervals(page, folder, name))
    trace = await page.evaluate("h44Read()")
    assert trace["dpr"] == PROFILE["device_scale_factor"] and trace["viewport"] == PROFILE["viewport"]
    print(name, view, flush=True)
    assert not errors, errors


async def observe_rocks(page, url, folder, name, info):
    await capture_rocks(page, url, folder, name, info, info["profile"]["stone"]["scale"])
    if name != "triplanar":
        return
    # Fresh contexts isolate the explicit user choice and the client-side resource fault.
    for key, filename in (("simple_restart", "optout"), ("runtime_missing", "runtime_missing")):
        restart = await page.context.browser.new_page(viewport=page.viewport_size)
        try:
            result = info[key] = {"pck_sha256": info["pck_sha256"]}
            if key == "runtime_missing":
                await restart.add_init_script(path=Path(__file__).with_name("ir3_rock_fault.js"))
            query = "?rock_quality=simple" if key == "simple_restart" else ""
            await capture_rocks(restart, url + query, folder, filename, result, 1)
            assert result["renderer"] == info["renderer"]
            if key == "runtime_missing":
                result["fault"] = await restart.evaluate("window.rockFault")
                assert result["fault"]["received_sha256"] == info["pck_sha256"]
                assert result["fault"]["resource"] == "res://scripts/modules/rock.gdshader"
        finally:
            await restart.close()


# Separate from the H44 acceptance run. Balance both position and launch order.
UNCAPPED = ["--disable-frame-rate-limit", "--disable-gpu-vsync"]
ORDER = ("simple", "triplanar", "triplanar", "simple", "triplanar", "simple", "simple", "triplanar")
WARMUP = 120 * PROFILE["warmups"]
SAMPLES = 120 * PROFILE["measurements"]


def gpu_summary(traces):
    pooled = {name: ([], []) for name in ("simple", "triplanar")}
    runs = []
    for name, rows in zip(ORDER, traces, strict=True):
        assert len(rows) == WARMUP + SAMPLES + 1
        assert all(ns > 0 for _, _, ns in rows), "invalid GPU query"
        intervals_ms = budget.frame_times({"frames": [(t, draws) for t, draws, _ in rows]})[WARMUP:]
        gpu_us = [ns / 1000 for _, _, ns in rows[WARMUP + 1:]]
        frame = budget.distribution(intervals_ms)
        assert frame["median"] < 1000 / 60, "uncapped measurement still refresh-limited"
        pooled[name][0].extend(intervals_ms)
        pooled[name][1].extend(gpu_us)
        runs.append({"quality": name, "frame_ms": frame, "gpu_us": budget.distribution(gpu_us)})
    return {"runs": runs, "pooled": {
        name: {"n": len(gpu), "frame_ms": budget.distribution(frame), "gpu_us": budget.distribution(gpu)}
        for name, (frame, gpu) in pooled.items()
    }}


async def measure_uncapped(cases, folder):
    from playwright.async_api import async_playwright

    traces = []
    async with async_playwright() as runtime:
        browser = await runtime.chromium.launch(executable_path=web.CHROMIUM, args=WEB_ARGS + UNCAPPED)
        assert browser.version == PROFILE["chromium"]
        try:
            for name in ORDER:
                files = release_policy.verified_files(paths.exports_dir() / name / "game.html", everything=True)
                assert budget.sha(files["game.pck"]) == cases[name]["pck_sha256"]
                async with live.serve(files) as origin:
                    page = await browser.new_page(viewport={"width": 1280, "height": 720})
                    try:
                        await page.add_init_script(path=Path(__file__).with_name("ir3_rock_gpu.js"))
                        info = {}
                        _, log, errors = await rock_view(page, origin + "/game.html", info)
                        assert info["renderer"] == cases[name]["renderer"]
                        assert [s for s in log if s.startswith("Style3D: rock ")] == [f"Style3D: rock {name}"]
                        assert await page.evaluate("devicePixelRatio") == PROFILE["device_scale_factor"]
                        async with asyncio.timeout(30):
                            traces.append(await page.evaluate("n => measureRocks(n)", WARMUP + SAMPLES + 1))
                        assert not errors, errors
                    finally:
                        await page.close()
        finally:
            await browser.close()
    with gzip.open(folder / "uncapped.json.gz", "wt") as stream:
        json.dump(traces, stream)
    return {"args": UNCAPPED, "timer": "EXT_disjoint_timer_query_webgl2", "warmup": WARMUP,
            "samples": SAMPLES, "disjoint": False, **gpu_summary(traces)}


async def test_rocks(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    variants = [("simple", rock_room("simple")), ("triplanar", rock_room()), ("double", rock_room(density=2))]
    report = await compare(tmp_path, ROCK_FOLDER, variants, rock_package, observe_rocks)
    cases = report["cases"]
    for info in cases.values():
        assert info["renderer"] == cases["simple"]["renderer"]
        assert info["tile_sha256"] == cases["simple"]["tile_sha256"]
    views = {key: info["views"]["rts"] for key, info in cases.items()}
    for key in ("simple_restart", "runtime_missing"):
        fallback = cases["triplanar"][key]["views"]["rts"]
        check_rocks(views, fallback)
        assert fallback["tile_correlation"] == views["simple"]["tile_correlation"]
    report["uncapped"] = await measure_uncapped(cases, ROCK_FOLDER)
    (ROCK_FOLDER / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("uncapped", report["uncapped"]["pooled"], flush=True)
