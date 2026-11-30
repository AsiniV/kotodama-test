"""Run explicitly with GODOT_HEADLESS_PATH set to a Godot 4 executable."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


GODOT = os.environ.get("GODOT_HEADLESS_PATH")
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not GODOT, reason="Set GODOT_HEADLESS_PATH to run the interactable smoke")
def test_interactable_in_headless_godot(tmp_path):
    for path in (
        "scripts/modules/interactable.gd", "scripts/modules/dialogue_runtime.gd",
        "scripts/modules/quest_runtime.gd", "scenes/modules/dialogue_ui.tscn",
    ):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "godot_core" / path, target)
    golden = ROOT / "tests/fixtures/golden_ir.json"
    shutil.copyfile(golden, tmp_path / "golden.json")
    ir = json.loads(golden.read_bytes())
    for section in ("dialogues", "quests"):
        directory = tmp_path / "data" / section
        directory.mkdir(parents=True)
        (directory / "golden.json").write_text(json.dumps({section: ir[section]}), encoding="utf-8")
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    shutil.copyfile(Path(__file__).with_suffix(".gd"), tmp_path / "smoke.gd")

    result = subprocess.run(
        [GODOT, "--headless", "--path", str(tmp_path), "--fixed-fps", "60",
         "--quit-after", "180", "--script", "res://smoke.gd"],
        env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20,
    )
    assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    assert "interactable smoke passed" in result.stdout, result.stdout
