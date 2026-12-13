"""One job per Unix connection. JSON lines frame bounded, uncompressed regular files."""
import asyncio
import json
import os
import stat
from pathlib import Path, PurePosixPath

MAX_SECONDS = 300
MAX_BYTES = 512 * 1024 * 1024
MAX_FILES = 16384
CHUNK = 128 * 1024
SOCKET = "/run/kotodama/godot.sock"


def relative_name(name: str) -> str:
    if (not isinstance(name, str) or not name or "\\" in name or ":" in name or "\0" in name
            or any(part in {"", ".", ".."} for part in name.split("/"))):
        raise ValueError("Invalid worker path")
    return name


def artifact_name(name: str) -> str:
    if "/" in relative_name(name) or name.startswith((".", "-")):
        raise ValueError("Invalid worker artifact name")
    return name


async def send(writer: asyncio.StreamWriter, record: dict) -> None:
    data = json.dumps(record).encode() + b"\n"
    if len(data) > 65536:
        raise ValueError("Worker record too large")
    writer.write(data)
    await writer.drain()


async def receive(reader: asyncio.StreamReader) -> dict:
    record = json.loads(await reader.readuntil(b"\n"))
    if not isinstance(record, dict):
        raise ValueError("Invalid worker record")
    return record


async def send_files(writer, root: Path, files) -> None:
    remaining = MAX_BYTES
    for index, path in enumerate(files):
        name = relative_name(path.relative_to(root).as_posix())
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Symlink or special worker file: {name}")
        # A game may replace an output between directory enumeration and open.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            size = info.st_size
            if not stat.S_ISREG(info.st_mode) or index >= MAX_FILES or size > remaining:
                raise ValueError("Invalid or oversized worker file")
            remaining -= size
            await send(writer, {"name": name, "size": size})
            while size:
                data = stream.read(min(size, CHUNK))
                if not data:
                    raise ValueError("Worker file truncated")
                writer.write(data)
                await writer.drain()
                size -= len(data)
    await send(writer, {})


async def receive_files(reader, root: Path, *, artifacts: bool = False) -> None:
    # The receiver creates a fresh directory. No tar links, file modes or special files.
    root.mkdir()
    remaining = MAX_BYTES
    for index in range(MAX_FILES + 1):
        header = await receive(reader)
        if not header:
            return
        name = (artifact_name if artifacts else relative_name)(header.get("name"))
        size = header.get("size")
        if type(size) is not int or not 0 <= size <= remaining or index >= MAX_FILES:
            raise ValueError("Invalid worker transfer size")
        remaining -= size
        path = root / PurePosixPath(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            while size:
                block = await reader.readexactly(min(size, CHUNK))
                stream.write(block)
                size -= len(block)
