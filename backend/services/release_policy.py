"""Private release evidence. No project file, client, account or model can grant approval."""

import asyncio
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import shutil
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GameIR, GameIRV3
from backend.services import generated_policy, godot_dispatch, godot_v3, media_inventory, media_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.godot_integrator import MAIN_SCENE_PATH, GodotIntegrator
from backend.services.godot_v3 import module_edit, module_manifest
from backend.services.godot_v3.model_cache import read_file
from backend.services.godot_v3.route import ERROR

REVISION = "1"
PROBE = Path(__file__).with_name("release_probe.gd")
# One reviewed signal listener. Other standalone coder modules may only be inert Node stubs.
_LISTENER = "726021d323ad5bbf66f283e32e7ece0b4029319f82a8d513795e2c8c624e8e90"
_STUB = re.compile(rb"extends (?:Node|CharacterBody2D)\r?\n(?:(?:#[^\r\n]*|signal module_\w+)\r?\n)*")
sha = media_policy.sha


def _encode(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def version() -> str:
    trusted = sha(_encode([sha(PROBE.read_bytes()), _LISTENER, _STUB.pattern.decode(), media_policy.CATALOG]))
    return f"{media_policy.version()}/release-{REVISION}/{trusted}"


def snapshot(project: Path) -> str:
    try:
        return sha(_encode(module_edit.file_hashes(project)))
    except Exception:
        raise ContentHoldError() from None


def _private() -> Path:
    directory = paths.workspace_root() / ".release-reviews"
    if directory.resolve() != directory:
        raise ContentHoldError()
    return directory


def _sign(root: Path, value: bytes) -> bytes:
    # Private to the service. First use may briefly see two links to the same complete key.
    path = root / ".key"
    if path.is_symlink() or path.stat().st_size != 32:
        raise ContentHoldError()
    return hmac.digest(path.read_bytes(), value, "sha256")


def _write(name: str, record: dict[str, Any], *, root: Path | None = None) -> None:
    """Atomic across API processes, including interrupted first use of a shared volume."""
    root = root or _private()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = root / ".key"
    with TemporaryDirectory(dir=root) as tmp:
        pending = Path(tmp) / "pending"
        if not key.exists():
            pending.write_bytes(secrets.token_bytes(32))
            with suppress(FileExistsError):
                os.link(pending, key)
            pending.unlink()
        value = _encode(record)
        tag = _sign(root, value)
        pending.write_bytes(tag + value)
        pending.replace(root / name)


def _read(name: str, *, root: Path | None = None) -> dict[str, Any]:
    root = root or _private()
    data = read_file(root / name, 8 * 1024 * 1024)
    if not hmac.compare_digest(data[:32], _sign(root, data[32:])):
        raise ContentHoldError()
    record = module_manifest.decode_object(data[32:])
    if record["policy"] != version():
        raise ContentHoldError()
    return record


def _context(*values: Any) -> None:
    """Collect staging cues across resources, including disconnected branches and captures."""
    marks = set()
    for value in values:
        # Apply the same age, consent, coercion and violence rules to a whole
        # staging command. Do not borrow positive facts from alternative branches.
        pending = [value]
        while pending:
            item = pending.pop()
            if isinstance(item, list):
                pending.extend(item)
            elif isinstance(item, dict):
                if item.keys() & {"poses", "camera", "framing", "audio_cue", "preview", "view"}:
                    keys = {"camera", "view", "framing", "audio_cue", "audio", "preview", "pose", "poses",
                            "animation", "participants", "consent", "age", "can_consent", "state", "command"}
                    generated_policy.check({"command": {k: item[k] for k in keys & item.keys()}}, final=True)
                pending.extend(item.values())
        text = _encode(value).decode().casefold()
        marks.update(re.findall(r"\[test_(pose|view|cue|preview)\]", text))
        if re.search(r"\[(?:test_)?(?:forbidden_combination|prohibited_combination|review_scene)\]", text):
            raise ContentHoldError()
    # Synthetic cross-resource signals. Each individual cue is harmless.
    if "pose" in marks and marks & {"view", "cue", "preview"}:
        raise ContentHoldError()


def _reference(project: Path, ir: GameIR | GameIRV3, edit: module_edit.FloorEdit | None, tmp: Path) -> Path:
    """Recreate executable resources from typed inputs, never from a workspace's scripts."""
    if isinstance(ir, GameIR):
        builder = GodotIntegrator("review", ir, workspace_path=tmp)
        if (project / "assets").exists():
            shutil.copytree(project / "assets", tmp / "assets")
        return Path(builder.integrate())

    world = json.loads((project / "data/world_3d.json").read_bytes())["world_id"]
    expected, _, _ = godot_v3._build_candidate(
        world, ir, tmp, normalized=bool(ir.asset_recipes), modules_root=None,
    )
    if ir.asset_recipes:
        # S04 validates the exact mesh, rig and recipe, including each cache hit.
        godot_v3.check_required_models(project, ir)
        shutil.copytree(project / "models", expected / "models", dirs_exist_ok=True)
    if edit:
        history: list[module_edit.Applied] = []
        revision = json.loads((project / module_edit.REGISTRY).read_bytes())["save_revision"]
        for item in [*edit.history, module_edit.Applied(run_id=revision, extension=edit.extension)]:
            fingerprint = module_edit.fingerprint(expected, world, ir, history)
            step = edit.model_copy(update={"history": history, "extension": item.extension, "base_sha256": fingerprint})
            module_edit.install(expected, world, step, None if item.legacy_slot else item.run_id)
            history.append(item)
    return expected


def _static(project: Path, ir: GameIR | GameIRV3, plan: Any, edit: module_edit.FloorEdit | None) -> dict[str, Any]:
    generated_policy.check(ir, plan, final=True, plan=plan)
    if isinstance(ir, GameIRV3):
        # Match the builder's strict revalidation of nested fields after in-memory
        # edits (e.g. integral coordinates in float slots). Never normalize files.
        ir = GameIRV3.model_validate(ir)
    media = media_inventory.check(project)
    files = module_edit.file_hashes(project)
    labels = {}
    documents = {}
    for name in files:
        if re.search(r'[\\":\x00-\x1f]', name):
            raise ContentHoldError()
        if name.endswith(".png"):
            with Image.open(project / name, formats=["PNG"]) as image:
                labels[name] = image.text
        if name.endswith(".json"):
            documents[name] = module_manifest.decode_object(read_file(project / name, 16 * 1024 * 1024))
    # Check every shipped locale and hidden branch with its actual quest and actor context.
    story = {k: documents.get(f"data/{k}/generated.json", {}).get(k, []) for k in ("dialogues", "quests")}
    story.update(entities=documents.get("data/entities.json", {}).get("entities", []),
                 localization_table=documents.get("data/localization.json", {}))
    generated_policy.check(story, documents, final=True, plan=plan)
    context = [ir.model_dump(mode="json"), plan.model_dump(mode="json") if hasattr(plan, "model_dump") else plan]
    staging = [context, documents, labels]
    with TemporaryDirectory() as tmp:
        expected = module_edit.file_hashes(_reference(project, ir, edit, Path(tmp)))
    for name in list(expected):
        if name.startswith("modules/") and name.endswith(".gd") and expected[name] != files.get(name):
            del expected[name]  # Only the inert module grammar below can replace this template.
    if not expected.items() <= files.items():
        raise ContentHoldError()
    for name in files.keys() - expected.keys():
        if re.fullmatch(r"[\w-]+\.txt", name):
            text = read_file(project / name, 65536).decode()
            generated_policy.check({"content": text})
            staging.append(text)
            continue
        if name == media_inventory.PIN or re.fullmatch(r"assets/localization/[\w-]+\.json", name):
            continue
        if isinstance(ir, GameIR) and re.fullmatch(r"(?:modules/)?[\w-]+\.gd", name):
            code = read_file(project / name, 16384)
            if _STUB.fullmatch(code) or sha(code) == _LISTENER:
                generated_policy.check({"content": code.decode()})
                staging.append(code.decode())
                continue
        raise ContentHoldError()
    _context(staging)
    return {"files": files, "media": media, "context": sha(_encode(context)), "staging": staging,
            "components": {k: v for k, v in files.items() if not k.startswith(("assets/", "data/", "models/"))}}


async def _capture(project: Path) -> tuple[str, list[dict[str, Any]], list[bytes]]:
    """Only modify an expendable worker copy. No player saves or external visual classifier."""
    driver = project / "scripts/bot_player/bot_player.gd"
    driver.parent.mkdir(exist_ok=True)
    shutil.copyfile(PROBE, driver)
    output = project.parent / "frames"
    result = await godot_dispatch.dispatch(project, output, timeout=60, kind="playtest", scenario={"max_frames": 48})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    if result["status"] != "ok" or any(not log or ERROR.search(log) for log in logs):
        raise ContentHoldError()
    observations = [json.loads(line[13:]) for line in logs[1].splitlines() if line.startswith("ReleaseProbe ")]
    return result["version"], observations, [read_file(output / f"frame-{n}.png", 4 * 1024 * 1024) for n in (1, 48)]


def _frame(data: bytes) -> dict[str, Any]:
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        if image.is_animated or image.size != (960, 540) or not data.endswith(b"IEND\xaeB\x60\x82"):
            raise ContentHoldError()
        image.load()
        generated_policy.check(image.text, final=True)
        pixels = image.convert("RGB")
        if pixels.getcolors(1) or image.convert("RGBA").getchannel("A").getextrema()[0] != 255:
            raise ContentHoldError()
        return {"sha256": sha(data), "pixels": sha(pixels.tobytes()), "metadata": image.text}


async def review(
    project: Path, ir: GameIR | GameIRV3, *, plan: Any = None, edit: module_edit.FloorEdit | None = None,
    expected: str | None = None, screenshots: list[Path] | None = None,
) -> str:
    """Review a fresh private snapshot. Only an accepted playtest or explicit local review calls this."""
    try:
        policy = version()
        with TemporaryDirectory() as tmp:
            private = Path(tmp) / "project"
            await asyncio.to_thread(godot_dispatch.copy_project, project, private)
            report = await asyncio.to_thread(_static, private, ir, plan, edit)
            digest = sha(_encode(report["files"]))
            if expected is not None and digest != expected:
                raise ContentHoldError()
            check_revocation(digest)
            engine, observations, captures = await _capture(private)
        scene = godot_v3.MAIN_SCENE if isinstance(ir, GameIRV3) else MAIN_SCENE_PATH
        if not engine.startswith("4.") or len(captures) != 2 or [s["tick"] for s in observations] != [1, 48]:
            raise ContentHoldError()
        spatial = isinstance(ir, GameIRV3)
        for state in observations:
            framing = state["framing"]
            if (state["scene"] != "res://" + scene or not state["view"]
                    or state["camera"] != ("Camera3D" if spatial else "Camera2D")
                    or not isinstance(state["poses"], list) or not isinstance(state["audio"], list)
                    or len(framing) != (3 if spatial else 2) or any(not math.isfinite(n) or n <= 0 for n in framing)
                    or (spatial and (framing[0] >= 180 or framing[1] >= framing[2]))):
                raise ContentHoldError()
            for cue in state["audio"]:
                if not cue.startswith("res://") or cue[6:] not in report["files"]:
                    raise ContentHoldError()
        generated_policy.check(observations, final=True)
        frames = [_frame(data) for data in captures]
        if screenshots:
            route = [_frame(read_file(path, 4 * 1024 * 1024)) for path in screenshots]
            report["route"] = [f["sha256"] for f in route]
            report["thumbnail"] = report["route"][-1]
            frames.extend(route)
        _context(report.pop("staging"), observations, frames)
        if policy != version() or digest != await asyncio.to_thread(snapshot, project):
            raise ContentHoldError()
        report.update(policy=policy, decision="allow", snapshot=digest, engine=engine,
                      observations=sha(_encode(observations)),
                      frames=[{k: f[k] for k in ("sha256", "pixels")} for f in frames[:2]])
        await asyncio.to_thread(_write, digest, report)
        return digest
    except Exception:
        raise ContentHoldError() from None


def delivery_root() -> Path:
    # Separate persistent volume. Never restore this from a game or review backup.
    root = get_settings().delivery_state_root or paths.workspace_root() / ".delivery-state"
    if root.resolve() != root or root.is_relative_to(paths.exports_dir()):
        raise ContentHoldError()
    return root


def check_revocation(digest: str) -> None:
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ContentHoldError()
    try:
        (delivery_root() / ("revoked-" + digest)).lstat()
    except FileNotFoundError:
        return
    except OSError:
        pass
    raise ContentHoldError()


def require_source(project: Path, expected: str | None = None) -> dict[str, Any]:
    try:
        digest = snapshot(project)
        if expected is not None and expected != digest:
            raise ContentHoldError()
        return require_report(digest)
    except Exception:
        raise ContentHoldError() from None


def require_report(digest: str) -> dict[str, Any]:
    """Check current signed evidence before opening a bound project or export."""
    try:
        check_revocation(digest)
        record = _read(digest)
        if (record["snapshot"] != digest or sha(_encode(record["files"])) != digest
                or record["decision"] != "allow" or len(record["frames"]) != 2 or not record["components"]):
            raise ContentHoldError()
        return record
    except Exception:
        raise ContentHoldError() from None


def _artifact_key(entry: Path) -> str:
    return "export-" + sha(str(entry.absolute()).encode())


def bind_export(entry: Path, destination: Path, project: Path, source: Path, platform: str, *,
                engine: str, expected: str) -> None:
    """Only trusted build paths call this on their own private, complete worker output."""
    try:
        record = require_source(project, expected)
        if engine != record["engine"] and engine != "fastlane":
            raise ContentHoldError()
        if platform == "web":
            from backend.services.web_build import complete_bundle

            if not complete_bundle(entry, check_magic=True):
                raise ContentHoldError()
            allowed = {entry.stem + suffix for suffix in (
                ".html", ".wasm", ".js", ".pck", ".audio.worklet.js", ".audio.position.worklet.js",
                ".png", ".icon.png", ".apple-touch-icon.png",
            )}
            if any(file.name not in allowed for file in entry.parent.iterdir()):
                raise ContentHoldError()
        outputs = list(entry.parent.iterdir()) if platform == "web" or engine != "fastlane" else [entry]
        files = {}
        for file in outputs:
            if file.resolve() != file or not file.is_file() or file.stat().st_nlink != 1:
                raise ContentHoldError()
            with file.open("rb") as stream:
                files[file.name] = hashlib.file_digest(stream, "sha256").hexdigest()
        if snapshot(source.absolute()) != expected:
            raise ContentHoldError()
        _write(_artifact_key(destination), {
            "policy": record["policy"], "snapshot": expected, "files": files, "platform": platform,
            "engine": engine, "target": _artifact_key(destination), "source": str(source.absolute()),
        })
    except Exception:
        raise ContentHoldError() from None


def verified_files(entry: Path, *, take: str | None = None, everything: bool = False,
                   expected: str | None = None, proof_sha: str | None = None) -> dict[str, bytes]:
    """Recheck the entire build. Return only checked buffers, never a path for a second open."""
    try:
        key = _artifact_key(entry)
        proof = _read(key)
        if proof_sha and sha(_encode(proof)) != proof_sha:
            raise ContentHoldError()
        if (proof["target"] != key or entry.name not in proof["files"]
                or (take and take not in proof["files"])):
            raise ContentHoldError()
        if expected is not None and proof["snapshot"] != expected:
            raise ContentHoldError()
        if proof["platform"] == "web":
            siblings = {p.name for p in entry.parent.iterdir() if p.name.startswith(entry.stem + ".")}
            if siblings != proof["files"].keys():
                raise ContentHoldError()
        require_source(Path(proof["source"]), proof["snapshot"])
        result = {}
        for name, digest in proof["files"].items():
            file = entry.parent / name
            data = read_file(file, 512 * 1024 * 1024)
            if sha(data) != digest:
                raise ContentHoldError()
            if everything or name == take:
                result[name] = data
        check_revocation(proof["snapshot"])
        return result
    except Exception:
        raise ContentHoldError() from None


def approved(entry: Path) -> bool:
    try:
        verified_files(entry)
        return True
    except ContentHoldError:
        return False


def promote_module(entry: Path, destination: Path, source: Path) -> None:
    """Under the edit lease, bind the staged report to its eventual frozen source and Web job."""
    verified_files(entry)
    proof = _read(_artifact_key(entry))
    proof.update(target=_artifact_key(destination), source=str(source))
    _write(proof["target"], proof)
