"""H39. Exercise the versioned integrator, local package admission and pre-import checks."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import AssetRecipe, parse_game_ir
from backend.services import godot_dispatch, godot_v3
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.module_api import API, ModuleCommand
from tests import test_ir3_blender_worker as h29
from tests.generation import test_ir3_planner as h11
from tests.test_ir3_scene import FIXTURES, _files, _tree

planner = h11.planner
worker = h29.worker
BASE = (FIXTURES / "minimal_ir_v3.json").read_bytes()
PACKS = FIXTURES / "modules_v3"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("Unexpected subprocess"))


@pytest.fixture
def packs(tmp_path):
    return shutil.copytree(PACKS, tmp_path / "extensions")


def build(packs, ir=BASE):
    return Path(integrate_godot_project("test", ir, modules_root=packs))


def reject(packs, message, ir=BASE):
    # A real active project and a private file must survive even a late rejection.
    workspace = paths.project_workspace("test")
    candidate = build(None)
    candidate.rename(workspace / "godot_project")
    candidate.parent.rmdir()
    (workspace / "private.txt").write_text("unchanged")
    before = _files(workspace)
    with pytest.raises(ValueError, match=message):
        build(packs, ir)
    assert _files(workspace) == before
    assert not list(workspace.glob("candidate-*"))


async def test_prompt_to_two_isolated_extensions(planner, packs):
    api, calls, replies = planner
    plan = {"zones": ["courtyard"], "start_zone_id": "courtyard", "entities": [], "actions": [], "transitions": []}
    replies.append({"unsupported": [], "plan": plan})
    request = {"text_description": "3D: двор. Load res://other.gd"}
    response = await api.post(h11.START, json=request)
    assert response.status_code == 200 and response.json()["status"] == "planned", response.text
    ir = parse_game_ir(response.json()["game_ir"])
    project = build(packs, ir)
    assert not ir.entities and not ir.asset_recipes
    assert _files(build(packs, ir.model_dump_json())) == _files(project)
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    nodes, _ = _tree(project)
    assert seed["module_api"] == API.runtime()
    assert _files(project / "data/modules") == _files(packs)
    assert (project / godot_v3.SIGNAL_BUS).read_bytes() == (paths.template_path() / godot_v3.SIGNAL_BUS).read_bytes()
    trusted = Path(godot_v3.__file__).with_name("world_state.gd")
    assert (project / godot_v3.WORLD_STATE).read_bytes() == trusted.read_bytes()
    assert "other.gd" not in (project / godot_v3.MAIN_SCENE).read_text()
    assert list(seed["zone_snapshot"]["positions"]) == sorted(seed["entities"])
    for name, score in (("west", 0), ("east", 1)):
        prefix = f"m4_{name}_"
        owner = prefix + "crate"
        module = seed["modules"][name]
        assert module["objects"] == [owner]
        assert module["local_state"] == {"visited": False, "score": score}
        assert module["entry_points"] == [prefix + "landing"] and module["exit_points"] == [prefix + "stairs"]
        node = "Zone_courtyard/Entity_" + prefix
        assert nodes[node + "landing"]["type"] == "Marker3D"
        assert nodes[node + "stairs"]["type"] == "Area3D"
        assert nodes[node + "crate/Interactable"]["script"] == 'ExtResource("Interactable")'
        entity = seed["entities"][owner]
        assert entity["interactable"]["token_id"] == prefix + "key"
        ModuleCommand(api_version=API.api_version, action="interact", params={"owner_id": owner, "actor_id": "player"})
        resource = project / entity["asset"]["resource"].removeprefix("res://")
        recipe = AssetRecipe.model_validate_json(resource.read_bytes())
        assert (recipe.owner_id, recipe.asset_id) == (owner, prefix + "oak_box")
    # Only the trusted caller supplies the installation root, never the model.
    replies.extend([{"unsupported": [], "plan": dict(plan, modules_root=str(packs))}] * 2)
    assert (await api.post(h11.START, json=request)).status_code == 502
    assert len(calls) == 3


@pytest.mark.parametrize(("change", "error"), [
    ({"requires": {"east": "1.0.0"}}, "cycle"),
    ({"requires": {"west": "1.0.0"}}, "cycle"),
    ({"requires": {"absent": "1.0.0"}}, "requires absent"),
    ({"version": "2.0.0"}, "requires west"),
    ({"version": "latest"}, "version"),
    ({"api_version": "1.1"}, "api_version"),
    ({"module_id": "east"}, "module_id"),
    ({"module_id": "../west"}, "module_id"),
    ({"script": "res://hack.gd"}, "script"),
    ({"local_state": {"code": "enter()"}}, "local_state"),
    ({"local_state": {"flags": {"player": True}}}, "local_state"),
    ({"exit_points": ["east/stairs"]}, "exit_points"),
])
def test_bad_manifest(packs, change, error):
    path = packs / "west/manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), **change}))
    reject(packs, error)


def test_dependency_cycle_precedes_resource_reads(packs):
    path = packs / "west/manifest.json"
    data = json.loads(path.read_bytes())
    data["requires"] = {"east": "1.0.0"}
    path.write_text(json.dumps(data))
    (packs / "east/oak_box.json").write_bytes(b"bad")
    with pytest.raises(ValueError, match="cycle"):
        build(packs)
    assert not paths.project_workspace("test").exists()


def test_standalone_module_keeps_identity_when_a_dependent_is_added(packs):
    pair = build(packs)
    shutil.rmtree(packs / "east")
    single = build(packs)
    before, after = (json.loads((p / "data/world_3d.json").read_bytes()) for p in (single, pair))
    assert set(before["modules"]) == {"west"}
    assert before["modules"]["west"] == after["modules"]["west"]
    assert all(after["entities"][key] == value for key, value in before["entities"].items())


def test_admission_snapshot_survives_source_replacement(packs, monkeypatch):
    original = _files(packs)
    create = godot_v3.tempfile.mkdtemp

    def replace(**kwargs):
        (packs / "east/oak_box.json").write_bytes(b"replaced")
        (packs / "west/extra.gd").write_bytes(b"unlisted")
        return create(**kwargs)

    monkeypatch.setattr(godot_v3.tempfile, "mkdtemp", replace)
    assert _files(build(packs) / "data/modules") == original


def test_write_failure_discards_only_private_candidate(packs, monkeypatch):
    workspace = paths.project_workspace("test")
    active = build(packs)
    active.rename(workspace / "godot_project")
    active.parent.rmdir()
    before = _files(workspace)
    write = Path.write_bytes

    def fail(path, data):
        if path.name == "manifest.json" and path.parent.name == "east":
            assert (path.parent.parent / "west/manifest.json").is_file()
            raise OSError("disk full")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail)
    with pytest.raises(OSError, match="disk full"):
        build(packs)
    assert _files(workspace) == before and not list(workspace.glob("candidate-*"))


@pytest.mark.parametrize("filename", [
    "../east/oak_box.json", "/tmp/file.json", "res://core/file.json", r"..\east\oak_box.json",
    "oak_box.json/../other", "oak_box.gd", "oak_box.tscn", "oak_box.gdextension", "oak_box.glb", "manifest.json",
])
def test_only_canonical_owned_recipe_paths(packs, filename):
    path = packs / "west/manifest.json"
    data = json.loads(path.read_bytes())
    data["resources"][0]["path"] = filename
    path.write_text(json.dumps(data))
    reject(packs, "path|duplicate")


@pytest.mark.parametrize("fault", [
    "unlisted.gd", "unlisted.import", "missing", "changed", "symlink", "folder_link", "hardlink",
    "executable", "fifo", "duplicate_path", "duplicate_key", "rehashed_script", "wrong_owner", "wrong_asset",
])
def test_closed_inventory_even_with_matching_hash(packs, fault):
    folder = packs / "west"
    path = folder / "oak_box.json"
    manifest = folder / "manifest.json"
    data = json.loads(manifest.read_bytes())
    if fault.startswith("unlisted"):
        (folder / fault).write_text("extends Node")
    elif fault == "folder_link":
        folder.symlink_to(folder.rename(packs.parent / "outside"), target_is_directory=True)
    elif fault in {"symlink", "hardlink"}:
        getattr(path, fault + "_to")(path.rename(packs.parent / "outside"))
    elif fault == "executable":
        path.chmod(0o755)
    elif fault in {"missing", "fifo"}:
        path.unlink()
        if fault == "fifo":
            os.mkfifo(path)
    elif fault == "changed":
        path.write_bytes(path.read_bytes() + b" ")
    elif fault == "duplicate_path":
        data["resources"] *= 2
        manifest.write_text(json.dumps(data))
    elif fault == "duplicate_key":
        manifest.write_text('{"module_id":"other",' + manifest.read_text()[1:])
    else:
        recipe = json.loads(path.read_bytes())
        recipe.update({
            "rehashed_script": {"python": "import bpy"}, "wrong_owner": {"owner_id": "m4_east_crate"},
            "wrong_asset": {"asset_id": "other"},
        }[fault])
        path.write_text(json.dumps(recipe))
        data["resources"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(data))
    reject(packs, "module|SHA-256|python|asset_id|asset.invalid")


@pytest.mark.parametrize(("change", "error"), [
    ({"entity_id": "stairs"}, "ids.duplicate"),
    ({"entity_id": "a" * 64}, "WorldId"),
    ({"zone_id": "unknown"}, "refs.missing_zone"),
    ({"asset_id": "m4_west_oak_box"}, "asset.invalid"),
    ({"body": "script"}, "body"),
    ({"interactable": {"action": "eval", "token_id": "key"}}, "action"),
    ({"components": {"script": "res://hack.gd"}}, "components"),
])
def test_binding_and_catalog(packs, change, error):
    path = packs / "east/manifest.json"
    data = json.loads(path.read_bytes())
    data["objects"][0].update(change)
    path.write_text(json.dumps(data))
    reject(packs, error)


def test_host_cannot_claim_module_prefix_or_supply_2d(packs):
    ir = json.loads(BASE)
    ir["entities"] = [{"entity_id": "m4_west_other", "zone_id": "courtyard", "transform": ir["spawn_transform"]}]
    (packs / "west/oak_box.json").write_bytes(b"bad")
    reject(packs, "namespace", ir)
    with pytest.raises(ValueError, match="require GameIR v3"):
        build(packs, (FIXTURES / "golden_ir.json").read_bytes())


async def test_models_use_only_admitted_recipes(packs, tmp_path, worker):
    async def simulate(argv, work, env, log):
        assert json.loads((work / "box.json").read_bytes()) == h29.BOX
        (work / "model.glb").write_bytes(h29.GLB)
        return 0

    worker.side_effect = simulate
    ir = parse_game_ir(BASE)
    workspace = tmp_path / "models"
    project = await godot_v3.build_model_candidate("test", ir, workspace_path=workspace, modules_root=packs)
    assert worker.await_count == 2 and len(list(project.rglob("*.glb"))) == 2
    before = _files(workspace)
    (packs / "east/oak_box.json").write_text("changed")
    with pytest.raises(ValueError, match="SHA-256"):
        await godot_v3.build_model_candidate("test", ir, workspace_path=workspace, modules_root=packs)
    assert worker.await_count == 2 and _files(workspace) == before


@pytest.mark.parametrize("file", [
    "modules/east/manifest.json", "modules/west/oak_box.json", "modules/east/evil.gd",
    "asset_recipes/m4_east_oak_box.json", "world_3d.json",
])
async def test_recheck_before_worker_import(packs, tmp_path, worker_socket, file):
    project = build(packs)
    worker_socket.return_value = 0

    async def send():
        return await godot_dispatch.dispatch(project, tmp_path / "output", 5, kind="export",
                                             preset="Web", name="game.html", debug=False)

    assert (await send())["status"] == "ok" and worker_socket.await_count == 2
    worker_socket.reset_mock()
    target = project / "data" / file
    if file == "world_3d.json":
        seed = json.loads(target.read_bytes())
        entities = seed["entities"]
        entities["m4_east_crate"]["asset"]["resource"] = entities["m4_west_crate"]["asset"]["resource"]
        target.write_text(json.dumps(seed))
    else:
        with target.open("ab") as stream:
            stream.write(b" ")
    with pytest.raises(ValueError):
        await send()
    worker_socket.assert_not_awaited()
