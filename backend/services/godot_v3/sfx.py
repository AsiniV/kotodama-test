"""Trusted action bindings and short, pre-rendered PCM samples for Godot Web."""

import io
import logging
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from backend.core.config import get_settings
from backend.schemas.agent_schemas import GameIRV3
from backend.services.audio_generator import get_audio_engine

RATE = 48_000
# Leave headroom for three coincident voices even at unity gain.
PEAK = 9_600
logger = logging.getLogger(__name__)


class Patch(BaseModel):
    """Fixed synthesis presets only. The planner supplies neither DSP nor paths."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", allow_inf_nan=False)
    duration_ms: int = Field(ge=80, le=500)
    attack_ms: float = Field(ge=0.25, le=10)
    decay_ms: float = Field(ge=5, le=150)
    frequency: float = Field(ge=40, le=4000)
    sweep_hz: float = Field(ge=0, le=1000)
    noise: float = Field(ge=0, le=1)
    rebound_ms: int = Field(default=0, ge=0, le=75)
    seed: int = Field(ge=0, le=2**32 - 1)


PATCHES = {
    "coin": Patch(duration_ms=320, attack_ms=1, decay_ms=76, frequency=1480, sweep_hz=0, noise=0.08, seed=201),
    "hit": Patch(duration_ms=160, attack_ms=0.5, decay_ms=32, frequency=78, sweep_hz=165, noise=0.85, seed=202),
    "place": Patch(
        duration_ms=240, attack_ms=1.5, decay_ms=30, frequency=330, sweep_hz=20, noise=0.45, rebound_ms=65, seed=203,
    ),
}
PROMPTS = {
    "coin": "one bright metallic coin clink",
    "hit": "short blunt melee impact",
    "place": "wooden workbench snapping into place",
}


def bindings(ir: GameIRV3) -> dict[str, list[str]]:
    """Only sources capable of a committed action need a sample."""
    cues = {}
    if ledger := ir.ledger:
        currency = {r.resource_id for r in ledger.resources if r.kind == "currency"}
        sellers = []
        for rule in ledger.exchanges:
            if rule.source_id == rule.recipient_id == ir.player_id:
                cost = {r.resource_id: r.quantity for r in rule.price}
                if any(r.resource_id in currency and r.quantity > cost.get(r.resource_id, 0) for r in rule.grant):
                    sellers.append(rule.entity_id)
        if ledger.order:
            sellers.append(ledger.order.customer_id)
        if sellers:
            cues["coin"] = sorted(sellers)
    attackers = [e.entity_id for e in ir.entities if e.components.combat and e.components.combat.melee]
    if ir.player_combat and ir.player_combat.melee:
        attackers.append(ir.player_id)
    if attackers:
        cues["hit"] = sorted(attackers)
    if ir.build:
        cues["place"] = [ir.build.object_id]
    return cues


def _wav(samples: np.ndarray) -> bytes:
    # Taper the cut as well as the onset. Never clamp an overflowing waveform.
    samples[-240:] *= np.linspace(1, 0, 240)
    peak = np.max(np.abs(samples))
    if not np.isfinite(peak) or peak <= 0:
        raise ValueError("Invalid SFX signal")
    pcm = np.rint(samples * (PEAK / peak)).astype("<i2")
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(pcm.tobytes())
    return output.getvalue()


def synthesize(patch: Patch) -> bytes:
    """Damped, inharmonic resonances over a short seeded contact transient."""
    t = np.arange(RATE * patch.duration_ms // 1000) / RATE
    rng = np.random.Generator(np.random.PCG64(patch.seed))
    noise = rng.uniform(-1, 1, len(t))
    # Integral of a pitch that falls exponentially to the resonant frequency.
    phase = 2 * np.pi * (patch.frequency * t + patch.sweep_hz * 0.018 * (1 - np.exp(-t / 0.018)))
    tone = np.sin(phase) + 0.48 * np.sin(2.71 * phase) * np.exp(-25 * t)
    envelope = np.minimum(t * 1000 / patch.attack_ms, 1) * np.exp(-t * 1000 / patch.decay_ms)
    signal = envelope * (tone + patch.noise * noise * np.exp(-45 * t))
    if delay := patch.rebound_ms * RATE // 1000:
        # A quieter second knock as the bench settles.
        signal[delay:] += 0.55 * signal[:-delay]
    return _wav(signal)


def _stable(name: str, patch: Patch) -> bytes:
    """Keep the original model output private. Import only a bounded, faded transient."""
    with TemporaryDirectory() as temp:
        path = get_audio_engine().generate_sfx(name, PROMPTS[name], temp, mono_rate=RATE)
        with wave.open(path, "rb") as stream:
            if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, RATE):
                raise ValueError("Expected mono PCM16")
            frames = np.frombuffer(stream.readframes(RATE * 5), "<i2").astype(float)
    onset = np.flatnonzero(np.abs(frames) >= 128)
    if not onset.size:
        raise ValueError("Silent SFX")
    start = max(0, int(onset[0]) - 48)
    sample = frames[start:start + RATE * patch.duration_ms // 1000]
    if len(sample) < RATE * patch.duration_ms // 1000:
        raise ValueError("Short SFX")
    sample[:48] *= np.linspace(0, 1, 48)
    return _wav(sample)


def render(project: Path, cues: dict[str, list[str]]) -> None:
    directory = project / "assets/audio"
    directory.mkdir(parents=True)
    stable = get_settings().ir3_sfx_provider == "stable"
    for name in cues:
        patch = PATCHES[name]
        data = None
        if stable:
            try:
                data = _stable(name, patch)
            except (httpx.HTTPError, subprocess.SubprocessError, OSError, ValueError, wave.Error, EOFError) as exc:
                logger.warning("Stable Audio unavailable (%s), using CPU SFX", type(exc).__name__)
                stable = False
        (directory / f"{name}.wav").write_bytes(data or synthesize(patch))
