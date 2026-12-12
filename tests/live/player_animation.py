"""Capture rendered poses from the real game under Xvfb. Run via make test-player-animation-live."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project

GODOT = (shutil.which(os.environ["GODOT_HEADLESS_PATH"]) if "GODOT_HEADLESS_PATH" in os.environ
         else shutil.which("godot") or shutil.which("godot4"))


@pytest.mark.skipif(not GODOT, reason="Player animation playback requires Godot 4.3+")
@pytest.mark.skipif(not all(shutil.which(x) for x in ("Xvfb", "xvfb-run", "xauth")),
                    reason="Rendered player sequences require Xvfb, xvfb-run and xauth")
def test_player_animation(player_animation_ir):
    project = Path(integrate_godot_project("animation", player_animation_ir))
    shutil.copyfile(Path(__file__).with_suffix(".gd"), project / "observe.gd")
    for args in (
        [GODOT, "--headless", "--import"],
        ["xvfb-run", "-a", GODOT, "--display-driver", "x11", "--rendering-method", "gl_compatibility",
         "--audio-driver", "Dummy", "--resolution", "960x540", "--fixed-fps", "60",
         "--quit-after", "360", "--script", "res://observe.gd"],
    ):
        result = subprocess.run([*args, "--path", str(project)], text=True, timeout=60,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env={**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1"})
        assert result.returncode == 0 and "ERROR:" not in result.stdout, result.stdout
    print(result.stdout)
    assert "second attack returned to walk, release returned to idle" in result.stdout
    samples = re.findall(r"tick=(\d+) clip=(\w+) frame=(\d+)", result.stdout)
    poses = [(name, int(frame)) for _, name, frame in samples]
    for name, ticks in (("idle", 60), ("walk", 30)):
        i = poses.index((name, 0))
        assert poses[i:i + 5] == [(name, frame) for frame in (0, 1, 2, 3, 0)]
        assert abs(int(samples[i + 4][0]) - int(samples[i][0]) - ticks) <= 1
    assert poses[0] == ("idle", 0)
    starts = [i for i, pose in enumerate(poses) if pose == ("attack", 0)]
    assert len(starts) == 2
    for i, resume in zip(starts, ("idle", "walk"), strict=True):
        assert poses[i:i + 5] == [("attack", j) for j in range(4)] + [(resume, 0)]
        assert 23 <= int(samples[i + 4][0]) - int(samples[i][0]) <= 25

    # Compare the centered viewport pixels with each corresponding source pose.
    # A scrolling camera or a changing frame number alone cannot pass this check.
    artifacts = Path(os.getenv("PLAYER_ANIMATION_ARTIFACTS", paths.REPO_ROOT / "workspace/player-animation"))
    artifacts.mkdir(parents=True, exist_ok=True)
    evidence = [result.stdout]
    for name in ("idle", "walk", "attack"):
        with Image.open(project / f"assets/player_{name}.png") as atlas:
            strip = Image.new("RGB", atlas.size)
            for i in range(4):
                with Image.open(project / f"{name}-{i}.png") as shot:
                    strip.paste(shot, (i * 48, 0))
            strip.save(artifacts / f"{name}.png")
            expected = Image.new("RGB", atlas.size, strip.getpixel((0, 0)))
            expected.paste(atlas, mask=atlas.getchannel("A"))
            error = max(high for _, high in ImageChops.difference(expected, strip).getextrema())
            assert error <= 3, (name, error)
            assert len({strip.crop((48 * i, 0, 48 * (i + 1), 48)).tobytes() for i in range(4)}) == 4
            evidence.append(f"{name}.png  4 distinct viewport poses  max RGB error vs atlas = {error}/255")
    (artifacts / "playback.log").write_text("\n".join(evidence) + "\n")
    print("Viewport strips and trace:", artifacts)
