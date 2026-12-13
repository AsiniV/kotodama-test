"""Networkless, serial Godot worker. Only the standard library and the wire format are shared."""
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from backend.services import godot_protocol as wire

GODOT = "/usr/local/bin/godot"


def job_environment(root: Path) -> dict[str, str]:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "LIBGL_ALWAYS_SOFTWARE": "1"}
    for key in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
        directory = root / key.lower()
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    data = Path(env["XDG_DATA_HOME"]) / "godot"
    data.mkdir()
    (data / "export_templates").symlink_to("/opt/templates", target_is_directory=True)
    return env


async def run_process(command: list[str], project: Path, env: dict, log: Path) -> int:
    with log.open("xb") as stream:
        process = await asyncio.create_subprocess_exec(
            *command, cwd=project, env=env, stdout=stream, stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            return await process.wait()
        except asyncio.CancelledError:
            # Include both Xvfb and Godot, even when the wrapper is still waiting.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
            raise


async def run_job(job: dict, root: Path) -> dict:
    project, output = root / "input", root / "output"
    output.mkdir()
    env = job_environment(root)
    headless = [GODOT, "--headless", "--path", str(project)]
    if job["kind"] == "playtest":
        scenario = root / "scenario.json"
        scenario.write_text(json.dumps(job["scenario"]), encoding="utf-8")
        command = [
            "xvfb-run", "-a", GODOT, "--path", str(project), "--display-driver", "x11",
            "--rendering-method", "gl_compatibility", "--resolution", "960x540",
            "--audio-driver", "Dummy", "--max-fps", "60", "--script",
            "res://scripts/bot_player/bot_player.gd", "--", str(scenario), str(output),
        ]
        action = "bot"
    elif job["kind"] == "export":
        preset = job["preset"]
        if not isinstance(preset, str) or not preset or preset.startswith("-") or "\0" in preset:
            raise ValueError("Invalid Godot preset")
        mode = "--export-debug" if job["debug"] else "--export-release"
        command = [*headless, mode, preset, str(output / wire.artifact_name(job["name"]))]
        action = "export"
    else:
        raise ValueError("Unknown Godot job")

    stage = "import"
    try:
        # Queueing and file transfer consume the same deadline as import and execution.
        remaining = min(wire.MAX_SECONDS, job["deadline"] - time.time())
        if remaining <= 0:
            raise TimeoutError
        async with asyncio.timeout(remaining):
            for stage, argv in (("import", [*headless, "--import"]), (action, command)):
                log = root / f"{stage}.log"
                code = await run_process(argv, project, env, log)
                if code:
                    message = f"Godot {stage} exited with code {code}"
                    if action == "export":
                        with log.open("rb") as stream:
                            stream.seek(max(0, log.stat().st_size - 4096))
                            message += ": " + stream.read(4096).decode(errors="replace")
                    return {"status": "failed", "error": message}
    except TimeoutError:
        return {"status": "timeout", "error": f"Godot {stage} timed out"}
    return {"status": "ok"}


async def handle(reader, writer, root: Path, version: str) -> None:
    try:
        job = await wire.receive(reader)
        await wire.receive_files(reader, root / "input")
        # A cancelled API request closes the socket. Stop its process group promptly.
        process = asyncio.create_task(run_job(job, root))
        disconnected = asyncio.create_task(reader.read(1))
        try:
            done, _ = await asyncio.wait((process, disconnected), return_when=asyncio.FIRST_COMPLETED)
            if disconnected in done:
                return
            result = process.result()
        finally:
            process.cancel()
            disconnected.cancel()
            await asyncio.gather(process, disconnected, return_exceptions=True)
        output = root / "output"
        if output.resolve() != output:
            raise ValueError("Invalid worker output directory")
        if job["kind"] == "playtest":
            for name in ("import.log", "bot.log"):
                log = root / name
                if log.exists():
                    log.replace(output / name)
            names = ["import.log", "bot.log", "frame-1.png", f"frame-{job['scenario']['max_frames']}.png"]
            files = [output / name for name in dict.fromkeys(names) if (output / name).is_file()]
        else:
            files = list(output.iterdir()) if result["status"] == "ok" else []
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {"status": "error", "error": str(exc)[:2048]}
        files = []
    await wire.send(writer, dict(result, version=version))
    await wire.send_files(writer, root / "output", files)


async def serve_one(fd: int, root: Path, version: str) -> None:
    reader, writer = await asyncio.open_unix_connection(sock=socket.socket(fileno=fd))
    try:
        await handle(reader, writer, root, version)
    finally:
        writer.close()
        await writer.wait_closed()


def reap_children() -> None:
    # As container PID 1 we adopt even detached grandchildren. No survivor may see
    # a subsequent input. Read only our own direct children, then repeat for orphans.
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0]:
                continue
        except ChildProcessError:
            return
        for proc in Path("/proc").glob("[0-9]*/stat"):
            try:
                # The command in parentheses may itself contain spaces or parentheses.
                if proc.read_bytes().rsplit(b")", 1)[1].split()[1] == b"1":
                    pid = int(proc.parent.name)
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
            except (FileNotFoundError, ProcessLookupError, ChildProcessError):
                continue


def serve() -> None:
    if os.getpid() != 1:
        raise RuntimeError("Run as PID 1 in the dedicated Compose worker")
    version = subprocess.check_output([GODOT, "--version"], text=True, timeout=10).strip()
    path = Path(wire.SOCKET)
    if path.is_socket():
        path.unlink()
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o666)  # Only the backend mounts this private volume.
        listener.listen()
        original = path.stat()
        print(f"Godot {version} ready on {path}")
        while True:
            connection, _ = listener.accept()
            with connection, tempfile.TemporaryDirectory(prefix="job-") as root:
                fd = connection.fileno()
                try:
                    subprocess.run(
                        [sys.executable, "-Bm", "docker.godot_worker", str(fd), root, version],
                        pass_fds=(fd,), timeout=wire.MAX_SECONDS,
                    )
                except subprocess.TimeoutExpired:
                    print("Godot worker deadline expired")
                finally:
                    reap_children()
            # Never reuse a listener replaced by project code or a dirty IPC volume.
            if path.lstat().st_ino != original.st_ino or set(path.parent.iterdir()) != {path}:
                raise RuntimeError("Worker IPC directory changed during job")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        serve()
    else:
        asyncio.run(serve_one(int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]))
