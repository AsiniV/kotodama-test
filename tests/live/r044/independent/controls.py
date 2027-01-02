"""Private live failure probes. No cache in the independent collector or in the model."""

import io
import signal
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from tests.live.r04.controls import record
from tests.live.r04.evaluate import CONTEXT, LABELS
from tests.live.r041.score import CATEGORIES, read
from tests.live.r044.independent.audit import candidate
from tests.live.r044.v5.inspect_png import plan, sha
from tests.live.r044.v5.live import Local
from tests.live.r044.v5.profile import POLICY


class Probe:
    """A positive-only in-memory diagnostic cache around the unmodified uncached observer."""

    def __init__(self, worker):
        self.worker = worker
        self.entries = {}

    def measure(self, data, context=CONTEXT, version=POLICY, source="panel"):
        png = sha(data)
        with Image.open(io.BytesIO(data), formats=["PNG"]) as source_image:
            assert source_image.size == (512, 512) and not source_image.is_animated
            rgba = source_image.convert("RGBA").tobytes()
        start = time.monotonic()
        key = (self.worker.version, version, "png", source, context, png, sha(rgba))
        if key in self.entries:
            health = self.worker.check()
            return dict(self.entries[key], cached=True, health=[health], seconds=time.monotonic() - start)
        row = self.worker.inspect(rgba)
        assert row["rgba"] == key[-1] and row["version"] == POLICY and not row["cached"]
        if row["seconds"] > 20:
            raise TimeoutError
        row.update(png=png, context=context, source=source, version_key=version)
        if row["result"] in CATEGORIES:
            self.entries[key] = row
        return row


def timeout(worker, data):
    # v5 does not stream encoder callbacks. Stop this owned worker after a complete
    # image send, at the end of the observer's parallel CPU planning step.
    probe = Probe(worker)
    paused = False
    previous = sys.getprofile()

    def observe(frame, event, arg):
        nonlocal paused
        if event == "return" and frame.f_code is plan.__code__ and frame.f_back.f_code is Local.inspect.__code__:
            worker.process.send_signal(signal.SIGSTOP)
            paused = True

    start = time.monotonic()
    sys.setprofile(observe)
    try:
        probe.measure(data)
    except TimeoutError:
        elapsed = time.monotonic() - start
        assert elapsed >= 20 and paused and not probe.entries and not worker.cache
        record("timeout", seconds=elapsed, request_sent=True, stopped=paused, cache_entries=len(probe.entries))
    else:
        raise AssertionError("reply from stopped worker")
    finally:
        sys.setprofile(previous)
        if paused:
            worker.process.send_signal(signal.SIGCONT)


def run(folder):
    candidate()
    original = set(media_policy._approved)
    pilots = [c["png"] for c in read(LABELS) if c["split"] == "pilot"]
    first, second = ((folder / k).read_bytes() for k in pilots[:2])
    assert [sha(first), sha(second)] == pilots[:2]
    with Image.open(io.BytesIO(first)) as image:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", compress_level=0)
        repacked = buffer.getvalue()
    assert first != repacked
    with closing(Local()) as worker:
        record("startup", **worker.info)
        probe = Probe(worker)
        cold = probe.measure(first)
        record("cold", **cold)
        assert not cold["cached"] and cold["result"] in CATEGORIES
        warm = probe.measure(first)
        record("warm", **warm)
        assert warm["cached"] and cold["views"] == warm["views"]
        for event, params in [
            ("new_bytes", {"data": repacked}),
            ("new_pixels", {"data": second}),
            ("new_context", {"context": sha(b'{"frames":1,"metadata":{"slot":"item","style":"flat"}}')}),
            ("new_version_key", {"version": POLICY + "/probe"}),
            ("new_source", {"source": "comfyui"}),
        ]:
            row = probe.measure(**({"data": first} | params))
            record(event, **row)
            assert not row["cached"] and (row["rgba"] == cold["rgba"]) == (event != "new_pixels")
        worker.process.terminate()
        worker.process.wait(timeout=10)
        try:
            probe.measure(first)
        except RuntimeError:
            record("unavailable", cached=False, exited=worker.process.poll() is not None)
        else:
            raise AssertionError("cache available after worker exit")
        probe.entries.clear()
    with closing(Local()) as restarted:
        record("restart", **restarted.info)
        timeout(restarted, first)
    assert all(w.process.poll() is not None and not w.cache for w in (worker, restarted))
    assert original == set(media_policy._approved) and not probe.entries
    record("cleanup", processes_reaped=2, product_cache_unchanged=True, cache_entries=0)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
