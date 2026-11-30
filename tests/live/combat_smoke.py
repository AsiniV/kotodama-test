"""Run explicitly with GODOT_HEADLESS_PATH pointing to a Godot 4 executable."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


GODOT = os.environ.get("GODOT_HEADLESS_PATH")
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not GODOT, reason="Set GODOT_HEADLESS_PATH to run the combat smoke")
def test_combat_in_headless_godot(tmp_path):
    for path in ("scripts/core/player_controller.gd", "scripts/modules/movement.gd", "scripts/modules/combat.gd"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "godot_core" / path, target)
    shutil.copyfile(ROOT / "tests/fixtures/golden_ir.json", tmp_path / "golden.json")
    shutil.copyfile(Path(__file__).with_suffix(".gd"), tmp_path / "smoke.gd")
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    result = subprocess.run(
        [GODOT, "--headless", "--path", str(tmp_path), "--fixed-fps", "60",
         "--quit-after", "400", "--script", "res://smoke.gd"],
        env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20,
    )
    assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    assert "combat smoke passed" in result.stdout, result.stdout
