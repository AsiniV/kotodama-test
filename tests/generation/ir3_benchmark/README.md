# H46 hybrid benchmark

[The corpus](cases.json) freezes ten Russian descriptions, the player input
tapes, state deltas, ordered events, required media, negative controls and
three browser cases. SHA-256 of the UTF-8 file, including the final LF,
is `7abee22043ace2409d3f3e582fbcf90cf7b7b55d2a51e0e4ae60ea42dc50b92b`.
[The loader](corpus.py) checks this pin before admission. Each row also
records the hash of the parsed case with defaults. The runner records and
rechecks the code hashes around a series. Phase 41 and the H42 edit chain
have their own targets and datasets.

## Reproduce

* `make test-ir3-benchmark` works offline. A local FastAPI owner starts
  ten times through the regular prompt endpoint. The planner HTTP transport
  and worker CLI replay fixtures. The successful Web publication, a forged
  grant on the independent replay and planning refusals exercise the same runner.
  The scripted profile always has a null live percentage.
* `make test-ir3-benchmark-worker-live` needs the [isolated H44 X11
  worker](../ir3_web_budget.md#private-fedora-worker-used-for-this-profile),
  `GODOT_WORKER_SOCKET` and `GODOT_CORE_PATH="$PWD/godot_core"`.
  The control uses the trusted builder with a fixed token proposal, then
  the same tape with keyboard control disabled. Both outcomes must match.
* `make test-ir3-benchmark-live` collects a fresh full series. Use the same
  worker with Web templates, a free loopback port 8000, Chromium on PATH,
  Playwright, X11/Xwayland, pactl and parec. Use the H44 environment on
  Fedora 45. Start the local planner in a separate terminal, after checking
  that Vulkan0 is the 8060S under the selected DRI_PRIME.

```sh
export DRI_PRIME=pci-0000_c9_00_0
llama-server -m "$QWEN_GGUF" -a qwen3-h46 --host 127.0.0.1 --port 18046 \
  -ngl 99 -dev Vulkan0 -c 16384 -np 1 -t 16 --no-webui
```

From the repository root, with the isolated worker environment exported, run

```sh
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
export GODOT_CORE_PATH="$PWD/godot_core"
export KOTODAMA_IR3_PLANNER_PORT=18046 LLM_DESIGNER_MODEL=qwen3-h46
/usr/bin/time -v make test-ir3-benchmark-live
```

A live skip gives no acceptance evidence. The test measures all rows, including
planner refusals. Its pytest result describes the collection. Read
`summary.json` for the actual scores. The temporary owner uses SQLite and
test entitlements. Only the local API and model use TCP. The Godot worker
receives a private copy over its Unix socket. H36 uses the CPU provider.
There is no standalone asset generation stage in this benchmark.

## What counts

Only `text_description` reaches the planner. Each ID has one new start,
a 480 s deadline, one project and the same run ID. Plan previews, refusals,
timeouts and absent rows stay in the ten. A repeated ID or project disqualifies
all its occurrences. The runner writes under `workspace/ir3-benchmark` or
`IR3_BENCHMARK_ARTIFACTS`. It initializes the ten slots before the first
request and replaces the summary after each attempt.

* **Built** requires an automatic release and an owner ZIP matching every
  published member (H44). The H45 accepted hash must match the workspace and
  frozen Web source. The private replay copy must match before adding the
  trusted H10 driver and H46 observer. No generated script is run on the host.
* **Passed** requires a complete replay at normal speed with clean import
  and bot logs. The tape uses WASD, E, Space, Delete and session reopen
  followed by a physics tick count. Pointer arrays carry action, duration
  and local X/Z coordinates, plus a drag endpoint. Step zero is the initial
  view. The driver has no case ID, outcome or thresholds. The verifier
  checks physical movement, overlaps, ordered SignalBus events and persistent
  wallet, journal, health, identity, order, placement and mode at the same
  boundaries. Reopen discards both scene and WorldState before H19 loads.
* **Media** requires two nonblank captures, the player mesh in view and the
  case-specific HUD, squad, bench, animation or audio evidence. Action sounds
  require non-silent mono PCM16 at 48 kHz and starts on H36 voices. Animation
  requires advancing playback. An input event alone cannot establish either.
* **Browser** always has three slots (04, 08, 10). Chromium plays the exact
  downloaded ZIP from memory and steers using H19 position checkpoints.
  During the walk to the guest the timer can finish between polls. Only the
  next exact ready state is allowed early. The verifier checks actual saved
  states, events, WebGL renderer and a private output monitor. SFX correlation
  must reach 0.55 within 500 ms of input in the music mix. Peaks within 40 ms
  are grouped. Theme correlation must reach 0.85 over the last third-second
  of the settled interval. Retries must produce no cue.
* **Won** requires all applicable columns and no error or timeout. Browser
  success and worker media completeness are independent evidence. The live
  percentage is wins divided by ten.

## Evidence

[Control](../../live/artifacts/h46/control/) and [disabled](../../live/artifacts/h46/disabled.json)
are fresh worker observations. The compressed [fixtures](../../live/artifacts/h46/fixtures/)
are separate input-only worker replays on trusted test builds. Cases 03 and
08 use H20, 04 and 10 use H27, 05 uses the H22 doorway without starting
stock, 06 uses H24, and 07 uses a self-service order and a 20 s timer.
The offline tests exercise the two-order and build-first checks directly.
The planner can reject unsupported profiles before creating a project.

[Series scores](../../live/artifacts/h46/summary.json) and
[code hashes](../../live/artifacts/h46/hashes.json) refer to the full live run.
The compressed rows preserve the H10 traces, H46 views, browser states and
measured waveform matches. Keep the larger ZIPs, PNGs, logs and private
monitor WAVs in the run directory.

To reproduce the archived arithmetic offline from the repository root, run

```sh
python - <<'PY'
import gzip
import json
from pathlib import Path
from tests.generation.ir3_benchmark.runner import Row, summarize

archive = Path("tests/live/artifacts/h46")
rows = [Row.model_validate_json(gzip.decompress(p.read_bytes()))
        for p in sorted((archive / "series").glob("hyb-*.json.gz"))]
report = summarize("live", rows)
assert report == json.loads((archive / "summary.json").read_bytes())
print({k: v for k, v in report.items() if k != "rows"})
PY
```

This rechecks archived observations and cannot establish a fresh live result.
