"""Opt-in H36. Compare a dedicated Chromium monitor with the pre-export samples and H19 commits."""

import asyncio
import hashlib
import json
import math
import os
import shutil
import subprocess
import wave
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation.ir3_web_live import renderer, watch_renderer
from tests.live import ir3_save

web_cli = ir3_save.web_cli
ART = Path(os.getenv("IR3_SFX_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-sfx"))
PLAN = paths.REPO_ROOT / "tests/fixtures/sfx_plan_v3.json"
RATE = 48_000
pytestmark = pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3 worker with Web templates",
)


@contextmanager
def output_sink():
    # Capture only this browser, never the default desktop output or microphone.
    if not all(shutil.which(tool) for tool in ("pactl", "parec")):
        pytest.skip("Install pactl and parec for a private Chromium monitor")
    name = "h36_" + uuid4().hex
    result = subprocess.run(
        ["pactl", "load-module", "module-null-sink", f"sink_name={name}", f"rate={RATE}"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode:
        pytest.skip("PulseAudio or PipeWire null sink unavailable: " + result.stderr.strip())
    try:
        yield name
    finally:
        subprocess.run(["pactl", "unload-module", result.stdout.strip()], check=True, timeout=5)


@asynccontextmanager
async def monitor(sink, directory=ART):
    capture = await asyncio.create_subprocess_exec(
        "parec",
        "--raw",
        f"--device={sink}.monitor",
        "--format=s16le",
        f"--rate={RATE}",
        "--channels=1",
        "--latency-msec=10",
        stdout=asyncio.subprocess.PIPE,
    )
    pcm = bytearray()

    async def read():
        while data := await capture.stdout.read(4096):
            pcm.extend(data)

    task = asyncio.create_task(read())
    try:
        async with asyncio.timeout(5):
            while len(pcm) < RATE:
                assert not task.done(), "Monitor stopped"
                await asyncio.sleep(0.01)
        yield lambda: len(pcm) // 2
    finally:
        if capture.returncode is None:
            capture.terminate()
        await capture.wait()
        await task
        with wave.open(str(directory / "browser.wav"), "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes(pcm)


def read_pcm(path):
    with wave.open(str(path), "rb") as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (RATE, 1, 2)
        return np.frombuffer(stream.readframes(stream.getnframes()), "<i2").astype(float) / 32768


def compare(pcm, clips, events):
    """Match the actual waveform and reject any unexplained audio, including a second copy."""
    assert np.abs(pcm).max() < 0.999
    outside = pcm.copy()
    for event in events:
        cue = event["cue"]
        if not cue:
            continue
        ref = clips[cue]
        start, commit = event["input"], event["observed"]
        assert 0 <= commit - start < RATE // 4
        stop = commit + RATE // 4 + len(ref)
        window = pcm[start:stop]
        assert len(window) == stop - start
        # Linear correlation over all candidate onsets, with no wrap into the next action.
        size = 1 << (len(window) + len(ref) - 1).bit_length()
        scores = np.fft.irfft(np.fft.rfft(window, size) * np.fft.rfft(ref, size).conj(), size)
        onset = start + int(scores[: len(window) - len(ref) + 1].argmax())
        part = pcm[onset : onset + len(ref)]
        gain = (part @ ref) / (ref @ ref)
        cosine = (part @ ref) / (np.linalg.norm(part) * np.linalg.norm(ref)) if part.any() else 0
        event.update(
            onset=onset,
            gain=round(float(gain), 4),
            correlation=round(float(cosine), 4),
            offset_ms=round((onset - commit) * 1000 / RATE, 2),
        )
        print(event, flush=True)
        db = {"coin": -4, "hit": -1, "place": -2}[cue]
        assert gain == pytest.approx(10 ** (db / 20), abs=0.02) and cosine > 0.95, event
        # A weaker, unrelated track under a valid one can pass a cosine check.
        assert np.abs(part - gain * ref).max() < 0.002, event
        assert -40 <= event["offset_ms"] <= 250
        outside[onset : onset + len(ref)] = 0
    peak = float(np.abs(outside).max())
    assert peak < 0.002, ("Unexpected audio outside commits", peak, np.abs(outside).argmax())
    return peak


async def walk(page, keys, target):
    # H05 moves in the overhead camera basis. Steer from persisted player positions.
    yaw = math.radians(22)
    for _ in range(6):
        state = await ir3_save.snapshot(page)
        x, _, z = state["zone_snapshot"]["positions"]["player"]
        pos = x * math.cos(yaw) - z * math.sin(yaw) if keys == "ad" else x * math.sin(yaw) + z * math.cos(yaw)
        delta = target - pos
        if abs(delta) < 0.18:
            return
        await page.keyboard.press(keys[delta > 0], delay=max(55, round(abs(delta) / 3 * 1000)))
        await page.wait_for_timeout(350)
    pytest.fail(f"Missed {keys} {target} from {pos}")


async def play(page, cursor):
    events = []
    press = page.keyboard.press

    async def action(label, key, predicate, cue=None):
        start = cursor()
        if key == "click":
            await page.mouse.click(582, 378)
        else:
            await press(key)
        if not cue:
            await page.wait_for_timeout(450)
        await ir3_save.wait_state(page, predicate)
        observed = cursor()
        state = await ir3_save.snapshot(page)
        events.append(
            {
                "action": label,
                "input": start,
                "observed": observed,
                "cue": cue,
                "order": state["order"]["status"],
                "shells": state["inventories"]["player"].get("shells", 0),
                "hp": state["health"]["target"],
                "benches": [k for k, op in state["applied_operations"].items() if op["action"] == "build"],
            }
        )
        print(events[-1], flush=True)
        if cue:
            await page.wait_for_timeout(550 if cue != "hit" else 350)

    await walk(page, "ad", -2.55)
    await action("cook", "e", "s.order.status === 'ready'")
    await walk(page, "ad", 2.55)
    paid = "s.order.status === 'served' && s.inventories.player.shells === 7 && s.applied_operations['order:A1:served']"
    await action("serve", "e", paid, "coin")
    await action("serve twice", "e", paid)
    await walk(page, "ad", 0)
    await action("preview", "e", "s.mode_id === 'sandbox'")
    built = (
        "s.inventories.player.shells === 2 && "
        "Object.values(s.applied_operations).filter(o=>o.action==='build').length===1"
    )
    await action("place", "click", built, "place")
    await action("occupied", "click", built)
    await action("leave preview", "e", "s.mode_id === 'walk'")
    await walk(page, "ad", 0.94)
    await walk(page, "ws", -2.3)
    await action("door", "e", "s.mode_id === 'combat'")
    await action("miss", "Space", "s.health.target === 5")
    await walk(page, "ad", 1.65)
    await action("strike", "Space", "s.health.target === 2", "hit")
    await action("cooldown", "Space", "s.health.target === 2")
    await action("defeat", "Space", "s.health.target === 0 && s.applied_operations['defeat:target']", "hit")
    await action("already defeated", "Space", "s.health.target === 0")
    await page.wait_for_timeout(400)
    return events


async def test_voice_pool(tmp_path):
    plan = GamePlan3D.model_validate_json(PLAN.read_bytes())
    plan.entities[-1].combat.melee = plan.player_combat.melee
    root = Path(integrate_godot_project("pool", assemble_game_ir_v3(plan), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(root, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=40, kind="playtest", scenario={"max_frames": 2})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(row[4:]) for row in logs.splitlines() if row.startswith("H36 "))
    assert report["voices"] == 3 and not report["rejected"] and not report["finished"]
    assert report["repeated"] == [["hit.wav", -1]] * 2
    assert report["full"] == report["repeated"] + [["coin.wav", -4]]
    assert report["reused"] == [["place.wav", -2]]
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "pool.log").write_text(logs)
    print(result["version"], report)


@asynccontextmanager
async def preview(project, pid, bearer_for, monkeypatch):
    """Real worker export, owner preview and a private, gesture-gated Chromium output."""
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright and Chromium")
    html = paths.project_exports(pid, 1) / str(uuid4()) / "index.html"
    from backend.services import delivery
    delivery.admit(pid, 1, None, project)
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
        with output_sink() as sink:
            browser = await playwright.chromium.launch(
                executable_path=chromium,
                args=[*args, "--autoplay-policy=user-gesture-required"],
                env=dict(os.environ, PULSE_SINK=sink),
                ignore_default_args=["--mute-audio"],
            )
            try:
                page = await browser.new_page(viewport={"width": 960, "height": 540})
                logs, errors = [], []
                watch_renderer(page, logs, errors)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)
                response = await page.request.post(f"{origin}/api/v1/generation/{pid}/preview", headers=bearer_for(1))
                assert response.ok
                async with page.expect_console_message(lambda m: "Local save: new" in m.text, timeout=45000):
                    await page.goto((await response.json())["preview_url"])
                webgl = await renderer(page, logs)
                yield page, sink, {"godot": result.godot_version, "chromium": browser.version, "webgl": webgl}, html
            finally:
                await browser.close()
    assert not errors, errors


async def test_chromium(ownership_db, bearer_for, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    pid = ir3_save.A
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, name="Action sounds", user_id=1))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(PLAN.read_bytes()))
    project = Path(integrate_godot_project(pid, ir, workspace_path=tmp_path / pid))
    ART.mkdir(parents=True, exist_ok=True)
    files = sorted((project / "assets/audio").glob("*.wav"))
    clips = {file.stem: read_pcm(file) for file in files}
    assert set(clips) == {"coin", "hit", "place"}
    from backend.services.release_policy import review
    await review(project, ir)
    async with preview(project, pid, bearer_for, monkeypatch) as (page, sink, versions, html):
        await page.locator("canvas").click()
        assert await page.evaluate("navigator.userActivation.hasBeenActive")
        await page.keyboard.press("m")
        await page.wait_for_timeout(250)  # Drain the pre-mute browser output before isolating SFX.
        async with monitor(sink) as cursor:
            events = await play(page, cursor)
    report = {
        **versions,
        "events": events,
        "rate": RATE,
        "clock": "PCM frame offsets at input, first observed matching save and fitted waveform onset",
        "clips_ms": {name: 1000 * len(pcm) / RATE for name, pcm in clips.items()},
        "capture": "parec, private Chromium sink after canvas click",
        "sha256": {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in [*files, html.with_suffix(".pck"), ART / "browser.wav"]
        },
    }
    path = ART / "report.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    report["outside_peak"] = compare(read_pcm(ART / "browser.wav"), clips, events)
    path.write_text(json.dumps(report, indent=2) + "\n")
