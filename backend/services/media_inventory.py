"""Reconcile actual project files with local media checks before each publication boundary."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from backend.schemas.agent_schemas import (
    AssetManifestEntry,
    AssetRecipe,
    AudioRequest,
    GeneratedAsset,
    NaturalMaterials3D,
)
from backend.services import generated_policy, media_policy
from backend.services.animation_assets import check_atlas
from backend.services.generated_policy import ContentHoldError
from backend.services.godot_v3 import materials, module_manifest, rig
from backend.services.godot_v3.geometry import normalize
from backend.services.godot_v3.model_cache import read_bundle, read_file

PIN = ".kotodama-media-v1"
_SOURCE = {".gd", ".godot", ".tscn", ".gdshader", ".cfg", ".json", ".txt", ".md", ".uid", ".import"}
_MEDIA_DATA = {"data/audio.json", "data/player_animations.json", "data/materials_3d.json"}
_ATLAS = re.compile(r"player_(idle|walk|attack)\.png")


def _model(root: Path, file: Path) -> str:
    recipe = root / "data/asset_recipes" / f"{file.parent.name}.json"
    model = normalize(AssetRecipe.model_validate_json(read_file(recipe, 65536)))
    if file != root / model.glb_path:
        raise ContentHoldError()
    report, data = read_bundle(file.parent, model)
    if (report.get("asset_id"), report.get("owner_id")) != (model.recipe.asset_id, model.recipe.owner_id):
        raise ContentHoldError()
    return media_policy.sha(data)


def _textures(root: Path, metadata: dict[str, Any]) -> dict[str, str]:
    profile = NaturalMaterials3D.model_validate({k: v for k, v in metadata.items() if k != "models"})
    result = {}
    if profile.bake or profile.rocks:
        for name, expected in materials.tiles(profile).items():
            file = root / "data" / name
            if read_file(file, len(expected)) != expected:
                raise ContentHoldError()
            result[f"data/{name}"] = media_policy.sha(expected)
    return result


def _scene(file: Path, files: dict[str, Path]) -> None:
    scene = file.read_text(encoding="utf-8")
    if re.search(r'\[sub_resource\s+type="(?:Image|AudioStream|Animation|VideoStream)|PackedByteArray\s*\(', scene):
        raise ContentHoldError()
    formats: dict[str, str | tuple[str, ...]] = {
        "Texture2D": ".png", "AudioStream": (".ogg", ".wav"), "AnimationLibrary": ".tres",
    }
    for entry in re.findall(r"\[ext_resource\s+([^\]]+)\]", scene):
        fields = dict(re.findall(r'(\w+)="([^"]*)"', entry))
        kind = fields.get("type", "")
        if kind in formats:
            path = fields.get("path", "").removeprefix("res://")
            if path not in files or not path.endswith(formats[kind]):
                raise ContentHoldError()


def _inventory(root: Path, upload: bool) -> dict[str, str]:
    if root.resolve() != root or not root.is_dir():
        raise ContentHoldError()
    files = {}
    for file in root.rglob("*"):
        if file.is_symlink() or not (file.is_file() or file.is_dir()):
            raise ContentHoldError()
        if file.is_file():
            files[file.relative_to(root).as_posix()] = file

    records: dict[str, str] = {}
    frames_by_path: dict[str, int] = {}
    origin = "upload" if upload else "project"
    for name in _MEDIA_DATA & files.keys():
        data = read_file(files[name], 1024 * 1024)
        metadata = module_manifest.decode_object(data)
        generated_policy.check(metadata, final=True)
        records[name] = media_policy.sha(data)
        if name == "data/materials_3d.json":
            records.update(_textures(root, metadata))
        elif name == "data/player_animations.json":
            entry = AssetManifestEntry.model_validate(metadata)
            for clip in entry.clips.values():
                atlas = clip.atlas.removeprefix("res://")
                check_atlas(files[atlas], clip)
                frames_by_path[atlas] = clip.frame_count
        elif name == "data/audio.json":
            for request in metadata["audio_requests"]:
                if request.keys() - AudioRequest.model_fields.keys():
                    raise ContentHoldError()
                AudioRequest.model_validate(request)
    for name, file in files.items():
        if name == PIN and upload:
            raise ContentHoldError()
        if name in records or name == PIN:
            continue
        suffix = file.suffix.lower()
        if name.startswith(("assets/", "models/")):
            if name.startswith("assets/localization/") and suffix == ".json":
                continue
            if name.startswith("models/") and file.name == "report.json" and file.with_name("model.glb").is_file():
                records[name] = media_policy.sha(read_file(file, 4096))
                continue
        elif suffix in _SOURCE or name.endswith("/__init__.py") or name == ".gitignore":
            # Imported external resources are scanned separately. Inline binary media and
            # arbitrary animation tracks have no approved reader in this release.
            if suffix == ".tscn":
                _scene(file, files)
            continue
        elif (name == "fastlane/Fastfile" or suffix in {".xcworkspacedata", ".apk", ".ipa"}) and not upload:
            continue
        generated_policy.check({"resource": name})
        if suffix == ".glb" and not upload:
            records[name] = _model(root, file)
            recipe = f"data/asset_recipes/{file.parent.name}.json"
            records[recipe] = media_policy.sha(read_file(files[recipe], 65536))
            continue
        data = read_file(file, media_policy.MAX_BYTES)
        if name in media_policy.CATALOG and media_policy.sha(data) == media_policy.CATALOG[name]:
            if name == rig.LIBRARY:
                rig.check_library(root, "player")
            decision = media_policy.catalog(name, data)
        elif suffix == ".png":
            frames = frames_by_path.get(name, 4 if _ATLAS.fullmatch(file.name) else 1)
            decision = media_policy.image(data, origin, {"path": name}, frames)
        elif suffix in {".ogg", ".wav"}:
            decision = media_policy.audio(data, suffix, origin, {"path": name})
        else:
            raise ContentHoldError()
        records[name] = decision.sha256
    return records


def check_art(root: Path, assets: list[GeneratedAsset]) -> None:
    for asset in assets:
        generated_policy.check(asset, final=True)
        for name, digest in asset.media_sha256_v1.items():
            path = root / "assets" / name
            if (Path(name).name != name or path.resolve() != path or not path.is_file()
                    or media_policy.sha(path.read_bytes()) != digest):
                raise ContentHoldError()


def check(root: Path, *, seal: bool = False, expected: str | None = None, upload: bool = False) -> str:
    """Check all bytes, even on legacy sources without a pin. A pin can only restrict reuse.

    Seal only a freshly assembled candidate. The checkpoint separately remembers its
    fingerprint so deleting or replacing the pin cannot promote an altered playtest.
    """
    try:
        version = media_policy.version()
        records = _inventory(root, upload)
        content = json.dumps({"policy": version, "files": records}, sort_keys=True).encode()
        digest = media_policy.sha(content)
        if version != media_policy.version() or (expected is not None and digest != expected):
            raise ContentHoldError()
        pin = root / PIN
        if seal:
            with TemporaryDirectory(dir=root.parent) as temp:
                pending = Path(temp) / PIN
                pending.write_bytes(content)
                pending.replace(pin)
        elif pin.exists() and read_file(pin, 1024 * 1024) != content:
            raise ContentHoldError()
        return digest
    except Exception:
        raise ContentHoldError() from None


def web_image(path: Path) -> bytes:
    """Godot's Web profile emits only the three pinned loader images."""
    try:
        data = read_file(path, media_policy.MAX_BYTES)
        for suffix in (".apple-touch-icon.png", ".icon.png", ".png"):
            if path.name.endswith(suffix):
                media_policy.catalog("web/" + suffix, data)
                return data
    except Exception:
        raise ContentHoldError() from None
    raise ContentHoldError()
