# H48 · Fedora acceptance and separate 2D regression

## Fedora rerun · 2026-12-30 · DONE

| Live collection | Starts | ZIP | Route / goal | Required media | Wins | Chromium with input and audio | Charges | Open reservations |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [H46 A](../../live/artifacts/h48/rerun/a/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 10 | 0 |
| [H46 B](../../live/artifacts/h48/rerun/b/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 10 | 0 |
| [Phase 41](../../live/artifacts/h48/rerun/flat/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 10 | 0 |

All three collections used their own manifests and scoring rules. The
[verification log](../../live/artifacts/h48/rerun/verification.txt) includes
the planning diagnostics, command summaries and independent audio rechecks.
The [original failed collection](#original-collection) remains
available below.

### H46 on the corrected planner

Both series ran consecutively in UTC+05. [A](../../live/artifacts/h48/rerun/a/observations.log)
ran 17:19:14–17:28:46 and [B](../../live/artifacts/h48/rerun/b/observations.log)
ran 17:28:46–17:38:15. The read-only audits for [A](../../live/artifacts/h48/rerun/a/audit.json)
and [B](../../live/artifacts/h48/rerun/b/audit.json) matched every start to a
single claim, publication, owner download and debit. No lease remained.
The 20 downloads ranged from 8,310,528 to 9,324,213 bytes. The browser
cohort comprised 04, 08 and 10. Recorded window matches, worker frames,
input checkpoints and ZIP hashes are in the [A](../../live/artifacts/h48/rerun/a/rows.jsonl.gz)
and [B](../../live/artifacts/h48/rerun/b/rows.jsonl.gz) observations.

* In 07 both runs opened the saved game with a workbench at (2, −2.5),
  four coins and zero leaves. The same cooking operation resumed. The
  remaining time decreased from 19,583.33 to 19,200 ms. The two journal
  entries were the construction and the start of cooking. Core logged a
  duplicate transition to PLAYING during scene recreation.
* In 08 each independent replay observed 38 distinct walk positions at
  step 1 and 32 attack positions at step 11. The browser recorded both
  themes and one matching hit in the attack window. The [A](../../live/artifacts/h48/rerun/a/h10.json.gz)
  and [B](../../live/artifacts/h48/rerun/b/h10.json.gz) worker proofs also
  show advancing clips before export.
* The separate worker control accepted [movement](../../live/artifacts/h48/rerun/control.json.gz)
  and rejected the [disabled variant](../../live/artifacts/h48/rerun/disabled.json.gz).
  Both [legacy](../../live/artifacts/h48/rerun/save/bot.log) and
  [Web persistence](../../live/artifacts/h48/rerun/save/trace.json) probes passed.

Raw H46 output is private under `a/live-dpnmthc1/` and `b/live-uaewojqy/`
in the rerun directory. To reproduce the compact H10 checks pass
`--h10 "$run/h10.json.gz"` to the H46 audit command below. It reads
the exact job input and first worker log, verifies the reconstructed IR
and replays the route checks before writing a new file.

### H44

All 12 measured runs passed the [original limits](../../fixtures/web_budget_v3.json).
The [report](../../live/artifacts/h48/rerun/budget/report.json) also includes
four warmups. The table shows maxima across the three scored runs in each
group, including the worst per-run frame p95. Times are in milliseconds.

| Scene | Cache | ZIP bytes | Frame p95 | First control | Transition |
|---|---|---:|---:|---:|---:|
| Lighthouse | Cold | 9,324,124 | 16.67 | 940.7 | 16.67 |
| Lighthouse | Warm | 9,324,124 | 16.67 | 923.8 | 16.67 |
| Dense | Cold | 9,347,431 | 16.67 | 996.9 | 16.67 |
| Dense | Warm | 9,347,431 | 16.67 | 968.0 | 16.67 |

The [paid start](../../live/artifacts/h48/rerun/budget/ledger.json) incurred
one debit and left no reservation. The dense fixture used a separate project.
The [three GLB files](../../live/artifacts/h48/rerun/budget/models.json) matched
the isolated Blender 4.5.18 LTS worker cache, covering 1 hero, 3 workers and
18 tables.

### Phase 41 live regression

[Ten fresh 2D games](../../live/artifacts/h48/rerun/flat/results.jsonl)
ran 17:49:33–18:16:04 UTC+05. All reached the required goal, with stability
75–100 and zero runtime errors. The scripted profile was skipped in this
live invocation. [Schema retries](../../live/artifacts/h48/rerun/flat/validation.log)
included orphan dialogue nodes on 08. The next reply repaired the dialogue
within the original request. The [audit](../../live/artifacts/h48/rerun/flat/audit.json)
matched all ten downloads to publications and debits. ZIP sizes ranged
from 9,733,015 to 10,736,239 bytes. Only the hybrid games use H44 limits.
The [media inventory](../../live/artifacts/h48/rerun/flat/media.log)
verified 30 four-frame strips and decoded 20 tracks.

The three Chromium checks used the actual owner ZIPs and private audio
monitors after [local service checks](../../live/artifacts/h48/rerun/flat/services.log).
Holding D in [01](../../live/artifacts/h48/rerun/flat/adv-01/chromium.log)
and [10](../../live/artifacts/h48/rerun/flat/adv-10/chromium.log) produced
movement and advancing walk frames followed by idle. Both recordings matched
their own music in 22/22 windows. In [04](../../live/artifacts/h48/rerun/flat/adv-04/chromium.log)
the music matched 44/44 windows. The [bell check](../../live/artifacts/h48/rerun/flat/adv-04/soundcheck.log)
measured residual correlation 0.0048 at spawn and 0.9437 near the bell.
The original [recording](../../live/artifacts/h48/rerun/flat/adv-04/browser.wav)
retains the full mix. Private files are in `flat/results/live-5h900n8z/`
and `web44/2026-12-30T17:38:24+05:00/`.

### Reproduction of the failures

The old A/B observations and private logs identify the last validation errors but
do not record the full declined proposals. We ran planner-only diagnostics on
`a0fefab` (same backend as `87e0463`) and `b3f6561` under the original local
Qwen settings. [Last replies](planner_replies.json) pair the historical
reproduction with the corrected planner. The [offline tests](test_stabilization.py)
also cover the distinct failure in 07 on BASE. None of these diagnostics
created an owner project or contributed a scored row.

| Game | Cause and correction |
|---|---|
| 01 | An invented pre-funded second wallet made a token trip preview-only. BASE already generated the correct trip. The older response now triggers a repair within the same request. Explicit wallet previews stay separate. |
| 02 | The model bound the kettle twice while trying to express two orders in a one-order contract. The follow-up starts only after successful ingredient debit. A rejected batch preserves the served ticket. The same transition restores the journal. |
| 05 | The model used a door to the same zone for a gap in a partition. Three mobile allies now use H22 navigation through physical geometry. The counter attendant stays put. |
| 06 | The planner omitted the exit and yard. The protected right-hand door and its return now use the funded H47 trip. H46 tests blocked placement, demolition and repeated Delete separately. |
| 07 | A bench was represented as a static exchange. In the previous preview it refunded its own price. On BASE it failed validation. Construction now uses H24 and cooking uses H14 in the same room. H46 actually discards the scene and autoload before reading the H19 record. |
| 08 | The H20 hero had only a capsule mesh. The requested built-in visual uses H34 joints and clips. Movement follows actual velocity. H15 confirmed damage starts the animation without a second strike. Imported H35 models keep their contact timing. |
| 09 | The model assigned a token grant to a hatch trigger. Its condition now checks a live workbench. Cooking requires a prior visit to the other room. The pre-publication route also tries to cook early. |

The three historical HTTP 502s were schema or semantic failures before job
creation. No transport retry, timeout increase or worker change was necessary.
The compact vocabularies describe a three-person passage, a removable workshop,
two one-second orders, a kitchen with a saved timer, and a build-gated trip
followed by a one-second order. The model supplies IDs and economic terms.
The planner checks canonical expansion and H10 exercises the supported routes
before publication. Other profiles still need their own proof. H49–H51
previews remain unbilled. The H52 optional floor pack is outside this run.

### Collection protocol

The private root was `workspace/h48r-oTzkNyOh/`. [Preflight](../../live/artifacts/h48/rerun/preflight.txt)
records the device, local weight checks against the previous manifest and
SHA-256 of every changed backend file in the measured checkout. All collections
used the same local clone of `b3f6561` plus those changes, without a project
`.env`. The Phase 41 runner records the clone's base revision. Only the H10
driver gained observations of formation and advancing clips. The H46 corpus,
input probe, scorer, browser cohort, 480 s deadline, Phase 41 sources and H44
limits were unchanged. The commands in [Reproduce](#reproduce) still apply.

An initial attempt was stopped during the independent replay of 02 after an
offline test exposed an H25 routing regression. It made two starts. The
worker was stopped before the second observation and the remaining connections
failed. The planner now preserves requests for workers and relocation.
The interrupted directory `pilot/` contributes no rows. A and B started from
scratch on the corrected sources with fresh processes, SQLite databases,
workspaces, test owners and output directories. Each private network namespace
had loopback only. No repair via a second POST, edit or manual export was used.

## Original collection

**IN PROGRESS on 2026-12-29.** Both complete H46 collections missed the proposed release gate.
Each needed ten automatic owner ZIPs, ten independently verified wins,
complete required media for all ten games and three browser passes. The
[H46 corpus](../ir3_benchmark/cases.json) and the [Phase 41 adventures](../prompt_benchmark/adventure.json)
have separate denominators. A later successful project cannot replace a failed attempt.

| Live collection | Starts | ZIP | Route / ordered goal | Required media | Wins | Chromium | Generation charges | Open reservations |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [H46 A](../../live/artifacts/h48/a/summary.json) | 10 | 4 | 4 | 3 | 3 | 3/3 | 4 | 0 |
| [H46 B](../../live/artifacts/h48/b/summary.json) | 10 | 4 | 4 | 3 | 3 | 3/3 | 4 | 0 |
| [Phase 41](../../live/artifacts/h48/flat/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 10 | 0 |

### Phase 41

The [fresh results](../../live/artifacts/h48/flat/results.jsonl) cover
21:12:43–21:39:07 UTC+05. They use the accepted manifest, driver,
runner, live entry point and scorer unchanged since
`55928cbd667226382f5fda9b71a1894b3011947e`. All ten
[starts](../../live/artifacts/h48/flat/observations.log) returned 200.
Median case time was 157.07 s, stability 65–100, zero deaths and runtime
errors. [Validation retries](../../live/artifacts/h48/flat/validation.log)
included orphan dialogue nodes on 08. The next reply repaired the dialogue
within the original request. The worker observed the postmaster conversation
and the start of the mail quest.

[The audit](../../live/artifacts/h48/flat/audit.json) matched all ten jobs,
claims, run and Web IDs, ZIPs and generation debits. Balance went from
20 to 10. No leases or reservations remained. The owner downloads ranged
from 9,672,572 to 10,657,798 bytes. H44's 10 MiB limit applies to the
hybrids only. The [inventory](../../live/artifacts/h48/flat/media.log)
found all requested PNGs, verified 30 four-frame strips against pose guides
and decoded 20 requested tracks. [First-frame player matches](../../live/artifacts/h48/flat/hero.log)
had RGB RMS errors of 0.683–0.772 on a 0–255 scale.

The [local service checks](../../live/artifacts/h48/flat/services.log)
include four real client probes and hashes of the existing local Phase 41
observation helpers. No new generation was requested for Chromium. Each
case used the matching owner ZIP over private loopback. The 960×540
browser frames and 16 kHz mono recordings come from the original protocol.

* [01](../../live/artifacts/h48/flat/adv-01/chromium.log) held D for
  1.062 s and [10](../../live/artifacts/h48/flat/adv-10/chromium.log) for
  1.052 s. Each moved right, advanced through walk frames and returned
  to idle. Both [01](../../live/artifacts/h48/flat/adv-01/browser.wav)
  and [10](../../live/artifacts/h48/flat/adv-10/browser.wav) matched their
  own music in 22/22 quarter-second windows at correlation ≥ 0.50.
* [04](../../live/artifacts/h48/flat/adv-04/chromium.log) pressed E
  [at spawn](../../live/artifacts/h48/flat/adv-04/far.png), walked left
  and up, then pressed E [near the bell](../../live/artifacts/h48/flat/adv-04/at-target.png).
  The [unmodified mix](../../live/artifacts/h48/flat/adv-04/browser.wav)
  matched the music in 44/44 windows. After subtracting the aligned
  music for analysis, [strike correlation](../../live/artifacts/h48/flat/adv-04/soundcheck.log)
  was 0.0313 far and 0.8751 near. The worker separately observed
  `interact:bell` followed by `sfx`.

### H46

A ran from 20:57:35 to 21:04:51 and B from 21:04:51 to 21:12:05
on 2026-12-29 UTC+05. Every ID had one HTTP start and the same 480 s
deadline. The [A log](../../live/artifacts/h48/a/observations.log) and
[B log](../../live/artifacts/h48/b/observations.log) keep the failed
validation attempts, including recoveries within one POST.

| ID | A seconds | B seconds | Outcome in each series |
|---|---:|---:|---|
| 01 | 14.825 | 14.903 | HTTP 200, plan only |
| 02 | 30.706 | 30.738 | HTTP 502, kettle rejected as the order station |
| 03 | 43.829 | 43.941 | Won |
| 04 | 112.572 | 112.564 | Won, including Chromium |
| 05 | 11.447 | 11.566 | HTTP 502, door did not change zones |
| 06 | 1.510 | 1.508 | HTTP 200, plan only |
| 07 | 10.276 | 9.974 | HTTP 200, plan only. In-progress order reopen unverified |
| 08 | 61.579 | 60.662 | ZIP, route and Chromium passed. Missing walk and attack playback |
| 09 | 17.839 | 17.725 | HTTP 502, trapdoor lacked a unique declared grant owner |
| 10 | 126.682 | 125.403 | Won, including Chromium |

A `planned` response is an unbilled preview in
[`start_from_prompt`](../../../backend/api/generation.py). Six requests per
series stopped before project creation. For 08 the worker saw no advancing
clips at steps 1 and 11. All 15 clip observations were empty. Both themes
and the hit were audible. Each published 08 consumed one token because the
accepted game had completed before the independent media check.

The [A audit](../../live/artifacts/h48/a/audit.json) and
[B audit](../../live/artifacts/h48/b/audit.json) bind prompt, owner, operation,
release, download and recording. All eight project IDs equalled their run
IDs. Each claim was unique, each completed generation had one matching
debit and no live lease remained. H45 candidate, published and replay hashes
matched. [A observations](../../live/artifacts/h48/a/rows.jsonl.gz) and
[B observations](../../live/artifacts/h48/b/rows.jsonl.gz) include actual input
checkpoints and waveform matches for 04, 08 and 10 on 8060S WebGL 2 at
1280×720. The [A](../../live/artifacts/h48/a/hyb-08.png) and
[B](../../live/artifacts/h48/b/hyb-08.png) frames show the final 08 state.
All eight downloads fit the ZIP limit. Frame measurements belong to the
separate H44 scenes.

### H47 · historical evidence only

Offline replay of [first use](../../live/artifacts/h47/first/summary.json)
confirmed 2/5 and three HTTP 502s. The [post-fix regression](../../live/artifacts/h47/regression/summary.json)
scored 5/5 with 3/3 Chromium. The price pair left 11 and 5 coins.
In both series the flight probe returned 422 with no debit outside the five.
[Two interrupted regressions](../ir3_novel_inputs/README.md#regression-after-changes)
remain excluded. No new H47 inference was counted in H48.
### H44 and persistence

[Hardware results and all four profiles](../../live/artifacts/h48/budget/report.json)
use the [original limits](../../fixtures/web_budget_v3.json). For each scene
and cache state the first run was a warm-up. All 12 subsequent runs passed
at 1280×720, DPR 1. Each row gives the worst measurement across three runs.

| Scene | Cache | ZIP bytes | Frame p95 ms | First movement ms | Transition gap ms |
|---|---|---:|---:|---:|---:|
| Limit | Both | 10,485,760 | 33.3 | 3,500 | 150 |
| Lighthouse | Cold | 9,319,535 | 16.67 | 949.9 | 16.67 |
| Lighthouse | Warm | 9,319,535 | 16.67 | 926.3 | 16.67 |
| Dense | Cold | 9,343,357 | 16.67 | 974.9 | 16.67 |
| Dense | Warm | 9,343,357 | 16.67 | 956.5 | 16.67 |

Peak sampled browser RSS was 1,434 MiB. The warm planner median was
3.344 s. The independent generation took 46.370 s to automatic publication.
The [ledger](../../live/artifacts/h48/budget/ledger.json) shows its one debit.
Four planner-only calls and the manually assembled dense fixture added none.
The [three GLB resources](../../live/artifacts/h48/budget/models.json) matched
the H32 cache files byte for byte. Bindings covered one hero, three workers
and 18 tables. This was a cold build with shared resources.

In all 16 browser traces H27 checked the final state against reload and
reopen. Separately, `make test-ir3-save-live` passed both the [native legacy
check](../../live/artifacts/h48/save/bot.log) and [browser checks](../../live/artifacts/h48/save/trace.json)
including migration, recovery, foreign data and resumed cooking
(4,133.33 ms paused, 3,866.67 ms resumed). Neither result fills the
missing H46 07 acceptance slot.

### Candidate and conditions

Started on `h47-ir3-novel-inputs`, clean and up to date with its tracking branch.
The measurements ran from a separate clean local clone of `h48-ir3-acceptance`
at `87e0463ac74603721c7e854bc11997e08537d974`. The clone had no project
`.env`. No application, planner, worker, prompt, route or scoring changes
between collections. [Before the first POST](../../live/artifacts/h48/preflight.txt)
we recorded the machine, sources, local weights, limits and cohorts.
The strict H targets are the proposal in this card. A test passing means
the run was collected or the recorded evidence checked.

* Fedora 45, kernel 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395, 128 GiB
  configuration. Linux reported 65,450,652 KiB and amdgpu 64 GiB VRAM.
  Mesa 26.2.8, RADV STRIX_HALO, Radeon 8060S at c9:00.0,
  throughput-performance, performance governor. Under
  `DRI_PRIME=pci-0000_c9_00_0` this was Vulkan0. ROCm required
  `ROCR_VISIBLE_DEVICES=1` to select the same device instead of the RX 9070 XT.
* Python 3.12.16, FastAPI 0.115.0, LangGraph 0.2.35, Playwright 1.66.1,
  Chromium 161.0.8219.4. The private Godot 4.3.stable.official.77dcf97d8
  worker used Xvfb, software GL and the single-threaded Web release template.
  Only the worker ran game import, playtests and export. Chromium played
  the owner downloads. Audio captures used private output monitors.
* llama.cpp b13533 served local Qwen3-30B-A3B-Instruct-2507 Q4_K_M
  via the OpenAI-compatible API. H46 and H44 used one slot, Vulkan0,
  99 requested GPU layers, 16,384 context, 16 threads and CPU procedural
  sound. H46 needed no image, external audio or model geometry service.
  H44's dense scene also used the isolated Blender 4.5.18 LTS worker and
  H32 cache. No model was needed for the separate H19 probe.
* Phase 41 used 49,152 context, one slot and flash attention for both
  model groups. Output limits were 4,096 / 16,384 tokens, 300 s and three
  schema repairs. VLM and remote fallback were off. ComfyUI 0.49.0 (torch 2.14.1+rocm7.2) used SDXL Base
  1.0 FP16 with FP32 VAE. ACE-Step 1.5.0 v15-turbo (torch 2.10.0+cpu) with Qwen3-Embedding-0.6B
  and VAE used BF16 files on FP32 CPU, optional 5 Hz LM off. Stable Audio
  Small-SFX (API 0.1.0, torch 2.7.1+cpu) used FP32 CPU with BF16 T5Gemma weights. No integer audio
  quantization. FFmpeg 9.0.3 decoded the media.
* All weights were already local. Fresh network namespaces had only
  loopback, no default route and external TCP returned `ENETUNREACH`.
  IPC remained available. Workers had their own Bubblewrap namespaces.
  Each H46 series restarted the model, API, worker and browser, with new
  temporary SQLite, test Diamond account, workspace, cache and evidence
  root. Owner 1 is local to each DB. Phase 41 had a separate registered
  test owner, API, DB, workspace, RustFS 1.1.0 store and media processes.
  The API used memory for progress and LangGraph checkpoints. No checkout
  or payment service was involved.

## Reproduce

Keep the same device mapping, versions, deadlines and limits. Use the
[H44 worker setup](../ir3_web_budget.md#private-fedora-worker-used-for-this-profile)
and [H46 planner setup](../ir3_benchmark/README.md#reproduce) in a private
loopback environment. Run A then B. Restart services and create a fresh root
for each invocation. Never point pytest's base temp at an existing work area.

```bash
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S GODOT_CORE_PATH="$PWD/godot_core"
export KOTODAMA_IR3_PLANNER_PORT=18046 LLM_DESIGNER_MODEL=qwen3-h46
mkdir -p workspace
run=$(mktemp -d "$PWD/workspace/h48-XXXXXXXX")
IR3_BENCHMARK_ARTIFACTS="$run" PYTEST_ADDOPTS="--basetemp=$run/pytest" \
  /usr/bin/time -v make test-ir3-benchmark-live > "$run/live.log" 2>&1
python -m tests.generation.ir3_acceptance.audit h46 "$run"/live-* \
  "$run/pytest/test_series0/workspaces" "$run/pytest/test_series0/ownership.db" "$run/live.log"
```

For the independent probes use `make test-ir3-benchmark-worker-live` and
`make test-ir3-save-live`. For [H44](../ir3_web_budget.md#reproduce)
use port 18044, alias `qwen3-h44`, `BLENDER_DIR` and `IR3_GODOT_WORKER_PID`.
Run `/usr/bin/time -v make test-ir3-web-budget-live` on an otherwise idle
GPU. Use a non-root UID in the outer namespace. On this host we set up
loopback with `unshare -Un --map-current-user --keep-caps`, then dropped
inherited and ambient capabilities with `setpriv` before starting the
workers and test in that namespace. Keep both workers in their own scopes.

For [Phase 41](../prompt_benchmark/README.md#run-all-ten) set a fresh `run` directory, the local API
origin, private test bearer, shared `WORKSPACE_ROOT`, `GODOT_WORKER_SOCKET`
and a fresh `KOTODAMA_BENCHMARK_OUTPUT`. Keep the stock 2 s poll and
3,600 s per case. Check the provider probes before the first start.

```bash
KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live > "$run/live.log" 2>&1
python -m tests.generation.ir3_acceptance.audit phase41 "$KOTODAMA_BENCHMARK_OUTPUT"/live-* \
  "$WORKSPACE_ROOT" "$private_sqlite_file" "$run/live.log"
```

The two runners post only the frozen text once per case. Neither script
reposts, edits or requests a manual export. The Phase 41 browser checks are
separate from its pytest collector. Follow the [original procedure](../prompt_benchmark/phase-41d.18.md#chromium-evidence)
on the three preselected ZIPs. Missing builds and live prerequisite skips
cannot count as successes.

`make test-ir3-acceptance` runs offline. It exercises both start-prompt paths
with mocked transports, replays saved observations through the original
scorers, and checks billing and capture links. The read-only audit above
additionally requires the private raw downloads, workspaces, logs and DBs.
It checks each member against the published bundle and rehashes the 3D
source, frames and PCM. The compact evidence excludes credentials,
private databases and generated game code.

[Verification commands, prerequisite failures and test tails](../../live/artifacts/h48/verification.txt)
cover the original checkout. The private evidence root on the test machine was
`workspace/h48-gdvLEC5w/`. Full H46 downloads, worker output and monitor
WAVs remain in `a/live-ec0jpwnx/` and `b/live-5pl76b2z/`. Phase 41 used
`flat/results/live-g4pke3ob/`. The budget packages are in
`web44/2026-12-29T21:39:31+05:00/`. Keep the surrounding directories private.
