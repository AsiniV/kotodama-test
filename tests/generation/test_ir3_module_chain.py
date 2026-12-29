"""H42 offline. Real HTTP, database, builder and worker protocol. Local replies and H40 route fixtures."""

import hashlib
import json

import pytest

from backend.core import paths
from backend.models.schemas import GenerationJob
from backend.services import godot_v3
from backend.services.godot_v3.module_edit import REGISTRY
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation.ir3_module_chain import CONFLICT, PROMPTS, context_bytes, measure
from tests.generation.test_ir3_module_edit import DELTA, edit_host
from tests.generation.test_ir3_module_rollback import playable

ADDITIONS = {
    "floor": DELTA,
    "workshop": {"api_version": "1.0", "module_id": "workshop", "attach_to": "upper_hall", "station": "press"},
    "recipe": {
        "api_version": "1.0",
        "module_id": "recipe",
        "attach_to": "workshop",
        "station": "press",
        "ingredient": "blank",
        "product": "pendant",
    },
}


@pytest.fixture
async def chain(ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch):
    replies = {prompt: dict(ADDITIONS[name]) for name, prompt in PROMPTS.items()}
    replies[CONFLICT] = dict(DELTA, tables=4)
    async with edit_host(
        lambda m: replies[m[1]["content"]], ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch
    ) as setup:
        api, pid, _, billing, stages, requests = setup
        old = json.loads((paths.REPO_ROOT / "tests/live/artifacts/h40/trace.json").read_bytes())["saves"]["old"]
        payload = json.dumps(old, separators=(",", ":"))
        raw = json.dumps(
            {
                "project_id": pid,
                "world_id": pid,
                "version": 2,
                "payload": payload,
                "checksum": hashlib.sha256(payload.encode()).hexdigest(),
            }
        )
        yield api, pid, billing, stages, requests, replies, raw


async def test_chain_from_one_save(chain, ownership_db):
    api, pid, billing, stages, requests, _, raw = chain
    project = paths.godot_project_path(pid)
    initial = floor.hashes(project)
    jobs = set()
    for i, (name, prompt) in enumerate(PROMPTS.items()):
        before = floor.hashes(project)
        funds = await billing.get_balance(1)
        stages.clear()
        response = await api.post(f"{web.GEN}/{pid}/edit", json={"text_description": prompt, "save_copy": raw})
        assert response.status_code == 200, response.text
        rid = response.json()["run_id"]
        messages = requests[-1]
        assert len(requests) == i + 2 and messages[-1]["content"] == prompt
        system = messages[0]["content"]
        assert f'"installed": {json.dumps(list(PROMPTS)[:i])}' in system
        assert all(
            key not in system
            for key in [
                "applied_operations",
                "save_copy",
                "progression_check",
                floor.CASE["text"],
                *list(PROMPTS.values())[:i],
            ]
        )
        calls = [{"message_bytes": context_bytes(messages)}]
        step = await measure(api, ownership_db, pid, before, rid, name, raw, calls)
        assert step["job"] not in jobs and step["installed"] == sorted(list(PROMPTS)[: i + 1])
        jobs.add(step["job"])
        assert await billing.get_balance(1) == dict(funds, edit=funds["edit"] - 1)
        assert stages == [(True, f) for f in ("import.log", "bot.log", "import.log", "export.log")]
        assert initial.items() <= floor.hashes(project).items()
        await playable(api, pid, step["job"])
        ticket = (await api.post(f"{web.GEN}/{pid}/preview?for_edit=true")).json()
        script = (await api.get(ticket["copy_url"])).text
        assert rid in script and raw not in script
    data = json.loads((project / REGISTRY).read_bytes())
    assert data["entities"]["m8_workshop_supply"]["exchange"]["price"] == {"coins": 1}
    press = data["entities"]["m8_workshop_press"]["exchange"]
    assert press["price"] == {"m8_workshop_blank": 1} and press["grant"] == {"m6_recipe_pendant": 1}
    assert data["recipes"][0]["product_id"] == "m6_recipe_pendant"
    press["price"] = {}
    (project / REGISTRY).write_text(json.dumps(data))
    with pytest.raises(ValueError, match="registry"):
        godot_v3.check_module_snapshot(project)


@pytest.mark.parametrize("case", ["duplicate", "missing_workshop", "script", "bad_binding"])
async def test_diagnostic_project(chain, ownership_db, case):
    api, pid, billing, stages, _, replies, raw = chain
    url = f"{web.GEN}/{pid}/edit"
    first = await api.post(url, json={"text_description": PROMPTS["floor"], "save_copy": raw})
    rid = first.json()["run_id"]
    published, _ = await floor.release(api, pid, rid)
    funds = await billing.get_balance(1)
    before = floor.hashes(paths.godot_project_path(pid))
    stages.clear()
    prompt = CONFLICT
    if case == "missing_workshop":
        prompt = PROMPTS["recipe"]
    elif case in ("script", "bad_binding"):
        prompt = PROMPTS["workshop"]
        replies[prompt].update({"script": "evil.gd"} if case == "script" else {"attach_to": "cafe"})
    refused = await api.post(url, json={"text_description": prompt, "save_copy": raw})
    assert refused.status_code == (409 if case in ("duplicate", "missing_workshop") else 502)
    assert not stages and before == floor.hashes(paths.godot_project_path(pid))
    assert await billing.get_balance(1) == funds
    async with ownership_db() as db:
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1], [1, "edit", rid, -1]]
    await playable(api, pid, published)


async def test_failed_recipe_keeps_workshop_editable(chain, worker_socket, monkeypatch, ownership_db):
    api, pid, billing, _, _, _, raw = chain
    project = paths.godot_project_path(pid)
    url = f"{web.GEN}/{pid}/edit"

    async def submit(name):
        response = await api.post(url, json={"text_description": PROMPTS[name], "save_copy": raw})
        assert response.status_code == 200
        return response.json()["run_id"]

    first = await submit("floor")
    second = await submit("workshop")
    job, _ = await floor.release(api, pid, second)
    before = floor.hashes(project)
    funds = await billing.get_balance(1)
    simulate = worker_socket.side_effect

    async def damaged(command, source, env, log):
        status = await simulate(command, source, env, log)
        if log.name == "bot.log":
            log.write_text(log.read_text().replace("Migration3D:ok", "Migration3D:failed"))
        return status

    with monkeypatch.context() as patch:
        patch.setattr(worker_socket, "side_effect", damaged)
        failed = await submit("recipe")
    result = await web.status(api, pid)
    assert result["web_export"]["run_id"] == failed and result["web_export"]["status"] == "blocked"
    assert result["playable"] == {"run_id": second, "job_id": job, "status": "ready"}
    assert result["next_extension"] == "recipe" and await billing.get_balance(1) == funds
    assert before == floor.hashes(project)
    await playable(api, pid, job)
    retry = await submit("recipe")
    winner, _ = await floor.release(api, pid, retry)
    assert winner != job
    async with ownership_db() as db:
        assert await floor.debits(db, pid) == [
            [1, "generation", pid, -1],
            [1, "edit", first, -1],
            [1, "edit", second, -1],
            [1, "edit", retry, -1],
        ]


@pytest.mark.parametrize("legacy", [True, False])
async def test_unversioned_floor_only_for_h40(chain, ownership_db, legacy):
    api, pid, _, stages, requests, _, raw = chain
    url = f"{web.GEN}/{pid}/edit"
    first = await api.post(url, json={"text_description": PROMPTS["floor"], "save_copy": raw})
    rid = first.json()["run_id"]
    job, _ = await floor.release(api, pid, rid)
    path = paths.godot_project_path(pid) / REGISTRY
    registry = json.loads(path.read_bytes())
    del registry["save_revision"]
    path.write_text(json.dumps(registry))
    if legacy:
        # H40 jobs predate the H41 publication pin and separate slot.
        async with ownership_db.begin() as db:
            row = await db.get(GenerationJob, rid)
            row.wizard = {k: v for k, v in row.wizard.items() if k not in {"history", "base_job_id"}}
    stages.clear()
    response = await api.post(url, json={"text_description": PROMPTS["workshop"], "save_copy": raw})
    if legacy:
        assert response.status_code == 200
        assert (await floor.release(api, pid, response.json()["run_id"]))[0] != job
    else:
        assert response.status_code == 409 and not stages and len(requests) == 2
        await playable(api, pid, job)
