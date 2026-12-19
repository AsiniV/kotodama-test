"""Fixed oracle. Neither the generated project nor its playtest chooses what counts."""
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.schemas.agent_schemas import AssetSlot
from backend.schemas.api_schemas import PromptStartRequest

MANIFEST = Path(__file__).with_name("adventure.json")
Target = Annotated[str, StringConstraints(pattern=r"^[a-z_]+$")]
Event = Annotated[str, StringConstraints(
    pattern=r"^(end|return|sfx|musical_walk|(interact|pickup|dialogue|quest):[a-z_]+)$"
)]


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    goal: str = Field(min_length=1)
    text: str
    route: list[Target] = Field(min_length=1)
    expected: list[Event] = Field(min_length=1)
    slots: list[AssetSlot] = Field(min_length=1)


def load_cases() -> list[Case]:
    cases = [Case.model_validate(data) for data in json.loads(MANIFEST.read_bytes())]
    if [case.id for case in cases] != [f"adv-{i:02}" for i in range(1, 11)]:
        raise ValueError("Expected adv-01 through adv-10 in order")
    for field in ("goal", "text", "expected"):
        if len({str(getattr(c, field)) for c in cases}) != 10:
            raise ValueError(f"Duplicate {field}")
    for case in cases:
        PromptStartRequest(text_description=case.text)
        if not case.text.startswith("Жанр: приключение, 2D с видом сверху.") or "player" not in case.slots:
            raise ValueError(case.id)
    return cases


class Observation(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    scene: Literal["res://scenes/levels/main_level.tscn"]
    frames: int = Field(gt=0)
    travel: float = Field(ge=0)
    deaths: int = Field(ge=0)
    route_complete: bool
    visible_hero: bool
    missing_targets: list[str]
    events: list[str]
    animations: list[str]
    audio: list[str]


class Row(BaseModel):
    model_config = ConfigDict(validate_assignment=True, allow_inf_nan=False)
    id: str
    profile: Literal["live", "scripted"]
    versions: dict[str, str | None]
    report: str
    project_id: str | None = None
    run_id: str | None = None
    job_id: str | None = None
    seed: int | None = None
    art_seeds: dict[str, str] = {}
    seconds: dict[str, float] = {}
    stage_seconds: dict[str, list[float]] = {}
    requested_slots: list[AssetSlot] = []
    actual_slots: list[AssetSlot] | None = None
    stability: float | None = Field(default=None, ge=0, le=100)
    observation: Observation | None = None
    runtime_errors: int | None = None
    web_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    build: str | None = None
    failure_stage: str | None = None
    error: str | None = None
    timed_out: bool = False


def assess(case: Case, row: Row) -> dict:
    """Recompute every verdict from observations. Unknown media stay unknown."""
    observed = row.observation
    relevant = [e for e in observed.events if e in case.expected] if observed else []
    goal = relevant == case.expected
    if observed and "musical_walk" in case.expected:
        goal &= "walk" in observed.animations and any(a.startswith("Music:") for a in observed.audio)
    if observed and "sfx" in case.expected:
        goal &= any(a.startswith("SFX:") for a in observed.audio)
    required = set(case.slots).union(row.requested_slots)
    missing = None if row.actual_slots is None else sorted(required.difference(row.actual_slots))
    failure = row.failure_stage
    if not failure:
        if row.timed_out or row.error or not (row.project_id and row.project_id == row.run_id):
            failure = "generation"
        elif row.stability is None or row.stability < 60:
            failure = "playtest"
        elif not (row.job_id and row.web_sha256 and row.build):
            failure = "web"
        elif not row.observation or row.runtime_errors != 0 or row.observation.deaths:
            failure = "runtime"
        elif missing is None or missing or not row.observation.visible_hero:
            failure = "assets"
        elif not goal or not observed.route_complete or observed.missing_targets:
            failure = "goal"
    return {**row.model_dump(), "goal": case.goal, "expected": case.expected,
            "goal_passed": goal, "missing_slots": missing, "failure_stage": failure, "passed": failure is None}


def summarize(profile: str, rows: list[Row]) -> dict:
    cases = load_cases()
    summary = {"profile": profile, "rows": len(rows), "pass_percent": None}
    if not rows:
        return summary
    if [r.id for r in rows] != [c.id for c in cases] or any(r.profile != profile for r in rows):
        raise ValueError("Incomplete, duplicated or mixed profile")
    passed = sum(assess(c, r)["passed"] for c, r in zip(cases, rows, strict=True))
    # A transport rehearsal cannot measure a model. Count admissions that failed, too.
    if profile == "live" and any(r.project_id for r in rows):
        summary["pass_percent"] = 100 * passed / len(cases)
    return summary
