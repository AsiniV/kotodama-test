"""Opt-in H53. Render actual worker ZIPs locally, using H44's WebGL draw counter."""

import gzip
import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.api.generation import _zip_files
from backend.api.preview import GAME_MEDIA
from backend.core import paths
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_v3 import build_model_candidate
from tests.fixtures.style_v3 import material_rooms, natural
from tests.generation import ir3_web_budget as budget
from tests.generation import ir3_web_budget_live as live
from tests.generation import ir3_web_live as web
from tests.live import ir3_blender_worker, ir3_save
from tests.live.ir3_style_metrics import check_surfaces, material_patches, parameter_deltas

worker = ir3_blender_worker.worker
PROFILE = budget.PROFILE
PID = "a0000000-0000-4000-8000-000000000053"
pytestmark = [
    *web.PLAYER_REQUIREMENTS[1:],
    pytest.mark.skipif(os.getenv("IR3_WEB_GPU") != PROFILE["gpu"], reason="Set IR3_WEB_GPU=8060S for hardware WebGL 2"),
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
    html = paths.exports_dir() / name / "game.html"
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
        }},
    }
    print(name, info, flush=True)
    return info, files


def patches(folder, name, mode):
    with Image.open(folder / f"{name}-{mode}.png") as image:
        return material_patches(np.asarray(image.convert("RGB")), mode)


async def observe(page, url, folder, name, info):
    measure = name in ("ink", "procedural", "baked")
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
            count = PROFILE["warmups"] + PROFILE["measurements"]
            start = await page.evaluate("h44Read().frames.length")
            await page.wait_for_function("n => h44Read().frames.length >= n", arg=start + count * 120 + 1)
            frames = await page.evaluate("i => h44Read().frames.slice(i[0], i[1])", [start, start + count * 120 + 1])
            with gzip.open(folder / f"{name}-{mode}.json.gz", "wt") as stream:
                json.dump(frames, stream)
            times = budget.frame_times({"frames": frames})
            runs = [budget.distribution(times[i:i + 120]) for i in range(0, len(times), 120)]
            view.update(warmup_ms=runs[0], runs_ms=runs[1:], frame_ms=budget.distribution(times[120:]))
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
    if not Path("/etc/fedora-release").exists() or not os.getenv("DISPLAY"):
        pytest.skip("H53 timing requires Fedora and an X11 display for hardware Chromium")
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for Chromium")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    folder = Path(os.getenv("IR3_MATERIAL_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-materials"))
    folder.mkdir(parents=True, exist_ok=True)
    report = {
        "started": datetime.now().astimezone().isoformat(timespec="seconds"),
        "os": Path("/etc/fedora-release").read_text().strip(),
        "cpu": next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")),
        "chromium": PROFILE["chromium"], "limits": {k: PROFILE["limits"][k] for k in ("frame_p95_ms", "zip_bytes")},
        "cases": {},
    }
    # Prime H32 once so all compared ZIPs include cache-hit reports.
    await build_model_candidate(PID, material_rooms(), workspace_path=tmp_path / PID)
    async with pw.async_playwright() as runtime:
        browser = await runtime.chromium.launch(
            executable_path=web.CHROMIUM,
            args=["--use-angle=gl", "--ozone-platform=x11", "--ignore-gpu-blocklist", "--enable-gpu"],
        )
        assert browser.version == PROFILE["chromium"]
        try:
            for name, profile in profiles():
                info, files = await package(tmp_path, name, profile)
                report["cases"][name] = info
                async with live.serve(files) as origin:
                    page = await browser.new_page(viewport={"width": 1280, "height": 720})
                    try:
                        await observe(page, origin + "/game.html", folder, name, info)
                    finally:
                        await page.close()
                        (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        finally:
            await browser.close()
    for info in report["cases"].values():
        assert info["models"] == report["cases"]["ink"]["models"]
        assert info["zip_bytes"] <= PROFILE["limits"]["zip_bytes"]
        for view in info["views"].values():
            assert all(run["p95"] <= PROFILE["limits"]["frame_p95_ms"] for run in view.get("runs_ms", []))
