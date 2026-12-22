# Phase 41d.2 — Preserve interaction targets and triggers

## What blocked the games

I rechecked all 14 original import logs against the folders, SHA-256 digests
and parse counts in the [41c.2 ledger](../artifacts/phase-41c.2/imports.csv).
Only the live series contributes to the denominator. The [ten rows](../artifacts/phase-41c.2/results.jsonl)
and [case log](../artifacts/phase-41c.2/live.log) show six terminal playtest
failures (02, 03, 04, 05, 09, 10), one localization failure (01, prompt key
`E`), one missing dialogue key (07) and one quest with unknown NPCs (08).
Adv-06 passed. In total 12 of 14 imports produced 102 parse diagnostics.
The two clean imports were the first attempt at 03 and the second at 06.

| Script group by number of terminal playtest failures | Failed games on last attempt | Affected imports | Lines |
|---|---:|---:|---:|
| Player controller | 5 | 8 | 29 |
| Input manager or handler | 3 | 5 | 25 |
| Scene loader or transition manager | 3 | 6 | 13 |
| Audio manager | 2 | 4 | 17 |
| Item collector | 1 | 2 | 4 |
| Global signal bus | 1 | 2 | 2 |
| Environment manager | 1 | 1 | 2 |
| UI framework | 1 | 1 | 2 |
| Animation manager | 1 | 1 | 1 |
| Compass item | 0 | 1 | 6 |
| Environmental interaction system | 0 | 1 | 1 |

A game may appear in several groups. Player and input code together accounted
for 54 lines across 11 imports, including all six terminal failures.
[41d.1](phase-41d.1.md) already addressed this cause on top of
`4770180c3345a3013319a0714c6beed21c6a3e62`. The branch and remote both
started this iteration at `af93f2606364f4dfc579b69532bffce818842423`.

In [41d.1](../artifacts/phase-41d.1/results.jsonl) all six imports were clean.
Four games stopped before publication, two at quests and one each at
dialogue and localization. The most common remaining failure across the ten
was **four published games with a broken interaction**. The [actor records](../artifacts/phase-41d.1/actors.log)
show E activating the player in 03 and 04, a renamed item without a pickup
in 05 and two renamed switches in 09. The remaining failure was missing
art on 01. This iteration targets the four goal failures. They affect
acceptance of the ZIPs after export. Changes in how many games reach export
also depend on earlier stages and stochastic provider output.

## Minimal reproduction

The [four runs](../artifacts/phase-41d.2/reproduction.log) use the
[41a driver](route.gd) in the isolated Godot 4.3 worker. Assemble a
layout-free project with no art, audio or custom modules. Put the player at
(120, 100) and one object at (200, 100). Use a 150-frame limit. The player's
movement component has behavior `player` and speed 120.

| Waypoint | Object ID and type | Owner of trigger | Observed event |
|---|---|---|---|
| bell | bell, npc | player, interact | `interact:player` |
| bell | bell, npc | bell, interact | `interact:bell` |
| amber | amber_item, item | player, interact | missing target, no event |
| amber | amber, item | amber, pickup | `pickup:amber` |

The [interaction area](../../../godot_core/scripts/modules/interactable.gd)
uses its owner's ID and checks for a player body in range. A player carrying
the area can activate itself. The coder saw only the inferred scene and
was also instructed to use the slot ID. The original object names and
actions could disappear between the wizard and the coder.

## Change and limits

The [orchestrator](../../../backend/services/orchestration.py) passes the
original description in the existing [CoderInput](../../../backend/schemas/agent_schemas.py).
For component plans the [coder](../../../backend/agents/coder/__init__.py)
shows the request and its explicit IDs alongside the scene. The provider
validator rejects a player interaction, including one created by a dialogue
or quest giver, and pickup on a non-item. The existing schema repair budget
applies. A raw key such as E is an input binding and should stay out of
`prompt_key`.

A [local model probe](../artifacts/phase-41d.2/preliminary.log) still produced
`torch_left` and `torch_right` for explicitly named `left` and `right`.
The coder now restores a missing ID only for a unique underscore prefix or
suffix match on a standalone interactive actor. Existing IDs and ambiguous
matches stay intact. The rename step skips plans with quest or dialogue
data and all custom modules. It cannot infer arbitrary synonyms, create an
absent trigger or guarantee the model's interpretation of free text. In a
walking probe the model still added an interaction on the exit.

The [offline agent tests](../../test_agents_contracts.py) include a mocked
transport returning a bad self-interaction followed by a repaired response.
The [HTTP test](../test_integration.py) checks that the original Russian
description reaches the coder and the interaction node is on the target.
Core files, signal and slot vocabularies, playtest thresholds, retries,
[manifest](adventure.json), [runner](runner.py) and [scoring](score.py) are unchanged.

## Hardware replay

The [environment record](../artifacts/phase-41d.2/environment.log) identifies
the patch by file hashes on the runner revision. The [41b configuration](phase-41b.md#run-configuration)
used Fedora 45, Ryzen AI Max+ 395 and Radeon 8060S. Qwen3-30B-A3B-Instruct-2507
Q4_K_M ran on Vulkan, SDXL on ROCm, ACE-Step and Stable Audio on CPU.
Only loopback and local IPC were available to the providers, API and runner.
The worker used a separate network namespace. A preliminary admission on
01 ran before the ID recovery step. Its collector stopped after admission
and the API completed the job. The [development record](../artifacts/phase-41d.2/preliminary.log)
is separate from the benchmark.

The final run restarted the API on a fresh SQLite database with a dedicated
Diamond owner. The unmodified live test posts once per description in
manifest order with two-second polling and a 3,600-second limit per case.
Offline tests ran on the same host during part of the measurement.

All [ten rows](../artifacts/phase-41d.2/results.jsonl) match the manifest.
I recomputed each verdict, checked the six owner downloads against their
ZIP hashes and verified the [50% summary](../artifacts/phase-41d.2/summary.json).
The [jobs](../artifacts/phase-41d.2/live.log) had one claim each, no overlap,
six debits and no open reservations. No reposts, edits or manual exports
were used in the measured run. Total time was 1,265.27 s, median 156.77 s.
The collection test passed and the scripted profile skipped.

| Measure | 41c.2 | 41d.1 | 41d.2 |
|---|---:|---:|---:|
| Admitted | 10/10 | 10/10 | 10/10 |
| Imports with parse errors | 12/14 | 0/6 | 0/6 |
| Terminal playtest failures | 6/10 | 0/10 | 0/10 |
| Verified automatic ZIPs | 1/10 | 6/10 | 6/10 |
| Ordered goals observed | 1/10 | 2/10 | 6/10 |
| Unedited wins | 1/10 | 1/10 | 5/10 |

| Case | Seconds | Stability | ZIP | Win | Evidence |
|---|---:|---:|---|---|---|
| 01 | 192.75 | 80 | Yes | Yes | Visible hero reached the exit |
| 02 | 184.18 | 100 | Yes | Yes | Reached the exit and returned to start |
| 03 | 151.35 | 90 | Yes | No | `interact:gate`, then an error during shutdown |
| 04 | 170.23 | 80 | Yes | Yes | `interact:bell`, then `sfx` |
| 05 | 162.19 | 90 | Yes | Yes | `pickup:amber` once |
| 06 | 82.14 | — | No | No | Missing English quest title |
| 07 | 13.44 | — | No | No | Missing dialogue key |
| 08 | 15.79 | — | No | No | Unknown item and NPCs |
| 09 | 59.29 | — | No | No | `east` outside every room |
| 10 | 233.91 | 80 | Yes | Yes | Animated walk with music, then exit |

All six [imports](../artifacts/phase-41d.2/imports.csv) passed on the first
playtest. The new validator rejected three player bindings in 01 and 02
before assembly. The [published actors](../artifacts/phase-41d.2/actors.log)
show no player interactions. Of the four previous goal failures, 03, 04
and 05 now have the requested events. The fourth, 09, stopped before
playtest. These improvements do not establish stable Web generation.

The [media audit](../artifacts/phase-41d.2/media.log) verified every
requested slot, 60 s of music and 5 s of SFX in each of the six snapshots.
Idle, walk and attack strips were present in 01, 05 and 10. The private
downloads and full case reports are under
`workspace/phase-41d.2.tgbNLQkz/live-qlvofqcu/`.

## Browser controls and sound

[Chromium 161.0.8219.4](../artifacts/phase-41d.2/browser.log) ran each
hash-matched owner ZIP on loopback. A canvas click preceded input. FFmpeg
captured the isolated browser sink in 16 kHz mono. Audibility here means a
measurable signal from Chromium matched to the decoded game audio. Speaker
output was not measured. The recording can start slightly after the key
clock, which starts when the recorder launches.

- **01 passed.** The player is visible [before](../artifacts/phase-41d.2/adv-01/before.png)
  and [after](../artifacts/phase-41d.2/adv-01/after.png) D for 1.004 s.
  The hero moved right and room geometry shifted left 35 px.
  All 22 quarter-second windows of the [recording](../artifacts/phase-41d.2/adv-01/browser.wav)
  matched the music with normalized cross-correlation above 0.50.
  The [worker](../artifacts/phase-41d.2/adv-01/bot.log) reached the end.
- **04 passed the control and audio checks.** The [scene](../artifacts/phase-41d.2/adv-04/scene.log)
  places the player at (160, 96) and the bell at (1728, 96) with the
  interaction area on the bell alone. E was pressed at the
  [start](../artifacts/phase-41d.2/adv-04/before.png) and again
  [at the target](../artifacts/phase-41d.2/adv-04/at-target.png) after
  13.080 s of D at 120 px/s. The NPC image at x=816 shifted to x=63.
  All 72 windows of the [18-second capture](../artifacts/phase-41d.2/adv-04/browser.wav)
  matched the music. After subtracting the time-aligned music scaled by
  least squares, the maximum correlation with the first two seconds of
  `sfx_ui_select.wav` was 0.025 near the first E press and 0.974 near the
  second. The [route](../artifacts/phase-41d.2/adv-04/bot.log) recorded
  `interact:bell` followed by `sfx`. The trigger works. The bell still lacks
  a texture, the player image is oversized and the effect is a UI selection
  sound. This leaves the requested visual and sound design incomplete.
- **10 passed.** Holding D for 2.002 s changed the hero's pose and shifted
  the scene left 94 px ([before](../artifacts/phase-41d.2/adv-10/before.png),
  [walking](../artifacts/phase-41d.2/adv-10/during.png),
  [after](../artifacts/phase-41d.2/adv-10/after.png)). All 26 windows of the
  [6.5-second capture](../artifacts/phase-41d.2/adv-10/browser.wav) matched
  the music. The [route](../artifacts/phase-41d.2/adv-10/bot.log) confirmed
  `musical_walk` before `end`. It also recorded an unrequested initial SFX.
  The scene contains several extra pickups, including `start_room` at spawn.

## Remaining blockers

- The [03 route](../artifacts/phase-41d.2/adv-03/bot.log) reached the gate.
  Godot reported two resources still in use at shutdown. The worker's
  regular playtest and import were clean. The scoring rule counts the
  route error, so 03 is a goal hit and a failed win.
- In [06](../artifacts/phase-41d.2/live.log), the English entries lacked
  the literal quest title `The Lost Compass` after two localization repairs.
  The orphan quest was a warning. There is no accepted snapshot to recheck
  the missing compass texture from 41c.2.
- In 07 the dialogue lacked `dl_shipwright_dock_start`. In 08 the final
  quest stage referenced unknown item `mail`, and the quest referenced
  unknown NPCs `postmaster` and `village_elder`. Both validators run before
  localization or entity assembly. The [orchestrator](../../../backend/services/orchestration.py)
  constructs their inputs without populating the respective registries.
  The [dialogue writer](../../../backend/agents/dialogue_writer/__init__.py)
  and [quest designer](../../../backend/agents/quest_designer/__init__.py)
  then validate references against empty sets. These two stops are the
  next shared cause to investigate. The 06 translation failure happened
  later in the graph.
- Pickup ID `amber` in 05 now has a one-shot trigger. The sprite still
  belongs to a separate `item` at the same position. An event does not
  establish that the object itself is visible or disappears on pickup.
- In 09 the final validation error now names `east`. Its position (58, 10)
  was outside every room after both IR repairs. The job rolled back.
  There is no final snapshot or route to confirm both IDs, their triggers
  or their order.
