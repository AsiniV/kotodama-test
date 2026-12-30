"""Original joint angles for the rigid H30 hero. Only this builder writes Godot resources."""

import math
from pathlib import Path

from backend.services import media_policy
from backend.services.godot_v3.model_cache import read_file

LIBRARY = "models/player_clips.tres"

# One key per quarter. Local degrees, +Y up, -Z forward. All six joints are keyed
# even at rest so playing a new clip cannot inherit a previous limb's rotation.
# Root stays at the feet. Only H05 moves the CharacterBody3D, at up to 3 m/s.
JOINTS = ("Spine", "Head", "ArmL", "ArmR", "LegL", "LegR")
REST = (0, 0, 0, 0, 0, 0)
CLIPS = {
    # seconds, loop, poses (spine yaw, then head, shoulder and hip pitch)
    "idle": (2.0, True, (REST, (-4, -7, 6, -6, 0, 0), REST, (4, 6, -6, 6, 0, 0), REST)),
    "walk": (0.8, True, (REST, (-9, -4, 32, -32, -38, 38), REST, (9, -4, -32, 32, 38, -38), REST)),
    "attack": (0.6, False, (REST, (-30, 8, 24, 152, 0, 0), (35, 18, -30, 76, 0, 0), (14, 6, -12, 32, 0, 0), REST)),
    "work": (1.2, True, (REST, (0, 22, 70, 70, 0, 0), (0, 28, 38, 38, 0, 0), (0, 22, 70, 70, 0, 0), REST)),
}


def _animation(name: str) -> str:
    duration, loop, poses = CLIPS[name]
    rows = [
        f'[sub_resource type="Animation" id="{name}"]',
        f'resource_name = "{name}"',
        f"length = {duration}",
        f"loop_mode = {int(loop)}",
    ]
    for i, joint in enumerate(JOINTS):
        keys = []
        for step, pose in enumerate(poses):
            half = math.radians(pose[i]) / 2
            x, y = (0, math.sin(half)) if joint == "Spine" else (math.sin(half), 0)
            # Godot 4 rotation_3d stores time, transition and quaternion XYZW.
            keys.extend((duration * step / 4, 1, x, y, 0, math.cos(half)))
        rows.extend(
            (
                f'tracks/{i}/type = "rotation_3d"',
                f'tracks/{i}/path = NodePath("Skeleton3D:{joint}")',
                f'tracks/{i}/keys = PackedFloat32Array({", ".join(f"{n:.9g}" for n in keys)})',
            )
        )
    return "\n".join(rows)


def library() -> bytes:
    entries = ",\n".join(f'&"{name}": SubResource("{name}")' for name in CLIPS)
    resources = [
        f'[gd_resource type="AnimationLibrary" load_steps={len(CLIPS) + 1} format=3]',
        *map(_animation, CLIPS),
        f"[resource]\n_data = {{\n{entries}\n}}\n",
    ]
    return "\n\n".join(resources).encode()


def check_library(project: Path, owner: str) -> None:
    """Check the closed resource before dispatch, including on a GLB cache hit."""
    expected = library()
    label = f"{LIBRARY} for entity {owner}"
    try:
        actual = read_file(project / LIBRARY, len(expected) + 1024)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Missing or invalid {label}") from exc
    if actual != expected:
        for name in CLIPS:
            if f'&"{name}": SubResource("{name}")'.encode() not in actual:
                raise ValueError(f"Missing required clip {name} in {label}")
            if _animation(name).encode() not in actual:
                raise ValueError(f"Invalid tracks for clip {name} in {label}")
        raise ValueError(f"Unexpected animation data in {label}")
    media_policy.catalog(LIBRARY, actual)
