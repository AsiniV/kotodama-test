"""Phase 18 offline Web export contract. Only the Godot subprocess is faked."""
from configparser import ConfigParser
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from backend.core import paths
from backend.services.export_service import ExportConfig, GodotExportService


def test_template_web_preset():
    core = paths.REPO_ROOT / "godot_core"
    presets = ConfigParser(interpolation=None)
    presets.read(core / "export_presets.cfg")
    preset = next(section for section in presets.values() if section.get("name") == '"Web"')
    assert preset["platform"] == '"Web"'
    assert preset["export_filter"] == '"all_resources"'
    assert "*.json" in preset["include_filter"].strip('"').split(",")
    assert preset["export_path"] == '""'
    options = presets[preset.name + ".options"]
    assert not options.getboolean("variant/thread_support")
    rendering = (core / "project.godot").read_text().split("[rendering]\n")[1].split("\n[")[0]
    assert 'renderer/rendering_method.web="gl_compatibility"' in rendering.splitlines()


@pytest.fixture
def export_config(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    project = paths.godot_project_path("forest")
    project.mkdir(parents=True)
    (project / "project.godot").write_text("[application]\n")
    return ExportConfig(project_path=project, platform="web", preset_name="Web",
                        output_path=paths.project_exports("forest", 17) / "job-1" / "forest_web.html")


@pytest.mark.parametrize("outcome", ["release", "debug", "missing-wasm", "empty-pck", "failed-cli"])
async def test_worker_publishes_only_complete_builds(export_config, outcome, monkeypatch):
    config = export_config
    config.debug = outcome == "debug"
    mode = "--export-debug" if config.debug else "--export-release"
    source = config.project_path
    if config.debug:
        config.output_path = paths.exports_dir() / "existing" / "debug.html"
        config.output_path.parent.mkdir(parents=True)
    output = config.output_path
    calls = []

    async def launch(binary, *args, **kwargs):
        assert binary == "fake-godot"
        code, stdout = 0, b"4.3.stable"
        if args != ("--version",):
            headless, flag, directory, action, *rest = args
            assert (headless, flag) == ("--headless", "--path")
            staged = Path(directory)
            assert staged.is_relative_to(paths.exports_dir()) and staged != source
            assert (staged / "export_presets.cfg").is_file()  # Legacy project got the preset.
            calls.append(action)
            if action == "--import":
                (staged / ".godot").mkdir()
            else:
                assert (staged / ".godot").is_dir() and action == mode
                name, target = rest
                html = Path(target)
                assert name == "Web" and html.name == output.name
                assert html.is_relative_to(paths.exports_dir()) and not html.exists()
                for suffix in (".html", ".js", ".pck", ".wasm", ".png"):
                    if suffix == ".wasm" and outcome == "missing-wasm":
                        continue
                    data = b"" if suffix == ".pck" and outcome == "empty-pck" else b"exported"
                    html.with_suffix(suffix).write_bytes(data)
                if outcome == "failed-cli":
                    code, stdout = 1, b"template missing"
        return Mock(returncode=code, communicate=AsyncMock(return_value=(stdout, None)))

    monkeypatch.setattr("asyncio.create_subprocess_exec", launch)
    result = await GodotExportService("fake-godot").export_project(config)
    assert calls == ["--import", mode]
    assert {p.name for p in source.iterdir()} == {"project.godot"}
    if outcome in ("release", "debug"):
        assert result.success, result.error_message
        assert result.output_file == output and result.file_size_bytes == len(b"exported")
        assert {p.suffix for p in output.parent.iterdir()} == {".html", ".js", ".pck", ".wasm", ".png"}
    else:
        expected = {"missing-wasm": ".wasm", "empty-pck": ".pck", "failed-cli": "template missing"}
        assert not result.success and expected[outcome] in result.error_message
        assert not output.parent.exists()


async def test_worker_rejects_output_in_tracked_project(export_config, monkeypatch):
    worker = GodotExportService("fake-godot")
    monkeypatch.setattr(worker, "_get_godot_version", AsyncMock(return_value="4.3"))
    export_config.output_path = export_config.project_path / "build" / "index.html"
    result = await worker.export_project(export_config)
    assert not result.success and not export_config.output_path.parent.exists()
