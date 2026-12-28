"""H04. Inspect actual projects from the versioned entry point without an engine or transport."""

import json
import re
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import parse_game_ir
from backend.services.godot_integrator import MAIN_SCENE_PATH, GodotIntegrator, integrate_godot_project

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def _payload(name):
    return json.loads((FIXTURES / f"{name}_ir_v3.json").read_bytes())


def _tree(project, resource=None):
    """Resolve the actual main scene and check references in load order, including all parents."""
    settings = (project / "project.godot").read_text()
    (main,) = re.findall(r'^run/main_scene="res://([^"]+)"$', settings, re.M)
    plan = json.loads((project / "data/modes_3d.json").read_bytes())
    targets = {
        project / "scenes" / f"zone_{edge['zone']}.tscn"
        for zone in plan["routes"].values()
        for routes in zone.values()
        for edge in routes.values()
        if "zone" in edge
    }
    assert set(project.rglob("*.tscn")) == {project / main, *targets}
    assert 'SignalBus="*res://scripts/core/signal_bus.gd"' in settings
    nodes, resources = {}, {}
    scene = (project / (resource or main)).read_text()
    for block in scene.strip().split("\n\n")[1:]:
        header, *lines = block.splitlines()
        attrs = dict(re.findall(r'(\w+)="([^"]+)"', header))
        props = dict(line.split(" = ", 1) for line in lines)
        for ref in re.findall(r'(?:Sub|Ext)Resource\("[^"]+"\)', block):
            assert ref in resources
        if header.startswith("[node "):
            if "parent" in attrs:
                parent = attrs["parent"]
                assert parent in nodes
                path = attrs["name"] if parent == "." else parent + "/" + attrs["name"]
            else:
                path = "."
            assert path not in nodes
            nodes[path] = {"header": header, "type": attrs["type"], **props}
        else:
            if "path" in attrs:
                assert (project / attrs["path"].removeprefix("res://")).is_file()
            ref = ("Ext" if "path" in attrs else "Sub") + f'Resource("{attrs["id"]}")'
            assert ref not in resources
            resources[ref] = {"type": attrs["type"], **props}
    assert nodes["."]["type"] == "Node3D"
    for path in re.findall(r'NodePath\("([^"]+)"\)', scene):
        assert path in nodes
    return nodes, resources


def _geometry(nodes, resources, path):
    visual, collision = nodes[path + "/Visual"], nodes[path + "/Collision"]
    assert (visual["type"], collision["type"]) == ("MeshInstance3D", "CollisionShape3D")
    for prop in ("position", "rotation_degrees", "scale"):
        assert visual.get(prop) == collision.get(prop)
    mesh, shape = resources[visual["mesh"]], resources[collision["shape"]]
    assert mesh["type"].removesuffix("Mesh") == shape["type"].removesuffix("Shape3D")
    for prop in ("size", "height", "radius"):
        assert mesh.get(prop) == shape.get(prop)
    return shape


def test_two_rooms_and_physical_roots():
    floors = []
    for name in ("minimal", "workshop"):
        ir = parse_game_ir(_payload(name))
        before = ir.model_dump_json()
        project = Path(integrate_godot_project(name, ir))
        assert ir.model_dump_json() == before
        nodes, resources = _tree(project)
        zone = "Zone_" + ir.start_zone_id
        (camera,) = (p for p, n in nodes.items() if n["type"] == "Camera3D")
        assert nodes[camera]["current"] == "true" and camera.startswith(zone + "/")
        assert any(n["type"] == "DirectionalLight3D" for n in nodes.values())
        for part in ("Floor", "North", "South", "West", "East"):
            body = zone + "/" + part
            assert nodes[body]["type"] == "StaticBody3D"
            assert _geometry(nodes, resources, body)["type"] == "BoxShape3D"
        floors.append(_geometry(nodes, resources, zone + "/Floor")["size"])
        (player,) = (p for p, n in nodes.items() if 'groups=["player"]' in n["header"])
        assert nodes["."]["player_path"] == f'NodePath("{player}")'
        assert nodes[player]["type"] == "CharacterBody3D"
        spawn = ir.spawn_transform.position
        assert nodes[player]["position"] == f"Vector3({spawn.x}, {spawn.y}, {spawn.z})"
        assert _geometry(nodes, resources, player) == {"type": "CapsuleShape3D", "height": "1.8", "radius": "0.35"}
        assert nodes[player + "/Collision"]["position"] == "Vector3(0, 0.9, 0)"
    assert floors == ["Vector3(10.0, 0.2, 8.0)", "Vector3(15.0, 0.2, 7.0)"]


def test_entity_identity_and_components():
    nodes, resources = _tree(Path(integrate_godot_project("workshop", _payload("workshop"))))
    zone = "Zone_west-hall"
    assert nodes[zone]["position"] == "Vector3(12.0, 2.0, -5.0)"
    assert nodes[zone]["rotation_degrees"] == "Vector3(0.0, 30.0, 0.0)"
    for name, kind in (("work-bench", "StaticBody3D"), ("work_bench", "Area3D"), ("guide", "CharacterBody3D")):
        path = f"{zone}/Entity_{name}"
        assert nodes[path]["metadata/entity_id"] == f'"{name}"'
        assert nodes[path]["type"] == kind
        _geometry(nodes, resources, path)
    bench = nodes[zone + "/Entity_work-bench"]
    assert bench["position"] == "Vector3(1.0, 0.0, -1.0)"
    assert bench["rotation_degrees"] == "Vector3(0.0, 25.0, 0.0)"
    assert bench["scale"] == "Vector3(2.5, 1.0, 1.0)"


def test_h03_graph_entities_and_inactive_zone():
    world = _payload("cafe")
    world["zones"].reverse()
    world["entities"][0]["components"] = {"visible": False}
    project = Path(integrate_godot_project("cafe", json.dumps(world)))
    nodes, _ = _tree(project)
    assert "Zone_cafe/Floor" in nodes and "Zone_cellar" not in nodes
    assert "Zone_cafe/Entity_map/Visual" not in nodes and "Zone_cafe/Entity_map/Collision" in nodes
    cellar, _ = _tree(project, "scenes/zone_cellar.tscn")
    assert cellar["."]["position"] == "Vector3(0.0, -4.0, 0.0)"
    for edge in world["mode_graph"]["transitions"]:
        for key, state, kind in (("trigger_id", "source", "Area3D"), ("entry_point_id", "target", "Marker3D")):
            if edge[key]:
                entity = "Entity_" + edge[key]
                node = nodes["Zone_cafe/" + entity] if edge[state]["zone_id"] == "cafe" else cellar[entity]
                assert node["type"] == kind


def _files(project):
    return {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()}


def test_candidates_are_private_and_reproducible(tmp_path):
    old = paths.godot_project_path("test")
    old.mkdir(parents=True)
    (old / "project.godot").write_text("do not replace")
    (old / "untrusted.gd").write_text("bad content")
    (old / "link").symlink_to(tmp_path)
    original = _files(old)
    first, second = (Path(integrate_godot_project("test", _payload("minimal"))) for _ in range(2))
    assert first.parent != second.parent
    assert first.parent.parent == second.parent.parent == old.parent
    assert _files(old) == original
    assert _files(first) == _files(second)
    assert set(_files(first)) == {
        "project.godot",
        "export_presets.cfg",
        "data/world_3d.json",
        "data/modes_3d.json",
        "scenes/room_3d.tscn",
        "scripts/core/signal_bus.gd",
        "scripts/core/input_manager.gd",
        "scripts/core/state_machine.gd",
        "scripts/modules/game_mode_manager.gd",
        "scripts/modules/walk_3d.gd",
        "scripts/modules/walk_input_3d.gd",
        "scripts/modules/room_3d.gd",
        "scripts/modules/world_state.gd",
        "scripts/modules/save_3d.gd",
        "scripts/modules/save_adapter.gd",
        "scripts/modules/extension_registry.gd",
        "scripts/modules/zone_candidate.gd",
        "scripts/modules/ink.gdshader",
        "scripts/modules/style_3d.gd",
    }
    bus = "scripts/core/signal_bus.gd"
    assert _files(first)[bus] == (paths.template_path() / bus).read_bytes()


def test_versioned_v2_is_the_legacy_build(tmp_path):
    payload = (FIXTURES / "golden_ir.json").read_bytes()
    actual = Path(integrate_godot_project("old", payload))
    direct = GodotIntegrator("old", parse_game_ir(payload), workspace_path=tmp_path / "direct").integrate()
    assert actual == paths.godot_project_path("old") and (actual / MAIN_SCENE_PATH).is_file()
    assert _files(actual) == _files(Path(direct))


@pytest.mark.parametrize(
    "invalid",
    [
        {"zone_id": "missing"},
        {"entity_id": 'a"]\n[node name="oops'},
        {"components": {"script": "res://bad.gd"}},
        {"components": {"body": "static"}},
        {"components": {"body": "res://bad.gd"}},
    ],
)
def test_bad_entity_or_conflicting_graph_never_writes(invalid, tmp_path):
    world = _payload("cafe")
    world["entities"][0].update(invalid)
    with pytest.raises(ValueError):
        integrate_godot_project("bad", world)
    assert not list(tmp_path.iterdir())


def test_workspace_and_resource_symlinks_are_rejected(tmp_path, monkeypatch):
    world = _payload("minimal")
    (tmp_path / "link").symlink_to(tmp_path, target_is_directory=True)
    for project_id in ("../escape", "link"):
        with pytest.raises(ValueError):
            integrate_godot_project(project_id, world)
    fake_core = tmp_path / "core"
    (fake_core / "scripts").mkdir(parents=True)
    (fake_core / "scripts/core").symlink_to(paths.template_path() / "scripts/core")
    monkeypatch.setattr(paths, "template_path", lambda: fake_core)
    with pytest.raises(ValueError, match="unsafe trusted resource"):
        integrate_godot_project("test", world)
    assert not list((tmp_path / "test").iterdir())


def test_spawn_and_entity_ids_remain_distinct():
    world = _payload("minimal")
    world["entities"] = [
        {"entity_id": key, "zone_id": "courtyard", "transform": {"position": {"x": i, "y": 0, "z": 2}}}
        for i, key in enumerate(("player", "player_0", "Camera3D", "Floor"))
    ]
    nodes, _ = _tree(Path(integrate_godot_project("ids", world)))
    identities = [n["metadata/entity_id"] for n in nodes.values() if "metadata/entity_id" in n]
    assert len(identities) == len(set(identities)) == 5
    for entity in world["entities"]:
        path = "Zone_courtyard/Entity_" + entity["entity_id"]
        assert nodes[path]["type"] == "StaticBody3D"


@pytest.mark.parametrize("scale", [0, -1, float("inf")])
def test_invalid_physics_scale_cannot_leave_a_candidate(scale, tmp_path):
    ir = parse_game_ir(_payload("minimal"))
    ir.spawn_transform.scale.x = scale
    with pytest.raises(ValueError):
        integrate_godot_project("invalid", ir)
    assert not list(tmp_path.iterdir())
