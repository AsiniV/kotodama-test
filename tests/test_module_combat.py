import json
import re
from pathlib import Path

import pytest

from backend.schemas.agent_schemas import CombatComponent, MovementComponent


MODULES = Path(__file__).resolve().parents[1] / "godot_core/scripts/modules"
MANIFEST = json.loads((MODULES / "combat.json").read_text(encoding="utf-8"))


def test_entrypoint_and_signal_payloads():
    assert MANIFEST["id"] == "combat"
    assert MANIFEST["script"] == "res://scripts/modules/combat.gd"
    script = (MODULES / "combat.gd").read_text(encoding="utf-8")
    expected = {
        "module_attacked": [("actor", "CharacterBody2D")],
        "module_damaged": [("actor", "CharacterBody2D"), ("amount", "int"), ("health", "int")],
        "module_died": [("actor", "CharacterBody2D")],
    }
    assert {name: list(args.items()) for name, args in MANIFEST["signals"].items()} == expected
    signals = re.findall(r"^signal (\w+)\(([^)]*)\)", script, re.MULTILINE)
    assert {
        name: [tuple(arg.strip().split(": ")) for arg in args.split(",")] for name, args in signals
    } == expected


@pytest.mark.parametrize("component", [CombatComponent, MovementComponent])
def test_game_ir_parameters(component):
    parameters = MANIFEST["parameters"]
    for name, schema in component.model_json_schema()["properties"].items():
        expected = {key: schema[key] for key in ("type", "default", "minimum", "exclusiveMinimum") if key in schema}
        if name == "speed":
            # The player controller supplies the standalone default. A serialized IR supplies its own speed.
            movement = json.loads((MODULES / "movement.json").read_text(encoding="utf-8"))
            expected["default"] = movement["parameters"]["speed"]["default"]
        assert {key: parameters[name][key] for key in expected} == expected


def test_health_contract_and_export_defaults():
    params = MANIFEST["parameters"]
    assert params["max_health"] == {"type": "integer", "minimum": 1, "default": 100}
    assert set(params) == {"max_health", *CombatComponent.model_fields, *MovementComponent.model_fields}
    script = (MODULES / "combat.gd").read_text(encoding="utf-8")
    exports = re.findall(r"^@export var (\w+): (\w+) = (.+)$", script, re.MULTILINE)
    types = {"integer": "int", "number": "float", "string": "String"}
    assert {name: (gd_type, json.loads(value)) for name, gd_type, value in exports} == {
        name: (types[param["type"]], param["default"]) for name, param in params.items() if name != "speed"
    }
