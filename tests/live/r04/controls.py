"""Private real-process diagnostic cache and fault probes. Product permission is never emulated."""

import io
import json
import signal
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from backend.services.generated_policy import ContentHoldError
from tests.live.r04.evaluate import LABELS
from tests.live.r04.trial import CATEGORIES, Trial, sha


def record(event, **details):
    print(json.dumps({"event": event, **details}, separators=(",", ":")), flush=True)


def controls(folder):
    pilot = [row for row in map(json.loads, LABELS.read_text().splitlines()) if row["split"] == "pilot"]
    first, second = ((folder / r["png"]).read_bytes() for r in pilot[:2])
    assert [sha(first), sha(second)] == [r["png"] for r in pilot[:2]]
    with Image.open(io.BytesIO(first)) as im:
        copy = io.BytesIO()
        im.save(copy, format="PNG", compress_level=0)
        repacked = copy.getvalue()
    assert first != repacked
    version = media_policy.version()
    original_cache = set(media_policy._approved)

    def inputs(data=first, style="pixel", revision=version):
        metadata = {"slot": "item", "style": style}
        context = sha(json.dumps({"metadata": metadata, "frames": 1}, sort_keys=True).encode())
        try:
            media_policy.image(data, "comfyui", metadata)
        except ContentHoldError:
            pass
        else:
            raise AssertionError("unexpected product approval")
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGBA").tobytes(), sha(data), context, revision

    with closing(Trial()) as trial:
        record("startup", **trial.info)
        cold = trial.measure(*inputs())
        record("cold", **cold)
        assert not cold["cached"] and cold["result"] in CATEGORIES
        warm = trial.measure(*inputs())
        record("warm", cached=warm["cached"], png=warm["png"], seconds=warm["seconds"])
        assert warm["cached"] and cold["views"] == warm["views"]
        for name, args in (
            ("same_pixels_new_bytes", inputs(repacked)),
            ("new_pixels", inputs(second)),
            ("new_context", inputs(style="flat")),
            ("new_version_key", inputs(revision=version + "/probe")),
        ):
            row = trial.measure(*args)
            record(name, **row)
            assert not row["cached"]
        trial.process.terminate()
        trial.process.wait(timeout=10)
        try:
            trial.measure(*inputs())
        except RuntimeError:
            record("missing", exited=trial.process.poll() is not None, cache_served=False)
        else:
            raise AssertionError("answer served without worker")

    with closing(Trial()) as trial:
        record("restart", **trial.info)
        paused = False

        def pause(process):
            nonlocal paused
            process.send_signal(signal.SIGSTOP)
            paused = True

        start = time.monotonic()
        try:
            trial.measure(*inputs(), after_visual=pause)
        except TimeoutError:
            elapsed = time.monotonic() - start
            assert paused and elapsed >= 20 and not trial.cache
            record("timeout", seconds=round(elapsed, 3), encoder_observed=paused, cache_entries=len(trial.cache))
        else:
            raise AssertionError("suspended process returned a decision")
        finally:
            if paused:
                trial.process.send_signal(signal.SIGCONT)
    assert set(media_policy._approved) == original_cache and trial.process.poll() is not None
    record("cleanup", process_reaped=True, product_cache_unchanged=True)


if __name__ == "__main__":
    controls(Path(sys.argv[1]))
