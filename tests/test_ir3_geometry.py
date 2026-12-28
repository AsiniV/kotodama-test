"""H30. Replay recorded Blender 4.5 responses through the H29 worker in memory."""
import hashlib
import json
import struct
from pathlib import Path

import pytest

from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import build_model_candidate
from backend.services.ir3_planner import assemble_game_ir_v3
from tests import test_ir3_blender_worker as h29
from tests.generation import test_ir3_planner as h11
from tests.test_ir3_scene import _tree

planner = h11.planner
offline = h29.offline
worker = h29.worker
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def plan():
    return json.loads((FIXTURES / "geometry_plan_v3.json").read_bytes())


@pytest.fixture
def ir(plan):
    return assemble_game_ir_v3(GamePlan3D.model_validate(plan))


def _doc(glb):
    length, = struct.unpack_from("<I", glb, 12)
    return json.loads(glb[20:20 + length])


@pytest.fixture
def replay(worker, plan):
    # The worker receives only one box at a time, never an entity ID or any model-authored text.
    replies = {}
    for recipe in plan["asset_recipes"]:
        box = {"dimensions_m": list(recipe["dimensions_m"].values()), "color": recipe["palette"][0]}
        replies[recipe["asset_id"]] = (box, (FIXTURES / f"geometry/{recipe['asset_id']}.glb").read_bytes())

    async def render(argv, work, env, log):
        request = json.loads((work / "box.json").read_bytes())
        data, = (data for box, data in replies.values() if request == box)
        (work / "model.glb").write_bytes(data)
        return 0

    worker.side_effect = render
    return replies


async def test_prompt_to_models_and_single_physics_owner(planner, plan, worker, replay, tmp_path):
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START, json={"text_description": "3D: стол, дверь, герой и молоток"})
    assert response.status_code == 200 and response.json()["status"] == "planned", response.text
    assert 'body "rigid"' in calls[0]["messages"][0]["content"]
    ir = parse_game_ir(response.json()["game_ir"])
    plain = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    _tree(plain)
    assert not (plain / "models").exists()
    worker.assert_not_awaited()

    project = await build_model_candidate("test", ir, workspace_path=tmp_path)
    assert project != plain and worker.await_count == 4
    nodes, resources = _tree(project)
    scene = (project / "scenes/room_3d.tscn").read_text()
    assert scene.rindex("[ext_resource") < scene.index("[sub_resource")
    assert "Concave" not in scene and "trimesh" not in scene
    for name, asset, body, shape, pivot, parts in (
        ("Entity_desk", "oak", "Static", "Box", [0, -0.4, 0], 5),
        ("Entity_door", "hinged", "Animatable", "Box", [-0.55, -1.05, 0], 4),
        ("Player", "hero", "Character", "Capsule", [0, -0.9, 0], 7),
        ("Entity_hammer", "steel", "Rigid", "ConvexPolygon", [0, -0.15, 0], 2),
    ):
        path = f"Zone_workshop/{name}"
        assert nodes[path]["type"] == body + "Body3D"
        assert [p for p, n in nodes.items() if p.startswith(path + "/") and n["type"] == "CollisionShape3D"] == [
            path + "/Collision"
        ]
        visual, collider = nodes[path + "/Visual"], nodes[path + "/Collision"]
        assert resources[collider["shape"]]["type"] == shape + "Shape3D"
        assert resources[visual["source"]]["type"] == "PackedScene" and "mesh" not in visual
        resource = visual["source"].removeprefix('ExtResource("').removesuffix('")')
        assert f'path="res://models/{asset}/model.glb" id="{resource}"' in scene
        folder = project / "models" / asset
        glb = (folder / "model.glb").read_bytes()
        report = json.loads((folder / "report.json").read_bytes())
        assert report["pivot_m"] == pivot and report["collision_owner"] == "room"
        assert report["source_sha256"] == hashlib.sha256(replay[asset][1]).hexdigest()
        assert report["sha256"] == hashlib.sha256(glb).hexdigest() and report["size"] == len(glb)
        doc = _doc(glb)
        assert len(doc["nodes"]) == parts
        assert all(set(node) == {"mesh", "name", "translation", "scale"} and "-" not in node["name"]
                   for node in doc["nodes"])
        # Derive the envelope from actual split vertices, independent of the builder's profile.
        vertices = list(struct.iter_unpack("<3f", glb[-648:-360]))
        for i, size in enumerate(report["dimensions_m"]):
            coords = [n["translation"][i] + v[i] * n["scale"][i] for v in vertices for n in doc["nodes"]]
            assert [min(coords), max(coords)] == pytest.approx([-size / 2 - pivot[i], size / 2 - pivot[i]], abs=1e-6)
    assert nodes["Zone_workshop/Entity_hammer"]["position"] == "Vector3(0.0, 0.15, -2.5)"
    assert nodes["Zone_workshop/Player/Visual"]["rotation_degrees"] == "Vector3(0, 180.0, 0)"
    capsule = resources[nodes["Zone_workshop/Player/Collision"]["shape"]]
    assert capsule["radius"] == "0.35" and capsule["height"] == "1.8"


async def test_grip_height_survives_two_room_layout(plan, replay, tmp_path):
    trip = h11.proposal()["plan"]
    owner = trip["entities"][0]
    owner.update(body="rigid", asset_id="steel")
    trip["asset_recipes"] = [dict(plan["asset_recipes"][-1], owner_id=owner["entity_id"])]
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(trip))
    entity = next(e for e in ir.entities if e.entity_id == owner["entity_id"])
    assert entity.transform.position.y == pytest.approx(0.15)
    project = await build_model_candidate("trip", ir, workspace_path=tmp_path)
    # The return trip reloads its own zone scene, without the persistent player.
    zone = ir.start_zone_id
    nodes, _ = _tree(project, f"scenes/zone_{zone}.tscn")
    assert nodes["Entity_" + entity.entity_id]["type"] == "RigidBody3D"
    assert "source" in nodes["Entity_" + entity.entity_id + "/Visual"]


async def test_rotated_hinge_and_grip_offset(ir, tmp_path, replay):
    door = next(r for r in ir.asset_recipes if r.shape == "door")
    door.rotation_degrees.y = 90
    tool = next(r for r in ir.asset_recipes if r.shape == "tool")
    tool.collision = "box"
    tool.pivot.x = 0.03
    project = await build_model_candidate("rotated", ir, workspace_path=tmp_path)
    nodes, resources = _tree(project)
    hinge = nodes["Zone_workshop/Entity_door/Collision"]
    assert hinge["rotation_degrees"] == "Vector3(0, 90.0, 0)"
    assert list(map(float, hinge["position"][8:-1].split(","))) == pytest.approx([0, 1.05, -0.55])
    grip = nodes["Zone_workshop/Entity_hammer/Collision"]
    assert grip["position"] == "Vector3(-0.03, 0.15, 0.0)" and resources[grip["shape"]]["type"] == "BoxShape3D"


@pytest.mark.parametrize("bad", ["script", "trimesh", "double_player", "trigger", "unbound"])
async def test_invalid_plan_does_not_dispatch(planner, plan, worker, bad):
    api, _, replies = planner
    table, door, hero, tool = plan["asset_recipes"]
    if bad == "script":
        table["script"] = "res://models/evil.gd"
    elif bad == "trimesh":
        tool["collision"] = "trimesh"
    elif bad == "double_player":
        plan["asset_recipes"].append(dict(hero, asset_id="twin"))
    elif bad == "trigger":
        plan["entities"][1]["body"] = "trigger"
    else:
        plan["entities"][-1].pop("asset_id")
        plan["asset_recipes"].pop()
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D: мастерская с героем"})
    assert result.status_code == 502 and result.json()["detail"] == "Invalid 3D plan from the model"
    worker.assert_not_awaited()


@pytest.mark.parametrize("bad", [
    "height", "depth", "capsule", "grip", "scale", "tilt", "material", "slot", "body", "none", "details",
])
async def test_invalid_geometry_before_any_ipc(ir, tmp_path, worker, bad):
    models = {r.shape: r for r in ir.asset_recipes}
    if bad == "height":
        models["table"].dimensions_m.y = 2
    elif bad == "depth":
        models["door"].dimensions_m.z = 1.1
    elif bad == "capsule":
        models["character"].collision = "box"
    elif bad == "grip":
        models["tool"].pivot.y = 0.28
    elif bad == "scale":
        ir.spawn_transform.scale.x = 2
    elif bad == "tilt":
        models["door"].rotation_degrees.z = 90
    elif bad == "material":
        models["table"].materials.append(models["table"].materials[0])
    elif bad == "slot":
        models["tool"].slot = "player"
    elif bad == "body":
        ir.entities[1].components.body = "actor"
    elif bad == "none":
        models["tool"].collision = "none"
    else:
        other = GamePlan3D.model_validate_json((FIXTURES / "asset_recipe_plan_v3.json").read_bytes())
        models["table"].details = other.asset_recipes[0].details
    with pytest.raises(ValueError):
        await build_model_candidate("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())
    worker.assert_not_awaited()


@pytest.mark.parametrize("fault", ["import_hint", "node_scale", "material", "texture", "min", "normal", "translated"])
async def test_corrupt_last_reply_discards_entire_candidate(ir, tmp_path, worker, replay, fault):
    request, data = replay["steel"]
    doc = _doc(data)
    if fault == "import_hint":
        doc["nodes"][0]["name"] = "Cube-col"
    elif fault == "node_scale":
        doc["nodes"][0]["scale"] = [1, 1, -1]
    elif fault == "material":
        doc["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"][0] = 0
    elif fault == "texture":
        doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    elif fault == "min":
        doc["accessors"][0]["min"][0] = 0
    elif fault == "normal":
        data = data[:-360] + struct.pack("<f", float("nan")) + data[-356:]
    else:
        for i in range(len(data) - 648, len(data) - 360, 12):
            data = data[:i] + struct.pack("<f", struct.unpack_from("<f", data, i)[0] + 1) + data[i + 4:]
    payload = json.dumps(doc).encode()
    payload += b" " * (-len(payload) % 4)
    binary = data[-656:]
    replay["steel"] = (request, struct.pack("<4sIII4s", b"glTF", 2, 20 + len(payload) + len(binary),
                                           len(payload), b"JSON") + payload + binary)
    with pytest.raises(ValueError):
        await build_model_candidate("bad", ir, workspace_path=tmp_path)
    assert worker.await_count == 4 and not list(tmp_path.glob("candidate-*"))
