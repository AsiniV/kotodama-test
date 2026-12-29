"""Frozen H46 inputs. Only the tape crosses the worker boundary."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.api_schemas import PromptStartRequest
from backend.services.godot_v3.route import PointerStep, RoutePlan, Step
from backend.services.prompt_start import requests_3d

MANIFEST = Path(__file__).with_name("cases.json")
CORPUS_SHA256 = "7abee22043ace2409d3f3e582fbcf90cf7b7b55d2a51e0e4ae60ea42dc50b92b"
BROWSER = ("hyb-04", "hyb-08", "hyb-10")
KEYS = {"a": "move_left", "d": "move_right", "w": "move_up", "s": "move_down", "e": "interact", "space": "attack"}


class SessionStep(Step):
    action: Literal["delete", "reopen"]


class Tape(RoutePlan):
    route: list[Step | SessionStep | PointerStep] = Field(min_length=1, max_length=128)


def inputs(route: list) -> Tape:
    actions = []
    for item in route:
        if isinstance(item, str):
            key, ticks = re.fullmatch(r"([a-z]+)([1-9]\d*)", item).groups()
            cls = Step if key in KEYS else SessionStep
            actions.append(cls(action=KEYS.get(key, key), ticks=int(ticks)))
        else:
            action, ticks, x, z, *end = item
            if len(end) != (2 if action == "drag" else 0):
                raise ValueError("Invalid pointer input")
            actions.append(PointerStep(action=action, ticks=ticks, point=(x, z), end=tuple(end) or None))
    return Tape(route=actions)


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    at: int = Field(ge=0)
    event: str
    mode: str | None = None
    delta: dict[str, int] = {}
    ops: list[str] = []
    hp: dict[str, int] = {}
    damage: int | None = None
    working: str | None = None
    cue: Literal["coin", "hit", "place"] | None = None
    theme: Literal["cafe", "battle"] | None = None
    clip: Literal["walk", "attack"] | None = None
    quiet: bool = False


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str
    text: str
    route: list[str | list]
    steps: list[Checkpoint]
    media: list[Literal["player", "hud", "bench", "squad", "coin", "hit", "place", "walk", "attack", "cafe", "battle"]]
    negative: str = Field(min_length=1)
    browser: bool = False

    @property
    def sha256(self):
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


def load_cases() -> list[Case]:
    raw = MANIFEST.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CORPUS_SHA256:
        raise ValueError("H46 corpus changed")
    cases = [Case.model_validate(data) for data in json.loads(raw)]
    if [c.id for c in cases] != [f"hyb-{i:02}" for i in range(1, 11)] or len({c.text for c in cases}) != 10:
        raise ValueError("Incomplete or duplicated H46 corpus")
    if tuple(c.id for c in cases if c.browser) != BROWSER:
        raise ValueError("Browser cohort changed")
    for c in cases:
        PromptStartRequest(text_description=c.text)
        indices = [s.at for s in c.steps]
        if (
            not requests_3d(c.text)
            or not re.search("[а-я]", c.text)
            or "player" not in c.media
            or indices != sorted(set(indices))
            or indices[0]
            or indices[-1] != len(inputs(c.route).route)
        ):
            raise ValueError(c.id)
        if c.browser and not any(s.cue in c.media for s in c.steps):
            raise ValueError("Missing browser sound")
        wallet = Counter()
        for step in c.steps:
            wallet.update(step.delta)
            if any(n < 0 for n in wallet.values()):
                raise ValueError("Impossible balance")
    return cases


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
