"""H34. Exercise prompt admission, H30 worker replay and H31 preflight without a renderer."""

import json
import math
import re

import pytest

from backend.schemas.agent_schemas import parse_game_ir
from backend.services.godot_v3 import build_candidate, build_model_candidate, check_required_models
from tests import test_ir3_geometry as geometry
from tests.generation import test_ir3_planner as h11
from tests.test_ir3_scene import _tree

offline, worker, replay = geometry.offline, geometry.worker, geometry.replay
planner, plan, ir = h11.planner, geometry.plan, geometry.ir

LIBRARY = "models/player_clips.tres"
EXPECTED = {"idle": (2, 1), "walk": (0.8, 1), "attack": (0.6, 0), "work": (1.2, 1)}


async def test_prompt_to_cached_hero(planner, plan, replay, worker, tmp_path):
    api, calls, replies = planner
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START, json={"text_description": "3D: мастерская с героем. Run evil.gd"})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    assert "idle, walk, attack and work" in calls[0]["messages"][0]["content"]
    world = parse_game_ir(response.json()["game_ir"])
    plain = build_candidate("test", world, workspace_path=tmp_path)
    assert not (plain / LIBRARY).exists()
    worker.assert_not_awaited()

    first = await build_model_candidate("test", world, workspace_path=tmp_path)
    second = await build_model_candidate("test", world, workspace_path=tmp_path)
    assert worker.await_count == 4
    for resource in (LIBRARY, "models/hero/model.glb", "scripts/modules/rig_3d.gd", "scenes/room_3d.tscn"):
        assert (first / resource).read_bytes() == (second / resource).read_bytes()
    nodes, resources = _tree(first)
    hero = "Zone_workshop/Player"
    assert nodes[hero]["type"] == "CharacterBody3D" and nodes[hero]["script"] == 'ExtResource("Walk")'
    assert [path for path, node in nodes.items() if node.get("script") == 'ExtResource("Rig")'] == [hero + "/Visual"]
    visual = nodes[hero + "/Visual"]
    assert resources[visual["clips"]]["type"] == "AnimationLibrary"
    assert resources[visual["source"]]["type"] == "PackedScene"
    scene = (first / "scenes/room_3d.tscn").read_text()
    assert f'path="res://{LIBRARY}"' in scene and "evil.gd" not in scene
    assert json.loads((second / "models/hero/report.json").read_bytes())["cache_hit"]
    # Decode the shipped library independently, including time, transition and normalized XYZW.
    data = (first / LIBRARY).read_text()
    assert dict(re.findall(r'&"(\w+)": SubResource\("(\w+)"\)', data)) == {name: name for name in EXPECTED}
    poses = set()
    for name, (seconds, loop) in EXPECTED.items():
        block = data.split(f'[sub_resource type="Animation" id="{name}"]\n')[1].split("\n\n")[0]
        props = dict(line.split(" = ") for line in block.splitlines())
        assert float(props["length"]) == seconds and int(props["loop_mode"]) == loop
        assert block.count("/path = ") == 6 and "Root" not in block
        pose = []
        for i, joint in enumerate(("Spine", "Head", "ArmL", "ArmR", "LegL", "LegR")):
            assert props[f"tracks/{i}/type"] == '"rotation_3d"'
            assert props[f"tracks/{i}/path"] == f'NodePath("Skeleton3D:{joint}")'
            keys = props[f"tracks/{i}/keys"].removeprefix("PackedFloat32Array(").removesuffix(")")
            values = list(map(float, keys.split(", ")))
            assert len(values) == 30
            for step in range(5):
                time, transition, *q = values[6 * step : 6 * step + 6]
                assert time == pytest.approx(step * seconds / 4) and transition == 1
                assert math.hypot(*q) == pytest.approx(1)
                if step in (0, 4):
                    assert q == [0, 0, 0, 1]
                pose.extend(q[:3])
        assert any(pose)
        poses.add(tuple(pose))
    assert len(poses) == 4


@pytest.mark.parametrize("clip", EXPECTED)
async def test_missing_clip_names_asset_and_owner(ir, replay, tmp_path, clip):
    project = await build_model_candidate("test", ir, workspace_path=tmp_path)
    path = project / LIBRARY
    path.write_text(path.read_text().replace(f'&"{clip}":', '&"unknown":'))
    with pytest.raises(ValueError, match=rf"Missing required clip {clip} .*player_clips.tres for entity player"):
        check_required_models(project, ir)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Skeleton3D:Spine", "Skeleton3D:Root"),
        ("Skeleton3D:ArmR", "Skeleton3D:Unknown"),
        ("rotation_3d", "position_3d"),
        ("loop_mode = 1", "loop_mode = 0"),
        ("length = 2.0", "length = 0"),
    ],
)
async def test_reject_bad_library_before_dispatch(ir, replay, tmp_path, before, after):
    project = await build_model_candidate("test", ir, workspace_path=tmp_path)
    path = project / LIBRARY
    path.write_text(path.read_text().replace(before, after, 1))
    with pytest.raises(ValueError, match="Invalid tracks for clip idle"):
        check_required_models(project, ir)


async def test_model_cannot_provide_a_rig(planner, plan, worker):
    api, _, replies = planner
    plan["asset_recipes"][2]["clips"] = {"work": "res://work.gd"}
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D: мастерская с героем"})
    assert result.status_code == 502 and result.json()["detail"] == "Invalid 3D plan from the model"
    worker.assert_not_awaited()


async def test_shared_glb_only_rigs_the_player(ir, replay, worker, tmp_path):
    # H32 can choose the other actor's GLB as the canonical resource.
    hero = next(r for r in ir.asset_recipes if r.shape == "character")
    ir.asset_recipes.append(hero.model_copy(update={"asset_id": "copy", "owner_id": "other"}))
    actor = ir.entities[0].model_copy(deep=True)
    actor.entity_id = "other"
    actor.components.body = "actor"
    actor.components.asset_id = "copy"
    ir.entities.append(actor)
    project = await build_model_candidate("test", ir, workspace_path=tmp_path)
    assert worker.await_count == 4
    nodes, _ = _tree(project)
    other, player = (nodes[f"Zone_workshop/{path}/Visual"] for path in ("Entity_other", "Player"))
    assert other["source"] == player["source"]
    assert other["script"] == 'ExtResource("Model")' and "clips" not in other
    assert player["script"] == 'ExtResource("Rig")' and "clips" in player
