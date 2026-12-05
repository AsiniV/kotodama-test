"""Frozen IR cases shared by offline preparation and explicit Godot playtests."""

from pathlib import Path, PurePosixPath

import pytest
from PIL import Image

from backend.core import paths
from backend.schemas.agent_schemas import GameIR, PlaytestConfig
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir_validator import validate_game_ir


@pytest.fixture
def golden_root(tmp_path):
    return tmp_path


@pytest.fixture(params=[
    pytest.param(("golden_ir.json", ["room_0", "room_1", "room_2"]), id="forest-lantern"),
])
def golden_game(request, golden_root, monkeypatch):
    filename, route = request.param
    monkeypatch.setattr(paths, "workspace_root", lambda: golden_root)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    ir = GameIR.model_validate_json((paths.REPO_ROOT / "tests/fixtures" / filename).read_bytes())
    validation = validate_game_ir(ir, check_files=False)
    assert validation.ok, validation.render()
    assert route[0] == ir.level_layout.start_room and route[-1] == ir.level_layout.end_room

    # Supply local sprite stand-ins through the integrator's normal staging directory.
    game_id = Path(filename).stem
    colors = {"player": "gold", "enemy": "red", "npc": "teal", "item": "white"}
    for asset in ir.asset_manifest:
        if asset.kind == "sprite":
            relative = PurePosixPath(asset.path.removeprefix("res://")).relative_to("assets")
            sprite = paths.staging_assets_path(game_id) / relative
            sprite.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (16, 16), colors.get(asset.entity_id, "silver")).save(sprite)

    project = Path(integrate_godot_project(game_id, ir))
    config = PlaytestConfig(workspace_path=str(project.parent), scenario=["move"], room_route=route,
                            max_frames=1600, timeout_seconds=120)
    return ir, project, config


def pytest_terminal_summary(terminalreporter):
    # Count one outcome per IR, including preparation errors. A skipped run has no rate.
    outcomes = {}
    for status in ("passed", "failed", "error", "skipped"):
        for report in terminalreporter.getreports(status):
            if report.nodeid.startswith("tests/golden/games.py::"):
                outcomes[report.nodeid] = status
    if outcomes:
        passed = sum(status == "passed" for status in outcomes.values())
        tested = sum(status != "skipped" for status in outcomes.values())
        rate = f"{passed}/{tested} ({passed / tested:.0%})" if tested else "N/A (no IR tested)"
        terminalreporter.write_line(f"Golden games playtest pass rate: {rate}")
