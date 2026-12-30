"""Explicit headless Web export of the integrated Forest Lantern fixture."""
import os
from pathlib import Path
from uuid import uuid4

import pytest

from backend.core import paths
from backend.services.release_policy import review
from backend.core.config import get_settings
from backend.services.export_service import ExportConfig, GodotExportService


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running Compose worker")
async def test_golden_web_export(golden_game, monkeypatch):
    ir, project, _ = golden_game
    # Keep the generated input in pytest's temp dir and retain the bundle for inspection.
    workspace = Path(os.environ.get("WORKSPACE_ROOT", paths.REPO_ROOT / "workspace")).resolve()
    monkeypatch.setattr(paths, "workspace_root", lambda: workspace)
    output = paths.project_exports(project.parent.name, None) / str(uuid4()) / "index.html"
    config = ExportConfig(project_path=project, output_path=output, preset_name="Web", platform="web")
    await review(project, ir)
    result = await GodotExportService().export_project(config)
    assert result.success, result.error_message
    assert result.output_file == output
    html = output.read_text(encoding="utf-8")
    assert "<html" in html.lower() and "GODOT_THREADS_ENABLED = false" in html
    for suffix, magic in [(".wasm", b"\x00asm"), (".pck", b"GDPC")]:
        with output.with_suffix(suffix).open("rb") as artifact:
            assert artifact.read(4) == magic
    assert not (project / ".godot").exists()
    print(f"Godot {result.godot_version} Web export: {output}")


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running Compose worker")
async def test_media_recheck_before_and_after_web_export(golden_game):
    from PIL import Image

    from backend.services import media_inventory
    from backend.services.generated_policy import ContentHoldError

    ir, project, _ = golden_game
    media_inventory.check(project, seal=True)
    file = project / "assets/sprites/player.png"
    before = file.read_bytes()
    output = paths.project_exports(project.parent.name, None) / str(uuid4()) / "index.html"
    config = ExportConfig(project_path=project, output_path=output, preset_name="Web", platform="web")
    service = GodotExportService()
    Image.new("RGB", (16, 16), "blue").save(file)
    held = await service.export_project(config)
    assert not held.success and "STANDARD_ONLY" in held.error_message and not output.exists()
    file.write_bytes(before)
    await review(project, ir)
    result = await service.export_project(config)
    assert result.success, result.error_message
    for suffix in (".png", ".icon.png", ".apple-touch-icon.png"):
        image = output.with_suffix(suffix)
        assert media_inventory.web_image(image) == image.read_bytes()
        Image.new("RGB", (16, 16), "blue").save(image)
        with pytest.raises(ContentHoldError):
            media_inventory.web_image(image)


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running isolated X11 worker")
async def test_release_combination(golden_game):
    from backend.services import media_inventory, release_policy
    from tests.generation.test_media_policy import png

    ir, project, _ = golden_game
    actor = project / "assets/sprites/actor.png"
    camera = project / "assets/sprites/camera.png"
    actor.write_bytes(png(label="[TEST_POSE]"))
    await review(project, ir)
    actor.unlink()
    camera.write_bytes(png("green", label="[TEST_VIEW]"))
    await review(project, ir)
    actor.write_bytes(png(label="[TEST_POSE]"))
    media_inventory.check(project)
    with pytest.raises(release_policy.ContentHoldError):
        await review(project, ir)
    with pytest.raises(release_policy.ContentHoldError):
        release_policy.require_source(project)
    output = paths.exports_dir() / "held" / "game.html"
    config = ExportConfig(project_path=project, output_path=output, preset_name="Web", platform="web")
    assert not (await GodotExportService().export_project(config)).success
    assert actor.exists() and camera.exists() and not output.exists()
