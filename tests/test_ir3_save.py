"""H19 offline. Real candidates and export IPC, scripted worker CLI and in-memory Web Storage."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from tests.live import ir3_save as live
from tests.test_ir3_scene import _payload

MODULES = paths.REPO_ROOT / "backend/services/godot_v3"
TRACE = Path(__file__).parent / "live/artifacts/h19/trace.json"


@pytest.fixture(autouse=True)
def core(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def test_export_scopes_only_data(tmp_path):
    hostile = 'world"/../</script>\n[autoload]\nIntruder="*res://bad.gd'
    for pid in (hostile, live.A, live.B):
        project = Path(integrate_godot_project(pid, _payload("minimal"), workspace_path=tmp_path))
        assert json.loads((project / "data/world_3d.json").read_bytes())["world_id"] == pid
        for path in project.rglob("*"):
            if path.is_file() and path.suffix != ".json":
                assert b"Intruder" not in path.read_bytes()
        for name in ("save_3d.gd", "save_adapter.gd", "world_state.gd"):
            module = (project / "scripts/modules" / name).read_bytes()
            assert module == (MODULES / name).read_bytes()
            assert b"kotodama_save.json" not in module
        assert not (project / "scripts/modules/save_system.gd").exists()


@pytest.mark.parametrize("field", ["save", "world_id", "project_id", "applied_operations", "save_script", "save_path"])
def test_model_cannot_supply_a_save(tmp_path, field):
    ir = _payload("minimal")
    ir[field] = "user://kotodama_save.json"
    with pytest.raises(ValueError, match=field):
        integrate_godot_project(live.A, ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("version", [None, 1, 2])
def test_legacy_save_file_and_template_are_unchanged(tmp_path, version):
    ir = json.loads((live.FIXTURES / "golden_ir.json").read_bytes())
    if version is None:
        ir.pop("schema_version")
    else:
        ir["schema_version"] = version
    project = Path(integrate_godot_project(live.A, ir, workspace_path=tmp_path))
    save = Path("scripts/modules/save_system.gd")
    module = (project / save).read_bytes()
    assert module == (paths.template_path() / save).read_bytes()
    assert b"user://kotodama_save.json" in module and b"const VERSION := 1" in module
    assert b"WorldState=" not in (project / "project.godot").read_bytes()
    assert not (project / "scripts/modules/save_3d.gd").exists()
    assert b"KotodamaSave" not in (project / "export_presets.cfg").read_bytes()


async def test_offline_web_export_and_storage(tmp_path, web_cli):
    html, version = await live.export(tmp_path, live.A)
    assert html.is_file() and version.startswith("4.")
    assert web_cli.await_count == 2
    staged, mode, *_ = web_cli.await_args.args
    assert mode == "--export-release" and not staged.exists()
    (project,) = (tmp_path / live.A).glob("candidate-*/godot_project")
    preset = (project / "export_presets.cfg").read_text()
    head = json.loads(preset.split("html/head_include=")[1])
    script = (MODULES / "save_web.js").read_text()
    assert head == "<script>" + script + "</script>"
    # Exercise the actual trusted bridge. Never run candidate or model code on the host.
    subprocess.run(
        [
            "node",
            "-e",
            """
        const assert = require("node:assert/strict");
        const slots = new Map();
        let hidden;
        global.window = {addEventListener: (event, fn) => {assert.equal(event, "pagehide"); hidden = fn}};
        require(process.argv[1]);
        const bridge = window.KotodamaSave;
        global.localStorage = {
            setItem: (k,v) => slots.set(k,v), getItem: k => slots.get(k), removeItem: k => slots.delete(k)
        };
        let flushed = false;
        assert(bridge.open("A", () => {flushed = true}));
        assert.equal(slots.size, 0);
        hidden();
        assert(flushed);
        assert(bridge.write("A", "saved"));
        assert.equal(bridge.read("B"), "");
        localStorage.setItem = () => {throw Error("quota")};
        assert(!bridge.write("A", "lost"));
        assert.equal(bridge.read("A"), "saved");
        Object.defineProperty(global,"localStorage",{get(){throw Error("denied")}});
        assert(!bridge.open("B", () => {}));
        assert.equal(bridge.read("A"), null);
        assert(!bridge.write("A", "blocked"));
    """,
            str(MODULES / "save_web.js"),
        ],
        check=True,
        timeout=10,
    )


def test_h07_migration_input_and_recorded_web_run():
    log = Path(__file__).parent / "live/artifacts/h07/session/bot.log"
    (report,) = (json.loads(line[4:]) for line in log.read_text().splitlines() if line.startswith("H07 "))
    assert json.loads((live.FIXTURES / "save_h07.json").read_bytes()) == report["reloaded"]["state"]
    live.check_trace(json.loads(TRACE.read_bytes()))


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        (("starts", 2, 1), "loaded"),
        (("starts", 4, 1), "new"),
        (("starts", 6, 1), "recovered"),
        (("starts", 7, 1), "loaded"),
        (("starts", -1, 1), "new"),
        (("samples", "resumed", "order", "remaining_ms"), 4800),
        (("samples", "returned", "order", "worker_id"), "clone"),
        (("samples", "returned", "zone_snapshot", "positions", "worker"), [3, 0, -2.5]),
        (("samples", "arena", "cooldowns"), {}),
        (("samples", "reopened", "mode_id"), "walk"),
        (("samples", "reopened", "inventories", "player", "fang"), 2),
        (("samples", "reopened", "health", "wolf"), 6),
        (("samples", "recovered", "inventories", "player", "coins"), 7),
        (("samples", "recovered", "applied_operations"), {}),
        (("migrated", "flags"), {}),
    ],
)
def test_reject_bad_evidence(path, bad):
    trace = json.loads(TRACE.read_bytes())
    data = trace
    for part in path[:-1]:
        data = data[part]
    data[path[-1]] = bad
    with pytest.raises(AssertionError):
        live.check_trace(trace)


@pytest.mark.parametrize("damage", [False, True])
async def test_worker_replay_rejects_changed_2d_save(tmp_path, worker_socket, damage):
    async def simulate(command, project, env, log):
        driver = project / live.BOT_SCRIPT
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (driver.parent / "save_system.gd").read_bytes() == (
            paths.template_path() / "scripts/modules/save_system.gd"
        ).read_bytes()
        data = (TRACE.parent / "native" / log.name).read_text()
        if damage:
            data = data.replace('"unchanged":true', '"unchanged":false')
        log.write_text(data)
        return 0

    worker_socket.side_effect = simulate
    if damage:
        with pytest.raises(AssertionError):
            await live.native(tmp_path)
    else:
        await live.native(tmp_path)
    assert worker_socket.await_count == 2


def test_preset_symlink_cannot_supply_html(tmp_path, monkeypatch):
    core = tmp_path / "core"
    core.mkdir()

    shutil.copytree(paths.template_path() / "scripts/core", core / "scripts/core")
    fake = tmp_path / "fake"
    fake.write_text("html/head_include=untrusted")
    (core / "export_presets.cfg").symlink_to(fake)
    monkeypatch.setattr(paths, "template_path", lambda: core)
    with pytest.raises(ValueError, match="unsafe trusted resource: export_presets.cfg"):
        integrate_godot_project(live.A, _payload("minimal"), workspace_path=tmp_path)
    assert not list(tmp_path.glob("candidate-*"))
