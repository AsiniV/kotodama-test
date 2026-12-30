"""Opt-in H37. Measure the actual worker build and the private Chromium output."""

import hashlib
import json
import os
import shutil
from pathlib import Path
from time import perf_counter_ns

import numpy as np
import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import music
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.live import ir3_rewards, ir3_save, ir3_sfx

web_cli = ir3_save.web_cli
pytestmark = ir3_sfx.pytestmark
ART = Path(os.getenv("IR3_MUSIC_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-music"))
RATE = ir3_sfx.RATE


async def test_reversal(tmp_path):
    data = json.loads((paths.REPO_ROOT / "tests/fixtures/mode_ir_v3.json").read_bytes())
    # H08 local, position-preserving transitions. Make overview the peaceful mode.
    overview = next(m for m in data["mode_graph"]["modes"] if m["mode_id"] == "overview")
    overview["allowed_actions"].remove("attack")
    project = Path(integrate_godot_project("local", data, workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=45, kind="playtest", scenario={"max_frames": 300})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(row[4:]) for row in logs.splitlines() if row.startswith("H37 "))
    print(report, flush=True)
    assert report["rejected"] == {"ok": False, "reason": "prepare_failed"}
    assert report["switches"] == 20 and report["unchanged"] and report["same_pair"]
    assert report["voices"] == [["Music", True, True]] * 2
    assert report["initial"] == report["after_rejection"] == report["final"] == pytest.approx([1, 0], abs=0.001)
    assert 0 < report["falling"][1] < report["rising"][1] < 1
    assert 0 < report["rising"][0] < report["falling"][0] < 1
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "reversal.log").write_text(logs)


async def play(page, cursor):
    marks = {}
    press = page.keyboard.press

    def mark(name):
        marks[name] = cursor()
        print(name, marks[name] / RATE, flush=True)

    async def walk(axis, position):
        await ir3_save.walk(page, axis, position)

    async def act(label, condition, key="e"):
        await press(key)
        await ir3_save.wait_state(page, condition)
        mark(label)

    async def door(label, out):
        await walk(0, 3 if out else -3)
        await walk(2, 0)
        mode = "combat" if out else "walk"
        await act(label, f"s.mode_id === '{mode}'")

    mark("click")
    await page.locator("canvas").click()
    assert await page.evaluate("navigator.userActivation.hasBeenActive")
    await page.wait_for_timeout(1200)
    await walk(0, -1.95)
    await act("cook", "s.order.status === 'cooking'")
    await walk(0, 0)
    await walk(2, -1.45)
    await ir3_save.wait_state(page, "s.order.status === 'ready'")
    await act("serve", "s.order.status === 'served'")
    await walk(2, 1.45)
    await act("buy", "s.inventories.player.blade === 1")
    await walk(2, 0)
    await door("battle", True)
    await ir3_save.wait_state(page, "s.health.player < 12")
    await act("won", "s.health.wolf === 0 && s.inventories.player.fang === 1", "Space")
    win = await ir3_save.snapshot(page)
    await page.wait_for_timeout(6600)
    await door("cafe", False)
    await page.wait_for_timeout(1750)
    await door("return", True)
    await page.wait_for_timeout(2200)
    await press("m")
    mark("mute")
    await door("quiet", False)
    await page.wait_for_timeout(1200)
    async with page.expect_console_message(lambda m: "Local save: loaded" in m.text, timeout=45000):
        await page.reload()
    await page.locator("canvas").click()
    mark("reload")
    await page.wait_for_timeout(1200)
    await page.screenshot(path=ART / "quiet.png")
    restored = await ir3_save.snapshot(page)
    for field in ("applied_operations", "inventories", "health"):
        assert restored[field] == win[field]
    await walk(2, -1.65)
    await walk(0, -2.35)
    await walk(2, -1.65)
    await act("sale", "s.inventories.player.coins === 6")
    await page.wait_for_timeout(1000)
    await page.mouse.click(875, 36)
    mark("unmute")
    await page.wait_for_timeout(2100)
    return {
        "marks": marks,
        "restored_inventory": restored["inventories"]["player"],
        "restored_journal": restored["applied_operations"],
    }


async def test_chromium(ownership_db, bearer_for, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    pid = ir3_save.A
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, name="Cafe music", user_id=1))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(ir3_rewards.FIXTURE.read_bytes()))
    ART.mkdir(parents=True, exist_ok=True)
    render = music.render
    timings = []

    def measure(root):
        start = perf_counter_ns()
        render(root)
        timings.append(round((perf_counter_ns() - start) / 1e6, 3))

    monkeypatch.setattr(music, "render", measure)
    music.synthesize.cache_clear()
    project = Path(integrate_godot_project(pid, ir, workspace_path=tmp_path / pid))
    from backend.services.release_policy import review
    await review(project, ir)
    print("Cold render + WAV writes (ms)", timings, flush=True)
    async with (
        ir3_sfx.preview(project, pid, bearer_for, monkeypatch) as (page, sink, versions, html),
        ir3_sfx.monitor(sink, ART) as cursor,
    ):
        report = await play(page, cursor)
    files = [*sorted((project / "assets").rglob("*.wav")), html.with_suffix(".pck"), ART / "browser.wav"]
    report.update(
        **versions,
        render_ms=timings[0],
        rate=RATE,
        capture="parec, private Chromium monitor, marks in PCM frames",
        sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    )
    clips = {f.stem: ir3_sfx.read_pcm(f) for f in files if f.suffix == ".wav"}
    report["mix"] = compare(clips, report["marks"])
    print("Mix", report["mix"], flush=True)
    (ART / "report.json").write_text(json.dumps(report, indent=2) + "\n")


def compare(clips, marks):
    """Fit the real output to the same two clocks throughout the first browser session."""
    pcm, cafe, battle = (clips[name] for name in ("browser", "cafe", "battle"))
    assert len(cafe) == len(battle) == 6 * RATE and np.max(np.abs(pcm)) < 0.999
    click = marks["click"]
    assert np.abs(pcm[:click]).max() < 0.002
    # Find output latency once. Never realign at a transition or loop boundary.
    fragment = pcm[click : click + RATE]
    n = 2 * RATE
    scores = np.fft.irfft(np.fft.rfft(fragment, n) * np.fft.rfft(cafe[: RATE // 2], n).conj(), n)
    onset = click + int(scores[: RATE // 2].argmax())
    result = {"onset": onset, "fades": {}}
    loops = np.stack([cafe, battle], axis=1)

    def reference(start, stop):
        return loops[(np.arange(start, stop) - onset) % len(loops)]

    # Include complete periods and seams. Exclude only the action sounds and changes of mix.
    for name, start, stop, index in [
        ("start", onset + RATE // 4, marks["serve"] - RATE // 4, 0),
        ("loop", marks["serve"] + RATE // 2, marks["battle"] - RATE // 4, 0),
        ("battle", marks["won"] + RATE, marks["cafe"] - RATE // 4, 1),
        ("cafe", marks["cafe"] + RATE, marks["return"] - RATE // 4, 0),
        ("return", marks["return"] + RATE, marks["mute"] - RATE // 4, 1),
    ]:
        expected = reference(start, stop)[:, index]
        actual = pcm[start:stop]
        assert len(actual) >= RATE // 2 and np.max(np.abs(actual - expected)) < 0.002, name
        result[name] = round(float(np.corrcoef(actual, expected)[0, 1]), 6)

    # The first visit includes H15 strikes. Both directions after victory are music alone.
    for label, outgoing in (("cafe", 1), ("return", 0)):
        rows = []
        for offset in range(-100, 1100, 50):
            start = marks[label] + offset * RATE // 1000
            end = start + RATE // 20
            window = pcm[start:end]
            gains, residual, _, _ = np.linalg.lstsq(reference(start, end), window, rcond=None)
            assert residual[0] < 0.03 * (window @ window), (label, offset)
            assert 0.89 < np.linalg.norm(gains) < 1.11, (label, offset, gains)
            rows.append(gains)
        incoming = np.array(rows)[:, 1 - outgoing]
        assert incoming[0] < 0.05 and incoming[-1] > 0.95
        assert np.all((np.diff(incoming) > -0.06) & (np.diff(incoming) < 0.2))
        both = np.flatnonzero(np.min(rows, axis=1) > 0.1)
        assert len(both) >= 10
        result["fades"][label] = {
            "overlap_ms_above_0.1": len(both) * 50,
            "midpoint_gains": np.round(rows[both[len(both) // 2]], 3).tolist(),
        }

    # The full muted interval spans a door and a reload. Only the new sale may sound.
    start = marks["mute"] + RATE // 4
    sale = marks["sale"] - start
    event = {"cue": "coin", "input": sale - RATE // 10, "observed": sale}
    result["quiet_peak_outside_sale"] = ir3_sfx.compare(pcm[start : marks["unmute"]], clips, [event])
    result["sale_match"] = event["correlation"]
    assert np.std(pcm[marks["unmute"] + RATE // 2 :]) > 0.005
    return result
