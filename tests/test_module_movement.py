import json
from pathlib import Path

import pytest


MODULES = Path(__file__).resolve().parents[1] / "godot_core/scripts/modules"


@pytest.fixture
def manifest():
    return json.loads((MODULES / "movement.json").read_text(encoding="utf-8"))


def test_module_entrypoint_and_signals(manifest):
    assert manifest["id"] == "movement"
    assert manifest["script"] == "res://scripts/modules/movement.gd"
    assert (MODULES.parents[1] / manifest["script"].removeprefix("res://")).is_file()
    assert manifest["signals"] == {
        "module_moved": {"player": "CharacterBody2D", "displacement": "Vector2"},
        "module_motion_changed": {"player": "CharacterBody2D", "moving": "bool"},
        "module_landed": {"player": "CharacterBody2D"},
    }


def test_parameter_names_and_modes(manifest):
    parameters = manifest["parameters"]
    assert set(parameters) == {"mode", "speed", "jump", "gravity"}
    mode = parameters["mode"]
    assert mode["type"] == "string"
    assert sorted(mode["enum"]) == ["first_person", "platformer", "top_down"]
    assert mode["default"] == "top_down"


@pytest.mark.parametrize(
    ("key", "default", "unit"),
    [
        ("speed", 200.0, "px/s"),
        ("jump", 450.0, "px/s"),
        ("gravity", 1400.0, "px/s²"),
    ],
)
def test_numeric_parameter_contract(manifest, key, default, unit):
    parameter = manifest["parameters"][key]
    assert parameter["type"] == "number"
    assert parameter["minimum"] == 0
    assert parameter["default"] == default
    assert parameter["unit"] == unit
