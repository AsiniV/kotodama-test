"""Explicit headless Web export of the integrated Forest Lantern fixture."""
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from backend.core import paths
from backend.services.export_service import ExportConfig, GodotExportService


GODOT = shutil.which(os.environ.get("GODOT_HEADLESS_PATH", ""))


@pytest.mark.skipif(GODOT is None, reason="Set GODOT_HEADLESS_PATH to Godot 4.3+ with matching Web templates")
async def test_golden_web_export(golden_game, monkeypatch):
    _, project, _ = golden_game
    # Keep the generated input in pytest's temp dir and retain the bundle for inspection.
    workspace = Path(os.environ.get("WORKSPACE_ROOT", paths.REPO_ROOT / "workspace")).resolve()
    monkeypatch.setattr(paths, "workspace_root", lambda: workspace)
    output = paths.project_exports(project.parent.name, None) / str(uuid4()) / "index.html"
    config = ExportConfig(project_path=project, output_path=output, preset_name="Web", platform="web")
    result = await GodotExportService(GODOT).export_project(config)
    assert result.success, result.error_message
    assert result.output_file == output
    html = output.read_text(encoding="utf-8")
    assert "<html" in html.lower() and "GODOT_THREADS_ENABLED = false" in html
    for suffix, magic in [(".wasm", b"\x00asm"), (".pck", b"GDPC")]:
        with output.with_suffix(suffix).open("rb") as artifact:
            assert artifact.read(4) == magic
    assert not (project / ".godot").exists()
    print(f"Godot {result.godot_version} Web export: {output}")
