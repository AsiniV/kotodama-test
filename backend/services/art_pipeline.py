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
from backend.schemas.agent_schemas import (
    ArchitecturePlan, ArtDirectorInput, AssetPrompt, AssetPromptsOutput, GeneratedAsset,
)
from backend.services.minio_service import get_minio_service

logger = logging.getLogger("kotodama.services.art_pipeline")
_WORKFLOW = Path(__file__).with_name("comfyui_workflow.json")
_JOB_TIMEOUT = 300.0


async def _render_png(client: httpx.AsyncClient, prompt: AssetPrompt, dest: Path) -> tuple[int, int]:
    """Submit one API-format graph and fetch its SaveImage output before the deadline."""
    settings = get_settings()
    workflow = json.loads(_WORKFLOW.read_text(encoding="utf-8"))
    workflow["4"]["inputs"]["ckpt_name"] = settings.stable_diffusion_checkpoint
    workflow["5"]["inputs"].update(width=prompt.width, height=prompt.height)
    workflow["6"]["inputs"]["text"] = prompt.prompt
    workflow["7"]["inputs"]["text"] = prompt.negative_prompt
    workflow["3"]["inputs"].update(seed=secrets.randbits(63), steps=settings.sd_default_steps)
    workflow["9"]["inputs"]["filename_prefix"] = f"kotodama/{prompt.slot}"

    async with asyncio.timeout(_JOB_TIMEOUT):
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
                response = await client.get("view", params={
                    "filename": image["filename"], "subfolder": image.get("subfolder", ""),
                    "type": image.get("type", "output"),
                })
                png = response.raise_for_status().content
                break
            await asyncio.sleep(1)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp_dir:
        pending = Path(temp_dir) / dest.name
        pending.write_bytes(png)
        with Image.open(pending, formats=["PNG"]) as image:
            dimensions = image.size
            image.verify()
        pending.replace(dest)
    return dimensions


class ArtPipelineService:
    def __init__(self):
        self.art_director = get_art_director_agent()
        self.minio = get_minio_service()

    async def generate_project_assets(
        self,
        architecture_plan: ArchitecturePlan,
        lore_context: Optional[str] = None,
        art_style: str = "pixel-art",
        project_id: Optional[str] = None,
    ) -> AssetPromptsOutput:
        slots = architecture_plan.asset_slots_needed
        valid, errors = self.validate_asset_slots(slots)
        if not valid:
            raise ValueError(", ".join(errors))
        workspace_id = project_id if project_id is not None else uuid4().hex
        if not workspace_id or Path(workspace_id).name != workspace_id or workspace_id == "..":
            raise ValueError("Invalid project ID")

        output = await self.art_director.execute(ArtDirectorInput(
            architecture_plan=architecture_plan, lore_context=lore_context, art_style=art_style,
        ))
        prompt_slots = [prompt.slot for prompt in output.prompts]
        valid, errors = self.validate_asset_slots(prompt_slots)
        if not valid or set(prompt_slots).difference(slots):
            raise ValueError(", ".join(errors) or "Art Director returned an unrequested slot")

        # Only a successfully rendered PNG may appear in the generated asset list.
        output.assets = []
        assets_dir = paths.project_assets_path(workspace_id)
        async with httpx.AsyncClient(base_url=str(get_settings().comfyui_url), timeout=_JOB_TIMEOUT) as client:
            for prompt in output.prompts:
                filename = f"{prompt.slot}.png"
                dest = assets_dir / filename
                try:
                    dimensions = await _render_png(client, prompt, dest)
                except Exception as exc:
                    logger.warning("Failed to render ComfyUI slot %s: %s", prompt.slot, exc)
                    continue

                path = f"assets/{filename}" if project_id is not None else str(dest)
                try:
                    uri = await self.minio.upload_asset(dest, f"assets/{workspace_id}/{filename}")
                    if uri.startswith("minio://"):
                        path = uri
                except Exception as exc:
                    logger.warning("Keeping local %s after MinIO upload failed: %s", dest, exc)
                output.assets.append(GeneratedAsset(
                    slot=prompt.slot, path=path, provider="local",
                    asset_type="sprite" if prompt.slot in ("player", "enemy", "npc", "item") else "texture",
                    tags=[prompt.style], dimensions=dimensions, used_in=[], prompt_used=prompt.prompt,
                    generated_at=datetime.now(UTC),
                ))
        return output

    async def download_assets_for_project(
        self,
        assets: list[GeneratedAsset],
        workspace_path: Path
    ) -> list[Path]:
        """
        Download assets from MinIO to workspace.
        
        Args:
            assets: List of GeneratedAsset metadata
            workspace_path: Path to project workspace
            
        Returns:
            List of downloaded asset paths
        """
        # Canonical layout: {workspace}/godot_project/assets (res://assets/)
        assets_dir = workspace_path / paths.GODOT_PROJECT_DIR_NAME / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        
        downloaded_paths = []
        
        for asset in assets:
            try:
                dest_path = assets_dir / f"{asset.slot}.png"
                if asset.path == f"assets/{dest_path.name}" and dest_path.is_file():
                    downloaded_paths.append(dest_path)
                    continue
                # Standalone renders without a project ID may only have a local copy.
                source = Path(asset.path)
                if source.is_absolute():
                    source = source.resolve(strict=True)
                    relative = source.relative_to(paths.workspace_root())
                    if source != paths.project_assets_path(relative.parts[0]) / dest_path.name:
                        raise ValueError(f"Unexpected local asset path: {source}")
                    if source != dest_path:
                        shutil.copyfile(source, dest_path)
                    downloaded_paths.append(dest_path)
                    continue
                # Extract object name from MinIO path
                if asset.path.startswith("minio://"):
                    # Parse minio://bucket/path format
                    parts = asset.path.replace("minio://", "").split("/", 1)
                    if len(parts) == 2:
                        object_name = parts[1]
                    else:
                        object_name = asset.path.replace("minio://", "")
                else:
                    object_name = asset.path
                
                # Download to workspace
                await self.minio.download_asset(object_name, dest_path)
                
                if not dest_path.is_file():
                    continue
                downloaded_paths.append(dest_path)
                logger.info(f"Downloaded asset {asset.slot} to {dest_path}")
                
            except Exception as e:
                logger.error(f"Failed to download asset {asset.slot}: {e}")
                # Continue with other assets
        
        return downloaded_paths
    
    async def get_asset_paths_for_coder(
        self,
        assets: list[GeneratedAsset],
        workspace_path: Path
    ) -> list[str]:
        """
        Get list of asset paths for the Coder agent.
        
        The Coder needs local paths to integrate assets into GDScript.
        
        Args:
            assets: List of GeneratedAsset metadata
            workspace_path: Path to project workspace
            
        Returns:
            List of local asset paths relative to godot_project
        """
        # First ensure assets are downloaded
        downloaded = await self.download_assets_for_project(assets, workspace_path)
        
        # Return paths relative to godot_project/assets/ (res://assets/)
        relative_paths = [f"assets/{path.name}" for path in downloaded]
        
        logger.info(f"Prepared {len(relative_paths)} asset paths for Coder")
        return relative_paths
    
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
