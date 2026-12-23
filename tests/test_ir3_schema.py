"""H02. Read real IR documents and build the 2D scenes offline without running Godot."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.core import paths
from backend.schemas.agent_schemas import (
    MAX_IR3_ENTITIES,
    MAX_IR3_ZONES,
    GameIR,
    GameIRV3,
    UnsupportedGameIRVersionError,
    parse_game_ir,
)
from backend.services.godot_integrator import MAIN_SCENE_PATH, GodotIntegrator, integrate_godot_project
from backend.services.ir_assembler import assemble_game_ir
from backend.services.ir_validator import validate_game_ir

FIXTURES = Path(__file__).parent / "fixtures"
MINIMAL = FIXTURES / "minimal_ir_v3.json"


@pytest.fixture
def world():
    return json.loads(MINIMAL.read_bytes())


@pytest.mark.parametrize("version", [None, 1, 2])
def test_legacy_reader_and_scene_positions(version, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    if version == 2:
        payload = json.loads((FIXTURES / "golden_ir.json").read_bytes())
        scale = 32
    else:
        # Layout-free v1 stores pixels. Missing tags get v2 defaults.
        payload = {"entities": [{"id": "guide", "position_x": 0.0, "position_y": 4.5}]}
        if version is not None:
            payload["schema_version"] = version
        scale = 1

    ir = parse_game_ir(payload)
    assert isinstance(ir, GameIR)
    assert ir.schema_version == (2 if version is None else version)
    assert validate_game_ir(ir).ok
    project = Path(integrate_godot_project("legacy", ir, workspace_path=tmp_path))
    scene = (project / MAIN_SCENE_PATH).read_text(encoding="utf-8")
    for actor in payload["entities"]:
        marker = f'metadata/entity_id = "{actor["id"]}"'
        node, = (node for node in scene.split("[node ") if marker in node.splitlines())
        x, y = actor["position_x"] * scale, actor["position_y"] * scale
        assert f"position = Vector2({x}, {y})" in node.splitlines()


def test_agent_assembly_still_defaults_to_2d():
    result = assemble_game_ir({"audio_requests": [], "entities": [{"id": "guide", "position_y": 4.5}]})
    assert result.ok, result.error_summary
    assert isinstance(result.ir, GameIR) and result.ir.schema_version == 2
    checkpoint = dict(result.ir.model_dump(mode="json"), files=[], validation={"ok": True})
    assert parse_game_ir(checkpoint) == result.ir


def test_minimal_v3_and_canonical_json():
    ir = parse_game_ir(MINIMAL.read_bytes())
    assert isinstance(ir, GameIRV3)
    assert (ir.schema_version, ir.units, ir.up_axis, ir.ground_plane) == (3, "meters", "Y", "XZ")
    assert ir.start_zone_id == ir.zones[0].zone_id == "courtyard"
    assert ir.spawn_transform.position.model_dump() == {"x": 1, "y": 0.5, "z": -2}
    assert ir.entities == []
    assert validate_game_ir(ir).ok
    encoded = ir.model_dump_json()
    assert parse_game_ir(encoded).model_dump_json() == encoded


def test_two_zones_preserve_local_transforms_and_ids(world):
    world["zones"].append({
        "zone_id": "tower",
        "transform": {
            "position": {"x": -15.25, "y": 8, "z": 40},
            "rotation_degrees": {"x": 0, "y": 90, "z": 0},
            "scale": {"x": 2, "y": 2, "z": 2},
        },
    })
    world["start_zone_id"] = "tower"
    world["entities"] = [
        {"entity_id": name, "zone_id": zone, "transform": {"position": {"x": 1, "y": 2, "z": -3}}}
        for name, zone in [("gate", "courtyard"), ("bell", "tower")]
    ]
    assert validate_game_ir(world).ok
    ir = parse_game_ir(json.dumps(world))
    assert ir.zones[0].transform != ir.zones[1].transform
    assert ir.zones[1].transform.model_dump() == world["zones"][1]["transform"]
    assert ir.entities[1].transform.position.model_dump() == {"x": 1, "y": 2, "z": -3}
    assert ir.spawn_transform.position.model_dump() == world["spawn_transform"]["position"]
    ir.zones.reverse()
    ir.entities.reverse()
    restored = parse_game_ir(ir.model_dump_json())
    assert restored == ir and validate_game_ir(restored).ok
    assert restored.start_zone_id == "tower"
    assert {e.entity_id: e.zone_id for e in restored.entities} == {"gate": "courtyard", "bell": "tower"}


@pytest.mark.parametrize("version", [0, -1, 4, "3", 3.0, True, None])
def test_no_fallback_for_unknown_or_coerced_version(world, version):
    world["schema_version"] = version
    with pytest.raises(UnsupportedGameIRVersionError):
        parse_game_ir(world)
    error, = validate_game_ir(world).errors
    assert (error.code, error.path) == ("schema.version_unsupported", "schema_version")


def test_do_not_downgrade_or_reinterpret_coordinates(world):
    with pytest.raises(ValidationError):
        GameIR.model_validate(world)
    del world["schema_version"]
    assert not validate_game_ir(world).ok
    assert not validate_game_ir(dict(world, schema_version=2)).ok
    legacy = json.loads((FIXTURES / "golden_ir.json").read_bytes())
    assert not validate_game_ir(dict(legacy, schema_version=3)).ok


def test_2d_builders_refuse_v3_before_writing_files(world, tmp_path):
    ir = parse_game_ir(world)
    for data in (world, ir):
        result = assemble_game_ir(data)
        assert result.ir is None and result.report.error_codes == {"schema.version_unsupported"}
    with pytest.raises(UnsupportedGameIRVersionError):
        GodotIntegrator("wrong-version", ir, workspace_path=tmp_path)
    assert not (tmp_path / "godot_project").exists()


@pytest.mark.parametrize(("field", "value"), [
    ("units", "pixels"), ("up_axis", "Z"), ("ground_plane", "XY"), ("zones", []),
    ("start_zone_id", " "), ("spawn_transform", {"position": {"x": 1, "y": 0}}),
])
def test_world_contract_is_fixed(world, field, value):
    world[field] = value
    assert "schema.invalid" in validate_game_ir(world).error_codes


@pytest.mark.parametrize("field", ["zones", "start_zone_id", "spawn_transform"])
def test_missing_world_fields(world, field):
    del world[field]
    error, = validate_game_ir(world).errors
    assert (error.code, error.path) == ("schema.invalid", field)


def test_ids_are_required_and_never_derived_from_list_order(world):
    del world["zones"][0]["zone_id"]
    world["entities"] = [{"zone_id": "courtyard", "transform": world["spawn_transform"]}]
    assert {e.path for e in validate_game_ir(world).errors} == {"zones.0.zone_id", "entities.0.entity_id"}


def test_nonfinite_json_and_mutated_models_fail_at_the_validator(world):
    overflow = json.dumps(world).replace("0.5", "1e999")
    ir = parse_game_ir(world)
    ir.spawn_transform.position.y = float("inf")
    for data in (overflow, ir):
        error, = validate_game_ir(data).errors
        assert (error.code, error.path) == ("schema.invalid", "spawn_transform.position.y")


@pytest.mark.parametrize("value", ["1.5", "east", True, None, float("nan"), float("inf"), -float("inf")])
def test_strict_finite_numbers_in_all_transforms(world, value):
    world["spawn_transform"]["position"]["y"] = value
    world["zones"][0]["transform"]["rotation_degrees"] = {"x": value, "y": 0, "z": 0}
    world["entities"] = [{
        "entity_id": "gate", "zone_id": "courtyard",
        "transform": {"position": {"x": 0, "y": 1, "z": 0}, "scale": {"x": 1, "y": 1, "z": value}},
    }]
    errors = validate_game_ir(world).errors
    assert {e.path for e in errors} == {
        "spawn_transform.position.y", "zones.0.transform.rotation_degrees.x", "entities.0.transform.scale.z",
    }


def test_duplicate_ids_across_zones_and_dangling_references(world):
    world["zones"].extend([world["zones"][0], {"zone_id": "tower", "transform": world["spawn_transform"]}])
    world["entities"] = [
        {"entity_id": "bell", "zone_id": zone, "transform": world["spawn_transform"]}
        for zone in ("courtyard", "tower")
    ]
    world["start_zone_id"] = "unknown"
    world["entities"].append({"entity_id": "gate", "zone_id": "outside", "transform": world["spawn_transform"]})
    assert {(e.code, e.path) for e in validate_game_ir(world).errors} == {
        ("ids.duplicate", "zones[1].zone_id"), ("ids.duplicate", "entities[1].entity_id"),
        ("level.unknown_start_zone", "start_zone_id"), ("refs.missing_zone", "entities[2].zone_id"),
    }


@pytest.mark.parametrize(("field", "limit"), [("zones", MAX_IR3_ZONES), ("entities", MAX_IR3_ENTITIES)])
def test_collection_limits(world, field, limit):
    if field == "zones":
        world[field] = [dict(world["zones"][0], zone_id=f"z{i}") for i in range(limit)]
        world["start_zone_id"] = "z0"
    else:
        world[field] = [
            {"entity_id": f"e{i}", "zone_id": "courtyard", "transform": world["spawn_transform"]}
            for i in range(limit)
        ]
    assert validate_game_ir(world).ok
    world[field].append(world[field][0])
    error, = validate_game_ir(world).errors
    assert (error.code, error.path) == ("schema.invalid", field)
