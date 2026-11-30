"""Run explicitly with GODOT_HEADLESS_PATH pointing to a Godot 4 executable."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


GODOT = os.environ.get("GODOT_HEADLESS_PATH")
CORE = Path(__file__).resolve().parents[2] / "godot_core"


@pytest.mark.skipif(not GODOT, reason="Set GODOT_HEADLESS_PATH to run the movement smoke")
def test_movement_in_headless_godot(tmp_path):
    # Load the production scripts in isolation from unrelated template autoloads.
    for path in ("scripts/core/player_controller.gd", "scripts/modules/movement.gd", "scripts/modules/movement.json"):
        destination = tmp_path / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CORE / path, destination)
    shutil.copyfile(Path(__file__).with_suffix(".gd"), tmp_path / "smoke.gd")
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    result = subprocess.run(
        [
            GODOT,
            "--headless",
            "--path",
            str(tmp_path),
            "--fixed-fps",
            "60",
            "--quit-after",
            "500",
            "--script",
            "res://smoke.gd",
        ],
        env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "data")},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    assert "movement smoke passed" in result.stdout, result.stdout
