"""Opt-in smoke for the dialogue scene. Run this file explicitly with pytest."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


GODOT = os.environ.get("GODOT_HEADLESS_PATH")
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not GODOT, reason="Set GODOT_HEADLESS_PATH to run the dialogue smoke")
def test_dialogue_scene_in_headless_godot(tmp_path):
    for path in ("scripts/modules/dialogue_runtime.gd", "scenes/modules/dialogue_ui.tscn"):
        destination = tmp_path / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "godot_core" / path, destination)
    fixtures = ROOT / "tests/fixtures"
    dialogues = tmp_path / "data/dialogues"
    shutil.copytree(fixtures / "dialogues", dialogues)
    golden = json.loads((fixtures / "golden_ir.json").read_text(encoding="utf-8"))
    (dialogues / "golden.json").write_text(json.dumps({"dialogues": golden["dialogues"]}), encoding="utf-8")
    shutil.copyfile(Path(__file__).with_suffix(".gd"), tmp_path / "smoke.gd")
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    result = subprocess.run(
        [GODOT, "--headless", "--path", str(tmp_path), "--quit-after", "120", "--script", "res://smoke.gd"],
        env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20,
    )
    assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    assert "dialogue smoke passed" in result.stdout, result.stdout
