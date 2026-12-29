# H47 · Five new 3D descriptions

## First use on 2026-12-29

**2 of 5 games passed.** The paired games differed by one price in English.
At the same shop interaction, the balance fell from 17 to [11 coins](../../live/artifacts/h47/first/novel-01.png)
or [5 coins](../../live/artifacts/h47/first/novel-02.png). Both finished with one pickaxe and
one balm after a second attempt to redeem the fang. Godot and Chromium independently
observed the difference. Three Russian or English requests failed validation before admission.

| ID | Frozen objective | Owner ZIP, bytes | Goals and media observed | Seconds | LLM calls | Input / output tokens | Debits |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| 01 | Sell infusion, spend 6, defeat bear, redeem fang once | 9,274,136 | Pass, player, coin, hit, both themes, Chromium | 65.842 | 1 | 2,565 / 57 | 1 |
| 02 | Identical trip and stock, spend 12 | 9,274,182 | Pass, same media in worker and Chromium | 63.229 | 1 | 2,566 / 58 | 1 |
| 03 | Try locked left exit, get one seal on right, cross and return | None | HTTP 502, room treated as building. No media | 11.718 | 4 | 11,000 / 800 | 0 |
| 04 | Build before walking to two wings, keep bench and 5 coins | None | HTTP 502, missing starting ledger. No media | 20.691 | 4 | 12,464 / 1,573 | 0 |
| 05 | Serve, equip, fight, command the same cook and crew, defend, build | None | HTTP 502, wrong price quotation. No media | 21.804 | 4 | 6,411 / 1,817 | 0 |

**Separate refusal.** Powered flight returned HTTP 422, `UNSUPPORTED_3D_MECHANIC`,
`["flight"]`, with no project or debit. One call used 2,241 / 10 tokens in 0.392 s.
A generic 422, 502, a preview, an unrelated refusal or a charge fails this probe.

The [first summary](../../live/artifacts/h47/first/summary.json) retains all five slots.
The [hashes](../../live/artifacts/h47/first/hashes.json) identify the original planner and scorer.
The first console progress display showed the last pending slot for 01–04. The persisted
rows and verdicts use their own IDs. The offline test replays those observations.
The display now indexes the completed row.

## Regression after changes

The [planner](../../../backend/services/ir3_planner.py) distinguishes travel from quests
and shows the ledger before construction. Repair feedback identifies missing funds and
all misquoted [hybrid terms](../../../backend/services/hybrid_plan.py) in a single reply.
Names and prices come from the validated proposal. Neither the planner nor the builder
reads these test files.

A funded workshop with only one or two unobstructed return trips can now reach Web
publication. Its [acceptance route](../../../backend/services/godot_v3/build_route.py)
spends the declared price and checks both directions of every leg. It uses different
placement and walking inputs from the independent replay. Other workshop layouts
outside the existing profiles remain unbilled previews. The
[controls](../../live/artifacts/h47/controls/) exercised both graph sizes with H24 names.
The offline transport test also corrupts the charge and requires a blocked export and refund.

The [complete regression](../../live/artifacts/h47/regression/summary.json) passed
**5/5** with the same frozen inputs and checks. The [code hashes](../../live/artifacts/h47/regression/hashes.json)
cover the changes. The two price variants still left 11 and 5 coins. The seal counter
stayed at zero on the locked exit and at one after the return. The bench survived
both round trips. The fourth model response for 05 cleared quote validation.
Ines returned to the counter after defense. The final placement left 9 coins and
5 opals. A second click on the occupied cells cost nothing and stayed silent.

| ID | Goals | Worker media | Chromium | ZIP bytes | Seconds | Calls | Input / output tokens | Debits |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 01 | Pass | Coin, hit, themes | Pass | 9,274,157 | 65.740 | 1 | 2,641 / 57 | 1 |
| 02 | Pass | Coin, hit, themes | Pass | 9,274,149 | 63.281 | 1 | 2,642 / 58 | 1 |
| [03](../../live/artifacts/h47/regression/novel-03.png) | Pass | Token HUD | Outside sample | 8,306,259 | 42.408 | 2 | 5,235 / 501 | 1 |
| [04](../../live/artifacts/h47/regression/novel-04.png) | Pass | Bench and placement sound | Outside sample | 8,355,802 | 41.600 | 1 | 2,636 / 226 | 1 |
| [05](../../live/artifacts/h47/regression/novel-05.png) | Pass | Squad, bench, coin, hit, placement | Pass | 9,319,624 | 134.306 | 4 | 6,049 / 1,180 | 1 |

Flight again returned 422 with zero debits in 0.382 s
(2,317 / 10 tokens). Its result stays outside the five.
One [interrupted regression](../../live/artifacts/h47/interrupted.json) lost its model server
after 02. A [second attempt](../../live/artifacts/h47/interrupted-worker.json.gz) lost the worker
during 05 and the model before the refusal. The full rerun used a temporary systemd
unit and restarted at 01 with fresh projects. The diagnostic plan previews and both
interrupted attempts contribute no rows to either full series. Timings describe
individual attempts and do not establish a performance improvement.

## Method and reproduction

[Prompts](prompts.json), [input tapes and checkpoints](goals.json) and the [refusal](negative.json)
were [pinned separately](corpus.py) before inference. The H46 and Phase 41 lists, IDs,
scores and denominators stay separate. Each request sends only its own
`text_description` to `POST /api/v1/generation/start-prompt`. A fresh owner uses local
SQLite and a test Diamond allocation. No payment provider runs.

* One start per description, 480 s each. A failed or missing attempt stays in the five.
  The clock includes inference, generation, automatic export, owner download and applicable
  replays. Token counts sum the local model's usage across schema repairs. Debits are
  changes in the owner's generation balance. A successful pytest collection can include
  failed games. Read the five verdicts.
* The [H46 checks](../ir3_benchmark/README.md#what-counts) verify every ZIP member,
  candidate and release hashes, real movement, SignalBus order, inventory, solid objects,
  frames and sound. HUD counts follow the frozen grant step, including an earlier refused
  door attempt. Chromium plays 01, 02 and 05 from the owner downloads with private PCM
  monitoring. No Blender assets were requested.
* `make test-ir3-novel-inputs` uses local fixtures and mocked model and worker transports.
  This target is part of `make verify-offline`. Offline replay cannot establish a new live result.
* For live regression use the [H44 isolated X11 worker](../ir3_web_budget.md#private-fedora-worker-used-for-this-profile)
  and [H46 prerequisites](../ir3_benchmark/README.md#reproduce). Use the local GGUF identified in
  [verification.txt](../../live/artifacts/h47/verification.txt). Reserve port 8000 for the private API.
  Start the model in a separate terminal after checking the device mapping.

```sh
export DRI_PRIME=pci-0000_c9_00_0
llama-server --list-devices
llama-server -m "$QWEN_GGUF" -a qwen3-h47 --host 127.0.0.1 --port 18047 \
  -ngl 99 -dev Vulkan0 -c 16384 -np 1 -t 16 --no-webui
```

With the worker socket exported, run from the repository root

```sh
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
export GODOT_CORE_PATH="$PWD/godot_core"
export KOTODAMA_IR3_PLANNER_PORT=18047 LLM_DESIGNER_MODEL=qwen3-h47
/usr/bin/time -v make test-ir3-novel-inputs-live
```

Each execution creates a fresh directory under `workspace/ir3-novel-inputs` or
`IR3_NOVEL_ARTIFACTS`. Full downloads remain there as `<case>/<project_id>.zip`,
alongside the raw worker captures and any browser WAV and PNG. The tracked summaries
include project IDs, full SHA-256 values and sizes. The compressed rows preserve
the observations used to score each game. The two complete local directories
are `live-2hfgr2ap` (first use) and `live-wag_opz0` (regression). All further
live uses are regressions.
