# Phase 41b — Fedora 45 / Ryzen AI Max+ 395

**IN PROGRESS.** No target attempts have been collected. The [41a rehearsal](../artifacts/phase-41a/summary.json)
used scripted providers. Its ZIPs and scores cannot supply any of the ten rows.

## Before the first request

Use the repository root on the target, with the same revision and local provider
settings as the running API. Keep credentials and raw outputs private. Prepare
all weights locally, disconnect external Internet for the host and services,
and keep loopback, local dependencies and the worker socket available. Save the
isolation settings, a failed external connectivity check and a successful local
`curl -fsS http://127.0.0.1:8000/health` before and after the batch.

- Record `git rev-parse HEAD`, `cat /etc/fedora-release`, `uname -r`, `lscpu`,
  `lspci -k`, `rpm -q mesa-vulkan-drivers mesa-dri-drivers` and `ffmpeg -version`.
  Retain the actual worker and export versions from the case reports.
- Record the serving binary version, loaded weights, revisions or hashes,
  precision/quantization and role overrides. For a local llama.cpp server use
  `LLM_BACKEND=openai` and its local `LLM_BASE_URL` ending in `/v1`. For Ollama
  use `LLM_BACKEND=ollama` and `OLLAMA_BASE_URL`. Confirm actual device and
  layer offload from the service log. For Vulkan capture `vulkaninfo --summary`
  and the selected RADV device. Check ComfyUI, ACE-Step and Stable Audio
  versions, checkpoints, precision and execution devices independently,
  including any CPU fallback.
- Start timestamped sampling before the probes and continue through the last
  case. Record interval, units and peak per service (e.g. cgroup v2
  `memory.current` sampled every second), host `MemTotal - MemAvailable`
  from `/proc/meminfo`, and available AMD counters such as `gpu_busy_percent`,
  `mem_info_vram_used` and `mem_info_gtt_used` under `/sys/class/drm/card*/device/`.
  Keep sampled maxima separate from lifetime peaks. Shared RAM and GPU
  allocations can overlap. Mark unavailable counters explicitly.

## Probe the four local services once

In the API's Python environment, run these production clients with the actual
local endpoints. Check the reply, view the PNG and listen to both decoded
clips. Resolve any probe failure before starting the ten cases.

```bash
mkdir -p workspace
export KOTODAMA_BENCHMARK_OUTPUT
KOTODAMA_BENCHMARK_OUTPUT=$(mktemp -d "$PWD/workspace/phase-41b.XXXXXXXX")
(
  set -eu
  : "${KOTODAMA_BENCHMARK_OUTPUT:?missing output directory}"
  python - <<'PY'
import asyncio, os, secrets, subprocess
from pathlib import Path
import httpx
from backend.core.config import get_settings
from backend.schemas.agent_schemas import AssetPrompt
from backend.services.art_pipeline import _render_png
from backend.services.audio_generator import LocalAudioEngine
from backend.services.llm_client import LLMClient
from backend.services.prompt_start import PromptPreferences

out = Path(os.environ["KOTODAMA_BENCHMARK_OUTPUT"]) / "probes"
out.mkdir()
s = get_settings()

async def probe():
    llm = LLMClient(max_repair_retries=0)
    model = s.model_for_role("designer")
    try:
        answer = await llm.generate(model=model, role="designer", temperature=0,
            prompt='Return only {"genre":"adventure"}', response_model=PromptPreferences)
        reply = answer.model_dump_json(exclude_none=True)
        print(llm.backend, model, reply)
        (out / "reply.json").write_text(reply)
        if answer.genre != "adventure":
            raise ValueError("Unexpected LLM reply")
    finally:
        await llm.close()
    prompt = AssetPrompt(slot="player", style="pixel-art", prompt="pixel art lighthouse keeper")
    async with httpx.AsyncClient(base_url=str(s.comfyui_url), timeout=300) as client:
        await _render_png(client, prompt, out / "player.png", secrets.randbits(63))

def check_clip(path, seconds):
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", path,
                                  "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])
    print(path, len(pcm) / 32000, "seconds")
    if not any(pcm) or abs(len(pcm) / 32000 - seconds) > 0.1:
        raise ValueError(path)

asyncio.run(probe())
audio = LocalAudioEngine()
check_clip(audio.generate_bgm("theme", "coastal adventure", 10, True, str(out)), 10)
check_clip(audio.generate_sfx("bell", "single bell strike", str(out)), 5)
PY
  cd "$KOTODAMA_BENCHMARK_OUTPUT/probes"
  sha256sum reply.json player.png theme.ogg bell.wav > SHA256SUMS
  cat SHA256SUMS
)
```

## Run the unchanged 41a benchmark

In the same shell, privately export `KOTODAMA_BENCHMARK_TOKEN` without the
Bearer prefix. Use a dedicated owner with an active plan, at least ten
generation tokens and a login valid for the batch. Check expiry before starting.
The API defaults to a 30-minute login. The runner reuses one token and allows
3,600 seconds **per case** by default (`KOTODAMA_BENCHMARK_TIMEOUT`).
This example assumes the API on port 8000, its workspace mounted at
`$PWD/workspace` and the worker's host IPC directory in `GODOT_IPC_BIND`.
Adjust paths to match the deployment.

```bash
(
  set +x
  set -eu
  : "${KOTODAMA_BENCHMARK_TOKEN:?export the owner token privately}"
  : "${KOTODAMA_BENCHMARK_OUTPUT:?run the probes first}"
  (cd "$KOTODAMA_BENCHMARK_OUTPUT/probes" && sha256sum -c SHA256SUMS)
  export KOTODAMA_BENCHMARK_URL=http://127.0.0.1:8000
  export WORKSPACE_ROOT="$PWD/workspace"
  export GODOT_WORKER_SOCKET="${GODOT_IPC_BIND:?set the shared IPC directory}/godot.sock"
  test -S "$GODOT_WORKER_SOCKET"
  KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live
)
```

Require a passing `test_live` (one passed, one scripted skip). Preserve the fresh
`live-*/` directory and read the [scoring rules](README.md#read-the-evidence).
Confirm serial execution from job times. A client timeout can leave work
running on the API. Report overlaps and keep failures without reposting.

## Evidence still required

- One row per fixed ID from `adv-01` to `adv-10` in order. Include run/job IDs,
  Web ZIP hash, ordered goal events, `goal_passed`, `passed`, media checks,
  `seconds.total`, stage times, timeout, failure stage and supported cause.
  Keep `results.jsonl`, `summary.json`, case reports, logs and frames.
- Report separate counts out of ten for verified Web downloads, unedited
  wins under `passed` and complete media. Show goal-only hits separately.
  Require `missing_slots == []`, check requested animation strips and decode
  each track in `data/audio.json` against `assets/music/*.ogg` and
  `assets/audio/*.wav` in the matching `.web-sources/<project_id>/<run_id>/`.
  Check the bell in adv-04 and music and walking in adv-10 even if omitted
  from the generated requests. Distinguish missing evidence from failure.
- Open the actual live Web builds in the browser. Repeat the [41a control
  sample](../artifacts/phase-41a/web.log) (adv-01, hold D for one second),
  then check adv-04 (E at the bell) and adv-10 (walk with music).
  Record browser version, build hash, input,
  before/after frames and audible output after a click with a browser audio
  recording. Mark unavailable builds explicitly. Worker dummy audio cannot
  establish audibility.
- Summarize durations, including timeouts. Rank up to three evidenced primary
  causes by affected case count, linking case IDs and log excerpts. Leave
  unresolved failures unattributed. Exclude credentials and raw headers.
