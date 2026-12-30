"""Offline H53. Real prompt validation, v3 candidates and local H31 transport fixtures."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, NaturalMaterials3D, parse_game_ir
from backend.services import local_profiles
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import build_model_candidate, check_required_models
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.fixtures.style_v3 import material_rooms, natural
from tests.generation import ir3_materials_live as live
from tests.generation import ir3_web_budget as budget
from tests.generation import test_ir3_cafe_loop as h20
from tests.generation import test_ir3_hybrid_loop as h27
from tests.generation import test_ir3_model_pipeline as h31
from tests.generation import test_ir3_planner as h11
from tests.live.ir3_style_metrics import check_surfaces, parameter_deltas
from tests.test_ir3_scene import _files
from tests.test_ir3_style import TRUSTED, check_candidate

planner, blender = h11.planner, h31.blender
PROFILE = "data/materials_3d.json"


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")

    def candidate(ir):
        return Path(integrate_godot_project("paints", ir, workspace_path=tmp_path))

    return candidate


async def test_profile_through_start_prompt(planner, build):
    api, calls, replies = planner
    reply = h11.proposal()
    owner = h11.CASES[0].owner
    reply["plan"]["material_profile"] = {
        "name": "natural", "props": {owner: "metal"},
        "metal": {"palette": ["#1e2b30", "#defaca"], "roughness": 0.4, "metallic": 0.8, "noise": 0.5, "scale": 2},
    }
    replies.append(reply)
    text = h11.CASES[0].text + "Профиль natural, металлическая стойка. shader_type spatial;"
    result = await api.post(h11.START, json={"text_description": text})
    assert result.status_code == 200 and len(calls) == 1
    assert "plan.material_profile" in calls[0]["messages"][0]["content"]
    plan = GamePlan3D.model_validate(result.json()["plan"])
    ir = parse_game_ir(result.json()["game_ir"])
    assert assemble_game_ir_v3(plan) == ir and is_web_plan(plan)
    project = build(ir)
    check_candidate(project)
    files = _files(project)
    config = json.loads(files[PROFILE])
    assert config["metal"] == reply["plan"]["material_profile"]["metal"]
    assert config["props"] == {owner: "metal"} and "data/grain.png" not in files
    for name in ("natural.gdshader", "natural_3d.gd"):
        assert files["scripts/modules/" + name] == (TRUSTED / name).read_bytes()
    assert all(text.encode() not in content for content in files.values())


@pytest.mark.parametrize("bad", [
    "res://custom.gdshader", {"shader": "void fragment() {}"}, {"bake": "yes"},
    {"props": {"hatch": "wood"}}, {"props": {"unknown": "stone"}}, {"props": {"Desk-7": "script"}},
])
async def test_untrusted_or_unbound_material_never_builds(planner, blender, bad):
    api, calls, replies = planner
    reply = h11.proposal()
    reply["plan"]["material_profile"] = dict(name="natural", **bad) if isinstance(bad, dict) else bad
    replies.extend([reply, reply])
    result = await api.post(h11.START, json={"text_description": h11.CASES[0].text})
    assert result.status_code == 502 and len(calls) == 2
    blender.assert_not_awaited()


@pytest.mark.parametrize(("field", "bad"), [
    ("roughness", 1.01), ("metallic", -0.01), ("scale", 0), ("scale", 4.1),
    ("noise", float("nan")), ("noise", 1.01), ("palette", ["#AABBCC", "../wood.png"]),
    ("palette", ["#AABBCC"] * 3), ("texture", "res://grain.png"),
])
def test_surface_limits(field, bad):
    data = NaturalMaterials3D(name="natural").model_dump()
    data["stone"][field] = bad
    with pytest.raises(ValidationError):
        NaturalMaterials3D.model_validate(data)


def test_bounded_bake_and_ink_default(build):
    data = material_rooms().model_dump()
    default = _files(build(data))
    del data["material_profile"]
    assert _files(build(data)) == default
    assert not any("natural" in key or "grain.png" in key or key == PROFILE for key in default)
    candidate = _files(build(material_rooms(natural(bake=True))))
    assert candidate == _files(build(material_rooms(natural(bake=True))))
    assert {key: candidate[key] for key in default} == default
    assert set(candidate) - set(default) == {
        "scripts/modules/natural.gdshader", "scripts/modules/natural_3d.gd", PROFILE, "data/grain.png",
    }
    tile = build(material_rooms(natural(bake=True, seed=65535))) / "data/grain.png"
    assert candidate["data/grain.png"] != tile.read_bytes()
    with Image.open(tile) as image:
        assert image.mode == "L" and image.size == (128, 128)
        assert np.std(np.asarray(image)) > 10


async def test_model_kinds_follow_part_indices_without_rebuilding_glb(planner, blender, tmp_path):
    api, _, replies = planner
    replies.append({"unsupported": [], "models": dict(h31.SPEC, material_profile={"name": "natural"})})
    result = await api.post(h11.START, json={"text_description": h31.PROMPT + " Материалы natural."})
    assert result.status_code == 200
    ir = parse_game_ir(result.json()["game_ir"])
    assert ir.material_profile.name == "natural"
    ink = ir.model_copy(update={"material_profile": "ink"})
    baseline = await build_model_candidate("props", ink, workspace_path=tmp_path)
    natural_project = await build_model_candidate("props", ir, workspace_path=tmp_path)
    assert blender.await_count == 3
    assert json.loads((natural_project / PROFILE).read_bytes())["models"] == {
        "desk": ["wood", "wood"], "hammer": ["wood", "plastic"], "gift": ["fabric", "fabric"],
    }
    check_required_models(natural_project, ir)
    for recipe in ir.asset_recipes:
        model = Path("models") / recipe.asset_id
        assert (baseline / model / "model.glb").read_bytes() == (natural_project / model / "model.glb").read_bytes()
        assert json.loads((natural_project / model / "report.json").read_bytes())["cache_hit"]
    assert _files(baseline / "scenes") == _files(natural_project / "scenes")
    ir.material_profile.props["desk"] = "metal"
    with pytest.raises(ValueError, match="material.invalid_owner"):
        await build_model_candidate("props", ir, workspace_path=tmp_path)
    assert blender.await_count == 3


@pytest.mark.parametrize("route", ["cafe", "hybrid", "passage", "flight"])
def test_profile_preserves_layout_and_admission(build, route):
    if route == "cafe":
        plan = h20.expand_cafe(h20.coffee())
    elif route == "hybrid":
        plan = h27.expand_hybrid(h27.terms(h27.CASES[0]))
    elif route == "passage":
        plan = local_profiles.expand(local_profiles.Passage(room="hall", workers=["a", "b", "c"], attendant="guide"))
    else:
        plan = GamePlan3D.model_validate_json((paths.REPO_ROOT / "tests/fixtures/flight_plan_v3.json").read_bytes())
    baseline = assemble_game_ir_v3(plan)
    plan.material_profile = NaturalMaterials3D(name="natural")
    styled = assemble_game_ir_v3(plan)
    assert is_web_plan(plan) == (route != "flight")
    assert styled.model_copy(update={"material_profile": "ink"}) == baseline
    assert (build(styled) / PROFILE).is_file()


@pytest.mark.parametrize("seed", [-1, 65536, True, "53"])
def test_seed_requires_a_bounded_integer(seed):
    with pytest.raises(ValidationError):
        NaturalMaterials3D(name="natural", seed=seed)


EVIDENCE = paths.REPO_ROOT / "tests/live/artifacts/h53"


@pytest.mark.parametrize("mode", ["walk", "rts", "combat"])
def test_recorded_webgl_surfaces_and_draw_intervals(mode):
    report = json.loads((EVIDENCE / "report.json").read_bytes())
    cases = report["cases"]
    reference = live.patches(EVIDENCE, "procedural", mode)
    for name, profile in live.profiles():
        case = cases[name]
        measured = name in ("ink", "procedural", "baked")
        if mode == "combat" and not measured:
            continue
        assert case["profile"] == material_rooms(profile).model_dump()["material_profile"]
        assert case["models"] == cases["ink"]["models"] and len(case["models"]) == 3
        assert 0 < case["zip_bytes"] <= budget.PROFILE["limits"]["zip_bytes"]
        view = case["views"][mode]
        assert view["sha256"] == budget.sha((EVIDENCE / f"{name}-{mode}.png").read_bytes())
        sample = live.patches(EVIDENCE, name, mode)
        if not measured:
            assert parameter_deltas(reference, sample, name) == view["delta_rgb"]
            continue
        assert check_surfaces(sample, name).items() <= view.items()
        with gzip.open(EVIDENCE / f"{name}-{mode}.json.gz") as stream:
            times = budget.frame_times({"frames": json.load(stream)})
        assert len(times) == 480
        assert budget.distribution(times[120:]) == view["frame_ms"]
        runs = [budget.distribution(times[i:i + 120]) for i in range(120, 480, 120)]
        assert runs == view["runs_ms"]
        assert all(run["p95"] <= budget.PROFILE["limits"]["frame_p95_ms"] for run in runs)


def test_swapped_and_flat_surfaces_fail_even_with_the_same_palette():
    patches = live.patches(EVIDENCE, "procedural", "rts")
    with pytest.raises(AssertionError, match="identity"):
        check_surfaces(patches[::-1], "procedural")
    patches[1] = patches[1].mean(axis=(0, 1))
    with pytest.raises(AssertionError, match="flat"):
        check_surfaces(patches, "procedural")
