# P02 · H48 after H54 and P01

**Acceptance failed on 2026-12-31.** The clean candidate was
`e161294555d98c4d51292ae1a5d645ab5d9cafa2` on `codex/p02-kotodama`.
All three collections used this exact checkout. Release and P03 remain blocked.

| Collection (UTC+05) | Starts | Automatic owner ZIPs | Routes or goals | Full media | Wins | Chromium | Debits | Open reserves / leases | Median / max (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| H46 A · 11:51:43–12:03:09 | 10 | 10/10 | 9/10 | 9/10 | 8/10 | 2/3 | 10 | 0 / 0 | 54.499 / 139.312 |
| H46 B · 12:03:09–12:14:35 | 10 | 10/10 | 9/10 | 9/10 | 9/10 | 3/3 | 10 | 0 / 0 | 54.309 / 138.552 |
| Phase 41 · 12:16:40–12:20:57 | 10 | 0/10 | 0/10 | 0/10 | 0/10 | 0/3 · no ZIP | 0 | 0 / 0 | 25.58845 / 41.8944 |

Each series must independently reach 10/10 in all four game columns and 3/3
in Chromium. [All 30 attempts](attempts.csv) include failures. The median and maximum
use all ten H46 `seconds` or Phase 41
`seconds.total` values, including the HTTP 502. Phase 41 ended before export. Its short times measure
failures. H46 includes its in-run browser checks. All 20 distinct owner
downloads matched their published files and each cost one generation token.
The H10 prepublication checks passed 20/20. Both H46 collections and
the Phase 41 collection exited 0. Each collected ten attempts. The original
auditor verified all three receipts. A successful collection does not
satisfy the release criteria by itself.

In the CSV, 1 means passed and 0 means no credit. A blank Chromium cell is
outside the cohort. `no_zip` means the selected browser check could not run.
[Observations](observations.json) include hashes of the private read-only
audit receipts and captures. Each audio match lists the step, sound and
either the theme correlation or a list of onset sample offsets and
correlations. An empty list means no onset met the threshold.

## First reproducible failure

The frozen [hyb-01 request](../../../generation/ir3_benchmark/cases.json) puts the token
booth on the left and the exit on the right. Both new jobs stored `counter_side=right`.
Against the [previous passing A proof](../h48/rerun/a/h10.json.gz), this was the only
field that differed after validating the two plans with the current `GamePlan3D`
defaults. The [assembler](../../../../backend/services/ir3_planner.py) mirrors the
layout using that field. The plan's own route passed before publication. The independent
[H46 scorer](../../../generation/ir3_benchmark/score.py) rejected both released games
with `step 2: wallet`.

| Frozen inputs through step | Expected | Observed in A and B |
| --- | --- | --- |
| 1–2 · `a46 e10` | Reach booth, receive one brass token | At gate in quay, no operation, empty inventory, HUD `Tokens: 0` |
| 3–4 · `d92 e24` | Cross to deck | At booth in quay, first grant, HUD `Tokens: 1` |
| 5–8 · `a48 e24 a46 e10` | Return to quay, no second grant | End on deck with one token |

The wrong HUD count at step 2 also failed the media check. Each ZIP was ready and
charged once before the independent check. The repeated grant guard cannot be credited
on this path. These observations locate the mismatch in the accepted layout. They do not
establish which earlier code change caused the model choice.

## Controls and Chromium

| Owner ZIP | Input and sound evidence | A | B |
| --- | --- | --- | --- |
| hyb-04 | Click, keyboard and pointer, 22 states, coin at step 5 and no duplicate at 6 | Pass | Pass |
| hyb-08 | 15 states, café → battle → café, coin at 5 and hit at 11 | **Fail** · coin 0.5222 | Pass · coin 0.6310 |
| hyb-10 | Keyboard and pointer, 35 states, coin, hit and placement, blocked and repeated construction quiet | Pass | Pass |

All six H46 recordings matched the saved PCM hashes and reproduced the original
audio observations. In A 08 the [browser check](../../../generation/ir3_benchmark/browser.py)
raised `reaction`. The peak normalized correlation with the coin WAV for
onsets in samples `[285120, 301920)` at 48 kHz was below the unchanged 0.55
threshold. No qualifying coin onset was detected. Both runs had a qualifying
hit and both themes. The independent worker saw 38 walk and 32 attack
positions in each. A lost one win on the browser check despite passing the
worker media check.

In each series 02 rejected an unfunded order, 06 blocked a build on the exit
and refunded removal only once, and 07 restored four coins, zero leaves
and the same running order. Remaining time went from 19,583.33 ms to
19,200.00 ms in A and 19,183.33 ms in B. Both reloads logged the existing
`PLAYING → PLAYING` warning. The separate offline acceptance target passed
58 checks, including duplicate POST, inconsistent settlement and swapped
ZIP or PCM evidence. Archived results contributed no live rows.

## Phase 41 · no playable downloads

- The first setup stopped at the ACE-Step probe with zero game starts,
  jobs or reservations. A fresh setup reproduced the hold. Qwen and the
  ComfyUI PNG probe returned results. Both ACE-Step and Stable Audio served
  real audio over loopback, but the client raised `ContentHoldError` on
  both. The two ACE-Step WAVs had two channels at 48 kHz. The current
  [reviewer](../../../../backend/services/media_policy.py) requires mono
  and a limited non-speech profile. The SFX hold was observed separately.
  The failed probes receive no credit.
- With all services reachable, the original live runner submitted the
  ten frozen prompts to measure the failures. No review was overridden.
  `adv-07` exhausted four `PromptPreferences` validation attempts in one
  request and returned HTTP 502 before creating a job. Nine HTTP 200
  starts each produced one failed job, a `STANDARD_ONLY` hold and a blocked
  Web record. There were no debits, refunds, remaining leases or reservations.
- All nine failed at [localization](../../../../backend/services/orchestration.py),
  which also calls [art rendering](../../../../backend/services/art_pipeline.py)
  before audio. Each job interval contained one 192 × 48 player idle strip.
  All nine passed `check_atlas` against the original pose guide. All nine
  returned a hold when independently resubmitted to `media_policy.image`
  with origin `comfyui`, empty metadata and four frames. None of the 36
  frames passed the uniform-colour test in `_frame_allowed`. These holds establish a
  review limitation. They do not classify the prompts as 18+.
  The audio probe failure is separate from the nine game failures.
- Level seeds come from the runner. Its published art seed maps were empty.
  The CSV records each held render's seed from its local ComfyUI PNG and
  the file hash, matched by generation interval. No seed exists for the
  refused start. The ZIP guards stopped `adv-01`, `adv-04` and `adv-10`
  before browser launch. No Phase 41 playtest, media playback, real key
  input, bell comparison or browser audio recording was possible.

## Reproduction on the closed stand

1. Use a fresh clone at the measured SHA with a clean index and worktree, no project
   `.env` and the existing
   [H48 procedure](../../../generation/ir3_acceptance/README.md#reproduce). Check the
   [original manifest](../h48/preflight.txt) and
   [rerun helpers](../h48/rerun/flat/services.log) before any start. All nine engine,
   template and model files used here, both corpora, the H46 runner, worker probe and
   scorer, the Phase 41 runner, driver and scorer, and all seven local observer files
   matched their recorded SHA-256 values. The H48 audit module hash was
   `18dbb3b6063a4aff72bf504fef9f0fcaae25eeefb9a6169ad30e11a4990d7622`.
2. Run `make test-ir3-benchmark-worker-live` separately. The normal control reached the
   booth and collected a token. The disabled control stayed at the origin and failed
   movement as expected. Both checks passed. Neither contributed a scored row.
3. Run `make test-ir3-benchmark-live` twice, A then B. For each invocation create a
   fresh loopback-only namespace, local server, isolated worker, empty SQLite DB, test
   owner, workspace, pytest base directory and `IR3_BENCHMARK_ARTIFACTS`. Use the
   default 480 s deadline. Chromium is part of this runner. Keep one start per case,
   including refusals. Do not retry, edit or request export.
4. Start a third environment with the local API, object store, media services and a
   newly registered synthetic Diamond owner. Probe Qwen, PNG generation, BGM and SFX
   before the series. Use
   `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` with the original 2
   s poll and 3,600 s deadline. If the music probe stops on policy review, retain that
   failure and check the SFX client separately. Log all holds and keep the policy active
   during collection. Check only the three designated owner downloads using the
   [Phase 41 browser procedure](../../../generation/prompt_benchmark/phase-41d.18.md#chromium-evidence).
   Keep these observations separate from the collector's elapsed times.
5. For each series, run the original
   [read-only auditor](../../../generation/ir3_acceptance/audit.py) against its own raw
   files. With `run` set to that series' private directory, use the matching command
   below. The H46 proof destination must be new.

```bash
python -m tests.generation.ir3_acceptance.audit h46 "$run"/live-* \
  "$run/pytest/test_series0/workspaces" "$run/pytest/test_series0/ownership.db" \
  "$run/live.log" --h10 "$run/h10.json.gz"
python -m tests.generation.ir3_acceptance.audit phase41 "$run"/results/live-* \
  "$run/workspace" "$run/bench.sqlite3" "$run/live.log"
```

The test owner is local ID 1 in each independent DB. The audit checks prompt hashes,
HTTP order, one claim per job, release identity, every ZIP member, the ledger and
outstanding reservations. It recomputes each original summary. H46 also checks
candidate, publication and worker hashes, frames and PCM. Independently rerun
`browser.measure` with the recorded marks, published WAV files and original monitor PCM.
Use Phase 41 `score.assess` for every row. Inventory and FFmpeg checks on published
snapshots require a build. There were none. Keep databases, owner credentials, raw logs,
game files, images and recordings private.

The frozen [H46](../../../generation/ir3_benchmark/cases.json) SHA-256 was
`7abee22043ace2409d3f3e582fbcf90cf7b7b55d2a51e0e4ae60ea42dc50b92b`.
The [Phase 41](../../../generation/prompt_benchmark/adventure.json) SHA-256 was
`170e896436dbc8a9eb2ef472527edcee895352e2ce46a8ca50675b9c5350987e`.

### Environment and seeds

- Fedora 45, kernel 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395, 128 GiB configuration
  (Linux 65,450,652 KiB, Radeon 8060S 64 GiB), Mesa 26.2.8. `DRI_PRIME=pci-0000_c9_00_0`
  selected RADV STRIX_HALO as Vulkan0. ROCm used device 1. The runners had only
  loopback, with the external route check returning `ENETUNREACH`.
- Python 3.12.16, FastAPI 0.115.0, LangGraph 0.2.35. Only the isolated worker ran Godot
  4.3.stable.official.77dcf97d8, Xvfb, llvmpipe Compatibility and the single-threaded
  Web template. Playwright 1.66.1, Chromium 161.0.8219.4. H46 used 1280 × 720, WebGL 2
  on 8060S via ANGLE GL. The configured Phase 41 helper uses 960 × 540 headless WebGL 2
  with SwiftShader allowed. It never reached launch.
- Local llama.cpp b13533, Qwen3-30B-A3B-Instruct-2507 Q4_K_M, one slot and 99 requested
  GPU layers. H46 used `qwen3-h46`, 16 threads, 16,384 context and planner temperature
  0. No LLM seed was supplied. H46 used built-in geometry,
  [CPU effects](../../../../backend/services/godot_v3/sfx.py) with coin/hit/place seeds
  201/202/203 and [battle music](../../../../backend/services/godot_v3/music.py) noise
  seed 37.
- Phase 41 used 49,152 context, flash attention, output caps 4,096/16,384, 300 s and
  three schema repairs. Local
  [SDXL Base 1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) via
  ComfyUI 0.49.0 on Radeon 8060S (FP16, FP32 VAE, 20 steps),
  [ACE-Step 1.5](https://huggingface.co/ACE-Music/Ace-Step1.5) v15-turbo and
  [Stable Audio 3 Small-SFX](https://huggingface.co/stabilityai/stable-audio-3-small-sfx)
  on CPU were used for the provider probes. Only the image service rendered assets for
  Phase 41 jobs. The audio services used their default random seeds. No audio seed was
  returned to the runner. No external game, imported track, cloud inference, real
  payment or redistribution of model outputs was involved.
