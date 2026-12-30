"""H33 offline. Drive the real v3 entries, with recorded Blender and planner transports."""

import json
from configparser import ConfigParser
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.core import paths
from backend.schemas.agent_schemas import parse_game_ir
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import build_model_candidate, check_required_models
from tests.fixtures.style_v3 import rooms
from tests.generation import test_ir3_hybrid_loop as h27
from tests.generation import test_ir3_model_pipeline as h31
from tests.live.ir3_style_metrics import composition
from tests.test_ir3_scene import _tree

planner, blender = h27.planner, h31.blender
TRUSTED = paths.REPO_ROOT / "backend/services/godot_v3"


def check_candidate(project):
    project_config = (project / "project.godot").read_text()
    assert 'config/features=PackedStringArray("4.3", "GL Compatibility")' in project_config
    rendering = project_config.split("[rendering]\n")[1].splitlines()
    for suffix in ("", ".web"):
        assert f'renderer/rendering_method{suffix}="gl_compatibility"' in rendering
    preset = ConfigParser(interpolation=None)
    preset.read(project / "export_presets.cfg")
    assert preset["preset.0"]["name"] == preset["preset.0"]["platform"] == '"Web"'
    assert preset["preset.0"]["export_filter"] == '"all_resources"'
    assert "*.json" in preset["preset.0"]["include_filter"]
    options = preset["preset.0.options"]
    assert not options.getboolean("variant/thread_support") and not options.getboolean("variant/extensions_support")
    assert json.loads(options["html/head_include"]) == "<script>" + (TRUSTED / "save_web.js").read_text() + "</script>"
    for file in ("style_3d.gd", "ink.gdshader", "game_mode_manager.gd"):
        assert (project / "scripts/modules" / file).read_bytes() == (TRUSTED / file).read_bytes()


async def test_hybrid_prompt_to_web_candidate(planner, tmp_path, web_cli, monkeypatch):
    api, calls, replies = planner
    case = h27.CASES[0]
    replies.append({"unsupported": [], "hybrid_loop": h27.terms(case).model_dump()})
    result = await api.post(h27.h11.START, json={"text_description": case["text"]})
    assert result.status_code == 200 and len(calls) == 1
    ir = parse_game_ir(result.json()["game_ir"])
    project = Path(integrate_godot_project("hybrid", ir, workspace_path=tmp_path))
    check_candidate(project)
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    output = paths.project_exports("hybrid", 1) / "release" / "game.html"
    from backend.services.release_policy import review
    await review(project, ir)
    export = await GodotExportService().export_project(
        ExportConfig(project_path=project, output_path=output, platform="web", preset_name="Web")
    )
    assert export.success and web_cli.await_count == 2
    assert web_cli.await_args.args[1:3] == ("--export-release", "Web")
    modules = project / "scripts/modules"
    assert (modules / "build_3d.gd").read_bytes() == (TRUSTED / "build_3d.gd").read_bytes()
    for scene, prefix, roles in (
        (
            None,
            "Zone_cafe/",
            {
                "Player": "Player",
                "Entity_bar": "Station",
                "Floor": "Courtyard",
                "Entity_Mira": "Ally",
                "Entity_raider": "Actor",
                "Entity_hatch": "Pad",
            },
        ),
        ("scenes/zone_cafe.tscn", "", {"Entity_bar": "Station", "Floor": "Courtyard"}),
        ("scenes/zone_dungeon.tscn", "", {"Entity_guard": "Actor", "Floor": "Floor", "Entity_stairs": "Pad"}),
    ):
        nodes, resources = _tree(project, scene)
        assert not any(resource["type"] == "Shader" for resource in resources.values())
        assert nodes[prefix + "Sun"]["shadow_enabled"] == "true"
        for body, role in roles.items():
            visual = nodes[prefix + body + "/Visual"]
            assert resources[visual["mesh"]]["metadata/paint"] == f'"{role}"'


async def test_models_share_geometry_across_zones(tmp_path, blender):
    ir = rooms()
    project = await build_model_candidate("props", ir, workspace_path=tmp_path)
    check_candidate(project)
    assert blender.await_count == 2
    for scene in (None, "scenes/zone_cafe.tscn", "scenes/zone_dungeon.tscn"):
        text = (project / (scene or "scenes/room_3d.tscn")).read_text()
        assert 'path="res://models/table_model/model.glb"' in text
        assert 'path="res://models/reward_model/model.glb"' in text
        assert text.count('script = ExtResource("Model")') == 2
    check_required_models(project, ir)
    # A model's new paint must never hide a broken H30 binding.
    ir.asset_recipes[0].palette[0] = "#000000"
    with pytest.raises(ValueError, match="required GLB"):
        check_required_models(project, ir)


async def test_no_model_shader_override(planner, blender):
    api, calls, replies = planner
    spec = dict(h31.SPEC, shader="res://injected.gdshader")
    replies.extend([{"unsupported": [], "models": spec}] * 2)
    result = await api.post(h31.web.START, json={"text_description": h31.PROMPT})
    assert result.status_code == 502 and len(calls) == 2
    blender.assert_not_awaited()


@pytest.mark.parametrize("effect", ["ink", "basic"])
@pytest.mark.parametrize("zone", ["cafe", "dungeon"])
@pytest.mark.parametrize("zoom", ["far", "near"])
def test_recorded_silhouettes_and_contrast(effect, zone, zoom):
    folder = paths.REPO_ROOT / "tests/live/artifacts/h33"
    name = f"{effect}-{zone}-{zoom}"
    with Image.open(folder / f"{name}.png") as image:
        pixels = np.asarray(image.convert("RGB"))
    measured = composition(pixels, zone, zoom)
    view = json.loads((folder / "report.json").read_bytes())[effect]["views"][name]
    assert measured == {key: view[key] for key in measured}


def test_same_palette_and_bounds_cannot_replace_the_ribbon():
    path = paths.REPO_ROOT / "tests/live/artifacts/h33/ink-cafe-far.png"
    with Image.open(path) as image:
        pixels = np.array(image.convert("RGB"))
    # Permute the middle of the parcel, keeping the outer contour and every RGB count intact.
    center = pixels[372:403, 666:697]
    center[:] = np.roll(center, 12, axis=1)
    with pytest.raises(AssertionError, match="vertical ribbon"):
        composition(pixels, "cafe", "far")
