"""Generate or check the v3 reference against the trusted WorldState bindings, offline."""

import argparse
import difflib
import re
from pathlib import Path

from pydantic import TypeAdapter

from backend.core.paths import REPO_ROOT
from backend.schemas.agent_schemas import GAME_IR_V3_SCHEMA_VERSION, Combat3D, GamePlan3D, Ledger3D, WorldId
from backend.services.godot_v3 import module_api
from backend.services.godot_v3.module_api import API, Contract

WORLD = Path(module_api.__file__).with_name("world_state.gd")
DOC = REPO_ROOT / "core_api.md"


def signature(fields: dict[str, str]) -> str:
    return ", ".join(f"{key}: {kind}" for key, kind in fields.items())


def check_implementation(api: Contract, source: str) -> None:
    """Check the closed match against the original typed SignalBus receivers in both directions."""
    signals = dict(re.findall(r"^signal (module_\w+)\((.*)\)$", source, re.M))
    receivers = dict(re.findall(r'^\s*bus\.connect\(&"(module_\w+)", (\w+)\)$', source, re.M))
    handlers = dict(re.findall(r"^func (\w+)\((.*)\) -> bool:$", source, re.M))
    if api.game_ir != GAME_IR_V3_SCHEMA_VERSION:
        raise ValueError(f"game_ir: builder expects {GAME_IR_V3_SCHEMA_VERSION}")
    if f'const MODULE_API_VERSION := "{api.api_version}"' not in source.splitlines():
        raise ValueError(f"api_version: WorldState does not implement {api.api_version}")
    envelope = "request: Dictionary, result: Dictionary"
    if (
        signals.get("module_command_3d") != envelope
        or receivers.get("module_command_3d") != "_module_command"
        or f"func _module_command({envelope}) -> void:" not in source.splitlines()
    ):
        raise ValueError("module_command_3d: missing or incompatible command receiver")
    dispatch = source.partition("func _module_command(")[2].partition("\nfunc ")[0]
    arms = dict(re.findall(r'^\s*"([\w-]+)":\s+result\.accepted = (.+)$', dispatch, re.M))
    for action in sorted(arms.keys() ^ api.commands.keys()):
        raise ValueError(f"commands.{action}: {'not published' if action in arms else 'missing dispatch'}")

    def check_signal(path: str, name: str, fields: dict[str, str]) -> str:
        types = {}
        for key, kind in fields.items():
            if kind in api.id_types or kind == "OperationId":
                kind = "String"
            if kind not in ("String", "int"):
                raise ValueError(f"{path}.{key}: unknown type {kind}")
            types[key] = kind
        expected = signature(types)
        if signals.get(name) != expected:
            raise ValueError(f"{path}: expected {name}({expected}), found {signals.get(name)!r}")
        return expected

    for action, command in api.commands.items():
        path = f"commands.{action}"
        if command.params.get("actor_id") != "PlayerId":
            raise ValueError(f"{path}.params.actor_id: only PlayerId is allowed")
        expected = check_signal(f"{path}.params", command.request, command.params)
        handler = receivers.get(command.request, "")
        if handlers.get(handler) != expected:
            raise ValueError(f"{path}.request: {command.request} needs a bool handler ({expected})")
        args = ", ".join(f"params.{field}" for field in command.params)
        if arms[action] != f"{handler}({args})":
            raise ValueError(f"{path}.params: expected {handler}({args}), found {arms[action]}")
        for event in command.events:
            try:
                api.check_event(event)
            except ValueError as exc:
                raise ValueError(f"{path}.{exc}") from exc
        for field in command.plan_fields:
            parent, _, key = field.rpartition(".")
            model = {"": GamePlan3D, "ledger": Ledger3D, "player_combat": Combat3D}.get(parent)
            if not model or key not in model.model_fields or (parent and parent not in GamePlan3D.model_fields):
                raise ValueError(f"{path}.plan_fields: unknown field {field}")

    for name, fields in api.events.items():
        check_signal(f"events.{name}", name, fields)
        if not re.search(rf'^[^#\n]*\.emit_signal\(&"{name}",', source, re.M):
            raise ValueError(f"events.{name}: no WorldState emission")


def render(api: Contract) -> str:
    limits = TypeAdapter(WorldId).json_schema()
    example = module_api.ModuleCommand(api_version=api.api_version, action="attack", params={"actor_id": "player"})
    lines = [
        f"# GameIR v{api.game_ir} extension API {api.api_version}",
        "",
        "<!-- Generated from backend/services/godot_v3/module_api.json by python -m scripts.ir3_module_api --write -->",
        "",
        f'Only GameIR v{api.game_ir} and the exact string `api_version="{api.api_version}"` are compatible.',
        "The API version is independent of the save format. Core and WorldState remain private.",
        "",
        "## IDs",
        "",
        f"WorldId is case-sensitive, {limits['minLength']}–{limits['maxLength']} characters"
        f" matching `{limits['pattern']}`.",
        "",
        *(f"- `{name}` (WorldId) — {detail}." for name, detail in api.id_types.items()),
        "- `OperationId` — opaque journal string issued by WorldState, read only.",
        "",
        "## Player commands",
        "",
        "Send a data dictionary and an empty result dictionary via SignalBus `module_command_3d(request, result)`.",
        "",
        "```json",
        example.model_dump_json(),
        "```",
        "",
        "All fields are required. Extra fields are rejected. Only the active character mode can authorize its actions.",
        "Check `result.accepted` or the rejected field in `result.error`. An accepted swing can still be interrupted.",
        "",
        *(f"- `{name}({signature(cmd.params)})` — {cmd.requires} Events {', '.join(f'`{e}`' for e in cmd.events)}."
          for name, cmd in api.commands.items()),
        "",
        "## Read-only SignalBus events",
        "",
        "Observe committed effects. Never emit events or supply state, prices, damage or operation IDs.",
        "",
        *(f"- `{name}({signature(fields)})`" for name, fields in api.events.items()),
        "",
        "## Planner visibility",
        "",
        "The general 3D planner receives only this API projection alongside its existing catalog.",
        "Dedicated workshop and model-set prompts retain their own schemas.",
        "",
        "```json",
        api.planner_view(),
        "```",
        "",
    ]
    return "\n".join(lines)


def check_doc(path: Path, expected: str) -> None:
    actual = path.read_bytes() if path.is_file() else b""
    if actual != expected.encode():
        diff = difflib.unified_diff(actual.decode().splitlines(), expected.splitlines(), n=1, lineterm="")
        raise ValueError(f"{path.name} is stale. Run python -m scripts.ir3_module_api --write\n" + "\n".join(diff))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate core_api.md")
    try:
        check_implementation(API, WORLD.read_text(encoding="utf-8"))
        reference = render(API)
        if parser.parse_args().write:
            DOC.write_bytes(reference.encode())
        check_doc(DOC, reference)
    except ValueError as exc:
        parser.error(str(exc))
