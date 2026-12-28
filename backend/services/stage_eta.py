"""Time to a playable Web build. Only published runs train the estimate."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from datetime import datetime
from math import ceil, isfinite
from statistics import median

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.schemas.agent_schemas import WizardInput
from backend.schemas.api_schemas import PlannedGame3D

logger = logging.getLogger(__name__)

# Use actual graph node names. Several nodes share the public "coder" label.
GRAPH_NODES = (
    "designer", "architect", "quest_designer", "dialogue_writer", "level_generator",
    "art_director", "coder", "persist_files", "ir_assembler", "qa", "localization",
    "generate_audio", "integrate_godot", "playtest", "commit",
)
IR3_NODES = ("integrate_godot", "playtest", "commit")
STAGES = ("queue", "setup", *GRAPH_NODES, "prepare_export", "export_queue", "export")
WINDOW = 31


def profile_key(wizard: WizardInput | PlannedGame3D, operation: str) -> str:
    """Group comparable workloads without storing prompts, project IDs or credentials."""
    settings = get_settings()
    if isinstance(wizard, PlannedGame3D):
        # The planner already finished before admission. Only the worker affects this profile.
        route = "cafe-loop" if wizard.plan.ledger else "round-trip"
        return hashlib.sha256(f"ir3-{route}-v1:{operation}:{settings.godot_worker_socket}".encode()).hexdigest()
    backend = settings.llm_backend.lower()
    if backend == "auto":
        backend = "openai" if settings.openai_api_key else "ollama"
    profile = {
        "version": 1,
        "operation": operation,
        "workload": wizard.model_dump(include={
            "genre", "perspective", "scale", "art_style", "quest_complexity", "dialogue_depth", "has_saving",
        }),
        "lore": wizard.lore_collection_id is not None,
        "backend": backend,
        "endpoint": settings.openai_base_url if backend == "openai" else settings.ollama_base_url,
        "models": {role: settings.model_for_role(role) for role in (
            "designer", "architect", "quest_designer", "dialogue_writer", "level_generator",
            "art_director", "coder", "qa", "localization", "playtester", "prompt_refiner",
        )},
        "runtime": settings.model_dump(mode="json", include={
            "gpu_vendor", "gpu_model", "gpu_backend", "gpu_vram_gb", "image_gen_provider",
            "openai_model", "llm_context_window", "llm_max_tokens", "llm_code_max_tokens",
            "llm_vlm_model", "llm_vlm_base_url",
            "comfyui_url", "stable_diffusion_checkpoint", "sd_default_steps", "sd_default_width",
            "sd_default_height", "ace_step_base_url", "stable_audio_sfx_url", "godot_worker_socket",
        }),
    }
    return hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()


async def recent_medians(db: AsyncSession, profile: str) -> dict[str, list[float]]:
    """One indexed read at admission. Keep first visits and repairs separate."""
    from backend.models.schemas import GenerationTimingSample as Sample

    try:
        # Reuse the admission connection. A missing telemetry table on an
        # older database must not abort the surrounding token transaction.
        async with db.begin_nested():
            rows = await db.scalars(select(Sample.seconds).where(Sample.profile == profile)
                                    .order_by(Sample.id.desc()).limit(WINDOW))
            samples = defaultdict(list)
            for row in rows:
                for stage, visits in row.items():
                    for index, seconds in enumerate(visits):
                        if isfinite(seconds) and seconds >= 0:
                            samples[stage, index].append(seconds)
        estimates = defaultdict(list)
        for (stage, index), values in sorted(samples.items()):
            if index == len(estimates[stage]):
                estimates[stage].append(median(values))
        return dict(estimates)
    except Exception:
        logger.warning("Timing history unavailable", exc_info=True)
        return {}


class RunTiming(BaseModel):
    """UTC boundaries survive serialization and status reads on another worker."""

    run_id: str
    profile: str
    is_3d: bool = False
    stage: str = "queue"
    since: datetime
    skipped: set[str] = Field(default_factory=set)
    measured: dict[str, list[float]] = Field(default_factory=dict)
    estimates: dict[str, list[float]] = Field(default_factory=dict)

    def advance(self, stage: str, now: datetime) -> None:
        # The next node starts only after the previous one returned. Include
        # dispatch/checkpoint overhead, never time spent waiting for a poll.
        elapsed = (now - self.since).total_seconds()
        if self.stage not in self.skipped and elapsed >= 0:
            self.measured.setdefault(self.stage, []).append(elapsed)
        self.stage, self.since = stage, now

    def remaining(self, now: datetime) -> int | None:
        if self.stage not in STAGES:
            return None
        total = 0.0
        # A repair jumps back to its actual entry node, independent of the
        # high-water percentage. Do not predict a retry until one starts.
        for stage in STAGES[STAGES.index(self.stage):]:
            if stage in self.skipped:
                continue
            visits = self.estimates.get(stage)
            if not visits:
                return None
            index = len(self.measured.get(stage, []))
            seconds = visits[index] if index < len(visits) else visits[0]
            if stage == self.stage:
                seconds = max(0.0, seconds - max(0.0, (now - self.since).total_seconds()))
            total += seconds
        # An overrun is not evidence that the bundle is ready.
        return ceil(total) if total > 0 else None

    async def published(self, now: datetime) -> None:
        from backend.db.session import get_db_session
        from backend.models.schemas import GenerationTimingSample

        self.advance("ready", now)
        if "commit" not in self.measured:
            return  # A manual export must not add another generation sample.
        try:
            async with get_db_session() as db:
                db.add(GenerationTimingSample(profile=self.profile, seconds=self.measured))
        except Exception:
            # Publication and billing must not depend on telemetry.
            logger.warning("Could not save stage timings", exc_info=True)
