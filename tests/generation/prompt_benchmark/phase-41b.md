# Phase 41b — Fedora 45 / Ryzen AI Max+ 395

**IN PROGRESS.** The hardware series is complete. Browser control and sound
remain unverified because none of the three sample builds was published.

## Target run on 2026-12-20

The unchanged [41a runner](runner.py) sent only the ten [fixed descriptions](adventure.json)
to a separate FastAPI process at revision `5e95a27c2cb854e08557b7c6102a2fedd72ba693`.
The [live rows](../artifacts/phase-41b/results.jsonl) include IDs, hashes, seeds, timings
for each visit to each stage and the 41a verdicts. The [case log](../artifacts/phase-41b/cases.log)
pairs the POSTs with provider errors or job times and Godot reports.
All times below are wall seconds per case, including admission and internal retries.

**10/10 attempts recorded, 4/10 admitted.** Verified Web ZIPs **0/10 (0%)**,
unedited wins **0/10 (0%)**, ordered goals observed **0/10 (0%)** and
complete media confirmed **0/10 (0%)**. All ten media verdicts are unknown.
No project reached the automatic export snapshot, so no final inventory
could be checked. No export job IDs, ZIP hashes or route events exist.
[Runner summary](../artifacts/phase-41b/summary.json)

| Case and log | Total s | Web | Goal observed | Win | Final media | Terminal evidence |
|---|---:|---|---|---|---|---|
| [adv-01](../artifacts/phase-41b/cases.log#L4) | 629.4214 | No | No | No | Unknown | Playtest 5/100, undeclared GlobalSignalBus |
| [adv-02](../artifacts/phase-41b/cases.log#L31) | 50.0089 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-03](../artifacts/phase-41b/cases.log#L39) | 308.1904 | No | No | No | Unknown | Playtest 5/100, undeclared GlobalSignalBus |
| [adv-04](../artifacts/phase-41b/cases.log#L66) | 47.8492 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-05](../artifacts/phase-41b/cases.log#L74) | 47.9365 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-06](../artifacts/phase-41b/cases.log#L82) | 48.0445 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-07](../artifacts/phase-41b/cases.log#L90) | 432.0967 | No | No | No | Unknown | Playtest 15/100, undeclared GlobalSignalBus |
| [adv-08](../artifacts/phase-41b/cases.log#L121) | 47.9119 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-09](../artifacts/phase-41b/cases.log#L129) | 48.0664 | No | No | No | Unknown | start-prompt 503, peg-native parse failure |
| [adv-10](../artifacts/phase-41b/cases.log#L137) | 317.5005 | No | No | No | Unknown | Playtest 25/100, invalid connect() arguments |

The ten cases took 1,977.0264 s in total (mean 197.70 s, median 49.04 s,
range 47.85–629.42 s). None hit the 3,600 s timeout. The four jobs had one
claim each and no overlapping run intervals. The other six failed before
admission. There were ten POSTs, with no repost or manual edits.

### Two observed causes

1. **6/10 — llama.cpp failed to parse the response.** For 02, 04, 05, 06,
   08 and 09 the final preferences call generated 4,096 tokens. The server
   reported a mismatch with the expected `peg-native` format and returned
   HTTP 500. The API mapped this to 503. The logs establish the failure
   point but do not establish why the model produced that output.
2. **4/10 — generated scripts failed Godot import.** Each admitted project
   ran two 900-frame playtests before rollback. The final imports for 01,
   03 and 07 referenced `GlobalSignalBus` where the [autoload](../../../godot_core/project.godot#L20)
   is `SignalBus`. In adv-10 the final script passed an `AudioPlayer` where
   `connect()` required a `Callable`. The final attempts logged 12, 16, 28
   and 59 error lines respectively. In each case the [engine error penalty](../../../backend/agents/playtester.py#L57)
   alone capped stability at 25, below the required 60. The worker's ordinary
   movement test cannot prove a benchmark goal.

### Media and browser

[Intermediate object checks](../artifacts/phase-41b/intermediate.json) found
10, 6, 5 and 2 static slot PNGs for 01, 03, 07 and 10 respectively. The
idle, walk and attack strips for 01, 07 and 10 passed `check_atlas` with
the pose guides. FFmpeg decoded a 60 s theme and 5 s UI effect for every
admitted project. These uploads survived rollback. The final
`.web-sources` inventories and `missing_slots` remain unavailable.

**Browser checks remain open.** [Chromium 161.0.8219.4](../artifacts/phase-41b/browser.log)
requested owner status and Web metadata for all four projects. All four Web exports were
`blocked`, and the metadata requests returned HTTP 501. No sample could open a canvas.
The one-second D press in adv-01 and the musical walk in adv-10 could not be tested.
For adv-04 no project existed to try E at the bell.
There are no browser frames or post-click recordings for these cases.

### Run configuration

- [Platform and weight hashes](../artifacts/phase-41b/platform.log) cover Fedora 45,
  kernel 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395 (16 cores, 32 threads), Radeon 8060S
  (`gfx1151`), amdgpu, Mesa 26.2.8 and FFmpeg 9.0.3. The OS reported 65,450,760 KiB of RAM
  and amdgpu reported 64 GiB of VRAM. The account could read and write both GPU devices.
- The audio checkpoints were present locally. During preparation we fetched the GGUF
  and SDXL checkpoints and matched both SHA-256 digests to the source revisions.
  llama.cpp b13533 served Qwen3-30B-A3B-Instruct-2507 Q4_K_M (Unsloth) via the
  OpenAI-compatible endpoint on port 8080 for both role groups. No per-role overrides,
  VLM or remote fallback. Vulkan0 used RADV STRIX_HALO with 49/49 layers offloaded,
  one server slot, 49,152 context tokens and flash attention enabled. The client
  retained the 4,096/16,384 output budgets, 300 s timeout and three schema repairs.
- ComfyUI 0.49.0 used PyTorch 2.14.1+rocm7.2 on the 8060S. Its `cuda:0` label
  refers to HIP. SDXL Base 1.0 and CLIP used FP16, the VAE FP32. The repository
  workflow used 30 Euler steps. Both audio servers used CPU builds of PyTorch
  without integer quantization. ACE-Step 1.5.0 (API 1.0, torch 2.10.0+cpu)
  ran v15-turbo with Qwen3-Embedding-0.6B and VAE (BF16 files, FP32 CPU execution).
  The optional 5 Hz LM was disabled. Stable Audio API 0.1.0 (torch 2.7.1+cpu)
  served Stable Audio 3 Small-SFX with half precision disabled (FP32 model,
  BF16 T5Gemma file).
- Python 3.12.16, FastAPI 0.115.0 and LangGraph 0.2.35 ran locally with a fresh
  SQLite database, LangGraph MemorySaver and RustFS 1.1.0 behind the
  MinIO client. The progress service fell back to memory with Redis unavailable.
  The dedicated Diamond owner started with 20 generation tokens and a 900-minute
  login. The worker ran the unchanged `docker/godot_worker.py` as PID 1 under
  Bubblewrap with its own network namespace, Xvfb, software OpenGL, dummy audio
  and Godot 4.3.stable.official.77dcf97d8 with matching single-thread Web templates.
- [Isolation checks](../artifacts/phase-41b/isolation.log) were taken before the probes
  and on both sides of the series. The native runner, API, model servers and storage
  joined one network namespace (`unshare -Urn`, `ip link set lo up`, then `nsenter`).
  Only loopback was available. External TCP/443 returned `ENETUNREACH`, local
  health checks succeeded and the worker used a private Unix socket. The desktop
  outside the benchmark namespace retained its network connection.
- [Four probes](../artifacts/phase-41b/probes.log) ran in order through the production
  clients. The reply was `{"genre":"adventure"}`. The 512×512 PNG showed a lighthouse
  with no visible keeper. The melody and a single decaying strike were audible
  in the decoded 10 s Vorbis and 5 s PCM clips. These checks cover inference and
  file integrity only. Browser playback needs separate evidence.

### Sampled peaks

[Timestamped maxima](../artifacts/phase-41b/peaks.json) cover the four probes
and ten cases, with 2,016 samples at a nominal one-second interval. A sampler
restart left one 3.742 s interval from 09:36:06.930 to 09:36:10.672 UTC during
01. No interpolation was used. Shorter spikes may have gone unobserved.

| Metric | Probes | Ten prompts |
|---|---:|---:|
| Host RAM used, GiB | 27.787 | 34.041 |
| Card VRAM used, GiB | 33.728 | 33.867 |
| Card GTT used, GiB | 0.392 | 1.470 |
| GPU busy | 99% | 100% |
| llama.cpp RSS, GiB | 0.183 | 8.166 |
| ComfyUI RSS, GiB | 7.215 | 2.219 |
| ACE-Step RSS, GiB | 13.474 | 14.055 |
| Stable Audio RSS, GiB | 3.029 | 3.034 |
| API RSS, GiB | 0.154 | 0.238 |
| RustFS RSS, GiB | 0.217 | 0.246 |
| Worker RSS, GiB | 0.022 | 0.703 |
| Runner RSS, GiB | — | 0.154 |

Host usage is `MemTotal - MemAvailable`. RSS sums sampled `VmRSS` for each
service and visible child processes. Card totals use amdgpu's
`mem_info_vram_used`, `mem_info_gtt_used` and `gpu_busy_percent` on card1.
The card includes other desktop activity. Per-process DRM fdinfo recorded up
to 21.775 GiB of VRAM for llama.cpp and 11.329 GiB for ComfyUI. ComfyUI's
engine-time counters were unavailable. Do not sum these peaks. They may occur
at different times and include shared allocations.

The private output is `workspace/phase-41b.An2Z7ucw/live-a5wg8raj/`.
The parent contains `probes/` and `telemetry.csv`. Godot logs and frames are under
`workspace/<run_id>/playtests/`. The telemetry CSV SHA-256 is
`acad92adb4c48fd30919fd0593aefb44ae0956102edfee6eff6b8aa9ecc61d0e`.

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

## Evidence checklist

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
