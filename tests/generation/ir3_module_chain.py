"""H42 inputs and independent file/ledger observations shared by both transports."""

import hashlib
import json

from backend.core import paths
from backend.models.schemas import GenerationJob, ModuleRollback
from backend.services.web_build import source_root
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web

PROMPTS = {
    "floor": floor.PROMPT,
    "workshop": "На втором этаже открой мастерскую с прессом. Продавай там заготовки по одной монете.",
    "recipe": "Добавь в мастерскую рецепт кулона. На прессе из одной заготовки сделай один кулон.",
}
CONFLICT = "Добавь второй этаж с залом upper_hall, четырьмя столами и двусторонней лестницей над кафе."


def context_bytes(messages):
    return sum(len(m["content"].encode()) for m in messages)


async def measure(api, db_factory, pid, before, run, name, raw, calls):
    job, rooms = await floor.release(api, pid, run)
    assert rooms == ["cafe", "upper_hall", "cafe"]
    project = paths.godot_project_path(pid)
    after = floor.hashes(project)
    assert after == floor.hashes(source_root(pid) / run)
    changed = {path: digest for path, digest in after.items() if before.get(path) != digest}
    assert before.keys() <= after.keys()
    assert set(changed) == {
        "data/extensions_3d.json",
        "scenes/zone_upper_hall.tscn",
        f"data/modules/{name}/manifest.json",
        *({"scenes/floor_landing.tscn"} if name == "floor" else set()),
    }
    changed_modules = sorted(path.split("/")[2] for path in changed if path.startswith("data/modules/"))
    assert changed_modules == [name]
    registry = json.loads((project / "data/extensions_3d.json").read_bytes())
    assert registry["save_revision"] == run
    log = (project.parent / f"playtests/run-{name}/bot.log").read_text()
    proof = f"Migration3D:ok {run} {hashlib.sha256(raw.encode()).hexdigest()}"
    assert proof in log.splitlines()
    async with db_factory() as db:
        row = await db.get(GenerationJob, run)
        pin = await db.get(ModuleRollback, pid)
        assert pin.active_job_id == job and pin.save_copy is None
        assert row.wizard["text_description"] == PROMPTS[name] and row.status == "completed"
        assert row.wizard["extension"]["module_id"] == name and "save_copy" not in row.wizard
        assert row.wizard["game_ir"] == (await db.get(GenerationJob, pid)).wizard["game_ir"]
        ledger = await floor.debits(db, pid)
    runs = [r["run_id"] for r in row.wizard["history"]]
    assert registry.get("parents", []) == runs[::-1]
    assert ledger == [[1, "generation", pid, -1], *[[1, "edit", rid, -1] for rid in [*runs, run]]]
    manifest = json.loads((project / f"data/modules/{name}/manifest.json").read_bytes())
    assert manifest["requires"] == ({} if not runs else {list(PROMPTS)[len(runs) - 1]: "1.0.0"})
    assert calls and all(c["message_bytes"] > 0 for c in calls)
    status = await web.status(api, pid)
    assert status["playable"] == status["web_export"]
    assert status.get("next_extension") == {"floor": "workshop", "workshop": "recipe"}.get(name)
    return {
        "job": job,
        "run": run,
        "migration": proof,
        "rooms": rooms,
        "calls": calls,
        "edit_delta": ledger[-1][-1],
        "installed": sorted(registry["modules"]),
        "changed_modules": changed_modules,
        "touched_modules": [*manifest["requires"], *changed_modules],
        "requires": manifest["requires"],
        "changed_files_sha256": changed,
        "prompt": PROMPTS[name],
        "ledger": ledger,
    }
