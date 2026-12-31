"""H54. Drive v3 with a mocked planner and replay the recorded WebGL measurements without a GPU."""

import gzip
import json
from io import BytesIO
from unittest.mock import AsyncMock

import numpy as np
import pytest
from PIL import Image

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services import release_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests import test_ir3_materials as h53
from tests.fixtures.style_v3 import material_rooms, rock_room
from tests.generation import ir3_materials_live as live
from tests.generation import ir3_web_budget as budget
from tests.generation import test_ir3_planner as h11
from tests.live.ir3_style_metrics import check_rocks, rock_metrics
from tests.test_ir3_scene import _files, _tree
from tests.test_ir3_style import TRUSTED, check_candidate

planner, build = h11.planner, h53.build
PROFILE = h53.PROFILE
EVIDENCE = paths.REPO_ROOT / "tests/live/artifacts/h54"
ROCK = {"kind": "rock", "quality": "triplanar"}


def proposal(rock, body="static"):
    return {"unsupported": [], "plan": {
        "zones": ["cove"], "start_zone_id": "cove", "actions": [], "transitions": [],
        "entities": [{"entity_id": "crag", "zone_id": "cove", "body": body},
                     {"entity_id": "wall", "zone_id": "cove", "body": "static"}],
        "material_profile": {"name": "natural", "props": {"crag": rock, "wall": "stone"}},
    }}


async def test_static_rock_through_start_prompt(planner, build):
    api, calls, replies = planner
    replies.append(proposal(ROCK))
    text = "Сделай 3D-комнату со скалой crag и трипланарным материалом. res://untrusted.gdshader"
    result = await api.post(h11.START, json={"text_description": text})
    assert result.status_code == 200 and len(calls) == 1
    assert "triplanar" in calls[0]["messages"][0]["content"]
    plan = GamePlan3D.model_validate(result.json()["plan"])
    ir = parse_game_ir(result.json()["game_ir"])
    assert assemble_game_ir_v3(plan) == ir and is_web_plan(plan) == is_web_plan(plan.gameplay())
    project = build(ir)
    check_candidate(project)
    files = _files(project)
    assert json.loads(files[PROFILE])["props"] == {"crag": ROCK, "wall": "stone"}
    assert all(b"untrusted.gdshader" not in content for content in files.values())
    for name in ("rock.gdshader", "rock_3d.gd"):
        assert files["scripts/modules/" + name] == (TRUSTED / name).read_bytes()
    nodes, _ = _tree(project)
    crag = nodes["Zone_cove/Entity_crag/Visual"]
    wall = nodes["Zone_cove/Entity_wall/Visual"]
    assert crag["mesh"] == wall["mesh"] and "script" not in wall
    assert crag["script"] == 'ExtResource("Rock")'


@pytest.mark.parametrize(("rock", "body"), [
    (ROCK, "actor"), (ROCK, "rigid"), (dict(ROCK, quality="ultra"), "static"),
    (dict(ROCK, shader="res://evil.gdshader"), "static"), (dict(ROCK, kind="wood"), "static"),
])
async def test_wrong_rock_owner_or_parameters_rejected_before_build(planner, rock, body):
    api, calls, replies = planner
    replies.extend([proposal(rock, body)] * 2)
    result = await api.post(h11.START, json={"text_description": "Сделай 3D-игру со скалой."})
    assert result.status_code == 502 and len(calls) == 2


def test_rock_cannot_override_models_or_triggers(build):
    for owner in ("cafe_stone", "map_cafe"):
        data = material_rooms().model_dump()
        data["material_profile"] = {"name": "natural", "props": {owner: ROCK}}
        with pytest.raises(ValueError, match="material.invalid_owner"):
            build(data)


def test_simple_default_omits_effect_and_keeps_mesh_and_tile(build):
    data = rock_room().model_dump()
    high = _files(build(data))
    for prop in data["material_profile"]["props"].values():
        del prop["quality"]
    simple = _files(build(data))
    assert {v["quality"] for v in json.loads(simple[PROFILE])["props"].values()} == {"simple"}
    assert set(high) - set(simple) == {"scripts/modules/rock.gdshader"}
    assert {key for key, value in simple.items() if high[key] != value} == {PROFILE}
    with Image.open(BytesIO(high["data/rock.png"])) as tile:
        assert np.array_equal(np.asarray(tile), pixels("rock"))
    data["material_profile"]["seed"] = 54
    assert _files(build(data))["data/rock.png"] != high["data/rock.png"]


async def test_missing_shader_held_before_capture_or_export(build, offline_renderer, web_cli, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    ir = rock_room()
    project = build(ir)
    digest = await release_policy.review(project, ir)
    capture = AsyncMock(wraps=offline_renderer)
    monkeypatch.setattr(release_policy, "_capture", capture)
    hold = await live.check_missing_shader(tmp_path, project, ir)
    assert hold["message"] == str(ContentHoldError())
    assert hold["sha256"] == budget.sha((TRUSTED / "rock.gdshader").read_bytes())
    capture.assert_not_awaited()
    web_cli.assert_not_awaited()
    with pytest.raises(ContentHoldError):
        release_policy.require_source(tmp_path / "damaged")
    release_policy.require_source(project, digest)


def test_mixed_quality_on_loaded_zone_preserves_other_static_props(build):
    data = material_rooms().model_dump()
    data["asset_recipes"] = []
    data["entities"] = [e for e in data["entities"] if not e["components"]["asset_id"]]
    data["material_profile"] = {"name": "natural", "bake": True, "props": {
        "dungeon_stone": ROCK, "dungeon_metal": {"kind": "rock"}, "dungeon_wood": "wood",
    }}
    project = build(data)
    nodes, _ = _tree(project, "scenes/zone_dungeon.tscn")
    for key in ("stone", "metal"):
        visual = nodes[f"Entity_dungeon_{key}/Visual"]
        assert visual["script"] == 'ExtResource("Rock")'
    assert "script" not in nodes["Entity_dungeon_wood/Visual"]
    assert (project / "data/grain.png").is_file() and (project / "data/rock.png").is_file()


def pixels(name):
    with Image.open(EVIDENCE / f"{name}.png") as image:
        return np.asarray(image.convert("RGB"))


def test_rock_pixels_and_h44_draw_intervals():
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    cases = report["cases"]
    assert report["chromium"] == budget.PROFILE["chromium"]
    assert set(cases) == {"simple", "triplanar", "double", "missing"}
    assert "Style3D: rock simple" in cases["triplanar"]["simple_restart"]["log"]
    assert cases["triplanar"]["simple_restart"]["renderer"] == cases["simple"]["renderer"]
    views = {}
    for name, info in cases.items():
        density = 2 if name == "double" else 1
        quality = "simple" if name == "simple" else "triplanar"
        assert info["profile"] == rock_room(quality, density).model_dump()["material_profile"]
        assert info["renderer"] == cases["simple"]["renderer"]
        assert info["renderer"]["version"].startswith("WebGL 2.")
        assert budget.PROFILE["gpu"] in info["renderer"]["gpu"]
        assert info["renderer"]["pixels"] == budget.PROFILE["viewport"]
        assert 0 < info["zip_bytes"] <= budget.PROFILE["limits"]["zip_bytes"]
        assert info["tile_sha256"] == budget.sha((EVIDENCE / "rock.png").read_bytes())
        assert ("rock.gdshader" in info["resources"]) == (name in ("triplanar", "double"))
        active = "simple" if name == "missing" else quality
        assert f"Style3D: rock {active}" in info["log"]
        view = views[name] = info["views"]["rts"]
        assert view["sha256"] == budget.sha((EVIDENCE / f"{name}.png").read_bytes())
        assert rock_metrics(pixels(name), pixels("rock"), density).items() <= view.items()
        if name in ("simple", "triplanar"):
            with gzip.open(EVIDENCE / f"{name}.json.gz") as stream:
                times = budget.frame_times({"frames": json.load(stream)})
            assert len(times) == 480
            assert view["warmup_ms"] == budget.distribution(times[:120])
            assert view["frame_ms"] == budget.distribution(times[120:])
            assert view["runs_ms"] == [budget.distribution(times[i:i + 120]) for i in range(120, 480, 120)]
            assert all(run["p95"] <= budget.PROFILE["limits"]["frame_p95_ms"] for run in view["runs_ms"])
    check_rocks(views, views["missing"])


def test_wrong_world_density_does_not_pass():
    views = json.loads((EVIDENCE / "report.json").read_bytes())["cases"]
    samples = {name: case["views"]["rts"] for name, case in views.items()}
    samples["triplanar"] = rock_metrics(pixels("double"), pixels("rock"), 1)
    with pytest.raises(AssertionError, match="world projection"):
        check_rocks(samples, samples["missing"])


def test_uncapped_draw_samples_exclude_warmup_and_reject_invalid_queries():
    # Synthetic timestamps (µs), draws and GPU nanoseconds. No browser or GPU.
    rows = [[i * 500, 7, 900_000 if i <= live.WARMUP else 100_000] for i in range(live.WARMUP + live.SAMPLES + 1)]
    traces = [rows] * len(live.ORDER)
    result = live.gpu_summary(traces)
    for name, summary in result["pooled"].items():
        assert summary["n"] == live.ORDER.count(name) * live.SAMPLES
        assert summary["gpu_us"]["max"] == 100
        assert summary["frame_ms"]["median"] == 0.5
    rows[-1][2] = 0
    with pytest.raises(AssertionError, match="invalid GPU query"):
        live.gpu_summary(traces)
