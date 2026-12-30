"""Opt-in H43. Inspect live worker subscriptions and a real owner Web export."""

import hashlib
import json
import os
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.models.schemas import Project
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.live import ir3_save, ir3_sfx

web_cli = ir3_save.web_cli
pytestmark = ir3_sfx.pytestmark
ART = Path(os.getenv("IR3_FEEDBACK_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-feedback"))
PLAN = paths.REPO_ROOT / "tests/fixtures/feedback_plan_v3.json"
SALE = "exchange:guest:1"
BUILD = "build:workbench:cafe:1:2"
HIT = "hit:target:2"


def project(tmp_path, burst=False):
    plan = GamePlan3D.model_validate_json(PLAN.read_bytes())
    if burst:
        plan.ledger.initial[0].items[0].quantity = 10
    return Path(integrate_godot_project(ir3_save.A, assemble_game_ir_v3(plan), workspace_path=tmp_path))


async def observe(folder, toggles, burst=False):
    snapshot, output = folder / "input", folder / "output"
    copy_project(project(folder, burst), snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(
        snapshot, output, timeout=50, kind="playtest", scenario={"max_frames": 2, "toggles": toggles, "burst": burst}
    )
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert result["status"] == "ok" and not ERROR.search(logs), (result, logs)
    (report,) = (json.loads(row[4:]) for row in logs.splitlines() if row.startswith("H43 "))
    assert report["setting"] == toggles
    ART.mkdir(parents=True, exist_ok=True)
    name = "burst" if burst else ("off" if toggles == 2 else "on")
    (ART / f"{name}.json").write_text(json.dumps({"godot": result["version"], **report}, indent=2) + "\n")
    print(name, [row["receipt"]["operation_id"] for row in report["commits"]], report["zones"], flush=True)
    return report


async def test_worker(tmp_path):
    on = await observe(tmp_path / "on", 0)
    off = await observe(tmp_path / "off", 2)
    assert check_worker(on, 0) == check_worker(off, 2)


async def test_burst(tmp_path):
    report = await observe(tmp_path, 1, True)
    assert len(report["commits"]) == 10 and not report["drained"]
    assert sorted(row[0] for row in report["burst"]) == sorted(f"exchange:guest:{i}" for i in range(5, 11))


def check_worker(report, setting):
    assert report["setting"] == setting and report["restored"]
    assert report["clicks"] == ["funds", "ok", "occupied"]
    zones = report["zones"]
    assert [z for z, _, _ in zones] == ["cafe", "yard"] * 3 and len({node for _, _, node in zones}) == 1
    assert all(sorted(names) == ["ActionSFX", "FeedbackComponent"] for _, names, _ in zones)
    commits = report["commits"]
    assert [row["receipt"]["operation_id"] for row in commits] == [SALE, BUILD, HIT]
    rows = report["actions"]
    assert [r["action"] for r in rows] == ["funds", "sale", "sold out", "place", "occupied", "miss", "hit"]
    count = 0
    for row in rows:
        assert not row["late"] and not row["playing"]
        if row["action"] in ("sale", "place", "hit"):
            commit = commits[count]
            assert row["input"] <= commit["frame"] <= row["frame"]
            assert row["before"] != commit["data"] == row["after"]
            count += 1
        else:
            assert row["before"] == row["after"] and not row["visible"]
        assert row["cursor"] == row["late_cursor"] == (0 if setting == 2 else count)
    if setting == 2:
        assert not any(row["visible"] for row in rows)
    else:
        assert rows[1]["visible"] == [[SALE, "+7 shells", 0]]
        assert rows[3]["visible"] == [[BUILD, "", 0]]
        (hit,) = rows[6]["visible"]
        assert hit[:2] == [HIT, "-3"] and hit[2] > 0
    return [(row["receipt"], row["data"]) for row in commits]


def facts(state):
    return {
        "wallet": state["inventories"]["player"]["shells"],
        "ore": state["inventories"]["player"].get("ore", 0),
        "hp": state["health"]["target"],
        "operations": sorted(state["applied_operations"]),
    }


async def play(page, cursor):
    events = []
    press = page.keyboard.press
    # Observe the real primary write. A post-render poll can lag the audio thread
    # while the driver prepares the first frame of a hit.
    changes = []
    previous = facts(await ir3_save.snapshot(page))

    def saved(event):
        nonlocal previous
        if event["key"] == ir3_save.key(ir3_save.A):
            current = facts(json.loads(json.loads(event["newValue"])["payload"]))
            if current != previous:
                changes.append((cursor(), current))
                previous = current

    storage = await page.context.new_cdp_session(page)
    storage.on("DOMStorage.domStorageItemUpdated", saved)
    await storage.send("DOMStorage.enable")

    async def action(label, key, predicate, cue=None):
        before = facts(await ir3_save.snapshot(page))
        await page.screenshot(path=ART / f"{label}-before.png")
        assert not changes
        start = cursor()
        if key == "click":
            await page.mouse.click(582, 378)
        else:
            await press(key)
        await ir3_save.wait_state(page, predicate)
        await page.wait_for_timeout(25)
        await page.screenshot(path=ART / f"{label}.png")
        await page.wait_for_timeout(800)
        await page.screenshot(path=ART / f"{label}-after.png")
        after = facts(await ir3_save.snapshot(page))
        assert len(changes) == int(bool(cue)), changes
        observed = None
        if changes:
            observed, committed = changes.pop()
            assert committed == after
        new = set(after["operations"]) - set(before["operations"])
        if after["hp"] < before["hp"]:
            new.add(f"hit:target:{after['hp']}")
        event = {
            "action": label, "input": start, "observed": observed,
            "cue": cue, "ids": sorted(new), "before": before, "after": after,
        }
        events.append(event)
        print(event, flush=True)

    await press("e")
    await ir3_save.wait_state(page, "s.mode_id === 'sandbox'")
    await page.mouse.move(582, 378)
    await page.wait_for_timeout(250)
    await action("funds", "click", "s.inventories.player.shells === 2")
    await press("e")
    await ir3_save.wait_state(page, "s.mode_id === 'walk'")
    await ir3_sfx.walk(page, "ad", 2.55)
    await action("sale", "e", "s.inventories.player.shells === 9", "coin")
    await action("sold-out", "e", "s.inventories.player.shells === 9")
    await ir3_sfx.walk(page, "ad", 0)
    await press("e")
    await ir3_save.wait_state(page, "s.mode_id === 'sandbox'")
    await action("place", "click", "s.inventories.player.shells === 4", "place")
    await press("e")
    await ir3_save.wait_state(page, "s.mode_id === 'walk'")
    await ir3_sfx.walk(page, "ad", 0.94)
    await ir3_sfx.walk(page, "ws", -2.3)
    await press("e")
    await ir3_save.wait_state(page, "s.mode_id === 'combat'")
    await ir3_sfx.walk(page, "ad", 1.65)
    await action("hit", "Space", "s.health.target === 2", "hit")
    await storage.detach()
    return events


async def test_chromium(ownership_db, bearer_for, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    pid = ir3_save.A
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, name="Action feedback", user_id=1))
    root = project(tmp_path / pid)
    ART.mkdir(parents=True, exist_ok=True)
    from backend.services.release_policy import review
    await review(root, assemble_game_ir_v3(GamePlan3D.model_validate_json(PLAN.read_bytes())))
    async with ir3_sfx.preview(root, pid, bearer_for, monkeypatch) as (page, sink, versions, html):
        await page.locator("canvas").click()
        await page.keyboard.press("m")
        await page.wait_for_timeout(300)
        async with ir3_sfx.monitor(sink, ART) as cursor:
            events = await play(page, cursor)
        await page.emulate_media(reduced_motion="reduce")
        async with page.expect_console_message(lambda m: "Local save: loaded" in m.text):
            await page.reload()
        await page.wait_for_timeout(150)
        assert facts(await ir3_save.snapshot(page)) == events[-1]["after"]
        await page.screenshot(path=ART / "reload.png")
        await page.locator("canvas").focus()
        await page.keyboard.press("v")
        await page.wait_for_timeout(100)
        await page.screenshot(path=ART / "disabled.png")
        assert facts(await ir3_save.snapshot(page)) == events[-1]["after"]
    clips = {file.stem: ir3_sfx.read_pcm(file) for file in (root / "assets/audio").glob("*.wav")}
    peak = ir3_sfx.compare(ir3_sfx.read_pcm(ART / "browser.wav"), clips, events)
    counts = check_web(ART, events)
    files = [*(ART / name for name in counts), html.with_suffix(".pck"), ART / "browser.wav"]
    report = {
        **versions, "events": events, "pixels": counts, "outside_peak": peak, "audio_rate": ir3_sfx.RATE,
        "clock": "Private Chromium PCM frames at input, CDP primary save change and matched sound onset",
        "ids": "H19 journal delta or hit:target:<remaining HP>. Compare with worker receipts in on.json.",
        "frames": "Before input, during response, after 800 ms. Reload prefers reduced motion, then V turns FX off.",
        "sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    }
    (ART / "web.json").write_text(json.dumps(report, indent=2) + "\n")


def pixels(path):
    """Count the four marks around the projected guest, target and bench, excluding the HUD."""
    with Image.open(path) as image:
        assert image.size == (960, 540)
        rgb = np.asarray(image.convert("RGB"), dtype=np.int16)

    def count(region, color, tolerance=5):
        return int((np.abs(region - color).max(axis=2) <= tolerance).sum())

    # The green placement preview outlines the footprint. Only the burst
    # crosses both the upper and lower edges, outside the rectangle.
    sparks = min(count(rgb[y0:y1, 485:655], (99, 255, 223), 32) for y0, y1 in [(295, 355), (410, 470)])
    # H33 shades the cream paint into several tones. The lower torso excludes
    # both the permanent light horns and the damage number. Cream has more
    # green than blue, unlike the white HP label in the cafe.
    r, g, b = rgb[316:357, 589:620].transpose(2, 0, 1)
    flash = (r > 120) & (np.abs(r - g) < 20) & (g - b > 4) & (g - b < 30)
    return {
        "income": count(rgb[150:285, 510:705], (255, 219, 88)),
        "sparks": sparks,
        "damage": count(rgb[170:275, 555:655], (255, 132, 111)),
        "flash": int(flash.sum()),
    }


def check_web(folder, events):
    assert [(e["action"], e["ids"], e["cue"]) for e in events] == [
        ("funds", [], None), ("sale", [SALE], "coin"), ("sold-out", [], None),
        ("place", [BUILD], "place"), ("hit", [HIT], "hit"),
    ]
    state = {"wallet": 2, "ore": 1, "hp": 5, "operations": []}
    marks = {"sale": {"income": 200}, "place": {"sparks": 40}, "hit": {"damage": 40, "flash": 800}}
    counts = {}
    for event in events:
        assert event["before"] == state
        action = event["action"]
        if action == "sale":
            state.update(wallet=9, ore=0, operations=[SALE])
        elif action == "place":
            state.update(wallet=4, operations=[BUILD, SALE])
        elif action == "hit":
            state.update(hp=2)
        assert event["after"] == state
        for suffix in ("-before", "", "-after"):
            name = action + suffix + ".png"
            counts[name] = pixels(folder / name)
            expected = {} if suffix else marks.get(action, {})
            for mark, count in counts[name].items():
                assert (count >= expected[mark] if mark in expected else count < 10), (name, mark, count)
    for name in ("reload.png", "disabled.png"):
        counts[name] = pixels(folder / name)
        assert max(counts[name].values()) < 10
    # Compare only the hint. The scene and wallet must not be used to distinguish modes.
    hints = []
    for name in ("hit-after.png", "reload.png", "disabled.png"):
        with Image.open(folder / name) as image:
            region = np.asarray(image.convert("RGB"))[62:90, 800:940]
            hints.append((region.min(axis=2) > 180).tobytes())
    assert len(set(hints)) == 3
    return counts
