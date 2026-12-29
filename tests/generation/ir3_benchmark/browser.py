"""Play owner ZIP bytes on loopback. Collect H19 checkpoints and private Chromium PCM."""

import math
from pathlib import Path

import numpy as np

from tests.generation import ir3_web_live as web
from tests.generation.ir3_web_budget_live import serve
from tests.live import ir3_sfx
from tests.live.ir3_save import snapshot

from .corpus import KEYS, inputs, sha
from .score import check_state, checkpoints, require

RATE = ir3_sfx.RATE


def correlations(samples, clip):
    """Cosine for each full, non-wrapping window, including silence."""
    n = len(clip)
    if n < RATE // 16 or len(samples) < n or np.std(clip) < 0.0003:
        raise ValueError("Missing or silent audio")
    size = 1 << (len(samples) + n - 1).bit_length()
    product = np.fft.rfft(samples, size) * np.fft.rfft(clip, size).conj()
    dot = np.fft.irfft(product, size)[: len(samples) - n + 1]
    energy = np.cumsum(np.r_[0, samples * samples])
    norm = np.sqrt(np.maximum(energy[n:] - energy[:-n], 1e-10) * np.sum(clip * clip))
    return dot / norm


def measure(pcm, clips, marks):
    """Measure all cues, including the windows where no sound is expected."""
    if np.std(pcm) < 0.001 or np.max(np.abs(pcm)) >= 0.999:
        raise ValueError("Silent or clipped monitor")
    windows = []
    for start, stop in zip(marks[:-1], marks[1:], strict=True):
        sample = pcm[start:stop]
        hits, themes = {}, {}
        for name, clip in clips.items():
            if name in {"cafe", "battle"}:
                if len(sample) >= RATE:
                    tail = sample[-RATE // 3 :]
                    themes[name] = round(float(correlations(np.r_[clip, clip[: len(tail)]], tail).max()), 4)
                continue
            if len(sample) < len(clip):
                continue
            # Include the following tail in order to detect onsets near a window boundary.
            values = correlations(pcm[start : stop + len(clip) - 1], clip)
            onsets = []
            while values.max() >= 0.55:
                peak = int(values.argmax())
                onsets.append([peak, round(float(values[peak]), 4)])
                values[max(0, peak - RATE // 25) : peak + RATE // 25] = 0
            if onsets:
                hits[name] = sorted(onsets)
        windows.append({"hits": hits, "themes": themes})
    return windows


async def drive(page, pid, tape, cursor):
    """The same physical tape with steering feedback, no access to the oracle."""
    states, marks = [], []
    keys = {value: key for key, value in KEYS.items()}
    keys["attack"] = "Space"
    canvas = page.locator("canvas")
    box = await canvas.bounding_box()

    def screen(point):
        scale = box["height"] / (1.15 * 18 * 9 / 16)
        return (box["x"] + box["width"] / 2 + point[0] * scale, box["y"] + box["height"] / 2 + point[1] * scale)

    marks.append(cursor())
    await canvas.click()
    await page.wait_for_timeout(1400)
    states.append(await snapshot(page, pid))
    start_x = states[0]["zone_snapshot"]["positions"]["player"][0]
    yaw = math.radians(22) if abs(start_x) < 0.1 else 0
    target = [start_x, 0]
    for action in tape.route:
        marks.append(cursor())
        if action.action.startswith("move_"):
            key = keys[action.action]
            axis = int(key in "ws")
            target[axis] += action.ticks / 20 * (1 if key in "ds" else -1)
            for _ in range(8):
                x, _, z = (await snapshot(page, pid))["zone_snapshot"]["positions"]["player"]
                pos = (x * math.cos(yaw) - z * math.sin(yaw), x * math.sin(yaw) + z * math.cos(yaw))
                delta = target[axis] - pos[axis]
                if abs(delta) < 0.21:
                    break
                await page.keyboard.press(("ad", "ws")[axis][delta > 0], delay=max(55, round(abs(delta) / 3 * 1000)))
                await page.wait_for_timeout(400)
            else:
                raise ValueError("Missed waypoint")
        else:
            if action.action == "drag":
                await page.mouse.move(*screen(action.point))
                await page.mouse.down()
                await page.mouse.move(*screen(action.end), steps=12)
                await page.mouse.up()
            elif action.action in ("left", "right"):
                await page.mouse.click(*screen(action.point), button=action.action)
            else:
                await page.keyboard.press(keys[action.action])
            delay = 700 if action.action == "left" else 350
            await page.wait_for_timeout(max(delay, round(action.ticks * 1000 / 60)))
        state = await snapshot(page, pid)
        if state["zone_snapshot"]["zone_id"] != states[-1]["zone_snapshot"]["zone_id"]:
            x, _, z = state["zone_snapshot"]["positions"]["player"]
            target = [x, z]
        states.append(state)
    await page.wait_for_timeout(750)
    return states, [*marks, cursor()]


async def play(browser, sink, files, pid, project, folder: Path, tape, zip_sha):
    events, errors, log = [], [], []
    async with serve(files) as origin, ir3_sfx.monitor(sink, folder) as cursor:
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        web.watch_renderer(page, log, errors)

        def listen(message):
            if "ERROR:" in message.text:
                errors.append(message.text)
            if message.text.startswith(("Squad:", "Order:", "Build:", "On duty:", "Local save:")):
                events.append(message.text)

        page.on("console", listen)
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            async with page.expect_console_message(lambda m: "Local save:" in m.text, timeout=45000):
                await page.goto(f"{origin}/{pid}_web.html")
            gpu = await web.renderer(page, log)
            states, marks = await drive(page, pid, tape, cursor)
            await page.locator("canvas").screenshot(path=folder / "browser.png")
        finally:
            await page.close()
    require(not errors, "Chromium errors")
    wav = folder / "browser.wav"
    pcm = ir3_sfx.read_pcm(wav)
    clips = {p.stem: ir3_sfx.read_pcm(p) for p in (project / "assets").rglob("*.wav")}
    return {
        "project_id": pid,
        "zip_sha256": zip_sha,
        "chromium": browser.version,
        "renderer": gpu,
        "states": states,
        "events": events,
        "marks": marks,
        "pcm_sha256": sha(wav.read_bytes()),
        "audio": measure(pcm, clips, marks),
    }


def verify_browser(case, data, pid, zip_sha):
    require(data["project_id"] == pid and data["zip_sha256"] == zip_sha and data["pcm_sha256"], "wrong capture")
    require("8060S" in data["renderer"]["gpu"] and data["renderer"]["version"].startswith("WebGL 2."), "GPU")
    states, events, audio = data["states"], data["events"], data["audio"]
    require(len(states) == len(audio) == len(case.route) + 1 and events.count("Local save: new") == 1, "incomplete")
    tape = inputs(case.route)
    schedule = list(checkpoints(case))
    for p, expected in schedule:
        i = p.at
        s, sounds = states[i], audio[i]
        zone = s["zone_snapshot"]
        pos = zone["positions"]
        require(s["player_id"] == "player", "identity")
        # Steering polls H19 at 250 ms intervals. Cooking can finish during the
        # walk to the guest. Accept only the exact next ready state on this leg.
        if p.event == "idle" and expected.order == "cooking" and s["order"]["status"] == "ready":
            ready, expected = schedule[i + 1]
            require(ready.event == "ready", "early order")
        if i and tape.route[i - 1].action.startswith("move_"):
            previous = states[i - 1]["zone_snapshot"]["positions"]["player"]
            require(math.dist(pos["player"], previous) > 0.5, "no movement")
        check_state(
            expected,
            zone["zone_id"],
            s["mode_id"],
            s["inventories"]["player"],
            s["applied_operations"],
            s["order"]["status"],
            s["health"],
        )
        if p.working:
            require(
                p.working == s["order"]["worker_id"]
                and math.dist(pos[p.working], pos["bar"]) <= 1.5
                and "On duty: " + p.working in events,
                "worker",
            )
        if p.event.startswith("select "):
            require("Squad: " + ",".join(expected.crew) in events, "selection")
        if p.event == "arrive":
            points = {tuple(pos[k][::2]) for k in expected.crew}
            require(len(points) == 3 and all(math.dist(x, tape.route[i - 1].point) <= 1.3 for x in points), "gate")
        if p.event.startswith("defend "):
            require("Order: victory" in events, "victory")
        if p.cue:
            hits = sounds["hits"].get(p.cue, [])
            require(len(hits) == 1 and 0 <= hits[0][0] <= RATE // 2 and hits[0][1] >= 0.55, "reaction")
        if "battle" in case.media:
            allowed = {"hit"} if p.event.startswith("cross hatch") else {p.cue} if p.cue else set()
            require(sounds["hits"].keys() <= allowed, "unexpected SFX")
        if p.quiet:
            require(not sounds["hits"], "duplicate sound")
        if p.theme:
            require(sounds["themes"][p.theme] >= 0.85, "theme")
    if "bench" in case.media:
        require(
            [e for e in events if e.startswith("Build:")] == ["Build: blocked", "Build: placed", "Build: occupied"],
            "construction",
        )
