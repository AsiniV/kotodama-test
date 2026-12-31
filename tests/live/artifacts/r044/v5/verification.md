# R04.4b · attempt log

See [commands](reproduction.md), [development receipts](development.md)
and [frozen protocol](protocol.md). All codes below are process exits unless
explicitly identified as a test count. No previous results replaced.

- Clean existing branch `codex/r04-recovery`. Status, remote listing,
  fetch of both heads and rev-parse succeeded (0). HTTPS origin
  `https://github.com/AsiniV/kotodama-test.git`. Local and upstream START
  `bc125228b484817ccaf62a8bdbe12e73028f5979`, main
  `95a35dd467923493d4f0db741a26b5c4df541129`.
- Fedora 45, Ryzen AI Max+ 395, Radeon 8060S. R04.3 manifest check
  exited 0 with all ten matches including both shards. BF16 device
  and package check 0. Observer Python 3.12.16 with NumPy 1.26.4 and
  Pillow 10.4.0, browser Playwright 1.66.1. Worker Python 3.12.16,
  Torch 2.14.1+rocm7.2, Transformers 5.27.1, NumPy 2.5.5,
  Pillow 13.0.0, Safetensors 0.8.0. No installs.
- R04.4a rebuild 0, all 356 PNGs in private scratch. Old audits,
  layers, references and traces matched. N scores first, second, third,
  stress, contrasts and fresh returned 0, 0, 0, 0, 0, 1. Both output
  comparisons for each of the six returned 0. Stored R04.4a score
  returned 1 for the rejected addition. Recursive diff 0. The combined
  initial `make test-r043 test-r044` passed (0).
- Actual model attempts are listed separately in the development table.
  An initial command-construction syntax error produced no shell
  command, worker or exit. A scratch progress reader queried p5 before
  its header (Python 1, empty input). Later readings waited for output.
  Neither event discarded or restarted a measurement.
- Individual `make test-r041`, `make test-r042`, `make test-art-png`,
  `make test-art-comfyui`, `make test-vlm-qa`, `make test-r043`,
  `make test-r044` and `make help` each exited 0. Respectively
  28, 27, 19, 13, 12, 30 and 19 passed. No skips. Original diagnostic
  and media policy tests together passed 46 with 15 warnings (0).
- During CPU development the initial scorer lint and first test lint
  reported import, unused-name and literal style issues (1 each).
  Applied Ruff fixes (0). Three pre-registration CPU plan builds
  (p3, p5, p6) returned 0. New offline target on the respective
  versions returned 0 with 36, 37 and 40 passed. Three selected new
  socket, order and stress tests returned 0 with 37 deselected.
  Final `ruff check tests/live/r044` and `ruff format --check tests/live/r044`
  both returned 0 with the existing configuration warning.
- The aggregate offline target clears its test DSN. Separately ran
  [the R04.4a private socket procedure](../verification.md#isolated-postgres-check-from-the-verification-suite)
  with isolated TMPDIR and WORKSPACE_ROOT on the existing pgserver
  install. Init and startup 0, one passed in 0.98 s, exit 0.
  Clean shutdown 0. No TCP listener.

## GPU collectors and offline comparisons

The [probe log](development.md) gives individual exit pairs, including
the interrupted 4/44 exploratory run. The separate N replay exited 0.
All 77 calls matched. Component pipeline jobs used private sockets or
pipes in a network namespace. The real work here used the existing
R04.3 compiler cache. No model or decision result cache was consulted.

- First lock `29bc019800771f5dcceab6acd54e58c761aaf402`.
  `unshare -Urn make test-r044b-live` exit 0.
  [Ten process exits](attempt1/observations/exits.txt) all 0.
  Scoring `$P/v5` and rescoring the archived measurements both
  returned 1 for the [rejected first set](attempt1/README.md).
  Recursive comparison 0. A further replay with the locked Git
  archive after the profile change returned 1 and diff 0.
- After inventory isolation, `make test-r044b` passed again at 40,
  then twice at 42 tests (each exit 0). Final CPU plan generation
  `unshare -Urn python -m tests.live.r044.v5.known "$P/all" "$P/plan4"`
  and all eleven file comparisons returned 0. No new drawing or
  relabeling between attempts.
- Second lock `91cc4bc094406f1d98477102af36bfc7a6eb294e`.
  Used a new private subdirectory with an all link to the same rebuilt
  PNGs. The validated inputs were checked by digest again at decode.
  `P="$P/next" unshare -Urn make test-r044b-live` exit 0.
  [Ten process exits](observations/exits.txt) all 0. Both attempts
  contain complete measurements, 370/370 each.
- `unshare -Urn python -m tests.live.r044.v5.score "$P/next/v5" "$D/results"`
  returned 0. After copying the receipts unchanged,
  `unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/current"`
  returned 0. `diff -r "$D/results" "$P/current"` exit 0. See
  [action and timing results](trial.md) for all errors, including the
  contrast admission and two development misclassifications.
- Final `unshare -Urn make test-r044b` exit 0, 44 passed in 0.81 s.
  This includes recomputing the published tables, comparing both
  complete measurement streams and checking all original view inputs.
  Ruff check and format check on tests/live/r044, and
  `bash -n tests/live/r044/rebuild.sh` each exited 0.

## Separate unmodified R04.4a live target

After the last v5 observation, `unshare -Urn make test-r044-live`
exit 0. [All four exits](r044a-replay/exits.txt) 0. All 134 fresh
paired measurements agreed with the original [observations](../observations/)
after omitting seconds, health timing, peak bytes, detect_s, ask_s and
call_s. No prior collection was overwritten. This is the older nested
experiment, outside the two complete v5 attempts.

`unshare -Urn python -m tests.live.r044.score "$P/observations" "$P/r044a-results"`
and `unshare -Urn python -m tests.live.r044.score "$D/r044a-replay" "$P/r044a-audit"`
each returned 1. `diff -r "$P/r044a-results" "$P/r044a-audit"` exit 0.
[Statistics](r044a-replay/statistics.json) confirm complete measurements,
latency within bounds and rejection of the old addition. N and augmented
p95 in seconds were 8.988890 and 9.869903 on fourth, 9.014790 and
9.877364 on historical, 8.713440 and 9.581912 on design, 8.711030 and
9.518495 on transfer.

## Full offline runs

Run after GPU measurements with no service changes. Make clears
KOTODAMA_TEST_POSTGRES_DSN for test-offline. Use the private socket
check above to exercise that single excluded test.

```bash
mkdir -m 700 "$P/verify-tmp" "$P/verify-work"
TMPDIR="$P/verify-tmp" WORKSPACE_ROOT="$P/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

**First execution 2.** The system tmpfs had 1,048,576 of 1,048,576
inodes allocated, with 19 GiB still available by byte count.
Directory creation failed with errno 28 and SQLite could not open
new files. The private log SHA-256 is
`5b576809e32fc18ee781f00096a365ccce45e3570651bfa3e6381a67fcacec87`.
It contains local paths and is excluded from Git. The four failing
children each exited 1. Golden offline had 5 errors. Generation
audio had 1 failed, 9 passed, 6 warnings and 8 errors. Generation
integration had 1 failed, 26 passed, 24 warnings and 90 errors.
Full discovery ended with the following lines.

```text
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2 failed, 1665 passed, 1 skipped, 288 warnings, 1212 errors in 192.03s (0:03:12)
make: *** [Makefile:302: test-offline] Error 1
```

Moved only this task's scratch archive and completed temporary test
tree to the home filesystem. Kept the first result and repeated the
entire suite in new private directories on Btrfs, using identical
options. No changed assertions or exclusions.

```bash
A="$(mktemp -d "$HOME/.cache/r044b.XXXXXXXX")"
mkdir -m 700 "$A/verify-tmp" "$A/verify-work"
TMPDIR="$A/verify-tmp" WORKSPACE_ROOT="$A/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

**Second execution 0.** All targets completed. The two filtered
checks deselected 10 and 21 tests respectively, included in full
discovery. The preview group passed 13 tests while logging the existing
React `ReferenceError: document is not defined`. No skipped Node tests.
The only full-discovery skip passed separately on the private socket
as documented above. Actual tail follows.

```text
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2879 passed, 1 skipped, 1266 warnings in 284.00s (0:04:44)
Offline verification complete.
```

Final handoff rehearsal on saved responses, without inference.
`unshare -Urn make test-r043 test-r044 test-r044b` returned 0 with
30, 19 and 44 passes. `unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$A/current"`
and `diff -r "$D/results" "$A/current"` each returned 0.
