"""H44 inputs and measurements. Pure checks also used by the offline suite."""

import hashlib
import json
import math
import statistics
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

from backend.api.preview import GAME_MEDIA
from backend.core import paths
from backend.schemas.agent_schemas import GameIRV3
from backend.services.web_build import complete_bundle
from tests.generation import ir3_hybrid_loop_live as loop

FIXTURES = paths.REPO_ROOT / "tests/fixtures"
PROFILE = json.loads((FIXTURES / "web_budget_v3.json").read_bytes())
CASE = loop.CASES[0]
SCENES = ("lighthouse", "dense")
CACHES = ("cold", "warm")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dense_scene(ir: GameIRV3) -> GameIRV3:
    """H27 keeps its strict admission rules. Add load only to an independent test candidate."""
    data = ir.model_dump()
    shapes = {r["shape"]: r for r in json.loads((FIXTURES / "geometry_plan_v3.json").read_bytes())["asset_recipes"]}
    hero = shapes["character"]
    recipes = [hero]
    for entity in data["entities"]:
        owner = entity["entity_id"]
        if owner in loop.crew(CASE):
            asset = "rig_" + owner
            entity["components"]["asset_id"] = asset
            recipes.append(dict(hero, asset_id=asset, owner_id=owner, slot="npc"))
    # Two rows of non-overlapping 1.8 x 0.9 m tables outside the H27 route.
    for z in (-4.45, 4.45):
        for x in range(-8, 9, 2):
            name = f"table_{len(recipes)}"
            data["entities"].append({
                "entity_id": name, "zone_id": "cafe",
                "transform": {"position": {"x": x, "y": 0, "z": z}},
                "components": {"body": "static", "asset_id": name},
            })
            recipes.append(dict(shapes["table"], asset_id=name, owner_id=name))
    return GameIRV3.model_validate(dict(data, asset_recipes=recipes))


def archive_files(data: bytes, html: Path) -> dict[str, bytes]:
    """Only serve the owner's matching flat publication, directly from ZIP bytes."""
    if not complete_bundle(html, check_magic=True):
        raise ValueError("Incomplete publication")
    published = {
        file.name: file for file in html.parent.iterdir()
        if file.suffix in GAME_MEDIA and not file.name.startswith(".") and file.is_file() and not file.is_symlink()
    }
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.infolist()) != len(published) or set(archive.namelist()) != published.keys():
            raise ValueError("Unexpected ZIP members")
        files = {}
        for member in archive.infolist():
            file = published[member.filename]
            if member.file_size != file.stat().st_size:
                raise ValueError(f"ZIP size mismatch for {file.name}")
            files[file.name] = archive.read(member)
            if files[file.name] != file.read_bytes():
                raise ValueError(f"ZIP mismatch for {file.name}")
    return files


def distribution(values):
    assert values and all(0 < n < math.inf for n in values)
    return {
        "median": round(statistics.median(values), 3),
        "p95": sorted(values)[math.ceil(len(values) * 0.95) - 1],
        "max": max(values),
    }


def frame_times(trace):
    timestamps = [t for t, draws in trace["frames"] if draws > 0]
    assert len(timestamps) == len(trace["frames"]) >= 100
    return [(b - a) / 1000 for a, b in pairwise(timestamps)]


def summarize(trace, package):
    loop.check_web(CASE, trace)
    pid = package["project_id"]
    assert trace["project_id"] == pid and trace["zip_sha256"] == package["zip_sha256"]
    renderer = trace["renderer"]
    assert PROFILE["gpu"] in renderer["gpu"] and renderer["version"].startswith("WebGL 2.")
    assert trace["viewport"] == renderer["pixels"] == PROFILE["viewport"]
    assert trace["dpr"] == PROFILE["device_scale_factor"]
    assert any("Style3D: ink" in line for line in trace["renderer_log"])
    for ext in ("js", "wasm", "pck"):
        name = f"{pid}_web.{ext}"
        transferred, decoded = trace["transfer"][name]
        assert decoded == package["members"][name] > 0
        assert (transferred == 0) == (trace["cache"] == "warm"), trace["transfer"]

    # Camera is fixed over the entire 18 x 10 m courtyard at squad selection.
    # Count projected entity centres, excluding the non-rendering entry marker.
    positions = trace["samples"]["drag_three"]["positions"]
    visible = [key for key, (x, _, z) in positions.items()
               if key != "entry_0" and abs(x) <= 1.15 * 9 and abs(z) <= 1.15 * 9 * 9 / 16]
    assert set(loop.crew(CASE)) <= set(visible)
    times = frame_times(trace)
    expected = {}
    previous = "walk"
    for name, _, mode, *_ in loop.ORACLE["steps"]:
        if previous != mode:
            expected[name] = mode
            previous = mode
    peaks = {}
    for (name, mode), change in zip(expected.items(), trace["changes"], strict=True):
        assert change["mode"] == mode and change["latency_ms"] > 0
        start, end = change["start"], change["end"]
        assert 1 <= start <= end < len(times)
        # Include the frame spanning E and the next draw after the new H19 mode.
        peaks[name] = max(times[start - 1:end + 1])
    assert len(trace["rss_kib"]) > 10
    return {
        "frames": len(times), "frame_ms": distribution(times), "raf_ms": distribution(trace["raf_ms"]),
        "fps": round(1000 * len(times) / sum(times), 2), "first_control_ms": trace["first_control_ms"],
        "gap_ms": peaks, "transition_ms": max(peaks.values()),
        "input_to_mode_ms": max(c["latency_ms"] for c in trace["changes"]),
        "visible_rts": len(visible), "peak_draw_calls": max(d for _, d in trace["frames"]),
        "peak_rss_mib": round(max(trace["rss_kib"]) / 1024, 1),
    }


def score(package, cache, traces):
    count = PROFILE["warmups"] + PROFILE["measurements"]
    assert [t["index"] for t in traces] == list(range(count))
    assert cache in CACHES and all(t["cache"] == cache for t in traces)
    summaries = [summarize(t, package) for t in traces]
    runs = summaries[PROFILE["warmups"]:]
    failures = []
    for i, row in enumerate(runs, 1):
        values = {
            "zip_bytes": package["zip_bytes"], "frame_p95_ms": row["frame_ms"]["p95"],
            "first_control_ms": row["first_control_ms"], "transition_ms": row["transition_ms"],
        }
        for metric, value in values.items():
            if not 0 < value <= PROFILE["limits"][metric]:
                failures.append({"run": i, "metric": metric, "value": value})
    frames = [ms for trace in traces[PROFILE["warmups"]:] for ms in frame_times(trace)]
    return {
        "warmup": summaries[0], "runs": runs, "failures": failures,
        "frame_ms": distribution(frames), "fps": round(1000 * len(frames) / sum(frames), 2),
        "first_control_ms": distribution([row["first_control_ms"] for row in runs]),
        "transition_ms": distribution([v for row in runs for v in row["gap_ms"].values()]),
        "peak_rss_mib": max(row["peak_rss_mib"] for row in runs),
    }
