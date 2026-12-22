# Phase 41d.18 — Two consecutive live series on Fedora 45

On 2026-12-22 both series met the Phase 41 requirements independently.
Each series delivered ten verified automatic Web downloads and ten unedited wins.
The extra browser checks passed on 01, 04 and 10 in each series.
Phase 41b, 41d and 41 are complete. Work stops before 42a.

| Series | Accepted | Verified ZIP | Ordered goal | Win | Complete required media | Chromium | Sum of case seconds | Median |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [41d.2](phase-41d.2.md) | 10 | 6 | 6 | 5 | 6 inventories¹ | 2/3 | 1,265.27 | 156.77 |
| [A](../artifacts/phase-41d.18/a/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 1,789.25 | 170.65 |
| [B](../artifacts/phase-41d.18/b/summary.json) | 10 | 10 | 10 | 10 | 10 | 3/3 | 1,776.34 | 168.55 |

¹ Only six historical snapshots exist. All six had the files, but 03, 04 and
05 lacked a texture on the target. Historical 10 had an extra startup sound.
01 had extra pickup zones away from spawn. All three historical browser
samples responded to input and produced audio.
04 lacked a visible bell and used a UI effect.

## Which runs count

- Starting HEAD and origin/main were `19e8d7c71af97092d6b6a953e1c5f1b0c7681323`.
  The historical runner recorded `af93f2606364f4dfc579b69532bffce818842423`
  with the 41d.2 working patch. All seven [recorded source digests](../artifacts/phase-41d.2/environment.log#L15)
  match the committed base. Re-evaluating the [ten saved observations](../artifacts/phase-41d.2/results.jsonl)
  and all six ZIP digests confirmed wins for 01, 02, 04, 05 and 10.
  The two [early story failures](../artifacts/phase-41d.2/live.log#L136)
  affected 07 and 08. [06](../artifacts/phase-41d.2/live.log#L120) lost a literal
  quest title and [09](../artifacts/phase-41d.2/live.log#L157) put east outside
  all rooms. Those four stopped before import. [03](../artifacts/phase-41d.2/adv-03/bot.log)
  reached its goal but failed at exit.
- [41d.16](../artifacts/phase-41d.16/README.md) used
  `b8c2c140ca7d08007c881a6d2fed8022d2b06c8f`. SIGTERM interrupted the runner
  while polling 04. The first three rows stand on their own. Further polling
  of that same job and cases 05–10 are diagnostics. There was one POST per ID.
  The 04 time covers resumed polling through observation. No combined score
  or summary is assigned. Despite the scene visibility flag, artwork covered
  the player on 03 and during approaches on 04, 07 and 09. Diagnostic 08
  had no controllable body. The next two commits address these findings.
  A user service kept the next two runners independent of terminal lifetime.
- A and B used clean `phase-41d-acceptance` at
  `55928cbd667226382f5fda9b71a1894b3011947e`. Both ran the same
  [manifest](adventure.json), [runner](runner.py), [live entry point](live.py)
  and [score](score.py) as 41d.2. The only [driver change](route.gd) in
  41d.7 follows the report. [Both digests and comparisons](../artifacts/phase-41d.7/compare.log)
  cover the same gate snapshot. The old route leaked Ogg playback resources.
  Six new runs reproduced the report and frames with clean shutdown.
  A playback timeout or post-report error still fails the route. Both
  qualifying series started after this change.

Each qualifying live invocation ran `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live`.
The API restarted from this checkout with a fresh private SQLite database,
a Diamond owner, 20 generation tokens and more than ten hours left on the JWT.
The only request field was `text_description`. The ten POSTs were sequential,
in manifest order, with the original 2 s polling interval and 3,600 s timeout
per case. All publications were automatic. The owner downloaded the ZIPs.
Neither series had a timeout, overlap, repost, edit or manual export.
The database checks found one job claim and one generation debit per project,
no active leases and no outstanding reservations. All 20 run IDs, Web job IDs
and ZIP hashes are distinct. See [A jobs](../artifacts/phase-41d.18/a/jobs.log),
[B jobs](../artifacts/phase-41d.18/b/jobs.log),
[A audit](../artifacts/phase-41d.18/a/audit.log) and [B audit](../artifacts/phase-41d.18/b/audit.log).

## Case comparison

Each data cell gives **seconds / stability / failure stage / goal / win / media**.
A dash indicates no failure or an unavailable score. Goal and win use 1 for
true and 0 for false. Media describes the observed binding or the main issue
beyond inventory. The interrupted column has
the original rows for 01–03 and diagnostics for 04–10.
[CSV with full precision, slots, events, IDs and ZIP SHA-256](../artifacts/phase-41d.18/comparison.csv).

| ID | 41d.2 | 41d.16 partial or diagnostic | A | B |
|---|---|---|---|---|
| 01 | 192.75 / 80.0 / — / 1 / 1 / bound | 154.45 / 90.0 / — / 1 / 1 / bound | 175.73 / 90.0 / — / 1 / 1 / bound | 164.24 / 90.0 / — / 1 / 1 / bound |
| 02 | 184.18 / 100.0 / — / 1 / 1 / bound | 176.81 / 100.0 / — / 1 / 1 / bound | 200.98 / 80.0 / — / 1 / 1 / bound | 213.40 / 80.0 / — / 1 / 1 / bound |
| 03 | 151.35 / 90.0 / runtime / 1 / 0 / unbound target | 171.06 / 80.0 / — / 1 / 1 / occluded | 160.73 / 90.0 / — / 1 / 1 / bound | 169.77 / 80.0 / — / 1 / 1 / bound |
| 04 | 170.23 / 80.0 / — / 1 / 1 / unbound target | 80.29 / 90.0 / — / 1 / 1 / occluded | 168.98 / 80.0 / — / 1 / 1 / bound | 168.82 / 80.0 / — / 1 / 1 / bound |
| 05 | 162.19 / 90.0 / — / 1 / 1 / unbound target | 160.94 / 90.0 / — / 1 / 1 / bound | 160.58 / 90.0 / — / 1 / 1 / bound | 158.48 / 90.0 / — / 1 / 1 / bound |
| 06 | 82.14 / — / localization / 0 / 0 / unavailable | 172.28 / 90.0 / — / 1 / 1 / bound | 198.78 / 65.0 / — / 1 / 1 / bound | 182.77 / 75.0 / — / 1 / 1 / bound |
| 07 | 13.44 / — / dialogue_writer / 0 / 0 / unavailable | 166.22 / 90.0 / — / 1 / 1 / occluded | 165.94 / 90.0 / — / 1 / 1 / bound | 166.00 / 90.0 / — / 1 / 1 / bound |
| 08 | 15.79 / — / quest_designer / 0 / 0 / unavailable | 169.00 / 65.0 / runtime / 0 / 0 / no controller | 172.32 / 75.0 / — / 1 / 1 / bound | 168.29 / 75.0 / — / 1 / 1 / bound |
| 09 | 59.29 / — / coder / 0 / 0 / unavailable | 243.33 / 65.0 / — / 1 / 1 / occluded | 232.53 / 75.0 / — / 1 / 1 / bound | 230.41 / 75.0 / — / 1 / 1 / bound |
| 10 | 233.91 / 80.0 / — / 1 / 1 / startup cue | 154.27 / 100.0 / — / 1 / 1 / bound | 152.68 / 100.0 / — / 1 / 1 / bound | 154.15 / 90.0 / — / 1 / 1 / bound |

## Godot and media verification

[Series A rows](../artifacts/phase-41d.18/a/results.jsonl) and
[series B rows](../artifacts/phase-41d.18/b/results.jsonl) retain stage times,
seeds, versions, observations and failure fields. All twenty ordinary 900-frame
playtests passed on the first attempt. The [A log](../artifacts/phase-41d.18/a/live.log)
and [B log](../artifacts/phase-41d.18/b/live.log) pair each admission with its
import, recalculated stability and route. Every route completed under the
original frame budget with a visible hero, zero missing targets, deaths or
runtime errors. The minimum stability was 65 in A and 75 in B. Case durations ranged from
152.68 to 232.53 s in A and 154.15 to 230.41 s in B.
The ordinary playtest and route logs are separate in each case directory.

For each matching Web snapshot I compared the manifest and plan to the actual
PNG inventory, checked pose guides for four frames on each idle, walk and attack
strip, and decoded each requested OGG and WAV. Each series has 30 verified strips.
A has 22 decoded tracks and B has 23. Every case has `missing_slots == []`.
I checked which actor owns each sprite and sound in the scene and compared opaque
player pixels in the first rendered frame with the corresponding atlas pose.
First-frame RGB RMS errors were 0.701–0.769 on a 0–255 scale.
The comparison uses actual scene pixels to detect occlusion even when a
sprite has its visibility flag set.

| Evidence | A | B |
|---|---|---|
| Asset hashes and decodes | [media](../artifacts/phase-41d.18/a/media.log) | [media](../artifacts/phase-41d.18/b/media.log) |
| Actors, tiles, events | [actors](../artifacts/phase-41d.18/a/actors.log) | [actors](../artifacts/phase-41d.18/b/actors.log) |
| Per-actor asset references | [bindings](../artifacts/phase-41d.18/a/bindings.jsonl) | [bindings](../artifacts/phase-41d.18/b/bindings.jsonl) |
| Script excerpts, localized keys and quest data | [trace](../artifacts/phase-41d.18/a/trace.log) | [trace](../artifacts/phase-41d.18/b/trace.log) |
| Rendered player comparisons | [frames](../artifacts/phase-41d.18/a/hero.log) | [frames](../artifacts/phase-41d.18/b/hero.log) |

**The named events below come from the isolated Godot worker.** The browser
records input, rendered frames and audio. It does not expose a signal trace.

- 01 and 10 had no pickup or effect at startup. Both reached the end after
  walking to music. 02 reached the end then returned. 03 fired `interact:gate`
  and shut down cleanly. 04 fired `interact:bell → sfx`.
- 05 and 06 attached the item sprite and one-shot trigger to the same target.
  The item disappeared at pickup. The scored 06 reached the exit after
  `pickup:compass`. Separate input-only returns to the same targets counted
  one pickup each, even after leaving and re-entering. These extra routes
  never entered scoring. See [A amber](../artifacts/phase-41d.18/a/adv-05/reentry.json),
  [B amber](../artifacts/phase-41d.18/b/adv-05/reentry.json),
  [A compass](../artifacts/phase-41d.18/a/adv-06/reentry.json) and
  [B compass](../artifacts/phase-41d.18/b/adv-06/reentry.json).
- E gave `interact:ferryman → dialogue:ferryman` on 07 and
  `interact:postmaster → dialogue:postmaster → quest:mail` on 08.
  Each postmaster referenced `welcome` and granted `mail`, whose first stage
  was `intro`. The [observer](route.gd#L113) requires an active nonempty stage.
  A quest ID alone cannot introduce an item.
- 09 had two distinct interaction areas, 96 px apart on a 32 px tile grid,
  each beyond its 40 px radius at spawn. Two key actions produced
  `interact:west` then `interact:east`. No switch fired at spawn.

## Chromium evidence

Chromium 161.0.8219.4 loaded the hash-checked owner ZIPs over loopback.
After clicking the canvas I sent keyboard input and captured an isolated
browser audio sink with FFmpeg at 16 kHz mono. Audibility refers to that
recording. The physical speakers were outside the measurement.
[A browser log](../artifacts/phase-41d.18/a/browser.log) and
[B browser log](../artifacts/phase-41d.18/b/browser.log) include build hashes,
input times, image and recording hashes, decoded audio matches and pose fits.

| Case | Input | Before | During | After | Browser audio |
|---|---|---|---|---|---|
| A 01 | D for 1.054 s | [start](../artifacts/phase-41d.18/a/adv-01/before.png) | [walk 1](../artifacts/phase-41d.18/a/adv-01/during-1.png), [walk 2](../artifacts/phase-41d.18/a/adv-01/during-2.png) | [after](../artifacts/phase-41d.18/a/adv-01/after.png) | [WAV](../artifacts/phase-41d.18/a/adv-01/browser.wav) |
| A 04 | E, A, W, E | [start](../artifacts/phase-41d.18/a/adv-04/before.png) | [far](../artifacts/phase-41d.18/a/adv-04/far.png), [moving](../artifacts/phase-41d.18/a/adv-04/during.png), [near](../artifacts/phase-41d.18/a/adv-04/at-target.png) | [after](../artifacts/phase-41d.18/a/adv-04/after.png) | [WAV](../artifacts/phase-41d.18/a/adv-04/browser.wav) |
| A 05 | Approach twice | [start](../artifacts/phase-41d.18/a/adv-05/before.png) | [approach](../artifacts/phase-41d.18/a/adv-05/during.png), [pickup](../artifacts/phase-41d.18/a/adv-05/at-target.png) | [returned](../artifacts/phase-41d.18/a/adv-05/returned.png) | [WAV](../artifacts/phase-41d.18/a/adv-05/browser.wav) |
| A 06 | Approach twice | [start](../artifacts/phase-41d.18/a/adv-06/before.png) | [approach](../artifacts/phase-41d.18/a/adv-06/during.png), [pickup](../artifacts/phase-41d.18/a/adv-06/at-target.png) | [returned](../artifacts/phase-41d.18/a/adv-06/returned.png) | [WAV](../artifacts/phase-41d.18/a/adv-06/browser.wav) |
| A 10 | D for 1.051 s | [start](../artifacts/phase-41d.18/a/adv-10/before.png) | [walk 1](../artifacts/phase-41d.18/a/adv-10/during-1.png), [walk 2](../artifacts/phase-41d.18/a/adv-10/during-2.png) | [after](../artifacts/phase-41d.18/a/adv-10/after.png) | [WAV](../artifacts/phase-41d.18/a/adv-10/browser.wav) |
| B 01 | D for 1.053 s | [start](../artifacts/phase-41d.18/b/adv-01/before.png) | [walk 1](../artifacts/phase-41d.18/b/adv-01/during-1.png), [walk 2](../artifacts/phase-41d.18/b/adv-01/during-2.png) | [after](../artifacts/phase-41d.18/b/adv-01/after.png) | [WAV](../artifacts/phase-41d.18/b/adv-01/browser.wav) |
| B 04 | E, A, W, E | [start](../artifacts/phase-41d.18/b/adv-04/before.png) | [far](../artifacts/phase-41d.18/b/adv-04/far.png), [moving](../artifacts/phase-41d.18/b/adv-04/during.png), [near](../artifacts/phase-41d.18/b/adv-04/at-target.png) | [after](../artifacts/phase-41d.18/b/adv-04/after.png) | [WAV](../artifacts/phase-41d.18/b/adv-04/browser.wav) |
| B 05 | Approach twice | [start](../artifacts/phase-41d.18/b/adv-05/before.png) | [approach](../artifacts/phase-41d.18/b/adv-05/during.png), [pickup](../artifacts/phase-41d.18/b/adv-05/at-target.png) | [returned](../artifacts/phase-41d.18/b/adv-05/returned.png) | [WAV](../artifacts/phase-41d.18/b/adv-05/browser.wav) |
| B 06 | Approach twice | [start](../artifacts/phase-41d.18/b/adv-06/before.png) | [approach](../artifacts/phase-41d.18/b/adv-06/during.png), [pickup](../artifacts/phase-41d.18/b/adv-06/at-target.png) | [returned](../artifacts/phase-41d.18/b/adv-06/returned.png) | [WAV](../artifacts/phase-41d.18/b/adv-06/browser.wav) |
| B 10 | D for 1.052 s | [start](../artifacts/phase-41d.18/b/adv-10/before.png) | [walk 1](../artifacts/phase-41d.18/b/adv-10/during-1.png), [walk 2](../artifacts/phase-41d.18/b/adv-10/during-2.png) | [after](../artifacts/phase-41d.18/b/adv-10/after.png) | [WAV](../artifacts/phase-41d.18/b/adv-10/browser.wav) |

For 01 and 10 the hero moved right from idle, changed walk frames during D,
then returned to idle. The closest atlas poses on 10 included `walk[1] → walk[3] → walk[1] → walk[2]` in both runs.
All 22 quarter-second windows per recording on 01 and 10 matched the game's
own music at normalized cross-correlation ≥ 0.50. The 05 and 06 frames also
show the approach, pickup and empty location after return.

On B 10, three short windows also correlated with parts of the UI sound.
The full 5.5 s capture correlated at 0.99448 with the music. After fitting
and subtracting the music, the best complete 5 s effect correlation was
0.04248. No pickup area was present on 01 or 10 in either series and Godot
observed no effect on these routes. See [A music](../artifacts/phase-41d.18/a/music.log)
and [B music](../artifacts/phase-41d.18/b/music.log).

On 04 both sprites were visible, 72 px for the bell and 48 px for the hero
before the half-scale display transform. The bell
was gold in A and blue in B. The bell actor owned the sprite, interaction
area and local audio player. The request `single bell strike` generated
`sfx_action_0.wav`. The local interaction calls its player. The [series A scene](../artifacts/phase-41d.18/a/adv-04/scene.log) and
[series B scene](../artifacts/phase-41d.18/b/adv-04/scene.log) excerpts and
the traces above show the connection.

At spawn the actor was about 68 px away. E produced no strike. After moving
left and up the second E produced an audible ringing hit. I aligned the music
to the recording, removed its least-squares fit for the comparison only and
matched the first two seconds of the source effect against the residual near
each key press. The saved browser recordings contain the original mix.
Recorder launch and sample time can differ slightly.

| Run | E far / near, seconds | Max effect correlation far / near | Source | Browser |
|---|---|---|---|---|
| A | 1.848 / 4.843 | 0.0191 / 0.5841 | [strike](../artifacts/phase-41d.18/a/adv-04/sfx_action_0.wav) | [mix](../artifacts/phase-41d.18/a/adv-04/browser.wav) |
| B | 1.847 / 4.845 | 0.0222 / 0.9034 | [strike](../artifacts/phase-41d.18/b/adv-04/sfx_action_0.wav) | [mix](../artifacts/phase-41d.18/b/adv-04/browser.wav) |

## Hardware and isolation

[Platform](../artifacts/phase-41d.18/platform.log),
[A environment](../artifacts/phase-41d.18/a/environment.log) and
[B environment](../artifacts/phase-41d.18/b/environment.log) record the
runtime, code and checkpoint digests, four probe hashes per series,
local service checks and network tests.

- Fedora 45, kernel 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395, Radeon 8060S
  and Mesa 26.2.8. On this 128 GiB machine Linux reported 65,450,772 KiB
  of RAM and amdgpu reported 64 GiB of VRAM.
- llama.cpp b13533 served Qwen3-30B-A3B-Instruct-2507 Q4_K_M via the local
  OpenAI-compatible endpoint. Vulkan RADV STRIX_HALO offloaded 49/49 layers,
  with one slot, 49,152 context and flash attention. ComfyUI 0.49.0 used
  SDXL Base 1.0 via PyTorch 2.14.1+rocm7.2 on gfx1151, FP16 with an FP32 VAE.
  The service identifies the HIP device as `cuda:0`.
- ACE-Step 1.5.0 v15-turbo used torch 2.10.0+cpu with its optional LM off.
  Stable Audio API 0.1.0 used Small-SFX on torch 2.7.1+cpu with half precision
  disabled. Both reused the local [41b audio installations](../artifacts/phase-41b/platform.log#L50).
  FFmpeg 9.0.3 decoded the audio. The four real client probes returned
  the adventure preference, PNG, 10 s Vorbis and 5 s PCM before each series.
- Python 3.12.16, FastAPI 0.115.0 and LangGraph 0.2.35 used local object
  storage. Redis was unavailable. The API used its in-memory progress fallback
  alongside the persisted SQLite job records. The API, runner, storage, media
  providers and browser used a private loopback network. External TCP returned
  `ENETUNREACH`. The desktop network was unchanged. The isolated Bubblewrap
  worker used a shared workspace and private Unix socket, Godot
  4.3.stable.official.77dcf97d8, Xvfb, software OpenGL, dummy audio and
  matching single-thread Web templates. The worker's V-Sync warning remains
  in the logs.

Sampled live peaks in GiB are below. The per-service RSS totals include
visible descendants. Shared allocations and independent maxima make totals
across columns or processes misleading. Host and card measurements include
desktop activity. Sampling was nominally once a second and can miss brief
peaks. Offline verification and a separate integration worker ran during
part of A. Both series overlapped local browser checks. [A peaks](../artifacts/phase-41d.18/a/peaks.json) and
[B peaks](../artifacts/phase-41d.18/b/peaks.json) include probes, timestamps,
sample gaps, card usage, available per-process VRAM and GTT counters, and CSV
hashes. Unavailable readings are null.

| Series | Host used | VRAM | GTT | llama.cpp | ComfyUI | ACE-Step | Stable Audio | API | Storage | Worker | Runner |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 32.43 | 41.75 | 0.89 | 3.23 | 1.88 | 14.07 | 3.08 | 0.26 | 0.23 | 0.65 | 0.19 |
| B | 32.71 | 41.70 | 0.89 | 3.66 | 1.88 | 14.06 | 3.03 | 0.24 | 0.23 | 0.66 | 0.21 |

## Checks and reproduction

[Candidate test log](../artifacts/phase-41d.18/checks.log)

- `python -m pytest -q tests/test_agents_contracts.py tests/generation/test_integration.py`
  passed 104 tests. The requested integration, assembler, validator and
  localization targets passed 18, 49, 39 and 8. The dialogue, quest,
  interactable, offline playtest and benchmark targets passed 2, 5, 7, 23 and 12.
  These counts overlap with the full suite.
- `make verify-offline` under network isolation without Godot on PATH passed
  773 Python tests, 11/11 mocked contracts and 34/34 frontend tests.
  One live PostgreSQL checkpoint test skipped because
  `KOTODAMA_TEST_POSTGRES_DSN` was unset.
- `make test-generation-integration-live` passed nine tests with scripted
  providers and a separate real Godot worker. These include dialogue, an
  active quest with other names and two physical interaction targets.
  The two qualifying live collections each passed one test and skipped the scripted-only
  profile. See [A runner](../artifacts/phase-41d.18/a/runner.log) and
  [B runner](../artifacts/phase-41d.18/b/runner.log). The individual scores
  were verified separately.

Run from the checkout with the project Python environment to recheck the
[artifact manifest](../artifacts/phase-41d.18/SHA256SUMS), row verdicts and
both summaries. The full local checks also compared the original case
reports and ran `verified_zip` on every download.

```bash
(cd tests/generation/artifacts/phase-41d.18 && sha256sum -c SHA256SUMS)
python - <<'PY'
import json
from pathlib import Path
from tests.generation.prompt_benchmark.score import Row, assess, load_cases, summarize

root = Path("tests/generation/artifacts/phase-41d.18")
all_rows = []
for batch in ("a", "b"):
    folder = root / batch
    raw = [json.loads(s) for s in (folder / "results.jsonl").read_text().splitlines()]
    rows = [Row.model_validate(r) for r in raw]
    for case, row, r in zip(load_cases(), rows, raw, strict=True):
        assert case.id == row.id and assess(case, row) == r
        assert r["goal_passed"] and r["passed"] and r["missing_slots"] == []
    assert summarize("live", rows) == json.loads((folder / "summary.json").read_text())
    all_rows.extend(rows)
for field in ("run_id", "job_id", "web_sha256"):
    assert len({getattr(row, field) for row in all_rows}) == 20
PY
```

### Private originals

The unmodified reports, full ZIPs, recordings and runtime logs remain on the
target under `/home/Asini/Projects/kotodama-test/workspace/`.

| Set | Relative directory |
|---|---|
| 41d.2 | `phase-41d.2.tgbNLQkz/live-qlvofqcu/` |
| Diagnostic requests | `phase-41d3.TpK6rIJl/diagnostic-{3,6,11}/` |
| 41d.16 interrupted | `phase-41-d16-a.RCQwH51s/live-8fkioh72/` |
| A | `phase-41-d18-a.hRzTgLom/live-m8i6is4y/` |
| B | `phase-41-d18-b.u8CqXtUo/live-sfs6dsrf/` |

The parent of each live directory holds the probes and separate re-entry
observations where applicable. Snapshot roots are
`.web-sources/<project_id>/<run_id>/`. Ordinary playtests live in
`<run_id>/playtests/`. Private service logs, telemetry and test outputs
are under `/home/Asini/kotodama-41d3.08CkmvoZ/` with A in `d18-a/`
and B at the root. The repository holds compact evidence only. Raw log
digests refer to the originals. Trailing blank lines were removed from log
copies for Git. Browser PNGs, WAVs, results and summaries are byte-identical.

### Adjacent bugs noticed (NOT fixed)

An inferred destination can still receive an optional interaction, such as
the lighthouse in A 01. Unused actors can share the player's starting tile,
as in A 06 and B 03. The player now renders above them. Amber art can depict
several pieces or decorative motifs even though there is one collectible.
A quest description and its localized stage wording can differ. These checks
establish the requested interactions and quest start. They do not measure
the accuracy of all generated prose or guarantee future stochastic runs.
