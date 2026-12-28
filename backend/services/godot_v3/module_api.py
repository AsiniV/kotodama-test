"""Public v3 capabilities. Only the trusted builder supplies the runtime table."""

import json
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.schemas.agent_schemas import WorldId

Signal = Annotated[str, Field(pattern=r"^module_[a-z0-9_]+$")]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    request: Signal
    params: dict[WorldId, Literal["PlayerId", "OwnerId"]]
    requires: str = Field(min_length=1)
    events: list[Signal] = Field(min_length=1)
    plan_fields: list[str] = Field(min_length=1)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    api_version: str = Field(pattern=r"^[0-9]+\.[0-9]+$")
    game_ir: Literal[3]
    id_types: dict[WorldId, str]
    commands: dict[WorldId, Command] = Field(min_length=1)
    events: dict[Signal, dict[WorldId, WorldId]]

    def planner_view(self) -> str:
        fields = {name: cmd.plan_fields for name, cmd in self.commands.items()}
        return json.dumps({"api_version": self.api_version, "plan_fields": fields}, separators=(",", ":"))

    def runtime(self) -> dict:
        return {"api_version": self.api_version, "commands": {k: v.params.copy() for k, v in self.commands.items()}}

    def check_event(self, signal: str) -> None:
        if signal not in self.events:
            raise ValueError(f"events.{signal}: not a public SignalBus event")


API = Contract.model_validate_json(Path(__file__).with_suffix(".json").read_bytes())


class ModuleCommand(BaseModel):
    """Check a request before dispatch. WorldState alone decides whether it can commit."""

    model_config = ConfigDict(extra="forbid", strict=True)

    api_version: str
    action: WorldId
    params: dict[WorldId, WorldId]

    @model_validator(mode="after")
    def check_request(self) -> Self:
        if self.api_version != API.api_version:
            raise ValueError(f"api_version: expected {API.api_version}, got {self.api_version}")
        command = API.commands.get(self.action)
        if command is None:
            raise ValueError(f"action: unknown command {self.action}")
        for key in sorted(command.params.keys() ^ self.params.keys()):
            issue = "missing" if key in command.params else "unexpected"
            raise ValueError(f"commands.{self.action}.params.{key}: {issue}")
        return self
