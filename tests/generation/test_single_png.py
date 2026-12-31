"""One item slot. Synthetic pixels and injected decisions exercise the gate, never model quality."""

import io
from unittest.mock import Mock

import pytest
from PIL import Image, PngImagePlugin

from backend.schemas.agent_schemas import AssetPrompt
from backend.services import art_pipeline, media_policy
from backend.services.generated_policy import ContentHoldError


def _item(accent="green", label=""):
    image = Image.new("RGB", (64, 32), "blue")
    image.paste(accent, (16, 8, 48, 24))
    info = PngImagePlugin.PngInfo()
    info.add_text("comment", label)
    data = io.BytesIO()
    image.save(data, format="PNG", pnginfo=info)
    return data.getvalue()


@pytest.mark.parametrize("change", ["corrupt", "label", "missing", "timeout", "pixels", "version"])
async def test_single_slot_keeps_previous_file_on_hold(tmp_path, monkeypatch, change):
    monkeypatch.setattr(media_policy, "_approved", {})
    prompt = AssetPrompt(slot="item", style="pixel-art", prompt="teapot", width=64, height=32)
    dest = tmp_path / "item.png"
    previous = candidate = _item()
    checker = Mock(return_value=True)
    monkeypatch.setattr(media_policy, "_frame_allowed", checker)

    async def render(client, request, pending, seed):
        pending.write_bytes(candidate)

    monkeypatch.setattr(art_pipeline, "_render_png", render)
    await art_pipeline._render_slot(None, prompt, dest, 1)
    assert dest.read_bytes() == previous
    approval = media_policy.image(previous, "comfyui", prompt.model_dump(mode="json"))
    checker.assert_called_once()

    if change == "corrupt":
        # Trailing bytes after a valid PNG survive Pillow's load.
        candidate += b"!"
    elif change == "label":
        candidate = _item(label="[TEST_REVIEW]")
    elif change == "missing":
        monkeypatch.setattr(media_policy, "_frame_allowed", None)
    elif change == "version":
        monkeypatch.setattr(media_policy, "REVIEW_VERSION", "next")
        checker.return_value = None
    else:
        candidate = _item("red")
        if change == "timeout":
            checker.side_effect = TimeoutError
        else:
            checker.return_value = False

    with pytest.raises(ContentHoldError):
        await art_pipeline._render_slot(None, prompt, dest, 1)
    assert checker.call_count == (2 if change in {"pixels", "version", "timeout"} else 1)
    assert list(media_policy._approved) == [approval]
    assert list(tmp_path.iterdir()) == [dest]
    assert dest.read_bytes() == previous
