"""Opt-in H52 delivery for the reviewed H40 two-table floor on a current v3 host.

Build from private snapshots and the server's edit job. Never accept a PCK, an
inventory or a checksum from the client. The alternative HTML and its pins have
the same trust boundary as the base Web loader. Keep the original HTML for rollback.
"""

import hashlib
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

from backend.services.godot_v3 import module_edit, module_manifest, read_file
from backend.services.web_build import complete_module_bundle

# Reviewed builder outputs in tests/live/artifacts/h40/trace.json. Exact bytes
# pin even the nested BoxMesh and BoxShape3D resources. No general scene parser.
MANIFEST = "data/modules/floor/manifest.json"
APPROVED = {
    MANIFEST: "e42775a4919e6022c5c43d2cb967bd89ee0cbc6c2ecfdf5bd9354e66324e1746",
    module_edit.LANDING: "ac654c0bc84b9ae9796245e4d51f8b4086554703cd7c134f706549298fffe19e",
    module_edit.HALL_SCENE: "79c8773119337b61caa05c4884dc52b64c4df279371871c095382f76bf43090d",
}
FILES = {*APPROVED, module_edit.REGISTRY}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _encode(prefix: str, files: dict[str, bytes]) -> bytes:
    """Godot 4.3 PCK v2, relative offsets, unencrypted, no removal entries."""
    index = bytearray()
    payload = bytearray()
    for name in sorted(FILES):
        path = ("res://" + prefix + name).encode("ascii")
        path += bytes(-len(path) % 4)
        data = files[name]
        # MD5 is the engine's directory field. The independent Web pin covers
        # the entire canonical archive including paths, padding and header.
        md5 = hashlib.md5(data, usedforsecurity=False).digest()
        index += struct.pack("<I", len(path)) + path
        index += struct.pack("<QQ16sI", len(payload), len(data), md5, 0)
        payload += data
        payload += bytes(-len(payload) % 16)
    header = struct.Struct("<4s5IQ64xI")
    index += bytes(-(header.size + len(index)) % 16)
    return header.pack(b"GDPC", 2, 4, 3, 0, 0, header.size + len(index), len(FILES)) + index + payload


@dataclass(frozen=True)
class FloorPack:
    data: bytes
    registry: str
    world: str
    modes: str
    base: Path = field(repr=False)
    candidate: Path = field(repr=False)
    edit: module_edit.FloorEdit = field(repr=False)
    revision: str = field(repr=False)

    @property
    def filename(self) -> str:
        return f"floor-{_sha(self.data)}.pck"

    def launch_page(self, base_html: Path, *, owner: int) -> str:
        """A sibling entry point reusing the original cache keys for JS, WASM and main PCK."""
        from backend.services import delivery

        project = self.edit.base_run_id
        host = delivery.require(project, owner, project)
        floor = delivery.require(project, owner, self.revision)
        host.source(self.base)
        floor.source(self.candidate)
        files = host.files(base_html, "web", take=base_html.name)
        if not complete_module_bundle(base_html):
            raise ValueError("Incomplete Web host")
        if self != build(self.base, self.candidate, self.edit, self.revision):
            raise ValueError("Changed floor pack")
        floor.check()
        page = files[base_html.name].decode("utf-8")
        start = "engine.startGame({"
        if page.count(start) != 1 or "const GODOT_THREADS_ENABLED = false;" not in page:
            raise ValueError("Unsupported Godot Web loader")
        pins = json.dumps({
            "sha": _sha(self.data), "size": len(self.data), "registry": self.registry,
            "world": self.world, "modes": self.modes,
        })
        script = Path(__file__).with_name("floor_pack.js").read_text(encoding="utf-8")
        launch = f"{script}\nwindow.startKotodamaFloor = floorSession(engine, {pins});\nwindow.startKotodamaFloor({{"
        return page.replace(start, launch)


def build(base: Path, candidate: Path, edit: module_edit.FloorEdit, revision: str) -> FloorPack:
    """Package exactly one checked additive edit. All other edits require the normal full export."""
    if edit.history or edit.extension != module_edit.catalog(edit.game_ir)[0]:
        raise ValueError("Expected the first two-table floor")
    if module_edit.fingerprint(base, edit.base_run_id, edit.game_ir) != edit.base_sha256:
        raise ValueError("Changed floor base")
    before = module_edit.file_hashes(base)
    # A legacy v3 export cannot resolve a namespaced hall on resume. It must
    # receive the normal worker export before it can act as a pack host.
    for name in ("extension_registry.gd", "zone_candidate.gd", "room_3d.gd", "save_adapter.gd"):
        if before.get(f"scripts/modules/{name}") != _sha(Path(__file__).with_name(name).read_bytes()):
            raise ValueError("Incompatible floor pack host")
    after = module_edit.file_hashes(candidate)
    if not before.items() <= after.items() or after.keys() - before.keys() != FILES:
        raise ValueError("Expected only the four additive floor files")

    modules = module_manifest.load_modules(candidate / module_manifest.ROOT)
    seed = module_manifest.decode_object(read_file(candidate / "data/world_3d.json", 16 * 1024 * 1024))
    if module_edit.verify_registry(candidate, seed, modules) != [revision]:
        raise ValueError("Wrong floor save revision")
    # Regenerate the registry from the admitted manifest. Only the server's H41
    # revision can vary. Pack the checked buffers without opening the files again.
    ir, floor = module_edit.compose(edit.game_ir, edit.extension)
    expected = module_edit._registry([floor], ir.mode_graph.start_mode_id, ir.player_id)
    expected["save_revision"] = revision
    files = {path: read_file(candidate / path, 16 * 1024) for path in FILES}
    if (
        files[MANIFEST] != modules[0].files[module_manifest.MANIFEST]
        or files[module_edit.REGISTRY] != json.dumps(expected, sort_keys=True).encode()
        or {key: _sha(files[key]) for key in APPROVED} != APPROVED
    ):
        raise ValueError("Unapproved floor data or scene")
    registry = _sha(files[module_edit.REGISTRY])
    prefix = f"kotodama_floor_{registry}/"
    if any(p.name.casefold() == prefix[:-1] for p in base.iterdir()):
        raise ValueError("Occupied floor pack namespace")
    return FloorPack(
        _encode(prefix, files), registry, before["data/world_3d.json"], before["data/modes_3d.json"],
        base, candidate, edit, revision,
    )
