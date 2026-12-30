"""Private, local GLBs. A lock spans validation, one worker job and atomic directory publication."""

import asyncio
import hashlib
import json
import os
import re
import stat
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from backend.core import paths
from backend.services import blender_protocol as protocol
from backend.services import generated_policy
from backend.services.blender_dispatch import check_profile
from backend.services.godot_v3.geometry import Model

# Bump when changing the trusted geometry, normalization or Blender generation code.
GENERATOR_VERSION = 1


def cache_directory(workspace: Path, game_id: str, account_id: int | None) -> Path:
    # Only the server's authenticated lease supplies an account. Recipe.owner_id is an entity ID.
    root = paths.workspace_root()
    if account_id is None:
        # Standalone builds have no shared account. Scope to this local project only.
        if workspace.parent != root:
            root = workspace
        scope = "local-" + hashlib.sha256(game_id.encode()).hexdigest()
    elif type(account_id) is int and account_id > 0:
        scope = f"user-{account_id}"
    else:
        raise ValueError("Invalid model cache account")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    base = root / ".model-cache"
    for directory in (base, base / scope):
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if (directory.resolve() != directory or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("Unsafe model cache directory")
    return base / scope


def identity(model: Model, version: str) -> dict:
    profile = {"resource_id": model.resource_id, "version": version,
               "generator": GENERATOR_VERSION, "export": protocol.EXPORT_SETTINGS}
    key = hashlib.sha256(json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(profile, cache_key=key)


def read_file(path: Path, limit: int) -> bytes:
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Unsafe model path")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit:
            raise ValueError("Invalid model file")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError("Changed model file")
        return data


def write_bundle(target: Path, stage: Path, report: dict, data: bytes) -> None:
    # Never link files from the cache into a mutable project or expose a partial pair.
    with tempfile.TemporaryDirectory(dir=stage) as temp:
        bundle = Path(temp) / "bundle"
        bundle.mkdir(mode=0o700)
        (bundle / "model.glb").write_bytes(data)
        (bundle / "report.json").write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
        bundle.rename(target)


def read_bundle(folder: Path, model: Model, version: str | None = None) -> tuple[dict, bytes]:
    report = json.loads(read_file(folder / "report.json", 4096))
    data = read_file(folder / "model.glb", protocol.MAX_BYTES)
    if not isinstance(report, dict):
        raise ValueError("Missing model profile")
    actual_version = check_profile(report)
    expected = identity(model, version or actual_version)
    expected.update(status="ok", size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                    dimensions_m=list(model.size), pivot_m=list(model.pivot), collision_owner="room")
    if (any(report.get(k) != v for k, v in expected.items())
            or not isinstance(report.get("source_sha256"), str)
            or not re.fullmatch("[0-9a-f]{64}", report["source_sha256"])):
        raise ValueError("Mismatched model metadata")
    model.check_glb(data)
    if version is not None and report.keys() - expected.keys() != {"source_sha256"}:
        raise ValueError("Unexpected cached metadata")
    generated_policy.check(report, final=True)
    return report, data


@asynccontextmanager
async def _locked(path: Path):
    import fcntl  # Only the local Linux model worker path requires flock.

    # Keep the inode stable across processes. Closing the descriptor releases the lock even on cancellation.
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Unsafe model lock")
        async with asyncio.timeout(protocol.MAX_SECONDS + 1):
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    await asyncio.sleep(0.02)
        yield
    finally:
        os.close(fd)


@dataclass(frozen=True)
class ModelCache:
    directory: Path
    version: str

    async def get_or_create(
        self, model: Model, produce: Callable[[], Awaitable[tuple[dict, bytes]]],
    ) -> tuple[dict, bytes]:
        profile = identity(model, self.version)
        target = self.directory / profile["cache_key"]
        async with _locked(target.with_suffix(".lock")):
            if self.directory.resolve() != self.directory:
                raise ValueError("Unsafe model cache directory")
            if target.is_symlink() or target.exists():
                try:
                    report, data = read_bundle(target, model, self.version)
                except generated_policy.ContentHoldError:
                    raise  # A policy hold is not cache corruption. Never evict or rerender around it.
                except (ValueError, OSError, RuntimeError):
                    # Evict only this key, without following a bad link.
                    with tempfile.TemporaryDirectory(dir=self.directory) as temp:
                        target.rename(Path(temp) / "bad")
                else:
                    return dict(report, cache_hit=True), data

            report, data = await produce()
            if check_profile(report) != self.version:
                raise ValueError("Blender version changed during export")
            if self.directory.resolve() != self.directory or not 0 < len(data) <= protocol.MAX_BYTES:
                raise ValueError("Invalid model cache destination or size")
            model.check_glb(data)
            report.update(profile)
            cached = {k: v for k, v in report.items() if k not in ("job_id", "elapsed_ms")}
            write_bundle(target, self.directory, cached, data)
            return dict(report, cache_hit=False), data
