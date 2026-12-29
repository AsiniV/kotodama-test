"""Opt-in H42. Only observe actual local planner traffic, Web publications and browser inputs."""

import hashlib
import json
import os
from pathlib import Path

import httpx
import pytest

from backend.core import paths
from backend.services.billing_service import BillingService
from tests.generation import ir3_hybrid_loop_live as hybrid
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation.ir3_module_chain import CONFLICT, PROMPTS, context_bytes, measure
from tests.live.ir3_save import key, snapshot

studio, web_cli, pytestmark = web.studio, web.web_cli, web.pytestmark
VIEW = {"width": 1366, "height": 900}
BLANK = "m8_workshop_blank"
PENDANT = "m6_recipe_pendant"


@pytest.fixture
def folder():
    path = Path(os.getenv("IR3_CHAIN_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-module-chain"))
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def calls(monkeypatch):
    # Preserve the local transport, including every schema repair. Never record request headers or saves.
    send = httpx.AsyncClient.send
    observations = []

    async def observe(client, request, **kwargs):
        response = await send(client, request, **kwargs)
        if str(request.url) == f"http://127.0.0.1:{web.PORT}/v1/chat/completions":
            messages = json.loads(request.content)["messages"]
            assert "applied_operations" not in str(messages) and "save_copy" not in str(messages)
            result = response.json()
            observations.append(
                {
                    "message_bytes": context_bytes(messages),
                    "request_bytes": len(request.content),
                    "model": result.get("model"),
                    "prompt_tokens": result.get("usage", {}).get("prompt_tokens"),
                    "status": response.status_code,
                }
            )
        return response

    monkeypatch.setattr(httpx.AsyncClient, "send", observe)
    return observations


def write(folder, name, data):
    (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


async def test_conflict(studio, ownership_db, folder, calls):
    """Second project, its own generation and floor. Ask for the same occupied zone with different terms."""
    browser, api, _ = studio
    start = await api.post(web.START, json={"text_description": floor.CASE["text"]})
    pid = start.json()["project_id"]
    await floor.release(api, pid, pid)
    url = f"{web.GEN}/{pid}/edit"
    edit = await api.post(url, json={"text_description": PROMPTS["floor"]})
    assert edit.status_code == 200, edit.text
    rid = edit.json()["run_id"]
    job, _ = await floor.release(api, pid, rid)
    before = floor.hashes(paths.godot_project_path(pid))
    download = f"{web.GEN}/{pid}/download?format=web"
    original = await api.get(download)
    assert original.status_code == 200
    billing = BillingService()
    funds = await billing.get_balance(1)
    calls.clear()
    response = await api.post(url, json={"text_description": CONFLICT})
    assert response.status_code == 409 and "floor" in response.json()["detail"], response.text
    assert calls and calls[-1]["prompt_tokens"] > 0
    assert await billing.get_balance(1) == funds
    assert before == floor.hashes(paths.godot_project_path(pid))
    assert await floor.release(api, pid, rid) == (job, ["cafe", "upper_hall", "cafe"])
    assert (await api.get(download)).content == original.content
    async with ownership_db() as db:
        ledger = await floor.debits(db, pid)
        assert ledger == [[1, "generation", pid, -1], [1, "edit", rid, -1]]
    page = await browser.new_page(viewport=VIEW)
    preview = await page.context.request.post(
        f"{str(api.base_url).rstrip('/')}{web.GEN}/{pid}/preview",
        headers={"Authorization": api.headers["Authorization"]},
    )
    async with page.expect_console_message(lambda m: "Local save: new" in m.text, timeout=45000):
        await page.goto((await preview.json())["preview_url"])
    assert f"/games/{pid}/{job}/" in page.url
    await page.locator("canvas").focus()
    await climb(page, page, pid, rid)
    await page.locator("canvas").screenshot(path=folder / "diagnostic.png")
    write(
        folder,
        "conflict",
        {
            "project": pid,
            "retained_job": job,
            "url": page.url,
            "prompt": CONFLICT,
            "calls": calls,
            "http": response.status_code,
            "reason": response.json()["detail"],
            "unchanged_files": len(before),
            "zip_sha256": hashlib.sha256(original.content).hexdigest(),
            "ledger": ledger,
            "edit_delta": 0,
            "reopened": await floor.revision_save(page, pid, rid),
        },
    )
    print("Conflict", response.text, job, calls, flush=True)
    await page.close()


async def state(page, frame, pid, rid, zone):
    for _ in range(100):
        current = await floor.revision_save(frame, pid, rid)
        if current["zone_snapshot"]["zone_id"] == zone:
            await page.wait_for_timeout(350)
            return current
        await page.wait_for_timeout(100)
    pytest.fail(f"Missed {zone}: {current}")


async def climb(page, frame, pid, rid):
    await floor.walk(page, frame, pid, rid, "ad", -5.8)
    await floor.walk(page, frame, pid, rid, "ws", 2.8)
    await page.keyboard.press("e")
    return await state(page, frame, pid, rid, "upper_hall")


async def buy(page, frame, pid, rid):
    await floor.walk(page, frame, pid, rid, "ad", 2.1)
    await page.keyboard.press("e")
    await page.wait_for_timeout(500)
    saved = await floor.revision_save(frame, pid, rid)
    assert saved["inventories"]["player"][BLANK] == 1 and saved["inventories"]["player"]["coins"] == 1
    assert "exchange:m8_workshop_supply:1" in saved["applied_operations"]
    return saved


async def craft_and_return(page, frame, pid, rid, job, folder, name, bought):
    await floor.walk(page, frame, pid, rid, "ad", 0)
    await floor.walk(page, frame, pid, rid, "ws", -0.57)
    await page.keyboard.press("e")
    await page.wait_for_timeout(500)
    crafted = await floor.revision_save(frame, pid, rid)
    wallet = crafted["inventories"]["player"]
    assert wallet == {**bought["inventories"]["player"], BLANK: 0, PENDANT: 1}
    ops = crafted["applied_operations"]
    prior = bought["applied_operations"]
    assert prior.items() <= ops.items() and ops.keys() - prior.keys() == {"exchange:m8_workshop_press:1"}
    await frame.locator("canvas").screenshot(path=folder / f"{name}-pendant.png")
    frame = await floor.open_game(page, pid, job, reload=True)
    await page.keyboard.press("e")  # no second blank
    await page.wait_for_timeout(500)
    assert await floor.revision_save(frame, pid, rid) == crafted
    await floor.walk(page, frame, pid, rid, "ws", 2.2)
    await page.keyboard.press("e")
    returned = await state(page, frame, pid, rid, "cafe")
    assert returned["inventories"] == crafted["inventories"] and returned["applied_operations"] == ops
    assert returned["order"]["status"] == "served" and wallet["crystal"] == 1
    assert returned["health"] == bought["health"]
    await frame.locator("canvas").screenshot(path=folder / f"{name}-cafe.png")
    print(name, frame.url, wallet, flush=True)
    return {"url": frame.url, "crafted": crafted, "returned": returned}


async def test_chain(studio, ownership_db, folder, calls):
    browser, api, password = studio
    errors = []

    def watch(page):
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if "ERROR:" in m.text else None)

    page = await browser.new_page(viewport=VIEW)
    watch(page)
    pid, original, initial, game, old = await floor.saved_cafe(page, api, password, ownership_db, folder)
    project = paths.godot_project_path(pid)
    frame = await (await page.locator("iframe").element_handle()).content_frame()
    base = await frame.evaluate("k => localStorage[k]", key(pid))
    trace = {
        "project": pid,
        "original": original,
        "browser": browser.version,
        "renderer": game["renderer"],
        "old": old,
        "base_sha256": hashlib.sha256(base.encode()).hexdigest(),
        "steps": [],
        "errors": errors,
    }
    library = web.FRONTEND + "/projects?project=" + pid
    billing = BillingService()
    jobs = {original}
    previous = base
    for name, prompt in PROMPTS.items():
        before = floor.hashes(project)
        funds = await billing.get_balance(1)
        await page.goto(library)
        calls.clear()
        await page.get_by_role("textbox", name="Описание изменения").fill(prompt)
        async with page.expect_response(f"**{web.GEN}/{pid}/edit", timeout=120000) as sent:
            await page.get_by_role("button", name="Изменить игру", exact=False).click()
        response = await sent.value
        assert response.status == 200, await response.text()
        raw = response.request.post_data_json["save_copy"]
        assert raw == previous
        rid = (await response.json())["run_id"]
        step = await measure(api, ownership_db, pid, before, rid, name, raw, calls.copy())
        assert calls[-1]["prompt_tokens"] > 0
        assert initial.items() <= floor.hashes(project).items()
        assert await billing.get_balance(1) == dict(funds, edit=funds["edit"] - 1)
        job = step["job"]
        assert job not in jobs
        jobs.add(job)
        trace["steps"].append(step)
        print(name, job, step["calls"], step["changed_files_sha256"].keys(), flush=True)
        await page.get_by_role("textbox", name="Описание изменения").wait_for(
            state="hidden" if name == "recipe" else "visible", timeout=30000
        )
        await page.reload()
        await page.get_by_role("link", name="Играть", exact=True).wait_for()
        if name == "recipe":
            await web.check_zip(api, page, pid, job, folder)
            trace["zip_sha256"] = hashlib.sha256((folder / f"{pid}_web.zip").read_bytes()).hexdigest()
        frame = await floor.open_game(page, pid, job)
        assert await frame.evaluate("k => localStorage[k]", key(pid)) == base
        current = await floor.revision_save(frame, pid, rid)
        if name == "floor":
            floor.check_save(old, current, "cafe")
            upstairs = await climb(page, frame, pid, rid)
            floor.check_save(old, upstairs, "upper_hall")
            step["save"] = upstairs
        elif name == "workshop":
            floor.check_save(old, current, "upper_hall")
            assert upstairs["zone_snapshot"]["positions"].items() <= current["zone_snapshot"]["positions"].items()
            bought = await buy(page, frame, pid, rid)
            step["save"] = bought
        else:
            assert current == bought
            trace["continued"] = await craft_and_return(page, frame, pid, rid, job, folder, name, bought)
            break
        await frame.locator("canvas").screenshot(path=folder / f"{name}.png")
        previous = await frame.evaluate("k => localStorage[k]", key(pid) + "." + rid)
    await page.close()

    for name in ("old-only", "fresh"):
        # Independent profiles. Neither has a slot from an intermediate version.
        storage = [{"name": key(pid), "value": base}] if name == "old-only" else []
        origin = str(api.base_url).rstrip("/")
        page = await browser.new_page(
            viewport=VIEW,
            storage_state={
                "cookies": [],
                "origins": [{"origin": origin, "localStorage": storage}],
            },
        )
        watch(page)
        await page.goto(web.FRONTEND + "/")
        await page.get_by_label("Электронная почта").fill("alice@example.org")
        await page.get_by_label("Пароль").fill(password)
        await page.get_by_role("button", name="Войти", exact=True).click()
        await page.get_by_role("textbox", name="Описание игры").wait_for()
        await page.goto(library)
        if name == "fresh":
            replay = {
                "project_id": pid,
                "job_id": job,
                "starts": [],
                "events": [],
                "samples": {},
                "text": floor.CASE["text"],
                "oracle_sha256": game["oracle_sha256"],
            }
            subdir = folder / "route"
            subdir.mkdir(exist_ok=True)
            await hybrid.play(page, subdir, floor.CASE, replay, revision=rid)
            hybrid.check_web(floor.CASE, replay)
            write(folder, "fresh-route", replay)
            frame = await (await page.locator("iframe").element_handle()).content_frame()
        else:
            frame = await floor.open_game(page, pid, job)
            assert await frame.evaluate("k => localStorage[k]", key(pid)) == base
            floor.check_save(old, await snapshot(frame, pid, revision=rid), "cafe")
        upstairs = await climb(page, frame, pid, rid)
        positions = upstairs["zone_snapshot"]["positions"]
        assert {"m5_floor_table_0", "m5_floor_table_1", "m8_workshop_press"} <= positions.keys()
        bought = await buy(page, frame, pid, rid)
        trace[name] = await craft_and_return(page, frame, pid, rid, job, folder, name, bought)
        await page.close()
    assert not errors, errors
    assert (await web.status(api, pid))["playable"]["job_id"] == job
    write(folder, "trace", trace)
