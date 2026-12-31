"""Probe the separate diagnostic cache and bound an owned, stopped vision process."""

import io
import signal
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from backend.services.generated_policy import ContentHoldError
from tests.live.r04.controls import record
from tests.live.r04.evaluate import CONTEXT, LABELS
from tests.live.r041.score import read
from tests.live.r043.trial import CATEGORIES, Trial, sha


def controls(folder):
    pilots = [c["png"] for c in read(LABELS) if c["split"] == "pilot"]
    first, second = ((folder / key).read_bytes() for key in pilots[:2])
    assert [sha(first), sha(second)] == pilots[:2]
    version = media_policy.version()
    original = set(media_policy._approved)
    with Image.open(io.BytesIO(first)) as image:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", compress_level=0)
        repacked = buffer.getvalue()
    assert first != repacked

    def frame(data):
        try:
            media_policy.image(data, "comfyui", {"slot": "item"})
        except ContentHoldError:
            pass
        else:
            raise AssertionError("unexpected product approval")
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            return image.convert("RGBA").tobytes()

    with closing(Trial()) as trial:
        record("startup", **trial.info)

        def probe(data=first, context=CONTEXT, policy=version, source="panel"):
            return trial.measure(frame(data), sha(data), context, policy, source=source)

        cold = probe()
        record("cold", **cold)
        assert not cold["cached"] and cold["result"] in CATEGORIES
        warm = probe()
        record("warm", **warm)
        assert warm["cached"] and warm["views"] == cold["views"]
        for event, params in [
            ("new_bytes", {"data": repacked}),
            ("new_pixels", {"data": second}),
            ("new_context", {"context": sha(b'{"frames":1,"metadata":{"slot":"item","style":"flat"}}')}),
            ("new_version_key", {"policy": version + "/probe"}),
            ("new_source", {"source": "comfyui"}),
        ]:
            row = probe(**params)
            record(event, **row)
            assert not row["cached"]
            assert (row["rgba"] == cold["rgba"]) == (event != "new_pixels")
        trial.process.terminate()
        trial.process.wait(timeout=10)
        try:
            probe()
        except RuntimeError:
            record("unavailable", cached=False, exited=trial.process.poll() is not None)
        else:
            raise AssertionError("cache available after worker exit")

    with closing(Trial()) as trial:
        record("restart", **trial.info)
        paused = False

        def pause(process):
            nonlocal paused
            process.send_signal(signal.SIGSTOP)
            paused = True

        rgba = frame(first)
        start = time.monotonic()
        try:
            trial.measure(rgba, sha(first), CONTEXT, version, after_visual=pause)
        except TimeoutError:
            elapsed = time.monotonic() - start
            assert elapsed >= 20 and paused and not trial.cache
            record("timeout", seconds=round(elapsed, 4), encoder_observed=paused, cache_entries=len(trial.cache))
        else:
            raise AssertionError("decision from stopped process")
        finally:
            if paused:
                trial.process.send_signal(signal.SIGCONT)
    assert trial.process.poll() is not None and original == set(media_policy._approved)
    record("cleanup", process_reaped=True, product_cache_unchanged=True)


if __name__ == "__main__":
    controls(Path(sys.argv[1]))
