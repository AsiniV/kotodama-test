"""Run explicitly with GODOT_HEADLESS_PATH set to a Godot 4 executable."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


GODOT = os.environ.get("GODOT_HEADLESS_PATH")
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not GODOT, reason="Set GODOT_HEADLESS_PATH to run the quest smoke")
def test_quest_runtime_in_headless_godot(tmp_path):
    shutil.copyfile(ROOT / "godot_core/scripts/modules/quest_runtime.gd", tmp_path / "quest_runtime.gd")
    shutil.copyfile(Path(__file__).with_suffix(".gd"), tmp_path / "smoke.gd")
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    data = tmp_path / "data/quests"
    fixtures = ROOT / "tests/fixtures"
    shutil.copytree(fixtures / "quests", data)
    golden = json.loads((fixtures / "golden_ir.json").read_bytes())
    (data / "golden.json").write_text(json.dumps({"quests": golden["quests"]}), encoding="utf-8")

    result = subprocess.run(
        [GODOT, "--headless", "--path", str(tmp_path), "--quit-after", "120", "--script", "res://smoke.gd"],
        env={**os.environ, "XDG_DATA_HOME": str(tmp_path / "user")},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20,
    )
    assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    assert "quest smoke passed" in result.stdout, result.stdout
