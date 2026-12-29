"""Private H10 replay with additional read-only observations. No planner or oracle access."""

import shutil
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict

from backend.agents.playtester import BOT_SCRIPT
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_v3.route import DRIVER, Trace, read_trace
from backend.services.godot_v3.targeted_repair import digest

from .corpus import Tape, sha

PROBE = Path(__file__).with_name("probe.gd")


class View(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    world: str
    mode: str
    bodies: dict[str, tuple[float, float]]
    visible: list[str]
    order: str
    cook: str
    remaining: float
    working: bool
    selected: list[str]
    group: str
    paths: dict[str, list[tuple[float, float]]]
    solid: dict[str, tuple[float, float]]
    builds: list[str]
    feedback: list[str]
    sounds: list[str]
    themes: list[str]
    clips: dict[str, list[float]]
    loaded: str


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trace: Trace
    views: list[View]
    snapshot: str
    frames: list[str]
    audio: dict[str, str]
    godot: str


def clips(project):
    result = {}
    for folder in ("audio", "music"):
        for path in (project / "assets" / folder).glob("*.wav"):
            try:
                with wave.open(str(path)) as stream:
                    n = stream.getnframes()
                    if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, 48000):
                        continue
                    data = stream.readframes(n)
                    if len(data) == 2 * n and n >= 3840 and np.std(np.frombuffer(data, "<i2")) > 10:
                        result[path.stem] = sha(data)
            except (wave.Error, EOFError):
                continue
    return result


async def replay(project: Path, folder: Path, tape: Tape, expected_sha: str) -> Observation:
    output = folder / "worker"
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "game"
        copy_project(project, snapshot)
        signature = digest(snapshot)
        if signature != expected_sha:
            raise ValueError("Snapshot mismatch before replay")
        bot = snapshot / BOT_SCRIPT
        bot.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DRIVER, bot.with_name("h10.gd"))
        shutil.copyfile(PROBE, bot)
        result = await dispatch(
            snapshot, output, timeout=60, kind="playtest", scenario={**tape.model_dump(), "max_frames": tape.max_frames}
        )
    if result["status"] == "timeout":
        raise TimeoutError
    if result["status"] != "ok" or digest(project) != signature:
        raise ValueError("Worker failed or source changed")
    trace = read_trace(output, tape)
    views = [
        View.model_validate_json(line.removeprefix("Hybrid3D "))
        for line in (output / "bot.log").read_text().splitlines()
        if line.startswith("Hybrid3D ")
    ]
    frames = []
    for frame in (1, tape.max_frames):
        path = output / f"frame-{frame}.png"
        with Image.open(path, formats=["PNG"]) as image:
            if image.size == (960, 540) and image.convert("RGB").getcolors(16) is None:
                frames.append(sha(path.read_bytes()))
    return Observation(
        trace=trace, views=views, snapshot=signature, frames=frames, audio=clips(project), godot=result["version"]
    )
