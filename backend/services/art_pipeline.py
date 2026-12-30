"""Generate project art through ComfyUI and publish the resulting slot PNGs."""

import asyncio
import json
import logging
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Optional
from uuid import uuid4

import httpx
from PIL import Image

from backend.agents.art_director import ArtDirectorAgent, get_art_director_agent
from backend.core import paths
from backend.core.config import get_settings
from backend.db.generation import media_prefix
from backend.schemas.agent_schemas import (
    AnimationClip, ArchitecturePlan, ArtDirectorInput, AssetPrompt, AssetPromptsOutput,
    GeneratedAsset, PlayerAnimation,
)
from backend.services import generated_policy, media_policy
from backend.services.animation_assets import check_atlas
from backend.services.minio_service import get_minio_service

logger = logging.getLogger("kotodama.services.art_pipeline")
_WORKFLOW = Path(__file__).with_name("comfyui_workflow.json")
_POSES = Path(__file__).with_name("player_poses")
_FPS: dict[PlayerAnimation, int] = {"idle": 4, "walk": 8, "attack": 10}
_JOB_TIMEOUT = 300.0


async def _guide_player(client: httpx.AsyncClient, workflow: dict, name: PlayerAnimation) -> None:
    """Use the same costume, palette and silhouette guides across the three actions."""
    guide = (_POSES / f"{name}.png").read_bytes()
    media_policy.guide(name, guide)
    response = await client.post("upload/image", files={"image": (f"kotodama_{name}.png", guide, "image/png")})
    filename = response.raise_for_status().json()["name"]
    generated_policy.check({"reference": filename})
    # Replace EmptyLatentImage with img2img. Work at 4x, then restore the exact
    # pixel silhouettes using LoadImage's inverted alpha mask after VAE decoding.
    workflow["10"] = {"class_type": "LoadImage", "inputs": {"image": filename}}
    workflow["11"] = {"class_type": "ImageScaleBy", "inputs": {
        "image": ["10", 0], "upscale_method": "nearest-exact", "scale_by": 4,
    }}
    workflow["5"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["11", 0], "vae": ["4", 2]}}
    workflow["3"]["inputs"]["denoise"] = 0.26
    workflow["12"] = {"class_type": "ImageScaleBy", "inputs": {
        "image": ["8", 0], "upscale_method": "area", "scale_by": 0.25,
    }}
    workflow["13"] = {"class_type": "JoinImageWithAlpha", "inputs": {"image": ["12", 0], "alpha": ["10", 1]}}
    workflow["9"]["inputs"]["images"] = ["13", 0]


async def _render_png(
    client: httpx.AsyncClient, prompt: AssetPrompt, dest: Path, seed: int,
    animation: PlayerAnimation | None = None,
) -> None:
    """Download the SaveImage output into a temporary file for validation."""
    settings = get_settings()
    workflow = json.loads(_WORKFLOW.read_text(encoding="utf-8"))
    workflow["4"]["inputs"]["ckpt_name"] = settings.stable_diffusion_checkpoint
    workflow["5"]["inputs"].update(width=prompt.width, height=prompt.height)
    workflow["6"]["inputs"]["text"] = prompt.prompt
    workflow["7"]["inputs"]["text"] = prompt.negative_prompt
    workflow["3"]["inputs"].update(seed=seed, steps=settings.sd_default_steps)
    workflow["9"]["inputs"]["filename_prefix"] = f"kotodama/{dest.stem}"

    async with asyncio.timeout(_JOB_TIMEOUT):
        if animation:
            await _guide_player(client, workflow, animation)
        response = await client.post("prompt", json={"prompt": workflow})
        prompt_id = response.raise_for_status().json()["prompt_id"]
        while True:
            response = await client.get(f"history/{prompt_id}")
            job = response.raise_for_status().json().get(prompt_id)
            if job is not None:
                if job.get("status", {}).get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI execution failed for {prompt_id}")
                images = job.get("outputs", {}).get("9", {}).get("images", [])
                if not images:
                    raise ValueError(f"ComfyUI returned no SaveImage output for {prompt_id}")
                image = images[0]
                generated_policy.check(image)
                response = await client.get("view", params={
                    "filename": image["filename"], "subfolder": image.get("subfolder", ""),
                    "type": image.get("type", "output"),
                })
                dest.write_bytes(response.raise_for_status().content)
                break
            await asyncio.sleep(1)

    with Image.open(dest, formats=["PNG"]) as image:
        image.verify()


async def _render_slot(
    client: httpx.AsyncClient, prompt: AssetPrompt, dest: Path, seed: int,
) -> tuple[tuple[int, int], dict[PlayerAnimation, AnimationClip]]:
    """Publish only complete clips. Fall back to the original single render if all fail."""
    clips = {}
    if dest.resolve() != dest.absolute():
        raise generated_policy.ContentHoldError()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp_dir:
        pending = Path(temp_dir) / dest.name
        for name, fps in _FPS.items():  # prefer idle for the legacy PNG
            if name not in prompt.animations:
                continue
            atlas = Path(temp_dir) / f"player_{name}.png"
            clip = AnimationClip(atlas=f"res://assets/{atlas.name}", frame_width=48, frame_height=48,
                                 frame_count=4, fps=fps, loop=name != "attack")
            try:
                await _render_png(client, prompt, atlas, seed, name)
                check_atlas(atlas, clip, guide=_POSES / f"{name}.png")
                media_policy.image(atlas.read_bytes(), "comfyui", prompt.model_dump(mode="json"), clip.frame_count)
                if not clips:
                    with Image.open(atlas) as image:
                        image.crop((0, 0, clip.frame_width, clip.frame_height)).save(pending)
                clips[name] = clip
            except generated_policy.ContentHoldError:
                raise
            except Exception as exc:
                logger.warning("Omitting incomplete player clip %s: %s", name, exc)
        if not clips:
            await _render_png(client, prompt, pending, seed)
        with Image.open(pending) as image:
            image.load()
            dimensions = image.size
        media_policy.image(pending.read_bytes(), "comfyui", prompt.model_dump(mode="json"))
        for clip in clips.values():
            filename = Path(clip.atlas).name
            (Path(temp_dir) / filename).replace(dest.parent / filename)
        pending.replace(dest)
    return dimensions, clips


class ArtPipelineService:
    def __init__(self):
        self.art_director = get_art_director_agent()
        self.minio = get_minio_service()

    async def plan_project_assets(
        self, architecture_plan: ArchitecturePlan, lore_context: str | None = None, art_style: str = "pixel-art",
    ) -> list[AssetPrompt]:
        """Resolve the requested slots without opening a renderer or writing media."""
        valid, errors = self.validate_asset_slots(architecture_plan.asset_slots_needed)
        if not valid:
            raise ValueError(", ".join(errors))
        output = await self.art_director.execute(ArtDirectorInput(
            architecture_plan=architecture_plan, lore_context=lore_context, art_style=art_style,
        ))
        generated_policy.check(output)
        return output.prompts

    async def generate_project_assets(
        self,
        architecture_plan: ArchitecturePlan,
        lore_context: Optional[str] = None,
        art_style: str = "pixel-art",
        project_id: Optional[str] = None,
        workspace_path: Path | None = None,
        prompts: list[AssetPrompt] | None = None,
    ) -> AssetPromptsOutput:
        slots = architecture_plan.asset_slots_needed
        valid, errors = self.validate_asset_slots(slots)
        if not valid:
            raise ValueError(", ".join(errors))
        workspace_id = project_id if project_id is not None else uuid4().hex
        if not workspace_id or Path(workspace_id).name != workspace_id or workspace_id == "..":
            raise ValueError("Invalid project ID")

        if prompts is None:
            prompts = await self.plan_project_assets(architecture_plan, lore_context, art_style)
        generated_policy.check(architecture_plan, prompts, final=True)
        output = AssetPromptsOutput(prompts=prompts, assets=[])
        prompt_slots = [prompt.slot for prompt in output.prompts]
        valid, errors = self.validate_asset_slots(prompt_slots)
        if not valid or set(prompt_slots).difference(slots):
            raise ValueError(", ".join(errors) or "Art Director returned an unrequested slot")

        # Only a successfully rendered PNG may appear in the generated asset list.
        assets_dir = (workspace_path / paths.GODOT_PROJECT_DIR_NAME / "assets"
                      if workspace_path else paths.project_assets_path(workspace_id))
        async with httpx.AsyncClient(base_url=str(get_settings().comfyui_url), timeout=_JOB_TIMEOUT) as client:
            for prompt in output.prompts:
                filename = f"{prompt.slot}.png"
                dest = assets_dir / filename
                try:
                    seed = secrets.randbits(63)
                    dimensions, clips = await _render_slot(client, prompt, dest, seed)
                except generated_policy.ContentHoldError:
                    raise
                except Exception as exc:
                    logger.warning("Failed to render ComfyUI slot %s: %s", prompt.slot, exc)
                    continue

                path = f"assets/{filename}" if project_id is not None else str(dest)
                hashes = {}
                for file in [dest, *(assets_dir / Path(clip.atlas).name for clip in clips.values())]:
                    decision = media_policy.image(file.read_bytes(), "comfyui", prompt.model_dump(mode="json"),
                                                  1 if file == dest else 4)
                    hashes[file.name] = decision.sha256
                    try:
                        uri = await self.minio.upload_asset(file, f"assets/{media_prefix(workspace_id)}/{file.name}")
                        if file == dest and uri.startswith("minio://"):
                            path = uri
                    except generated_policy.ContentHoldError:
                        raise
                    except Exception as exc:
                        logger.warning("Keeping local %s after MinIO upload failed: %s", file, exc)
                output.assets.append(GeneratedAsset(
                    slot=prompt.slot, path=path, clips=clips, provider="local", seed=seed,
                    asset_type="sprite" if prompt.slot in ("player", "enemy", "npc", "item") else "texture",
                    tags=[prompt.style], dimensions=dimensions, used_in=[], prompt_used=prompt.prompt,
                    generated_at=datetime.now(UTC), media_sha256_v1=hashes,
                ))
        return output

    async def _prepare_png(
        self, location: str, dest: Path, workspace_id: str, clip: AnimationClip | None, expected: str | None,
    ) -> None:
        """Reuse project files or validate a standalone copy/download before replacing them."""
        key = location
        if location.startswith("minio://"):
            key = location.removeprefix("minio://").split("/", 1)[-1]

        def review(file: Path) -> None:
            if file.resolve() != file or file.stat().st_nlink != 1:
                raise generated_policy.ContentHoldError()
            decision = media_policy.image(file.read_bytes(), "storage", {"key": key}, clip.frame_count if clip else 1)
            if expected is not None and decision.sha256 != expected:
                raise generated_policy.ContentHoldError()

        if dest.is_file() and key in (f"assets/{dest.name}", f"assets/{workspace_id}/{dest.name}"):
            review(dest)
            if clip:
                check_atlas(dest, clip)
            return

        with TemporaryDirectory(dir=dest.parent) as temp_dir:
            pending = Path(temp_dir) / dest.name
            source = Path(location)
            if source.is_absolute():
                if source != source.resolve(strict=True):
                    raise generated_policy.ContentHoldError()
                relative = source.relative_to(paths.workspace_root())
                if source != paths.project_assets_path(relative.parts[0]) / dest.name:
                    raise ValueError(f"Unexpected local asset path: {source}")
                shutil.copyfile(source, pending)
            else:
                await self.minio.download_asset(key, pending)
            review(pending)
            if clip:
                check_atlas(pending, clip)
            pending.replace(dest)

    async def download_assets_for_project(
        self, assets: list[GeneratedAsset], workspace_path: Path,
    ) -> list[Path]:
        """Slot PNGs and their atlases are siblings in both the workspace and MinIO."""
        assets_dir = workspace_path / paths.GODOT_PROJECT_DIR_NAME / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        downloaded_paths = []
        for asset in assets:
            generated_policy.check(asset, final=True)
            files = {f"{asset.slot}.png": None, **{Path(c.atlas).name: c for c in asset.clips.values()}}
            if asset.media_sha256_v1 and files.keys() != asset.media_sha256_v1.keys():
                raise generated_policy.ContentHoldError()
            for filename, clip in files.items():
                dest = assets_dir / filename
                location = asset.path if clip is None else f"{asset.path.rsplit('/', 1)[0]}/{filename}"
                try:
                    await self._prepare_png(
                        location, dest, workspace_path.name, clip, asset.media_sha256_v1.get(filename),
                    )
                    downloaded_paths.append(dest)
                except generated_policy.ContentHoldError:
                    raise
                except Exception as exc:
                    logger.error("Failed to prepare %s: %s", filename, exc)
        return downloaded_paths

    async def get_asset_paths_for_coder(
        self, assets: list[GeneratedAsset], workspace_path: Path,
    ) -> list[str]:
        """Return local paths relative to godot_project after materializing each PNG."""
        downloaded = await self.download_assets_for_project(assets, workspace_path)
        return [f"assets/{path.name}" for path in downloaded]

    def validate_asset_slots(self, asset_slots: list[str]) -> tuple[bool, list[str]]:
        """
        Validate that requested asset slots are from the closed vocabulary.
        
        Args:
            asset_slots: List of requested slot names
            
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        valid_slots = ArtDirectorAgent.VALID_SLOTS
        errors = []
        
        for slot in asset_slots:
            if slot not in valid_slots:
                errors.append(f"Invalid asset slot '{slot}'. Must be one of: {valid_slots}")
        
        # Check for duplicates
        if len(asset_slots) != len(set(asset_slots)):
            duplicates = [slot for slot in asset_slots if asset_slots.count(slot) > 1]
            errors.append(f"Duplicate asset slots not allowed: {set(duplicates)}")
        
        is_valid = len(errors) == 0
        return is_valid, errors


# Singleton instance
_art_pipeline_service: Optional[ArtPipelineService] = None


def get_art_pipeline_service() -> ArtPipelineService:
    """Get or create ArtPipelineService singleton."""
    global _art_pipeline_service
    if _art_pipeline_service is None:
        _art_pipeline_service = ArtPipelineService()
    return _art_pipeline_service
