"""Shared Unix worker lifecycle. Commands and job formats stay in the individual workers."""
import asyncio
import os
import signal
import socket
import subprocess
import sys
import tempfile
from contextlib import suppress
from pathlib import Path


async def run_process(command: list[str], project: Path, env: dict, log: Path) -> int:
    with log.open("xb") as stream:
        process = await asyncio.create_subprocess_exec(
            *command, cwd=project, env=env, stdout=stream, stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL, start_new_session=True,
        )
        try:
            return await process.wait()
        except asyncio.CancelledError:
            # Include any subprocesses such as Xvfb, even when a wrapper is still waiting.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
            raise


async def until_disconnect(reader, job):
    # A cancelled API request closes the socket. Stop its process group promptly.
    process = asyncio.create_task(job)
    disconnected = asyncio.create_task(reader.read(1))
    try:
        done, _ = await asyncio.wait((process, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if disconnected in done:
            return None
        return process.result()
    finally:
        process.cancel()
        disconnected.cancel()
        await asyncio.gather(process, disconnected, return_exceptions=True)


async def serve_one(handle, fd: int, root: Path, version: str) -> None:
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


def supervise(module: str, path: Path, version: str, *, timeout: int) -> None:
    if os.getpid() != 1:
        raise RuntimeError("Run as PID 1 in the dedicated worker")
    if path.is_socket():
        path.unlink()
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o666)  # Only the backend mounts this private volume.
        listener.listen()
        original = path.stat()
        print(f"{module} {version} ready on {path}")
        while True:
            connection, _ = listener.accept()
            with connection, tempfile.TemporaryDirectory(prefix="job-") as root:
                fd = connection.fileno()
                try:
                    subprocess.run(
                        [sys.executable, "-Bm", module, str(fd), root, version],
                        pass_fds=(fd,), timeout=timeout,
                    )
                except subprocess.TimeoutExpired:
                    print(f"{module} deadline expired")
                finally:
                    reap_children()
            # Never reuse a listener replaced by project code or a dirty IPC volume.
            if path.lstat().st_ino != original.st_ino or set(path.parent.iterdir()) != {path}:
                raise RuntimeError("Worker IPC directory changed during job")
