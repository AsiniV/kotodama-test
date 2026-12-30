"""H52. Real edit endpoint and private snapshots. No external engines or network."""

import hashlib
import json
import struct
import subprocess
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend.core import paths
from backend.models.schemas import GenerationJob
from backend.services.godot_dispatch import copy_project
from backend.services.godot_v3 import floor_pack, module_edit
from tests.generation import ir3_web_live as web
from tests.generation.test_ir3_module_edit import BODY, edit_host
from tests.live import ir3_pck as live


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    return live.projects(tmp_path)


def unpack(pack):
    """Independent inventory of the wire output, including padding and offsets."""
    blob = pack.data
    assert struct.unpack_from("<4s5I", blob) == (b"GDPC", 2, 4, 3, 0, 0)
    offset, = struct.unpack_from("<Q", blob, 24)
    assert blob[32:96] == bytes(64) and blob[96:100] == b"\x04\0\0\0"
    assert offset % 16 == 0
    pos = 100
    end = offset
    result = {}
    prefix = f"res://kotodama_floor_{pack.registry}/"
    for _ in range(4):
        length, = struct.unpack_from("<I", blob, pos)
        pos += 4
        name = blob[pos:pos + length].rstrip(b"\0").decode()
        assert length % 4 == 0 and name.startswith(prefix)
        pos += length
        start, size, md5, flags = struct.unpack_from("<QQ16sI", blob, pos)
        pos += 36
        assert not flags and start % 16 == 0 and offset + start == end
        data = blob[end:end + size]
        assert len(data) == size and hashlib.md5(data, usedforsecurity=False).digest() == md5
        end += size + (-size % 16)
        result[name.removeprefix(prefix)] = data
    assert pos <= offset and end == len(blob)
    assert set(result) == {
        "data/modules/floor/manifest.json", "data/extensions_3d.json",
        "scenes/floor_landing.tscn", "scenes/zone_upper_hall.tscn",
    }
    return result


def test_reproducible_approved_bytes(inputs):
    base, candidate, _, revision = inputs
    pack = floor_pack.build(*inputs)
    assert pack == floor_pack.build(*inputs)
    data = unpack(pack)
    evidence = json.loads((live.ART / "h40/trace.json").read_bytes())
    for name, content in data.items():
        assert content == (candidate / name).read_bytes() and not (base / name).exists()
        if name != module_edit.REGISTRY:
            assert live.sha(content) == evidence["after"][name]
    assert json.loads(data[module_edit.REGISTRY])["save_revision"] == revision
    assert pack.registry == live.sha(data[module_edit.REGISTRY])
    assert (pack.world, pack.modes) == tuple(evidence["before"][f"data/{name}_3d.json"] for name in ("world", "modes"))


@pytest.mark.parametrize("case", ["success", "script"])
async def test_real_edit_and_full_download(case, ownership_db, bearer_for, prepare_generation, worker_socket,
                                           monkeypatch, tmp_path):
    async with edit_host(case, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch) as setup:
        api, pid, _, _, stages, _ = setup
        current = paths.godot_project_path(pid)
        base = tmp_path / "before"
        copy_project(current, base)
        response = await api.post(f"{web.GEN}/{pid}/edit", json=BODY)
        if case == "script":
            assert response.status_code == 502 and not stages
            assert module_edit.file_hashes(current) == module_edit.file_hashes(base)
            return
        assert response.status_code == 200
        revision = response.json()["run_id"]
        async with ownership_db() as db:
            edit = module_edit.FloorEdit.model_validate((await db.get(GenerationJob, revision)).wizard)
        pack = floor_pack.build(base, current, edit, revision)
        assert json.loads(unpack(pack)[module_edit.REGISTRY])["save_revision"] == revision
        assert stages[-1] == (True, "export.log")
        response = await api.get(f"{web.GEN}/{pid}/download?format=web")
        with ZipFile(BytesIO(response.content)) as archive:
            assert f"{pid}_web.pck" in archive.namelist()
            assert pack.filename not in archive.namelist()


@pytest.mark.parametrize("name", [
    "autorun.gd", "native.gdextension", "project.godot", "data/modules/floor/extra.json",
    "scenes/zone_upper_hall.tscn.remap", "scenes/inline.tres", "data/archive.pck",
])
def test_unlisted_or_overlaid_file(inputs, name):
    (inputs[1] / name).write_text('[autoload]\nBad="*res://bad.gd"')
    with pytest.raises(ValueError, match="additive"):
        floor_pack.build(*inputs)


@pytest.mark.parametrize("content", [
    '[ext_resource type="Script" path="res://evil.gd" id="1"]',
    '[sub_resource type="GDScript" id="Hidden"]',
    '[sub_resource type="PackedScene" id="Nested"]',
    '[node name="Extra" type="Node"]',
])
def test_same_path_does_not_authorize_scene_changes(inputs, content):
    with (inputs[1] / module_edit.HALL_SCENE).open("a") as out:
        out.write(content + "\n")
    with pytest.raises(ValueError, match="Unapproved"):
        floor_pack.build(*inputs)


@pytest.mark.parametrize(("path", "changes"), [
    (floor_pack.MANIFEST, {"version": "2.0.0"}),
    (floor_pack.MANIFEST, {"api_version": "9.0"}),
    (floor_pack.MANIFEST, {"requires": {"other": "1.0.0"}}),
    (floor_pack.MANIFEST, {"script": "bad.gd"}),
    (module_edit.REGISTRY, {"routes": []}),
    (module_edit.REGISTRY, {"save_revision": "a0000000-0000-4000-8000-000000000052"}),
])
def test_tampering(inputs, path, changes):
    file = inputs[1] / path
    file.write_text(json.dumps({**json.loads(file.read_bytes()), **changes}))
    with pytest.raises(ValueError):
        floor_pack.build(*inputs)


def test_pinned_base_and_namespace(inputs):
    base, candidate, edit, _ = inputs
    pack = floor_pack.build(*inputs)
    occupied = f"Kotodama_Floor_{pack.registry}"
    for source in (base, candidate):
        (source / occupied).write_text("{}")
    with pytest.raises(ValueError, match="Changed floor base"):
        floor_pack.build(*inputs)
    edit.base_sha256 = module_edit.fingerprint(base, edit.base_run_id, edit.game_ir)
    with pytest.raises(ValueError, match="Occupied"):
        floor_pack.build(*inputs)


def test_legacy_host_requires_full_export(inputs):
    base, _, edit, _ = inputs
    (base / "scripts/modules/extension_registry.gd").write_text("# previous loader")
    edit.base_sha256 = module_edit.fingerprint(base, edit.base_run_id, edit.game_ir)
    with pytest.raises(ValueError, match="Incompatible floor pack host"):
        floor_pack.build(*inputs)


def test_no_aliases_or_legacy_shell(inputs, tmp_path):
    pack = floor_pack.build(*inputs)
    from backend.services.generated_policy import ContentHoldError
    with pytest.raises(ContentHoldError):
        pack.launch_page(tmp_path / "game.html", owner=1)
    landing = inputs[1] / module_edit.LANDING
    target = tmp_path / "landing.tscn"
    landing.rename(target)
    landing.symlink_to(target)
    with pytest.raises(ValueError, match="Unsafe"):
        floor_pack.build(*inputs)


def test_web_transport_before_start(inputs, tmp_path):
    """Run only the repository bridge with a fake fetch and engine."""
    pack = floor_pack.build(*inputs)
    file = tmp_path / pack.filename
    file.write_bytes(pack.data)
    script = Path(floor_pack.__file__).with_name("floor_pack.js").read_text()
    subprocess.run(["node", "-e", script + """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const body = fs.readFileSync(process.argv[1]);
        const pins = {sha: process.argv[2], size: body.length};
        async function run(test) {
            global.window = {};
            const calls = [];
            global.fetch = async (url, opts) => {
                calls.push(url);
                assert.equal(opts.cache, 'no-store');
                assert.equal(opts.mode, 'same-origin');
                assert.equal(opts.redirect, 'error');
                if (test === 'timeout') throw Error('timeout');
                const data = Buffer.from(body);
                if (test === 'path') data[105] ^= 1;
                if (test === 'payload') data[data.length - 32] ^= 1;
                if (test === 'version') data[12] ^= 1;
                return new Response(data, {status: test === 'missing' ? 404 : 200,
                    headers: {'Content-Length': test === 'size' ? '1' : String(body.length)}});
            };
            const start = floorSession({
                preloadFile: async (bytes, path) => {
                    calls.push(path);
                    assert.deepEqual(Buffer.from(bytes), body);
                },
                startGame: () => {calls.push('start')}
            }, pins);
            await Promise.all([start(), start()]);
            const preload = test === 'ok' ? ['/kotodama-floor.pck'] : [];
            assert.deepEqual(calls, ['floor-' + pins.sha + '.pck', ...preload, 'start']);
            assert.equal(!!window.KotodamaFloor, test === 'ok');
        }
        (async () => {
            for (const test of ['ok', 'missing', 'size', 'path', 'payload', 'version', 'timeout']) await run(test);
        })().catch(err => {console.error(err); process.exitCode = 1});
    """, str(file), live.sha(pack.data)], check=True, timeout=10)


def test_recorded_delivery_matches_current_pack(inputs):
    """Replay the archived observations offline. Timings are local samples, not gates."""
    root = live.ART / "h52"
    report = json.loads((root / "report.json").read_bytes())
    pack = floor_pack.build(*inputs)
    assert report["pack"]["sha256"] == live.sha(pack.data)
    assert report["pack"]["bytes"] == len(pack.data) < report["zip"]["bytes"]
    assert report["files"] == {path: live.sha(data) for path, data in unpack(pack).items()}
    assert report["repeat_in_document"] == {"starts": 1, "mounts": 1, "pack_gets": 1}
    sessions = report["sessions"]
    assert sessions["delta"]["http"] == [["/host/floor.html", 200], ["/host/" + pack.filename, 200]]
    assert sessions["delta"]["http_body_bytes"] == len(pack.data) + report["pack"]["html_bytes"]
    assert ["/no-store/game.wasm", 200] in sessions["no_store_delta"]["http"]
    assert ["/host/" + pack.filename, 404] in sessions["missing"]["http"]
    assert sessions["conflict"]["floor"] == ["Floor pack rejected: occupied namespace"]
    assert sessions["tampered"]["floor"] == ["Floor pack skipped integrity"]
    saves = report["checkpoints"]
    assert saves["full"] == saves["delta"] == saves["returned"]
    assert saves["upstairs"] == saves["reopened"] and saves["reopened"]["zone"] == "upper_hall"
    for case in ("rollback", "conflict", "tampered", "missing"):
        assert saves[case] == saves["base"] and not saves[case]["stairs"]
    for name in ("upstairs.png", "rollback.png"):
        assert live.sha((root / name).read_bytes()) == report["screenshots"][name]


async def test_pack_requires_both_reviews(inputs, offline_renderer, tmp_path, monkeypatch):
    from backend.services import release_policy
    from tests.conftest import fixture_export

    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    base, candidate, edit, _ = inputs
    host = tmp_path / "host/game.html"
    host.parent.mkdir()
    host.write_text("const GODOT_THREADS_ENABLED = false; engine.startGame({")
    for ext, data in {".js": b"loader", ".pck": b"GDPC", ".wasm": b"\0asm"}.items():
        host.with_suffix(ext).write_bytes(data)
    monkeypatch.setattr(floor_pack, "complete_module_bundle", lambda _: True)
    pack = floor_pack.build(*inputs)
    from backend.services import delivery
    fixture_export(host, base)
    pid = edit.base_run_id
    delivery.admit(pid, 1, pid, base)
    with pytest.raises(release_policy.ContentHoldError):
        pack.launch_page(host, owner=1)
    await release_policy.review(candidate, edit.game_ir, edit=edit)
    delivery.admit(pid, 1, pack.revision, candidate)
    with pytest.raises(release_policy.ContentHoldError):
        pack.launch_page(host, owner=2)
    assert "startKotodamaFloor" in pack.launch_page(host, owner=1)
    (candidate / module_edit.LANDING).write_bytes(b"changed")
    with pytest.raises(release_policy.ContentHoldError):
        pack.launch_page(host, owner=1)
