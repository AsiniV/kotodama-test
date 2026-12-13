"""Opt-in playback of real files in the integrated game, using Godot and Chromium."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_integrator import integrate_godot_project

GODOT = shutil.which(os.getenv("GODOT_HEADLESS_PATH", "godot"))
pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg"), reason="Requires FFmpeg for the audio fixtures",
)


@pytest.fixture
def project(runtime_audio_ir, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    staging = paths.staging_assets_path("sound") / "audio"
    staging.mkdir(parents=True)
    # Distinct fundamentals let us identify each layer in the browser's mixed output.
    for name, hz in [("grove.ogg", 220), ("tower.ogg", 330), ("chime.wav", 920)]:
        melody = f"0.16*sin(2*PI*{hz}*t)+0.08*sin(2*PI*{hz}*(2+0.5*mod(floor(4*t),2))*t)"
        bell = f"0.6*sin(2*PI*{hz}*t)*exp(-4*t)"
        source = f"aevalsrc={bell}:d=0.8" if name.endswith(".wav") else f"aevalsrc='{melody}':d=12"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, str(staging / name)],
                       check=True, timeout=15)
    return Path(integrate_godot_project("sound", runtime_audio_ir))


@pytest.mark.skipif(not GODOT, reason="Requires Godot 4.3+ for the local audio probe")
def test_godot_playback(project):
    shutil.copyfile(Path(__file__).with_suffix(".gd"), project / "observe.gd")
    for args in (["--import"], ["--script", "res://observe.gd", "--max-fps", "60", "--quit-after", "600"]):
        result = subprocess.run([GODOT, "--headless", "--path", str(project), *args],
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    print(result.stdout)
    assert "outside zones: ambient restored" in result.stdout


MONITOR = os.getenv("KOTODAMA_AUDIO_MONITOR")
CHROMIUM = shutil.which("chromium")


@pytest.mark.skipif(
    not CHROMIUM or not MONITOR, reason="Requires Chromium and KOTODAMA_AUDIO_MONITOR set to its Pulse monitor",
)
@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running Compose worker")
async def test_browser_output(project, tmp_path):
    """Record the browser sink, leaving Web Audio, the game and its HTML untouched."""
    import asyncio
    import wave
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    import numpy as np

    from backend.services.export_service import ExportConfig, GodotExportService

    pw = pytest.importorskip("playwright.async_api", reason="Playwright drives the exported game")
    html = paths.exports_dir() / "sound" / "index.html"
    config = ExportConfig(project_path=project, output_path=html, preset_name="Web", platform="web")
    export = await GodotExportService().export_project(config)
    assert export.success, export.error_message

    async def record(page):
        capture = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-f", "pulse", "-fragment_size", "19200", "-i", MONITOR,
            "-ac", "1", "-ar", "16000", "-f", "s16le", "-flush_packets", "1", "pipe:1",
            stdout=asyncio.subprocess.PIPE,
        )
        with wave.open(str(tmp_path / "browser.wav"), "wb") as recording:
            recording.setparams((1, 2, 16000, 0, "NONE", "not compressed"))

            async def measure(label, seconds):
                # Peak amplitude per frequency over successive 100 ms windows.
                data = await asyncio.wait_for(capture.stdout.readexactly(32000 * seconds), timeout=10)
                recording.writeframes(data)
                samples = np.frombuffer(data, dtype="<i2").reshape(-1, 1600) / 32768
                spectrum = np.abs(np.fft.rfft(samples * np.hanning(1600))) / 400
                peaks = spectrum[:, [22, 33, 92]].max(axis=0)
                print(label, "220/330/920 Hz peaks", peaks.round(4))
                return peaks

            try:
                await page.locator("#canvas").click()
                assert await page.evaluate("navigator.userActivation.hasBeenActive")
                first, other, effect = await measure("click", 2)
                assert first > .03 and other < .01 and effect < .01
                await page.keyboard.press("e")
                first, other, effect = await measure("E", 2)
                assert first > .03 and other < .01 and effect > .05
                await page.keyboard.down("d")
                _, _, effect = await measure("walking", 2)
                await page.keyboard.up("d")
                assert effect < .01
                await measure("settle", 1)
                first, other, effect = await measure("second room", 1)
                assert first < .01 and other > .03 and effect < .01
            finally:
                if capture.returncode is None:
                    capture.terminate()
                await capture.communicate()

    with ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=html.parent)) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            async with pw.async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    executable_path=CHROMIUM, ignore_default_args=["--mute-audio"],
                )
                print("Godot", export.godot_version, "Chromium", browser.version)
                page = await browser.new_page(viewport={"width": 960, "height": 540})
                page.on("console", lambda msg: print(msg.text))
                await page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                await page.locator("#status").wait_for(state="hidden")
                await record(page)
                await browser.close()
        finally:
            server.shutdown()
