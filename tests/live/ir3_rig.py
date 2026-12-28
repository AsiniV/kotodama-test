"""Opt-in real Blender, isolated Godot 4.3 and Chromium running the same rig probe."""

import hashlib
import json
import math
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.core.config import get_settings
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_v3 import build_model_candidate, rig
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation.ir3_web_live import renderer, watch_renderer
from tests.live import ir3_blender_worker, ir3_save

worker, web_cli = ir3_blender_worker.worker, ir3_save.web_cli
pytestmark = pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3 worker with Xvfb and Web templates",
)
ART = Path(os.getenv("IR3_RIG_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-rig"))
NATIVE = """extends SceneTree
func _initialize() -> void:
    change_scene_to_file.call_deferred(ProjectSettings.get_setting("application/run/main_scene"))
"""


@pytest.fixture
async def candidate(worker, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    plan = GamePlan3D.model_validate_json((paths.REPO_ROOT / "tests/fixtures/geometry_plan_v3.json").read_bytes())
    plan.entities = []
    plan.asset_recipes = [r for r in plan.asset_recipes if r.shape == "character"]
    pid = str(uuid4())
    project = await build_model_candidate(pid, assemble_game_ir_v3(plan), workspace_path=tmp_path / pid)
    snapshot = tmp_path / "input"
    copy_project(project, snapshot)
    shutil.copyfile(Path(__file__).with_suffix(".gd"), snapshot / "probe.gd")
    config = snapshot / "project.godot"
    config.write_text(config.read_text().replace("[autoload]", '[autoload]\nRigProbe="*res://probe.gd"'))
    ART.mkdir(parents=True, exist_ok=True)
    return pid, snapshot


def check(report, project, name):
    assert report["skeletons"] == report["players"] == report["shapes"] == 1
    assert report["meshes"] == 7 and report["initial"] == "idle"
    assert report["bones"] == {"Root": -1, "Spine": 0, "Head": 1, "ArmL": 1, "ArmR": 1, "LegL": 0, "LegR": 0}
    assert report["max_drift_m"] < 0.00001
    assert report["physics_m"] == pytest.approx(1, abs=0.001) and report["release_m"] < 0.00001
    assert report["walk_s"] == pytest.approx(20 / 60, abs=0.02)
    assert report["clips"].keys() == rig.CLIPS.keys()
    for clip, (seconds, loop, poses) in rig.CLIPS.items():
        data = report["clips"][clip]
        assert data["length"] == pytest.approx(seconds)
        assert data["playing_after_end"] == loop
        assert data["after_end"] == pytest.approx(seconds / 8 if loop else seconds, abs=0.001)
        assert data["between"]["time"] == pytest.approx(seconds / 8)
        assert data["between"]["degrees"] == pytest.approx([angle / 2 for angle in poses[1]], abs=0.02)
        samples = data["samples"]
        for i, (sample, pose) in enumerate(zip(samples, poses, strict=True)):
            # At the loop boundary Godot wraps the playback clock back to zero.
            time = 0 if loop and i == 4 else i * seconds / 4
            assert sample["time"] == pytest.approx(time, abs=0.001)
            assert sample["degrees"] == pytest.approx(pose, abs=0.02), (clip, i)
        assert math.dist(samples[0]["arm_m"], samples[1]["arm_m"]) > 0.01
        assert samples[-1]["arm_m"] == pytest.approx(samples[0]["arm_m"], abs=0.0001)
    report["model"] = json.loads((project / "models/hero/report.json").read_bytes())
    report["library_sha256"] = hashlib.sha256((project / rig.LIBRARY).read_bytes()).hexdigest()
    (ART / f"{name}.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(
        name,
        report["godot"],
        report["renderer"],
        list(report["clips"]),
        "drift",
        report["max_drift_m"],
        "H05",
        report["physics_m"],
        flush=True,
    )


@pytest.mark.parametrize(
    ("fault", "error"),
    [
        ("native", ""),
        ("missing-work", "Missing required clip work"),
        ("root-track", "Invalid track idle/Spine"),
        ("duplicate", "Expected a single seven-bone skeleton"),
    ],
)
async def test_worker(candidate, tmp_path, fault, error):
    _, source = candidate
    driver = source / "scripts/bot_player/bot_player.gd"
    driver.parent.mkdir()
    driver.write_text(NATIVE)
    # Inject errors after the backend preflight, into the private snapshot only.
    library = source / rig.LIBRARY
    if fault == "missing-work":
        library.write_text(library.read_text().replace('&"work":', '&"unknown":'))
    elif fault == "root-track":
        library.write_text(library.read_text().replace("Skeleton3D:Spine", "Skeleton3D:Root", 1))
    elif fault == "duplicate":
        with (source / "scenes/room_3d.tscn").open("a") as scene:
            scene.write('\n[node name="Other" type="Skeleton3D" parent="Zone_workshop/Player/Visual"]\n')
    output = tmp_path / "output"
    response = await dispatch(source, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert response["version"].startswith("4.3."), response
    if error:
        assert response["status"] == "failed" and "H34 rejected" in logs, (response, logs)
        assert f"Player/Visual (res://models/hero/model.glb): {error}" in logs, logs
        print(fault, next(line for line in logs.splitlines() if error in line))
        return
    assert response["status"] == "ok" and "ERROR:" not in logs, (response, logs)
    (report,) = (json.loads(row[4:]) for row in logs.splitlines() if row.startswith("H34 "))
    assert report["display"] == "X11"
    check(dict(report, godot=response["version"]), source, "native")
    for i, clip in enumerate(("walk", "attack"), 1):
        shutil.copyfile(output / f"frame-{i}.png", ART / f"native-{clip}.png")


async def test_web(ownership_db, bearer_for, candidate, monkeypatch):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright and Chromium")
    pid, project = candidate
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, name="Rig", user_id=1))
    html = paths.project_exports(pid, 1) / str(uuid4()) / "index.html"
    result = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=html, platform="web", preset_name="Web")
    )
    assert result.success and result.godot_version.startswith("4.3."), result
    async with pw.async_playwright() as playwright, ir3_save.server(monkeypatch) as origin:
        chromium = shutil.which("chromium") or playwright.chromium.executable_path
        if not Path(chromium).is_file():
            pytest.skip("Install Chromium or run playwright install chromium")
        args = ["--enable-unsafe-swiftshader"]
        if os.getenv("IR3_WEB_GPU"):
            args = ["--use-angle=gl", "--ozone-platform=x11", "--ignore-gpu-blocklist", "--enable-gpu"]
        browser = await playwright.chromium.launch(executable_path=chromium, args=args)
        page = await browser.new_page(viewport={"width": 960, "height": 540})
        logs, errors = [], []
        watch_renderer(page, logs, errors)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
        response = await page.request.post(f"{origin}/api/v1/generation/{pid}/preview", headers=bearer_for(1))
        assert response.ok
        async with page.expect_console_message(lambda m: m.text.startswith("H34 "), timeout=45000) as ready:
            await page.goto((await response.json())["preview_url"])
            for clip in ("rest", *rig.CLIPS):
                await page.wait_for_function("key => window.rigPose === key", arg=clip)
                file = ART / f"web-{clip}.png"
                await page.locator("canvas").screenshot(path=file)
                frame = Image.open(file).convert("RGB")
                if clip == "rest":
                    rest = frame
                else:
                    assert ImageChops.difference(rest, frame).crop((300, 50, 660, 480)).getbbox()
                await page.evaluate("window.rigPose = null")
        report = json.loads((await ready.value).text[4:])
        report.update(
            godot=result.godot_version,
            chromium=browser.version,
            webgl=await renderer(page, logs),
            pck_sha256=hashlib.sha256(html.with_suffix(".pck").read_bytes()).hexdigest(),
        )
        await browser.close()
        assert not errors, errors
        check(report, project, "web")
