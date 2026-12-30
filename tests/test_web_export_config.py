"""Phase 18 offline Web export contract. Only the Godot subprocess is faked."""
from configparser import ConfigParser
from pathlib import Path

import pytest

from backend.core import paths
from backend.services import media_policy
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
    # The scripted Godot CLI emits this exact placeholder for its loader splash.
    monkeypatch.setitem(media_policy.CATALOG, "web/.png", media_policy.sha(b"exported"))
    project = paths.godot_project_path("forest")
    project.mkdir(parents=True)
    (project / "project.godot").write_text("[application]\n")
    from tests.conftest import fixture_review
    fixture_review(project)
    return ExportConfig(project_path=project, platform="web", preset_name="Web",
                        output_path=paths.project_exports("forest", 17) / "job-1" / "forest_web.html")


@pytest.mark.parametrize("outcome", ["release", "debug", "missing-wasm", "empty-pck", "failed-cli"])
async def test_worker_publishes_only_complete_builds(export_config, outcome, worker_socket):
    config = export_config
    config.debug = outcome == "debug"
    mode = "--export-debug" if config.debug else "--export-release"
    source = config.project_path
    if config.debug:
        config.output_path = paths.exports_dir() / "existing" / "debug.html"
        config.output_path.parent.mkdir(parents=True)
    output = config.output_path
    calls = []

    async def launch(command, staged, env, log):
        binary, headless, flag, directory, action, *rest = command
        assert binary == "/usr/local/bin/godot"
        assert (headless, flag) == ("--headless", "--path")
        assert staged == Path(directory) and not staged.is_relative_to(paths.exports_dir()) and staged != source
        assert (staged / "export_presets.cfg").is_file()  # Legacy project got the preset.
        calls.append(action)
        log.touch()
        if action == "--import":
            (staged / ".godot").mkdir()
        else:
            assert (staged / ".godot").is_dir() and action == mode
            name, target = rest
            html = Path(target)
            assert name == "Web" and html.name == output.name
            assert html.parent == staged.parent / "output" and not html.exists()
            for suffix in (".html", ".js", ".pck", ".wasm", ".png"):
                if suffix == ".wasm" and outcome == "missing-wasm":
                    continue
                data = b"" if suffix == ".pck" and outcome == "empty-pck" else {".pck": b"GDPC", ".wasm": b"\0asm"}.get(suffix, b"exported")
                html.with_suffix(suffix).write_bytes(data)
            if outcome == "failed-cli":
                log.write_bytes(b"template missing")
                return 1
        return 0

    worker_socket.side_effect = launch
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


async def test_worker_rejects_output_in_tracked_project(export_config, worker_socket):
    worker = GodotExportService("fake-godot")
    export_config.output_path = export_config.project_path / "build" / "index.html"
    result = await worker.export_project(export_config)
    assert not result.success and not export_config.output_path.parent.exists()
    worker_socket.assert_not_awaited()
