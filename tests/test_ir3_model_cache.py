"""H32. Real candidate builder and in-memory worker transport, with a recorded Blender box."""

import asyncio
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import parse_game_ir
from backend.services import blender_protocol, godot_v3
from backend.services.godot_v3 import build_model_candidate, check_required_models, model_cache
from tests import test_ir3_blender_worker as h29
from tests.fixtures.chairs_v3 import PLAN, chairs
from tests.generation import test_ir3_planner as h11
from tests.test_ir3_scene import _tree

offline = h29.offline
worker = h29.worker
planner = h11.planner
BOX = (Path(__file__).parent / "fixtures/geometry/chair.glb").read_bytes()


async def _export(argv, work, env, log):
    request = json.loads((work / "box.json").read_bytes())
    assert request["dimensions_m"] == [0.62, 1.05, 0.58] and request["color"].upper() == "#1C9FAD"
    (work / "model.glb").write_bytes(BOX)
    return 0


@pytest.fixture
def build(tmp_path, monkeypatch, worker):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    worker.side_effect = _export

    async def candidate(ir=None, *, account=1, name="first"):
        return await build_model_candidate(name, ir or chairs(1), workspace_path=tmp_path / name, account_id=account)

    return candidate


def _report(project):
    path, = project.glob("models/*/report.json")
    return json.loads(path.read_bytes())


async def test_prompt_to_shared_resource_and_rejected_cache_fields(planner, build, worker):
    api, calls, replies = planner
    plan = deepcopy(PLAN)
    plan["entities"].append(dict(plan["entities"][0], entity_id="other", asset_id="second"))
    plan["asset_recipes"].append(dict(plan["asset_recipes"][0], owner_id="other", asset_id="second"))
    replies.append({"unsupported": [], "plan": plan})
    request = {"text_description": "3D: два одинаковых стула. cache_key=../other"}
    response = await api.post(h11.START, json=request)
    assert response.status_code == 200 and response.json()["status"] == "planned"
    assert "chair" in calls[0]["messages"][0]["content"]
    worker.assert_not_awaited()
    project = await build(parse_game_ir(response.json()["game_ir"]))
    assert len(list(project.rglob("*.glb"))) == worker.await_count == 1
    plan["asset_recipes"][1]["cache_key"] = "../other"
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    assert (await api.post(h11.START, json=request)).status_code == 502
    worker.assert_awaited_once()


async def test_twenty_instances_one_scene_and_independent_bindings(worker, build):
    ir = chairs()
    ir.asset_recipes.reverse()
    project = await build(ir)
    nodes, resources = _tree(project)
    worker.assert_awaited_once()
    assert len(list(project.rglob("*.glb"))) == 1
    assert sum(r["type"] == "PackedScene" for r in resources.values()) == 1
    world = project / "data/world_3d.json"
    seed = json.loads(world.read_bytes())
    refs, positions = set(), set()
    for entity in ir.entities:
        base = f"Zone_hall/Entity_{entity.entity_id}"
        positions.add(nodes[base]["position"])
        refs.add(nodes[base + "/Visual"]["source"])
        assert nodes[base + "/Collision"]["type"] == "CollisionShape3D"
        binding = seed["entities"][entity.entity_id]["asset"]
        assert binding["asset_id"] == entity.components.asset_id
        assert binding["glb"] == "res://models/seat00/model.glb"
        assert binding["resource_id"] == _report(project)["resource_id"]
    assert len(refs) == 1 and len(positions) == 20
    seed["entities"]["chair19"]["asset"]["resource_id"] = "other"
    world.write_text(json.dumps(seed))
    with pytest.raises(ValueError, match="entity chair19"):
        check_required_models(project, ir)


async def test_same_account_across_projects_and_private_copies(tmp_path, worker, build):
    first = await build()
    cold = _report(first)
    ir = chairs(2)
    ir.entities.pop(0)
    ir.asset_recipes.pop(0)
    recipe = ir.asset_recipes[0]
    recipe.pivot.x = -0.0
    recipe.palette[0] = recipe.palette[0].lower()
    ir.entities[0].transform.rotation_degrees.y = 90
    warm = await build(ir, name="upstairs")
    hit = _report(warm)
    assert hit["cache_hit"] and not cold["cache_hit"] and hit["cache_key"] == cold["cache_key"]
    assert hit["owner_id"] == "chair01" and hit["asset_id"] == "seat01" and "job_id" not in hit
    (first / "models/seat00/model.glb").write_bytes(b"edited")
    check_required_models(warm, ir)
    assert _report(await build())["cache_hit"]
    worker.assert_awaited_once()
    other = await build(account=2)
    assert not _report(other)["cache_hit"] and worker.await_count == 2
    for account in (1, 2):
        folder = tmp_path / f".model-cache/user-{account}"
        assert folder.stat().st_mode & 0o777 == 0o700
        report = json.loads((folder / cold["cache_key"] / "report.json").read_bytes())
        assert not {"owner_id", "asset_id"} & report.keys()
    assert not list(first.parent.rglob(".model-cache"))
    assert not _report(await build(account=None))["cache_hit"]
    assert not _report(await build(account=None, name="second"))["cache_hit"]


@pytest.mark.parametrize("change", ["material", "palette", "seed", "generator", "blender", "export"])
async def test_invalidate_on_changed_inputs(change, build, worker, monkeypatch):
    ir = chairs(1)
    first = _report(await build(ir))
    recipe = ir.asset_recipes[0]
    if change == "material":
        recipe.materials[1].kind = "metal"
    elif change == "palette":
        recipe.palette[1] = "#050607"
    elif change == "seed":
        recipe.seed += 1
    elif change == "generator":
        monkeypatch.setattr(model_cache, "GENERATOR_VERSION", 2)
    elif change == "blender":
        monkeypatch.setattr(h29, "VERSION", "Blender 4.5.19 LTS")
    else:
        monkeypatch.setitem(blender_protocol.EXPORT_SETTINGS, "export_apply", True)
    second = _report(await build(ir))
    assert first["cache_key"] != second["cache_key"] and not second["cache_hit"]
    if change in ("material", "palette"):
        assert first["sha256"] != second["sha256"]
    assert _report(await build(ir))["cache_hit"] and worker.await_count == 2


@pytest.mark.parametrize("fault", ["truncated", "checksum", "rehashed", "metadata", "wrong_key", "symlink", "hardlink"])
async def test_damaged_entry_is_never_delivered(fault, build, worker, tmp_path):
    project = await build()
    original = _report(project)
    entry = tmp_path / ".model-cache/user-1" / original["cache_key"]
    glb, report = entry / "model.glb", entry / "report.json"
    outside = tmp_path / "outside"
    outside.write_bytes(glb.read_bytes())
    if fault == "truncated":
        glb.write_bytes(b"glTF")
    elif fault == "checksum":
        glb.write_bytes(glb.read_bytes().replace(b"glTF", b"glTf", 1))
    elif fault == "rehashed":
        data = glb.read_bytes().replace(b'"Seat"', b'"Evil"')
        glb.write_bytes(data)
        meta = json.loads(report.read_bytes())
        meta["sha256"] = hashlib.sha256(data).hexdigest()
        report.write_text(json.dumps(meta))
    elif fault == "metadata":
        report.write_text("{")
    elif fault == "wrong_key":
        meta = json.loads(report.read_bytes())
        meta["cache_key"] = "0" * 64
        report.write_text(json.dumps(meta))
    else:
        glb.unlink()
        (glb.symlink_to if fault == "symlink" else glb.hardlink_to)(outside)
    recovered = _report(await build())
    assert not recovered["cache_hit"] and recovered["sha256"] == original["sha256"]
    assert outside.read_bytes() == glb.read_bytes() and outside.stat().st_nlink == 1
    assert _report(await build())["cache_hit"] and worker.await_count == 2


async def test_symlink_scope_or_untrusted_account_cannot_read_other_cache(tmp_path, build, worker):
    await build()
    root = tmp_path / ".model-cache"
    (root / "user-2").symlink_to(root / "user-1")
    for account in (2, True, 0, "../user-1"):
        with pytest.raises(ValueError, match="cache"):
            await build(account=account)
    worker.assert_awaited_once()


@pytest.mark.parametrize("fault", ["bad_box", "version_race", "bad_composition"])
async def test_failed_validation_never_fills_cache(fault, build, worker, tmp_path, monkeypatch):
    async def broken(*args):
        await _export(*args)
        if fault == "bad_box":
            (args[1] / "model.glb").write_bytes(b"not a glb")
        return 0

    worker.side_effect = broken
    with monkeypatch.context() as patch:
        if fault == "version_race":
            patch.setattr(godot_v3, "blender_version", AsyncMock(return_value="Blender 4.5.10 LTS"))
        elif fault == "bad_composition":
            patch.setattr(godot_v3.Model, "compose", lambda *_: BOX)
        with pytest.raises(ValueError, match="Required GLB seat00 for entity chair00"):
            await build()
    assert not list(tmp_path.rglob("model.glb")) and not list(tmp_path.rglob("candidate-*"))
    worker.side_effect = _export
    assert not _report(await build())["cache_hit"] and worker.await_count == 2


@pytest.mark.parametrize("cancel", [None, "producer", "waiter"])
async def test_concurrent_builds_and_cancellation(cancel, build, worker, tmp_path, monkeypatch):
    started, release, waiting = asyncio.Event(), asyncio.Event(), asyncio.Event()
    fcntl = pytest.importorskip("fcntl", reason="Local Blender cache requires flock")
    real_flock = fcntl.flock

    def observe(*args):
        try:
            return real_flock(*args)
        except BlockingIOError:
            waiting.set()
            raise

    async def hold(*args):
        await _export(*args)
        if not started.is_set():
            started.set()
            await release.wait()
        return 0

    monkeypatch.setattr(fcntl, "flock", observe)
    worker.side_effect = hold
    async with asyncio.timeout(5), asyncio.TaskGroup() as group:
        first = group.create_task(build())
        await started.wait()
        second = group.create_task(build(name="other"))
        await waiting.wait()
        assert worker.await_count == 1 and not list((tmp_path / ".model-cache").rglob("model.glb"))
        if cancel == "producer":
            first.cancel()
        elif cancel == "waiter":
            second.cancel()
        if cancel:
            with pytest.raises(asyncio.CancelledError):
                await (first if cancel == "producer" else second)
        release.set()
    completed = [_report(t.result()) for t in (first, second) if not t.cancelled()]
    assert [r["cache_hit"] for r in completed] == ([False] if cancel else [False, True])
    assert len(list(tmp_path.glob("*/candidate-*"))) == len(completed)
    assert len(list((tmp_path / ".model-cache").rglob("model.glb"))) == 1
    assert _report(await build())["cache_hit"]
    assert worker.await_count == (2 if cancel == "producer" else 1)
