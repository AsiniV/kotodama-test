"""Serial, networkless worker. Never accepts a project, executable, path or source text."""
import asyncio
import hashlib
import json
import os
import resource
import stat
import subprocess
import sys
import time
from pathlib import Path

from backend.services import blender_protocol as protocol
from backend.services import godot_protocol as wire
from docker.worker_runtime import run_process, serve_one, supervise, until_disconnect

BLENDER = "/opt/blender/blender"
FLAGS = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--threads", "2"]
SCRIPT = "/opt/worker/docker/blender_box.py"


def read_model(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or not 0 < info.st_size <= protocol.MAX_BYTES):
            raise ValueError("Invalid Blender output")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError("Changed Blender output")
        return data


async def run_job(job: dict, root: Path) -> tuple[dict, bytes]:
    remaining = min(protocol.MAX_SECONDS, job["deadline"] - time.time())
    if remaining <= 0:
        raise TimeoutError
    # Exclusive creation also rejects accidental reuse of a previous job directory.
    work = root / "work"
    work.mkdir(mode=0o700)
    env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "2"}
    for key in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
        directory = root / key.lower()
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    (work / "box.json").write_text(json.dumps(job["box"]), encoding="ascii")
    command = [BLENDER, *FLAGS, "--python-exit-code", "1", "--python", SCRIPT]
    async with asyncio.timeout(remaining):
        code = await run_process(command, work, env, root / "blender.log")
    if code:
        return {"status": "failed", "exit_code": code}, b""
    data = read_model(work / "model.glb")
    return {"status": "ok", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, data


async def handle(reader, writer, root: Path, version: str) -> None:
    started = time.monotonic()
    job_id = None
    data = b""
    try:
        job = await wire.receive(reader)
        if job == {"query": "profile"}:
            await wire.send(writer, {"version": version, "export": protocol.EXPORT_SETTINGS})
            return
        protocol.check_request(job)
        job_id = job["job_id"]
        result = await until_disconnect(reader, run_job(job, root))
        if result is None:
            return
        report, data = result
    except TimeoutError:
        report = {"status": "timeout"}
    except asyncio.IncompleteReadError:
        return
    except (OSError, ValueError, RecursionError, asyncio.LimitOverrunError):
        report = {"status": "error"}
    elapsed_ms = round((time.monotonic() - started) * 1000)
    await wire.send(writer, dict(
        report, job_id=job_id, version=version, export=protocol.EXPORT_SETTINGS, elapsed_ms=elapsed_ms,
    ))
    writer.write(data)
    await writer.drain()


if __name__ == "__main__":
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (protocol.MAX_BYTES, protocol.MAX_BYTES))
    if len(sys.argv) == 1:
        if os.getpid() != 1 or os.getuid() == 0:
            raise RuntimeError("Use the isolated Blender worker profile")
        version = subprocess.check_output([BLENDER, "--version"], text=True, timeout=10).splitlines()[0]
        supervise("docker.blender_worker", Path(protocol.SOCKET), version, timeout=protocol.MAX_SECONDS)
    else:
        asyncio.run(serve_one(handle, int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]))
