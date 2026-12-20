# Phase 41c.1 — Recover rejected preference completions

## Selection and reproduction

[41b](phase-41b.md#two-observed-causes) recorded six provider parse failures and
four Godot import failures. In [the original rows](../artifacts/phase-41b/results.jsonl)
adv-02, 04, 05, 06, 08 and 09 all have `run_id = null`. The start failed
before the API could assign a UUID or reserve a token. The four UUIDs in
those rows belong to the separate Godot failures.

The [provider excerpts](../artifacts/phase-41c.1/reproduction.log) show repeated
prose followed by a 4,096-token cutoff and a `peg-native` parse error. On
`8de8df1` the real preferences call for adv-04 reproduced this HTTP 500.
A separate cold adv-02 POST reached admission after a schema repair. These
diagnostics are outside both measured series. The evidence does not explain
why the model repeated prose.

To reproduce the failing stage with the [41b server](phase-41b.md#run-configuration),
use the repository root and its API environment on the parent revision.

```python
import asyncio
from backend.schemas.api_schemas import PromptStartRequest
from backend.services.prompt_start import wizard_from_prompt
from tests.generation.prompt_benchmark.score import load_cases

case = load_cases()[3]
asyncio.run(wizard_from_prompt(PromptStartRequest(text_description=case.text)))
```

The failure can be intermittent. For a deterministic offline reproduction,
run `make test-prompt-start` with the new tests and the parent implementation.
The mocked HTTP transport sends the same structured 500 to the real client
through `POST /api/v1/generation/start-prompt`. Three assertions failed before
the fix. The positive test includes an invalid object before the 500, as in
adv-02.

## Change

The extraction instruction names the fields from `PromptPreferences`.
Previously the provider's error escaped before the JSON repair loop received
any message. Only preference extraction now opts into one fresh attempt on
that specific server error. It includes the schema in the system message,
drops prior invalid replies and preserves the user text, model, temperature,
token cap and structured output format. It consumes one of the existing
repairs. The response still has to pass Pydantic validation. Other server
errors and a second parser rejection still return 503 before reservation.

## Hardware replay

The two series used [the 41b setup](phase-41b.md#run-configuration) on the same
Fedora 45 / Ryzen AI Max+ 395 / Radeon 8060S host, with a fresh SQLite database
and Diamond owner per series. The same llama.cpp b13533 single slot served
Qwen3-30B-A3B-Instruct-2507 Q4_K_M over Vulkan with 49/49 layers on GPU,
49,152 context tokens, 4,096/16,384 output limits and a 300 s client timeout.
ComfyUI ran SDXL on the GPU. ACE-Step and Stable Audio ran on CPU.
The Godot 4.3 worker stayed in its own sandbox. The API, providers and runner
could reach only loopback and local IPC. Provider processes stayed warm.
The rows record HEAD `8de8df1` with the patch in the working tree.
[Configuration, probes and code hashes](../artifacts/phase-41c.1/environment.log)

The [affected rows](../artifacts/phase-41c.1/affected.jsonl) cover only the six
original 503s, in order. For each case the driver used the existing
[run_case](runner.py), a live owner HTTP client, a fresh Row and output
folder, a 3,600 s case timeout, two-second polling and [assess](score.py).
It did not compute a full-suite score for a subset. The [HTTP and Godot log](../artifacts/phase-41c.1/affected.log)
shows one POST and one job claim per case. Adv-06 and 09 recovered from
provider HTTP 500s. The other four needed ordinary schema repair.
The timer for adv-06 includes a later `httpx.ReadTimeout` in the coder after
two unterminated JSON strings. The runner's per-case timeout did not expire.
Adv-08 referenced unknown NPCs. Four final imports referenced an undeclared
`GlobalSignalBus`. No reservations remained and there were no token debits.

| Case | 41b run_id | Affected replay run_id | POST s | Total s | Last stage | Stability |
|---|---|---|---:|---:|---|---:|
| adv-02 | `null` | `fb5bf6e1-ac2a-4d32-9cfe-7c427385b77e` | 2.6373 | 426.6761 | playtest | 15 |
| adv-04 | `null` | `374c52d5-4db0-463d-9fad-278816f87c9b` | 2.2227 | 476.4965 | playtest | 5 |
| adv-05 | `null` | `a86c7b7e-618f-40bb-ad48-de406323688c` | 2.1072 | 379.8936 | playtest | 15 |
| adv-06 | `null` | `66f6b6cd-043b-4361-914b-20cd13e5103a` | 49.3118 | 1037.9364 | coder | — |
| adv-08 | `null` | `b11a701b-9e15-41c5-845a-2657d1a25096` | 2.5317 | 40.7373 | quest_designer | — |
| adv-09 | `null` | `84b8d65c-91e7-4e85-a867-6191d3f70106` | 49.6541 | 501.7939 | playtest | 15 |

## Full ten after the fix

`KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` ran the
unchanged suite on December 20–21, 2026 (UTC+05). It passed the live
measurement test. The scripted profile skipped. [Rows](../artifacts/phase-41c.1/results.jsonl)
and [summary](../artifacts/phase-41c.1/summary.json) include every original
case. The corpus and route hashes match 41b. Adv-09 needed the new retry.
A recovered parse error still costs about 49 seconds at admission.

| Case and evidence | Full replay run_id | POST s | Total s | Last stage | Stability |
|---|---|---:|---:|---|---:|
| [adv-01](../artifacts/phase-41c.1/live.log#L4) | `4ca6d032-a06a-4a66-a379-001b4a8e6737` | 2.3296 | 480.6374 | playtest | 5 |
| [adv-02](../artifacts/phase-41c.1/live.log#L20) | `8fb3bda6-fd77-420c-a65a-07b5f555268a` | 2.6585 | 454.9597 | playtest | 15 |
| [adv-03](../artifacts/phase-41c.1/live.log#L37) | `281e0e18-152c-4b36-b007-c6975b41e27a` | 2.2727 | 337.8630 | playtest | 5 |
| [adv-04](../artifacts/phase-41c.1/live.log#L53) | `2005a7a8-e5d7-4fb7-9a03-081c58cc98fb` | 3.3823 | 329.0369 | localization | — |
| [adv-05](../artifacts/phase-41c.1/live.log#L70) | `aeb1d16b-db19-4fdd-8c8e-cfe9562eb1c2` | 2.0635 | 333.6731 | playtest | 15 |
| [adv-06](../artifacts/phase-41c.1/live.log#L88) | `3f2807f8-cddc-4ab4-84d7-73ca45393f2b` | 2.1035 | 564.3922 | playtest | 15 |
| [adv-07](../artifacts/phase-41c.1/live.log#L104) | `adea2f73-50aa-4e9e-b66f-b71769875892` | 3.4087 | 25.5366 | dialogue_writer | — |
| [adv-08](../artifacts/phase-41c.1/live.log#L116) | `07ade9bd-9c03-4c93-ba41-8979aa84b4c7` | 1.6742 | 45.8752 | quest_designer | — |
| [adv-09](../artifacts/phase-41c.1/live.log#L126) | `3088b0f2-175a-4617-9621-c99ad7d4fec7` | 49.4576 | 455.1629 | playtest | 5 |
| [adv-10](../artifacts/phase-41c.1/live.log#L145) | `92c1b781-e8da-474f-8534-2a52f8f491f6` | 2.2387 | 661.0824 | playtest | 25 |

| Measure | 41b affected | 41c.1 affected | 41b full | 41c.1 full |
|---|---:|---:|---:|---:|
| Admitted | 0/6 | 6/6 | 4/10 | 10/10 |
| Provider parse errors at admission | 6/6 | 2/6 | 6/10 | 1/10 |
| Terminal start failures | 6/6 | 0/6 | 6/10 | 0/10 |
| Verified Web ZIPs | 0/6 | 0/6 | 0/10 | 0/10 |
| Ordered goals observed | 0/6 | 0/6 | 0/10 | 0/10 |
| Unedited wins | 0/6 | 0/6 | 0/10 | 0/10 |
| Complete final media confirmed | 0/6 | 0/6 | 0/10 | 0/10 |
| Unknown final media | 6/6 | 6/6 | 10/10 | 10/10 |
| Median POST s | 47.99 | 2.58 | 47.88 | 2.30 |
| Median total s | 47.99 | 451.59 | 49.04 | 396.41 |
| Sum of case times s | 289.82 | 2,863.53 | 1,977.03 | 3,688.22 |

More jobs reached generation, increasing total time. The ten averaged
368.82 s (range 25.54–661.08 s). Neither series had overlapping runs,
manual edits, replacement prompts, reposts or runner timeouts. The full
series also had one claim per case, no debits and no open reservations.
The provider outputs and generated seeds vary between runs.

Seven final playtests scored 5–25/100 against a threshold of 60. The last
imports for 01, 02, 03, 05 and 06 referenced `GlobalSignalBus`. Case 09
used an undeclared `input_system` and 10 had an unexpected identifier in
a class body. After a first playtest, 04 failed localization on `SPACE`.
Case 07 lacked a dialogue translation key. Case 08 referenced unknown NPCs
and omitted the outro reward.

Eight runs uploaded intermediate PNGs, three checked player animation strips
each and decodable 60 s OGG and 5 s WAV files. There were no final export
snapshots, export job IDs or route events. [Chromium](../artifacts/phase-41c.1/browser.log)
confirmed blocked Web publication and HTTP 501 for all ten metadata requests.
Controls and post-click sound remain unverified. The private output is
`workspace/phase-41c.1.3kEdjaHu/{affected,live-b_byc3gx}/`. The parent
also contains the probes and telemetry CSV.
