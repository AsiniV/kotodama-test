# Phase 41d.1 — Use the built-in player controls

## Frequency in 41c.2

The [full ten](../artifacts/phase-41c.2/results.jsonl) had nine terminal
failures. Six stopped at playtest (02, 03, 04, 05, 09, 10). The other three
stopped once each at [localization](../artifacts/phase-41c.2/live.log#L4)
(01, missing key `E`), [dialogue validation](../artifacts/phase-41c.2/live.log#L158)
(07, missing key `dl_fisherman_dock_start`) and
[quest validation](../artifacts/phase-41c.2/live.log#L169)
(08, unknown NPCs `PostmasterNPC` and `DeliveryTarget`). Only 06 shipped.
The separate [affected replay](phase-41c.2.md#four-affected-prompts-after-the-final-change)
had nested typed collections in 01. It is excluded from these counts.

Seven games reached Godot twice. **12/14** counts imports with at least one
parse error. There were **102** lines, including repeated messages and
cascading class resolution failures. The [diagnostic ledger](../artifacts/phase-41d.1/imports.csv)
matches each original log to the [41c.2 hash and attempt](../artifacts/phase-41c.2/imports.csv).
Each diagnostic is paired with its following GDScript reload location.
A clean import has one blank diagnostic row. Count distinct (case, attempt)
pairs for imports. Rank by distinct failed games with the location on the
last attempt. A game can appear in more than one group.

| Script location (case and underscores normalized) | Final failures | Cases on final failure | Affected imports | Lines |
|---|---:|---|---:|---:|
| PlayerController | 5 | 02, 03, 05, 09, 10 | 8 | 29 |
| InputManager or InputHandler | 3 | 03, 04, 09 | 5 | 25 |
| SceneLoader or SceneTransitionManager | 3 | 02, 04, 10 | 6 | 13 |
| AudioManager | 2 | 04, 10 | 4 | 17 |
| ItemCollector | 1 | 05 | 2 | 4 |
| GlobalSignalBus | 1 | 05 | 2 | 2 |
| EnvironmentManager | 1 | 05 | 1 | 2 |
| UIFramework | 1 | 05 | 1 | 2 |
| AnimationManager | 1 | 10 | 1 | 1 |
| CompassItem | 0 | — | 1 | 6 |
| EnvironmentalInteractionSystem | 0 | — | 1 | 1 |

**Selected cause.** The generator wrote a second implementation of behavior
already supplied by the runtime. Player controllers alone led the ranking.
Together with input handlers they account for **54 lines in 11 imports, six
distinct final failures**. Examples include arguments to `move_and_slide()`
in 02, undeclared `input` in 03, input registration and an autoload collision
in 04, overriding native position accessors in 05, `Key.E` in 09 and a
malformed initializer in 10. Several games also had other errors. The location
counts cannot establish how many would have passed by fixing one API call.

## Reproduction and change

The [two minimal reproductions](../artifacts/phase-41d.1/reproduction.log)
use the same integrated player at 120 px/s. Add either file to a fresh copy
of the generated project, leaving its scene unchanged.

```gdscript
# modules/player_controller.gd
extends CharacterBody2D

func _physics_process(_delta: float) -> void:
    move_and_slide(velocity, Vector2.UP)
```

```gdscript
# modules/input_manager.gd
class_name InputManager
extends Node

func _ready() -> void:
    Input.add_action("interact")
```

The isolated 4.3 worker reported a bad method signature for the first file
and two errors for the second. Even unreferenced scripts are imported.
The project with only [movement.gd](../../../godot_core/scripts/modules/movement.gd)
and the [existing input map](../../../godot_core/project.godot) imported cleanly.
All three bots moved 240 pixels in 120 frames.

The [designer](../../../backend/agents/designer/__init__.py) previously
offered PlayerController as an example module. The
[architect](../../../backend/agents/architect/__init__.py) now records
built-in behaviors in the scene and reserves module specifications and
signal contracts for custom work. When modules and contracts are both empty
and saving is off, the [coder](../../../backend/agents/coder/__init__.py)
requests only typed entities. An unsolicited file fails provider validation
and uses the existing repair budget. Otherwise the full code schema remains
available. Both paths return CoderOutput. No generated files are removed
after validation. The core, retry limits, QA, Godot gate and scoring are unchanged.

The [offline HTTP regression](../test_integration.py) failed before the
change when the coder still expected three extra fields. It follows the
component path through assembly, interaction binding and a mocked playtest.
[Contract tests](../../test_agents_contracts.py) exercise each reason to
keep full code generation and reject an unsolicited input manager.
The [worker test](../live.py) uses the same component fixture with real
Godot and scripted providers, separately from the benchmark.

## Hardware replay

One [development job](../artifacts/phase-41d.1/preliminary.log) on adv-01
showed why a coder-only check was insufficient. The first prompts still
produced four modules, including a player script and another UIManager.
The collector was stopped before the next admission. The API finished both
attempts and rolled back. In a separate planning probe the designer put
asset slot names into estimated_modules. The final instructions distinguish
art slots from custom code and show the empty module and signal arrays
alongside a scene with actors. The probes did not post more games.

The final run restarted the API with a fresh SQLite database and Diamond
owner. It used the [41b configuration](phase-41b.md#run-configuration) and
the existing [runner](runner.py), [corpus](adventure.json), [driver](route.gd)
and [scoring](score.py). The runner records the base revision. The
[environment log](../artifacts/phase-41d.1/environment.log) identifies the
working tree, providers, isolation and weights. Only loopback and local IPC
were available to the benchmark. The Godot worker ran in a separate network
namespace. Each description was sent once in order, with two-second polling
and a 3,600 s per-case limit. There were no game edits or manual exports.

[All ten results](../artifacts/phase-41d.1/results.jsonl) match the
manifest. Recomputing each verdict and the [summary](../artifacts/phase-41d.1/summary.json)
gave **10/10 admissions, 6/10 verified Web ZIPs, 2/10 ordered goals and
1/10 unedited wins**. The unchanged 41a download check validated the HTML,
JS, WASM and PCK. The [case log](../artifacts/phase-41d.1/live.log)
includes run IDs, ZIP hashes and worker results. The jobs had one claim
each, six generation debits and no open reservations. No request timed out.
Total case time was 1,282.02 s, median 150.72 s. The live test passed and
the scripted profile skipped.

| Measure | 41c.2 | 41d.1 |
|---|---:|---:|
| Imports with parse errors | 12/14 | 0/6 |
| Parse error lines | 102 | 0 |
| Terminal playtest failures | 6/10 | 0/10 |
| Stopped before playtest | 3/10 | 4/10 |
| Verified ZIPs | 1/10 | 6/10 |
| Ordered goals observed | 1/10 | 2/10 |
| Unedited wins | 1/10 | 1/10 |

| Case | Seconds | Stability | ZIP | Unedited win | Evidence |
|---|---:|---:|---|---|---|
| adv-01 | 134.41 | 90 | Yes | No | Exit reached without a player texture |
| adv-02 | 149.42 | — | No | No | Quest title `The Ascent to the Finish` missing from English translations |
| adv-03 | 156.76 | 90 | Yes | No | E activated the player. The gate lacked an interaction component |
| adv-04 | 209.40 | 80 | Yes | No | E activated the player. The bell lacked an interaction component |
| adv-05 | 152.02 | 90 | Yes | No | Missing `amber`. The item `amber_item` had no pickup trigger |
| adv-06 | 14.66 | — | No | No | No reward in the final quest stage |
| adv-07 | 13.44 | — | No | No | Missing dialogue key `dl_fisherman_dock_start` |
| adv-08 | 13.88 | — | No | No | Unknown NPCs `postmaster` and `village_elder`, no final reward |
| adv-09 | 215.43 | 80 | Yes | No | `signal_light_west` and `signal_light_east` replaced `west` and `east` |
| adv-10 | 222.59 | 80 | Yes | Yes | Animated walk with music, then exit |

All six games that reached Godot had clean imports on the first attempt.
Five of the six earlier playtest failures (03, 04, 05, 09, 10) shipped.
The sixth (02) stopped before Godot, so its import was not retested.
All three 41b samples shipped. The [actor records](../artifacts/phase-41d.1/actors.log)
show why four published games missed their goals. In two, the interaction
was on the wrong body. In two others the requested IDs were missing.
The [media audit](../artifacts/phase-41d.1/media.log) verified every
requested slot in five snapshots and decoded both tracks in all six.
Four snapshots included checked idle, walk and attack strips (04, 05,
09 and 10). Cases 02, 06, 07 and 08 had no accepted snapshot to inspect.

## Browser acceptance

[Chromium 161.0.8219.4](../artifacts/phase-41d.1/browser.log) ran the
original owner ZIPs over loopback. Before each launch the download hash
matched the corresponding row. A canvas click preceded input and recording.
FFmpeg captured the browser's isolated PulseAudio sink at 16 kHz, mono.
The key clock starts at recorder launch. The first PCM sample can arrive
later. To identify playback, compare 250 ms windows against the decoded
sources at the same sample rate using normalized cross-correlation.

- **01 — D and music confirmed, hero invisible.** D was held 1.003 s.
  Room geometry shifted left 35 px between the
  [first](../artifacts/phase-41d.1/adv-01/before.png) and
  [last](../artifacts/phase-41d.1/adv-01/after.png) frames.
  All 22 windows in the [5.5 s recording](../artifacts/phase-41d.1/adv-01/browser.wav)
  matched the music above 0.50. The [route](../artifacts/phase-41d.1/adv-01/bot.log)
  reached the exit. The art stage rejected slot `door`, leaving no player PNG.
- **04 — E produced sound, bell interaction failed.** From the
  [start](../artifacts/phase-41d.1/adv-04/before.png), D for 15.003 s
  shifted the NPC sprite left 752 px as the hero reached the [bell position](../artifacts/phase-41d.1/adv-04/at-target.png).
  The [scene](../artifacts/phase-41d.1/adv-04/scene.log) puts both bodies at y=96,
  with the player at x=160 and the bell at x=1728. Only the player has an
  Interaction child. The bell has no texture. E was held for 203 ms.
  The [20.05 s recording](../artifacts/phase-41d.1/adv-04/browser.wav)
  contains music and the UI selection sound around 16.89 s. Subtracting
  the time-aligned music scaled by least squares gave a correlation of
  0.979 with the first two seconds of `sfx_ui_select.wav`. The
  [route](../artifacts/phase-41d.1/adv-04/bot.log) recorded
  `interact:player` then `sfx`. It never recorded `interact:bell`.
- **10 — passed.** Holding D for 2.001 s moved the hero and shifted
  the scene left 94 px ([before](../artifacts/phase-41d.1/adv-10/before.png),
  [walking](../artifacts/phase-41d.1/adv-10/during.png),
  [after](../artifacts/phase-41d.1/adv-10/after.png)).
  All 26 windows of the [6.5 s recording](../artifacts/phase-41d.1/adv-10/browser.wav)
  matched the music above 0.50. The [route](../artifacts/phase-41d.1/adv-10/bot.log)
  recorded `musical_walk` before `end`, with no deaths or runtime errors.

The private ZIPs and reports remain in
`workspace/phase-41d.1.bbHn0vrY/live-xsogdxkh/`. One run with six releases
and one win does not establish stable Web generation. Phase 41 stays open.
