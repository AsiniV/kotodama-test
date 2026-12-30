"""Replay player input on a private v3 snapshot. The caller owns all game expectations."""

import asyncio
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.agents.playtester import BOT_SCRIPT
from backend.services import godot_dispatch

DRIVER = Path(__file__).with_suffix(".gd")
REPORT = "Route3D:report "
ERROR = re.compile(r"ERROR:|CRITICAL:|FATAL:|Unhandled Exception|module_\w+.*ERROR", re.I)


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Step(_Record):
    action: Literal["move_left", "move_right", "move_up", "move_down", "interact", "attack"]
    ticks: int = Field(ge=1, le=600)


class PointerStep(_Record):
    action: Literal["drag", "left", "right"]
    point: tuple[float, float]
    end: tuple[float, float] | None = None
    ticks: int = Field(ge=1, le=600)


class RoutePlan(_Record):
    route: list[Step | PointerStep] = Field(min_length=1, max_length=128)

    @property
    def max_frames(self) -> int:
        return 1 + sum(step.ticks for step in self.route)


class Economy(_Record):
    order: str
    damage: int
    health: dict[str, int]
    causes: dict[str, str]
    bodies: dict[str, tuple[float, float, float]]


class Workshop(_Record):
    mode: str
    cook: str
    working: bool
    selected: list[str]
    group: str
    benches: dict[str, tuple[float, float]]


class ModelView(_Record):
    glb: str
    visible: bool
    carried: bool
    solid: bool


class Formation(_Record):
    selected: list[str]
    group: str
    bodies: dict[str, tuple[float, float]]


class Sample(_Record):
    action: str
    ticks: int
    actor: str
    zone: str
    state_zone: str
    position: tuple[float, float, float]
    contacts: list[str]
    areas: list[str]
    events: list[list[str]]
    inventory: dict[str, int]
    operations: list[str]
    camera: str = ""
    hud: str = ""
    economy: Economy | None = None
    workshop: Workshop | None = None
    formation: Formation | None = None
    advanced: list[str] = Field(default_factory=list)
    models: dict[str, ModelView] = Field(default_factory=dict)
    flags: dict[str, bool] = Field(default_factory=dict)


class Trace(_Record):
    scene: str
    display: str
    time_scales: list[float]
    samples: list[Sample]
    trailing_events: list[list[str]]


def read_trace(output: Path, plan: RoutePlan) -> Trace:
    # dispatch returns only after both processes exit. Never stop scanning at the report.
    reports = []
    for name in ("import.log", "bot.log"):
        if not (output / name).stat().st_size:
            raise ValueError(f"Empty {name}")
        with (output / name).open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                if ERROR.search(line):
                    raise ValueError(f"{name}: {line[:240].strip()}")
                if name == "bot.log" and line.startswith(REPORT):
                    reports.append(line.removeprefix(REPORT))
    if len(reports) != 1:
        raise ValueError("Expected one 3D route report")
    trace = Trace.model_validate_json(reports[0])
    inputs = [("", 0)] + [(s.action, s.ticks) for s in plan.route]
    if [(s.action, s.ticks) for s in trace.samples] != inputs:
        raise ValueError("Incomplete 3D route input trace")
    return trace


async def play_route(project: Path, output: Path, plan: RoutePlan, *, save_copy: str | None = None) -> Trace:
    """Use the same playtest job, X11 capture slots and deadline as other worker probes."""
    with tempfile.TemporaryDirectory(prefix="kotodama-route-") as tmp:
        snapshot = Path(tmp) / "input"
        await asyncio.to_thread(godot_dispatch.copy_project, project, snapshot)
        driver = snapshot / BOT_SCRIPT
        driver.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DRIVER, driver)
        if save_copy is not None:
            revision = json.loads((snapshot / "data/extensions_3d.json").read_bytes())["save_revision"]
            with (snapshot / "h19-copy.txt").open("xb") as stream:
                stream.write(save_copy.encode())
        result = await godot_dispatch.dispatch(
            snapshot, output, timeout=60, kind="playtest", scenario={**plan.model_dump(), "max_frames": plan.max_frames}
        )
    if result["status"] != "ok":
        log = output / "bot.log"
        if save_copy is not None and log.is_file() and "Incompatible 3D save" in log.read_text(errors="replace"):
            raise ValueError("Incompatible 3D save")
        raise RuntimeError(result.get("error") or result["status"])
    trace = read_trace(output, plan)
    if save_copy is not None:
        expected = f"Migration3D:ok {revision} {hashlib.sha256(save_copy.encode()).hexdigest()}"
        if (output / "bot.log").read_text().splitlines().count(expected) != 1:
            raise ValueError("Missing save migration confirmation")
    return trace
