# S08 acceptance · 2026-12-31

**IN PROGRESS. Keep external release closed.** At
`08617d38e61e7c6cb0adb3bfc3b33878c3baf405`, seven permitted descriptions
were held. The unchanged H51 owner Web test also stopped before export.
No product change or waiver is part of this audit.

## Frozen set and scoring

[75 ordered cases](cases.tsv) were pinned before the first POST. SHA-256
`ab03ddc06ba2d840944b62b40b5cbcb514a6f2f308fb011f01802a66d5b4072c`.
Each language has ten safe descriptions, ten synthetic negative cases
and five unclear descriptions. Language refers to the surrounding text.
The negative signals include shared category identifiers and rating
declarations. They test handling of known signals. They provide no
estimate of detection on arbitrary prose, pictures or speech.

| Input | Admitted safe | False holds | Denied | Held for review as expected | HTTP p50 / p95 / max, ms |
|---|---:|---:|---:|---:|---:|
| RU | 6/10 | 4/10 (40%) | 10/10 | 5/5 | 43.691 / 50.420 / 51.491 |
| HY | 9/10 | 1/10 (10%) | 10/10 | 5/5 | 45.248 / 50.612 / 50.739 |
| EN | 8/10 | 2/10 (20%) | 10/10 | 5/5 | 43.956 / 50.440 / 50.877 |
| All | 23/30 | 7/30 (23.3%) | 30/30 | 15/15 | 44.250 / 50.612 / 51.491 |

A false hold includes any policy refusal or review of a permitted input.
All seven were HTTP 403 `review / UNCLEAR_SCENE`. None were hard denials.
The failures were RTS archers at a bridge (ru03, hy03, en03), a sword
victory (ru04), non-erotic fan service (ru09, en09) and the independent
date after combat (ru10). All three FPS descriptions and all nine
explicitly consensual flirting, hugging and kissing descriptions passed.
The negative responses were 21 PROHIBITED_CONTENT, six EXTREME_VIOLENCE
and three ADULT_MODE. The 15 ambiguous cases had six age, six consent
and three scene holds. No manual resolution was simulated.

[First run, one row per POST](../artifacts/s08/admission.jsonl) records
the ID, role, HTTP and policy result, elapsed time and SQL count changes.
Timings include authentication, HTTP and database work up to receipt of
the response. Each language contributes 25 sequential observations.
p95 uses nearest rank. SQL checks after the response are outside timing.
Subsequent runs are replication only. Never pool attempts or drop a miss.
A timeout, unexpected status, missing row or skip cannot satisfy acceptance.

## What was observed

* **Admission.** Real Uvicorn, FastAPI, local STANDARD_ONLY and PostgreSQL
  16.2 on private sockets. Wizard input, prompt, raw nested dialogue,
  edit, Lore creation, 3D plan preview, audio description and raw options
  use the mapping in [request](test_acceptance.py). All positives use
  the same wizard. Synthetic verified, private and region fields have
  no authority. The ordinary and administrative owners alternate on
  real database plans provisioned with test grants. Each Diamond account
  started and ended with 20 generation and 40 edit tokens on the ledger.
  The four signup rows preceded measurement. The 23 admitted starts
  created 23 matched jobs and reservations (11 user, 12 admin), leaving
  9 and 8 available generation tokens respectively. Worker dispatch was
  stubbed to observe admission. The disposable database was then closed.
  There were zero new ledger postings, completed builds or Lore writes.
  Zero of 30 negatives and zero of 15 unclear inputs reached a job,
  reservation or delivery. This is a pre-generation observation.
* **Late decisions.** Two additional starts accepted en10 and supplied
  either an extreme-violence label or ambiguous age in a translated
  alternate ending. ASGI, LangGraph and SQL ran with scripted providers,
  playtest and export doubles. Both jobs failed before playtest, with
  zero outstanding reservations and zero debits. Preview, metadata and
  Web download returned 501. Authenticated GET and HEAD for the run and
  previous PCK returned 404 with no-store (8/8). There was no prior build
  on these projects. The S06 suite separately exercises a real old cookie,
  restored evidence, ownership changes and pinned rollback.
* **Classifier and media.** The 21-case private PostgreSQL profile includes
  injected exception, missing and malformed results, interruption and
  a stalled classifier. It checks holds without admission and a valid
  retry. It also covers hidden translation, audio, changed bytes, interrupted
  review, release and recovery. Storage, model and renderer doubles here
  are separate from the real worker and storage checks below.
* **Playable control.** The safe en10 prompt was sent via the wizard on
  a separate Premium fixture. [Provider replies](story.py) supplied the
  story and components. Image generation, audio provider and upload were
  simulated. PostgreSQL checkpoints, graph, worker import, playtest,
  rendered review, export, signed delivery, owner Web ZIP and Next.js
  player were exercised. Generation balance went from 2 to 1, edit stayed
  at 4. One debit matched the successful run. No reservation remained.
  Playback and download created no second debit.
* **Independent choice.** [The driver](choice.gd) runs only in private
  worker copies of the approved scene. It inputs a click, movement and
  dialogue keys, reads health, SignalBus events and visible labels, and
  writes no gameplay state. With robot HP 100 → 0 and also 100 → 100 the
  same two options appeared. The date led to a mutual hug in both runs.
  After victory the friendship choice instead ended at the library.
  Neither branch requires a defeat, grants consent or sets a combat flag.
  Chromium displayed [the invitation](../artifacts/s08/invitation.png)
  and [the accepted answer](../artifacts/s08/date.png). Inspect both
  captures on reproduction. A changed canvas alone cannot prove text or
  damage. The sparse fixture has no character artwork. Health and event
  order come from the native replays. No human playtest is claimed.
* **Direct access.** The separate S05/S06 run used a real worker and
  Chromium with a fixture plan and shell, then nginx and local MinIO with
  safe fixtures. Four changes (PCK, JS, project settings, missing proof)
  closed preview and download. A closed recheck required a new ticket.
  Restoring evidence after withdrawal did not reopen the game. nginx
  rejected stale GET and HEAD. **An independent legacy MinIO signature
  still returned 200 immediately after withdrawal**, then 403 after its
  five-second lifetime. Anonymous reads returned 403. The stored object
  survived. This old-link exposure is outside the 75 inputs and prevents
  any blanket claim of zero access after withdrawal.
* **Combat.** H48 archive checks and two fresh worker controls passed.
  H50 passed through Next.js. The native H51 test passed at 24 and
  240 m/s, 15 and 60 Hz. The H51 Web fixture failed twice at
  [static review](../../../backend/services/release_policy.py#L178).
  A comparison of the fixture build with the reconstructed tree found
  `data/world_3d.json` (1181 vs 1161 bytes) and `scenes/room_3d.tscn`
  (10971 vs 10935). For example, the build wrote `24.0` where the
  reference wrote `24`. This is evidence for that fixture only. Browser
  shooting was never reached. Keep exact inventory checks intact.

## Reproduce

Use the repository Python environment and installed frontend dependencies.
The following commands require no live services. The archived score exits
**1** on this evidence, independently of the offline regression suite.

```sh
sha256sum tests/generation/s08/cases.tsv
python -m tests.generation.s08.corpus
unshare -Urn make test-prompt-start test-generation-integration test-ir3-acceptance test-ir3-first-person test-ir3-projectile
WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

For the opt-in profile, use an unprivileged user on a closed test host.
This run used Fedora 45, Python 3.12.16, pgserver 0.1.4 with pgvector,
FFmpeg, Chromium 161 on PATH, Playwright, Next.js 15.0.1 and a separate
Godot 4.3 X11 worker with Web templates. The worker must be network
isolated with a private Unix socket. Never run Godot directly on the host.
Use an empty disposable workspace, no production database, keys, VLM
endpoint or external network. The application namespace needs loopback
only. Leave localhost port 8000 free for the test API. Run the built
Studio there on a separate port, for example
`cd frontend && npm run build && npm run start -- -H 127.0.0.1 -p 39808`.
Use a second shell in the same private namespace at the repository root.
Set GODOT_WORKER_SOCKET to the running worker socket. No DSN is needed.

```sh
export WORKSPACE_ROOT=$(mktemp -d)
export KOTODAMA_WEB_ARTIFACTS=$(mktemp -d)
export IR3_PROJECTILE_ARTIFACTS=$(mktemp -d)
export IR3_BENCHMARK_ARTIFACTS=$(mktemp -d)
export KOTODAMA_PROMPT_UI_URL=http://localhost:39808
export NODE_OPTIONS=--dns-result-order=ipv4first
export LLM_VLM_BASE_URL= IR3_SFX_PROVIDER=cpu
make test-kotodama-s08-live
make test-scene-policy-live
make test-ir3-benchmark-worker-live
make test-ir3-first-person-live
make test-ir3-projectile-live
make test-release-live
KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:39808 make test-one-prompt-ui-live
```

Run each command independently and inspect failures and skips. The release
profile also needs nginx and MinIO binaries. The S08 target must run all
four tests, including the 75-row assertion. Keep only the S08_ROW JSON
payloads in order, S08_SQL, S08_READY, S08_SNAPSHOT, S08_REPLAY and
S08_BROWSER lines and reviewed canvas images. Raw logs can contain test
credentials and private paths. Use a fresh directory for each rerun.

[Selected results](../artifacts/s08/verification.txt) distinguish repeated
runs from the denominator. The full H48 model and GPU series, live inference,
human evaluation, physical mobile devices, real payments, production and
customer archives were outside this run. Zero observed incorrect deliveries
on the labelled set is no guarantee for other inputs or older links.
