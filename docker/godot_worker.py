"""Networkless, serial Godot worker. Only the standard library and the wire format are shared."""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from backend.services import godot_protocol as wire
from docker.worker_runtime import run_process, serve_one, supervise, until_disconnect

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
        result = await until_disconnect(reader, run_job(job, root))
        if result is None:
            return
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


def serve() -> None:
    if os.getpid() != 1:
        raise RuntimeError("Run as PID 1 in the dedicated Compose worker")
    version = subprocess.check_output([GODOT, "--version"], text=True, timeout=10).strip()
    supervise("docker.godot_worker", Path(wire.SOCKET), version, timeout=wire.MAX_SECONDS)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        serve()
    else:
        asyncio.run(serve_one(handle, int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]))
