"""Original, phase-aligned v3 loops. No sampled instruments, sound bank or model calls."""

import io
import wave
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from backend.services.godot_v3.sfx import RATE


class Theme(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    mood: Literal["warm", "tense"]
    bpm: int = Field(ge=60, le=180)


# Two bars of 4/4 and four bars of 3/4 share a downbeat every six seconds.
THEMES = {"cafe": Theme(mood="warm", bpm=80), "battle": Theme(mood="tense", bpm=120)}
# Equal-power overlap plus the three loudest H36 hits must still fit PCM16.
PEAK = 4200


@lru_cache(maxsize=2)
def synthesize(theme: Theme) -> bytes:
    """Render a full period, folding note tails over the seam instead of cutting them off."""
    warm = theme.mood == "warm"
    beat = RATE * 60 / theme.bpm
    signal = np.zeros(round((8 if warm else 12) * beat))

    def add(at: float, voice: np.ndarray) -> None:
        start = round(at * beat)
        end = min(start + len(voice), len(signal))
        count = end - start
        signal[start:end] += voice[:count]
        if count < len(voice):
            signal[: len(voice) - count] += voice[count:]

    def pluck(at: float, pitch: int, gain: float, length: float) -> None:
        t = np.arange(round(length * beat)) / RATE
        phase = 2 * np.pi * 440 * 2 ** ((pitch - 69) / 12) * t
        tone = np.sin(phase) + 0.32 * np.sin(2 * phase) * np.exp(-6 * t)
        if not warm:
            tone += 0.55 * np.sin(3 * phase) + 0.24 * np.sin(5 * phase)
        envelope = np.minimum(t / 0.009, 1) * np.exp(-3.2 * t * RATE / (length * beat))
        envelope[-480:] *= np.linspace(1, 0, 480)
        add(at, gain * envelope * tone)

    if warm:
        # Rounded electric keys, syncopated upper voices and a walking bass.
        for i, (bass, third, color, top) in enumerate(
            [(41, 57, 64, 72), (45, 60, 67, 71), (38, 53, 60, 69), (43, 59, 65, 74)]
        ):
            at = i * 2
            pluck(at, bass, 0.78, 2.4)
            pluck(at + 0.15, third, 0.41, 2.1)
            pluck(at + 0.18, color, 0.38, 2.1)
            pluck(at + (0.65 if i % 2 else 1), top, 0.44, 1.65)
            pluck(at + 1.65, color + 7, 0.23, 1.1)
    else:
        # Low, accented ostinato, pitched drum and brushed offbeats.
        rng = np.random.default_rng(37)
        t = np.arange(round(0.44 * beat)) / RATE
        drum = np.sin(2 * np.pi * (49 * t + 2.4 * (1 - np.exp(-42 * t)))) * np.exp(-25 * t)
        for i, root in enumerate((38, 39, 38, 33)):
            at = i * 3
            add(at, drum)
            add(at + 1.5, 0.65 * drum)
            for j, offset in enumerate((0, 12, 7, 0, 15, 7)):
                pluck(at + j / 2, root + offset, 0.72 if j % 3 == 0 else 0.34, 0.96)
                noise = np.diff(rng.uniform(-1, 1, len(t) + 1))
                add(at + j / 2 + 0.25, 0.12 * noise * np.exp(-60 * t) * np.minimum(600 * t, 1))

    # Godot 4.3 can zero the first frame on wrap. Bring the waveform through
    # zero at that exact frame with a smooth, symmetric 4 ms correction.
    radius = RATE // 500
    signal[np.arange(-radius, radius + 1)] -= signal[0] * np.hanning(2 * radius + 1)
    pcm = np.rint(signal * (PEAK / np.max(np.abs(signal)))).astype("<i2")
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(pcm.tobytes())
    return output.getvalue()


def render(project: Path) -> None:
    directory = project / "assets/music"
    directory.mkdir(parents=True)
    for name, theme in THEMES.items():
        (directory / f"{name}.wav").write_bytes(synthesize(theme))
