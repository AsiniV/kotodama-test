# Phase 41c.2 — Godot module import failures

## Selection

[41b](phase-41b.md#two-observed-causes) recorded two causes. [41c.1](phase-41c.1.md)
addressed the six failures before admission. The remaining four cases reached
the worker twice each and rolled back. All eight imports reported GDScript
parse errors. Every first attempt referenced an undeclared `GlobalSignalBus`.
The last attempts for 07 and 10 also passed an object where Godot 4 expected
a `Callable`. The two error counts overlap.

| [41b case](../artifacts/phase-41b/results.jsonl) | Original run_id | Parse errors on attempts 1 / 2 | Final stability |
|---|---|---:|---:|
| [adv-01](../artifacts/phase-41b/cases.log#L4) | `0094b09a-96fd-492c-bae4-b621f3ad366a` | 14 / 6 | 5 |
| [adv-03](../artifacts/phase-41b/cases.log#L39) | `fa028666-a0a1-4510-8120-4557fc3e90ad` | 20 / 11 | 5 |
| [adv-07](../artifacts/phase-41b/cases.log#L90) | `aae7eff4-283f-4785-bb05-8e27397774c7` | 26 / 23 | 15 |
| [adv-10](../artifacts/phase-41b/cases.log#L137) | `cc657bb9-be39-4d42-9d27-2419e9cbb100` | 12 / 54 | 25 |

The [per-import counts](../artifacts/phase-41c.2/imports.csv) come from the
original and replayed `workspace/<run_id>/playtests/run-*/import.log` files.
They count `SCRIPT ERROR: Parse Error:` lines and distinguish mentions of
`GlobalSignalBus` from the exact undeclared identifier diagnostic. The last
two columns separate invalid arguments 2 and 3 of `connect()`.
Stability uses the full worker error counts, including failed loads and bot errors.

## Reproduction and change

The [small module](../conftest.py) uses the declared `module_level_loaded` signal.
Its first call uses the wrong singleton. Its second uses the Godot 3 calling
convention. The [project](../../../godot_core/project.godot#L20) loads
[SignalBus](../../../godot_core/scripts/core/signal_bus.gd). One valid subscription
in the same module is `SignalBus.connect("module_level_loaded", Callable(self, "_on_loaded"))`.

Before the change both variants of
`test_coder_retry_uses_godot_import_errors` failed at the missing file and line
in the second coder prompt. The graph sent only GameIR validation feedback.
The [playtester](../../../backend/agents/playtester.py) now pairs each parser
diagnostic with its module location while reading the import log, before the
2,000-character tail can lose it. It keeps the first location for up to 12
distinct messages of at most 240 characters each. All errors still count.
The [graph](../../../backend/services/orchestration.py) passes those diagnostics
and up to 240 characters of the rejected line through `CoderInput.extra_context`
on the existing retry. Source text comes from the previous in-memory output.
No log path is opened to retrieve code. The [coder](../../../backend/agents/coder/__init__.py)
also gets the core autoload names and Godot 4 examples on both attempts.

`make test-generation-integration test-playtest-offline` exercises the HTTP
start, isolated worker protocol with a scripted CLI, repeated failure and
rollback, successful retry and automatic export. With a real worker,
`GODOT_WORKER_SOCKET=/path/to/godot.sock make test-generation-integration-live`
runs the [same two scripts](../live.py) through FastAPI and Godot. This
diagnostic uses scripted provider responses. [Godot reported](../artifacts/phase-41c.2/reproduction.log)
the two offending lines for the retry. The replacement passed 900 frames
with 360 pixels of movement, stability 100 and no engine or module errors.
This control is separate from the live rows.

## Hardware replay

The [environment record](../artifacts/phase-41c.2/environment.log) includes the
working tree hashes on `c8f4608`, provider probes, isolation and sampled peaks.
The [41b setup](phase-41b.md#run-configuration) ran on Fedora 45, Ryzen AI Max+
395 and Radeon 8060S. The same Qwen3-30B-A3B-Instruct-2507 Q4_K_M ran on Vulkan
with 49/49 layers offloaded and one 49,152-token slot. ComfyUI ran SDXL on the
GPU. ACE-Step and Stable Audio ran on CPU. The worker used Godot 4.3 with its
own network namespace. The API, providers and runner had only loopback and
local IPC. Each series used a fresh SQLite database and Diamond owner.

An [initial four-case run](../artifacts/phase-41c.2/preliminary.jsonl) used
the first version of the patch. The coder saw diagnostics without source
lines. Its instruction named `Vector2.lerp()` and [adv-01](../artifacts/phase-41c.2/preliminary.log#L4)
called the instance method on the class. The final patch shows
`position.lerp(target_position, weight)`, clarifies what the integrator
already builds and includes the rejected line. The API restarted after
the preliminary series. Its four results are excluded from both final
denominators. That series took 2,352.80 s and produced 0/4 Web ZIPs.
Adv-07 failed dialogue validation. The adv-10 retry exhausted four JSON
attempts. No individual prompt was selected for an extra attempt.

The affected replay filtered the original rows on `failure_stage == "playtest"`,
then ran [run_case](runner.py) and [assess](score.py) on those four IDs in
manifest order. The full replay ran
`KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live`.
Both used a 3,600 s per-case limit and two-second polling. The Russian texts,
route and scoring code are unchanged. Seeds and model outputs can vary.

### Four affected prompts after the final change

The [four rows](../artifacts/phase-41c.2/affected.jsonl) cover the same cases
as the original four admissions. None of the six new imports had either
signal API error. All six had other parse errors. The count fell from 166
lines across eight imports to 31 across six. Adv-07 stopped before import.
For the three cases that reached Godot in both runs, the counts were
117 across six imports and 31 across six. Web ZIPs, ordered goals,
unedited wins and confirmed final media remained 0/4. The total went
from 1,687.21 s to 1,451.12 s, including the early dialogue failure.

| Case and logs | New run_id | Total s | Parse errors 1 / 2 | Stability | Remaining failure |
|---|---|---:|---|---:|---|
| [adv-01](../artifacts/phase-41c.2/affected.log#L4) | `bb0fae85-2918-4660-bbaa-7ff034193ff3` | 764.21 | 2 / 3 | 5 | `Transform2D.basis` and nested typed collections |
| [adv-03](../artifacts/phase-41c.2/affected.log#L28) | `98fc710c-d1e3-44ff-b4e8-bb749d27d7af` | 339.86 | 2 / 1 | 30 | Nested typed collections |
| [adv-07](../artifacts/phase-41c.2/affected.log#L49) | `2f6a8d8a-a9a2-4bc1-8c4b-6399f2371a6e` | 37.59 | — | — | Dialogue key `dl_port_talker_start` missing |
| [adv-10](../artifacts/phase-41c.2/affected.log#L60) | `60077d48-355c-4468-88f6-6283d0fbbba2` | 309.46 | 15 / 8 | 15 | Undeclared `Math`, invalid Tween and Control constants |

### Full ten after the final change

[All ten rows](../artifacts/phase-41c.2/results.jsonl) match the manifest
and the [summary](../artifacts/phase-41c.2/summary.json) recomputes to **10%**.
The live test collected all results. The scripted profile skipped.

| Case and logs | Full replay run_id | Total s | Stability | Result or remaining failure |
|---|---|---:|---:|---|
| [adv-01](../artifacts/phase-41c.2/live.log#L4) | `9b2e3457-69c5-415a-9d15-f9c8fd2632d7` | 472.13 | — | Localization missing `E` |
| [adv-02](../artifacts/phase-41c.2/live.log#L18) | `7e3b43ba-612c-4105-97cf-b9ae21561110` | 460.92 | 5 | Movement and Tween arguments |
| [adv-03](../artifacts/phase-41c.2/live.log#L48) | `6910cbaf-ed6e-4c8f-bbf0-8795e6b262ca` | 658.52 | 15 | Key and input APIs |
| [adv-04](../artifacts/phase-41c.2/live.log#L75) | `88f53cff-bf70-4770-b6c2-196487a65e2d` | 383.86 | 15 | InputManager collision, Math and connect flags |
| [adv-05](../artifacts/phase-41c.2/live.log#L102) | `1a28d594-5c2a-4d1f-89f1-37233ef42437` | 424.13 | 15 | Generated GlobalSignalBus class fails to parse |
| [adv-06](../artifacts/phase-41c.2/live.log#L132) | `32b92b11-53e6-4a7e-b072-0c5ddcd0ff27` | 463.36 | 65 | Web and route passed |
| [adv-07](../artifacts/phase-41c.2/live.log#L158) | `08ba060c-14c0-4f52-95b8-f6aafb4f2ceb` | 25.55 | — | Missing dialogue key |
| [adv-08](../artifacts/phase-41c.2/live.log#L169) | `325c9890-e5f6-49aa-8153-f4dd0e929a26` | 35.93 | — | Unknown quest NPCs |
| [adv-09](../artifacts/phase-41c.2/live.log#L178) | `f4f853a2-7138-4bc4-84ae-db6af8716e70` | 278.45 | 15 | Key constants, get_singleton and yield |
| [adv-10](../artifacts/phase-41c.2/live.log#L204) | `d91b762c-73c6-4c05-a6f9-f7711d2ef7be` | 586.56 | 5 | AudioBus, add_bus and Tween arguments |

| Measure | 41b | 41c.1 | 41c.2 |
|---|---:|---:|---:|
| Admitted | 4/10 | 10/10 | 10/10 |
| Reached a Godot playtest | 4/10 | 8/10 | 7/10 |
| Terminal playtest failures | 4/10 | 7/10 | 6/10 |
| Verified Web ZIPs | 0/10 | 0/10 | 1/10 |
| Ordered goals observed | 0/10 | 0/10 | 1/10 |
| Unedited wins | 0/10 | 0/10 | 1/10 |
| Complete final media files verified | 0/10 | 0/10 | 1/10 |
| Final media unknown | 10/10 | 10/10 | 9/10 |
| Median total s | 49.04 | 396.41 | 442.52 |
| Sum of case times s | 1,977.03 | 3,688.22 | 3,789.40 |
| Imports with either original signal API error | 8/8 | 14/15 | 0/14 |
| Imports with any parse error | 8/8 | 15/15 | 12/14 |
| Parse error lines | 166 | 249 | 102 |

An import is one worker playtest attempt, including retries. The two
targeted errors were the undeclared identifier and the invalid second
argument. Related problems remain. Adv-04 passed an array for the flags
argument on both attempts. Adv-05 generated its own broken class named
`GlobalSignalBus`. Six games still rolled back at playtest. On adv-03 the
first import was clean and the bot scored 90. The [QA retry](../../../backend/services/orchestration.py#L182)
produced a new build that scored 15. The first build never reached export.

The full series averaged 378.94 s per case (25.55–658.52 s). All three
series ran serially. [Job audit](../artifacts/phase-41c.2/environment.log)
confirmed one claim per job, no timeouts, one generation debit on the full
run and no open reservations. Manual work consisted of starting the local
services, reviewing diagnostics, revising the patch between versions and
checking the browser after the run. There were no manual game edits, prompt
changes, individual reposts, extra model retries or manual exports.

### The published game

Adv-06 went from eight parse errors and 5/100 to a clean import and
65/100. The owner downloaded the automatic ZIP for job
`b3ab092f-7eb5-406c-be59-3dfa22b17b7e`. The [worker route](../artifacts/phase-41c.2/adv-06/bot.log)
on the matching snapshot recorded `pickup:compass` before `end`, 377 frames,
483.33 pixels travelled, zero deaths and zero runtime errors.
[Media checks](../artifacts/phase-41c.2/media.log) verified ten PNG slots,
four frames each of idle, walk and attack, 60 s of OGG music and a 5 s WAV.
The other nine runs had no final snapshot.

The [first frame](../artifacts/phase-41c.2/adv-06/frame-1.png) shows large
overlapping sprites that obscure the hero. The hero is visible in the
[final frame](../artifacts/phase-41c.2/adv-06/final.png). The [scene](../artifacts/phase-41c.2/adv-06/scene.log)
assigns the item texture to a separate `item` node. The collectible `compass`
has a pickup zone but no texture. The 41a checks accept this game because
they verify slot files, a player texture and the pickup event. They do
not check occlusion or the texture on the pickup itself.

[Chromium 161](../artifacts/phase-41c.2/browser.log) checked all ten owner
statuses and Web metadata. The adv-06 ZIP ran on loopback. After a canvas
click, holding D for 1.013 s shifted the scene 26 px left
([before](../artifacts/phase-41c.2/adv-06/before.png), [after](../artifacts/phase-41c.2/adv-06/after.png)).
The [5.5 s browser recording](../artifacts/phase-41c.2/adv-06/browser.wav)
contains music. The 41b samples 01, 04 and 10 all returned HTTP 501 for Web
metadata, so their controls and audibility remain unverified.

Private output is under `workspace/phase-41c.2.PtCnBxvs/` in `preliminary/`,
`affected/` and `live-_p0odwrj/`. The parent also holds the probes and telemetry.
The original report had two causes. There is no 41c.3.
