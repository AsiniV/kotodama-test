"""Local STANDARD_ONLY decisions. A path, provider or producer's success never grants permission."""

import hashlib
import io
import json
import re
import struct
import subprocess
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from backend.services import content_policy, generated_policy
from backend.services.generated_policy import ContentHoldError

# Bump on changes to detectors, catalogue or evidence requirements. Reuse never
# crosses a text-policy update, a different origin, a different role or new metadata.
REVIEW_VERSION = "1"
MAX_BYTES = 32 * 1024 * 1024

# Reviewed immutable resources, pinned independently of the files in the workspace.
GUIDES = {
    "attack": "345d79c5b30c53bdc945ba3fe4f2209b1c43a97053145efb9ee55c6495a1b9a2",
    "idle": "d2eb6b44dc1552abbd4e86968a68a2b79b665f5d4b4920c062a8984f4ee5f9ff",
    "walk": "404332225c70b96e32ec66edb9108d94946f2f217081ee33e0887a8410ce064e",
}
CATALOG = {
    # Default splash and icons, isolated Godot 4.3 Web export.
    "web/.png": "3cb4495c0b98dfbe4b663cbf2b6836473572339beb66d902367893162a70be0e",
    "web/.icon.png": "44e7564ec837660c7e25b924d17a0375819ffad005927aeff47e310f2c727f45",
    "web/.apple-touch-icon.png": "23da881fef0392ef6c3b417368502450ff17953a4b18d054beacb79433d4452a",
    # Forest Lantern and the three four-frame courier strips (Phase 34a).
    "assets/sprites/player.png": "2d4ea86ded134742fb7c64d4e03d5d16efe34474f64401fd8e446363ae182e47",
    "assets/player.png": "333e2c6304e6c3acc329be31323cf2671c9e115dddbdf6119d38e140278946fc",
    "assets/player_attack.png": "cb2840e404cb9888441327398f6e5dd8d56a2ad94a891aca303dc4e9e3c70299",
    "assets/player_idle.png": "a232fecbb7aaf670fcc4199dc646e20ba8ba41071c77de624488adfa841ec60d",
    "assets/player_walk.png": "a55656b3e44901c3245294e8b34160e3d2d68ebc6e600b6d5930f4cc4dd61a01",
    "scripts/modules/audio_buses.tres": "512d23e931bc8a0bb64d154c047faa0016104350f1db49853dd22e150b004a22",
    "models/player_clips.tres": "f0ed8af30c335a6685eeb30e8357bd13adda12e3e81aba4682b47d824e37cf04",
    "assets/audio/coin.wav": "4703994b17166141db0da3ccc6088a4a75387289db0501282f6d42bfcb684594",
    "assets/audio/hit.wav": "a167f89efe0b8808df701d4660cad38ee142a1f880435531eb9be11aeb4d5679",
    "assets/audio/place.wav": "cf2004b2df4b911cebcdf640e3ac0a41c6831f7fc88a46039e17603025ee5307",
    "assets/music/cafe.wav": "483d7558a6d897453ab4428dd897e4ce90d699d8bb0b632322d9f23b1b7a57bd",
    "assets/music/battle.wav": "8ad254ae067d2eb9abc45f87950ed94a6fee0c769f20eac783de31cd487475de",
}


def version() -> str:
    return f"{content_policy.STANDARD_ONLY}/{content_policy.POLICY_VERSION}/media-{REVIEW_VERSION}"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Approval:
    policy: str
    sha256: str
    kind: str
    origin: str
    context_sha256: str


# Only positive decisions. No media, prompts or transcripts retained. Disk manifests
# are integrity constraints, never inputs to this process-local permission cache.
_approved: dict[Approval, None] = {}
_lock = threading.Lock()


def _review(
    data: bytes, kind: str, origin: str, context: dict[str, Any], inspect: Callable[[], bool], *required: object,
) -> Approval:
    try:
        if not 0 < len(data) <= MAX_BYTES or not all(map(callable, (inspect, *required))):
            raise ContentHoldError()
        metadata = json.dumps(context, sort_keys=True, allow_nan=False).encode()
        key = Approval(version(), sha(data), kind, origin, sha(metadata))
        with _lock:
            if key in _approved:
                return key
        generated_policy.check(context, final=True)
        if inspect() is not True or version() != key.policy:
            raise ContentHoldError()
        with _lock:
            if len(_approved) >= 1024:
                _approved.pop(next(iter(_approved)))
            _approved[key] = None
        return key
    except Exception:
        raise ContentHoldError() from None


def catalog(name: str, data: bytes) -> Approval:
    expected = CATALOG.get(name)
    if not expected or sha(data) != expected:
        raise ContentHoldError()
    return _review(data, name, "catalog", {}, lambda: True)


def guide(name: str, data: bytes) -> Approval:
    if sha(data) != GUIDES.get(name):
        raise ContentHoldError()
    return _review(data, "reference", "catalog", {"action": name}, lambda: True)


def _frame_allowed(frame: Image.Image) -> bool:
    # A uniform swatch cannot depict a scene. Everything more complex needs
    # a reviewed reference or a local semantic decision. Never infer from skin colour.
    return frame.getcolors(maxcolors=1) is not None


def _png(data: bytes, frames: int) -> bool:
    if not data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"):
        return False
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        if image.width * image.height > 16_777_216 or image.is_animated:
            return False
        image.verify()
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        image.load()
        # Never discard embedded instructions, labels, or late PNG text chunks.
        generated_policy.check(image.text, final=True)
        if (image.info.keys() - image.text.keys() - {"dpi", "gamma", "srgb", "transparency"}
                or not 1 <= frames <= 128 or image.width % frames):
            return False
        width = image.width // frames
        rgba = image.convert("RGBA")
        for i in range(frames):
            if _frame_allowed(rgba.crop((width * i, 0, width * (i + 1), image.height))) is not True:
                return False
        return True


def image(data: bytes, origin: str, metadata: dict[str, Any], frames: int = 1) -> Approval:
    if origin not in {"comfyui", "local", "fal", "replicate", "upload", "storage", "project", "reference", "capture"}:
        raise ContentHoldError()
    return _review(data, "atlas" if frames > 1 else "png", origin, {"frames": frames, "metadata": metadata},
                   lambda: _png(data, frames), _png, _frame_allowed)


def _decode_audio(data: bytes, suffix: str) -> tuple[bytes, int]:
    """Decode the entire mono stream. Reject side streams, unsupported tags and excessive duration."""
    if suffix == ".wav":
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE" or int.from_bytes(data[4:8], "little") != len(data) - 8:
            raise ContentHoldError()
        offset = 12
        chunks = []
        while offset < len(data):
            tag, length = struct.unpack_from("<4sI", data, offset)
            offset += 8
            payload = data[offset:offset + length]
            offset += length + length % 2
            if tag == b"LIST" and payload.startswith(b"INFOISFT"):
                generated_policy.check(payload[12:].decode().rstrip("\0"))
            elif tag not in (b"fmt ", b"data"):
                raise ContentHoldError()
            chunks.append(tag)
        if chunks not in ([b"fmt ", b"data"], [b"fmt ", b"LIST", b"data"]) or offset != len(data):
            raise ContentHoldError()
        with wave.open(io.BytesIO(data)) as source:
            rate, width = source.getframerate(), source.getsampwidth()
            if source.getnchannels() != 1 or width not in (1, 2) or not 8000 <= rate <= 48000:
                raise ContentHoldError()
            raw = source.readframes(source.getnframes())
            if width == 1:
                raw = ((np.frombuffer(raw, "u1").astype("<i2") - 128) * 256).tobytes()
            return raw, rate
    args = ["-v", "error", "-protocol_whitelist", "pipe", "-f", "ogg", "-i", "pipe:0"]
    probe = subprocess.run(["ffprobe", *args, "-show_streams", "-show_format", "-of", "json"],
                           input=data, capture_output=True, check=True, timeout=10)
    info = json.loads(probe.stdout)
    stream, = info["streams"]
    rate = int(stream["sample_rate"])
    tags = stream.get("tags", {})
    generated_policy.check(tags, info["format"].get("tags"), final=True)
    if (stream["codec_name"] != "vorbis" or stream["channels"] != 1 or not 8000 <= rate <= 48000
            or tags.keys() - {"encoder"} or info["format"].get("tags")):
        raise ContentHoldError()
    pcm = subprocess.run(["ffmpeg", "-xerror", *args, "-t", "122", "-f", "s16le", "pipe:1"],
                         input=data, capture_output=True, check=True, timeout=15)
    return pcm.stdout, rate


def _tone(pcm: bytes, rate: int, lossy: bool) -> bool:
    """Narrow non-speech profile. Check every period, including the ends of Vorbis fades."""
    samples = np.frombuffer(pcm, "<i2")
    if len(samples) < rate // 20 or len(samples) > 121 * rate:
        return False
    # Exact short repeating periods (<= 2 ms) have no words or changing scene.
    # Vorbis can change individual samples. Require the same stable waveform
    # throughout the clip, allowing encoder noise and the engine's linear fade.
    signal = samples.astype(float)
    peak = np.max(np.abs(signal))
    if not peak:
        return True
    for n in range(1, rate // 500 + 1):
        if np.array_equal(samples[n:], samples[:-n]):
            return True
        if not lossy or peak < 2048 or np.max(np.abs(signal[n:] - signal[:-n])) > peak * .05:
            continue
        periods = signal[:len(signal) // n * n].reshape(-1, n)
        base = np.resize(np.median(periods, axis=0), len(signal))
        time = np.arange(len(signal))
        fade = np.clip(np.minimum(time, len(signal) - time) / (rate / 2), 0, 1)
        if any(np.max(np.abs(signal - base * envelope)) < peak * .08 for envelope in (1, fade)):
            return True
    return False


def _speech_allowed(pcm: bytes, rate: int, text: str, transcript: str | None) -> bool:
    # No validated voice classifier in this build. A supplied transcript alone cannot clear audio.
    return False


def audio(data: bytes, suffix: str, origin: str, metadata: dict[str, Any], *,
          text: str | None = None, transcript: str | None = None) -> Approval:
    if suffix not in (".wav", ".ogg") or origin not in {"ace", "stable", "project", "storage", "upload", "voice"}:
        raise ContentHoldError()
    voice = origin == "voice" or text is not None or transcript is not None

    def inspect() -> bool:
        pcm, rate = _decode_audio(data, suffix)
        if voice:
            if not text or not text.strip():
                return False
            return _speech_allowed(pcm, rate, text, transcript)
        return _tone(pcm, rate, suffix == ".ogg")

    return _review(data, "voice" if voice else suffix, origin,
                   {"metadata": metadata, "text": text, "line": transcript, "format": suffix},
                   inspect, _decode_audio, _speech_allowed if voice else _tone)


def _face(
    indices: NDArray[np.uint16], corners: NDArray[np.int_], normals: NDArray[np.float32], axis: int, side: int,
) -> bool:
    # Orthographic projection of the indexed surface toward one cardinal view.
    # Both triangles must face the viewer, cover all four corners and share a diagonal.
    faces = indices[(corners[indices, axis] == side).all(axis=1)]
    if len(faces) != 2 or not (normals[faces, axis] == side).all():
        return False
    triangles = corners[faces]
    edges = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    common = set(map(tuple, triangles[0])) & set(map(tuple, triangles[1]))
    return bool((edges[:, axis] == 4 * side).all() and len(common) == 2
                and np.count_nonzero(np.sum(list(common), axis=0)) == 1)


def model(data: bytes, metadata: dict[str, Any]) -> Approval:
    """Only after H29's closed mesh and H30's exact parts/material validation."""
    def inspect() -> bool:
        if not re.fullmatch(r"Khronos glTF Blender I/O v4\.5\.\d+", metadata["asset"]["generator"]):
            return False
        binary = data[-648:]
        vertices = np.frombuffer(binary, "<f4", count=144).reshape(48, 3)
        corners = np.sign(vertices[:24]).astype(int)
        indices = np.frombuffer(binary, "<u2", offset=576).reshape(12, 3)
        return all(_face(indices, corners, vertices[24:], axis, side) is True
                   for axis in range(3) for side in (-1, 1))

    return _review(data, "glb", "blender", metadata, inspect, _face)
