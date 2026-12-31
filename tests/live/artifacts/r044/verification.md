# R04.4a · verification and attempt log

[Exact reconstruction commands](reproduction.md). Logs below retain
outcomes and codes. Local paths, PNGs, raw answers and process IDs
are excluded. No prior receipts were overwritten.

## Git, environment and inputs

| Step | Exit | Observation |
| --- | ---: | --- |
| `git status --short --branch`, `git remote get-url origin`, `git fetch origin main codex/r04-recovery`, `git rev-parse HEAD origin/main origin/codex/r04-recovery` | 0 each | Clean, same START as the remote branch |
| `sha256sum -c -` in the local model directory | 0 | All ten OK, including both shards |
| `python -m tests.live.r043.score` on first, second, third, stress, contrasts and fresh | 0 0 0 0 0 1 | Stored observations. Contrast actions separately verified 12/12 |
| Same fresh command writing comparison and statistics to scratch | 1 | Both `cmp` checks 0 |
| First R04.3 reconstruction in `unshare -Urn` | 0 | References, audits, nearest neighbors, ink and development matched |
| `unshare -Urn python -m tests.live.r043.evaluate "$P/final4" "$H/six.sha256"` | 0 | Six fresh uncached N observations. No retry |
| `python -m tests.live.r044.render` contrast preflights | 0 0 0 | Diamonds, thick zigzag, thin zigzag. No detector comparisons or Qwen calls in preflight |
| `python -m tests.live.r044.seal` | 0 | 134 frozen rows |
| `python -m tests.live.r044.overlap` | 0 | Exact pixel counts on 58 overlays, including 16 ornaments |
| `python -m tests.live.r044.loss` first attempt | 1 | Evaluator flood fill produced no component. ValueError before the first output row. No measurement discarded |
| Same after replacing flood fill with explicit eight-neighbor growth | 0 | Four missed text signals traced. No change to detector, N, inputs, masks or thresholds |
| `unshare -Urn bash tests/live/r044/rebuild.sh` complete repeat from new private scratch | 0 | All 356 PNGs rebuilt, including 308 existing cases. Frozen inputs, coverage and loss exactly reproduced |
| `unshare -Urn make help` | 0 | Both R04.4 commands listed |
| `PYTEST_ADDOPTS=-rs unshare -Urn make test-r043` | 0 | 30 passed, no skips |
| `unshare -Urn python -m pytest tests/live/r044/test_r044_diagnostic.py -q -rs -p no:libtmux -k 'not recorded_calls and not offline_evidence'` | 0 | 17 passed, 2 receipt tests deselected pending live results |

During development Ruff reported C408 and C401 on the initial
renderer and seal code (1), then UP027 on the selector (1). Applied
the suggested literal and generator rewrites and checked again (0).
The project emits its existing deprecated Ruff configuration warning.

## Isolated Postgres check from the verification suite

The suite explicitly clears its test DSN. Separately ran its existing
roundtrip test on the stand's PostgreSQL 16.2 from the local pgserver
installation. Unix socket in a private directory only. This exercises
the database. It gives no visual evidence.

- First `initdb` returned 1 under `unshare -Urn`, which maps the
  user to UID 0. No server started.
- `unshare -Un --map-current-user` allowed init and startup (0).
  The roundtrip exited 1 at the existing success assertion at line
  545 without a private workspace. Server stopped. An offline run
  of the original persistence module with `--showlocals --tb=short`
  confirmed the failure without a DB (1, 4 failed, 13 passed,
  1 skipped). The stub generation returned a STANDARD_ONLY hold.
- Restored the R04.3 test environment with private `WORKSPACE_ROOT`
  and `TMPDIR`. Same offline module (0, 17 passed, 1 skipped).
  The separate roundtrip below passed (0, 1 passed in 1.05 s).
  Both started servers shut down cleanly. No policy, assertion,
  system package or environment file changed.

On the existing stand set PG_BIN to its existing pgserver/pginstall/bin.
Use an empty private P with TMPDIR and WORKSPACE_ROOT as in reproduction.

```bash
export PG_BIN
mkdir -m 700 "$P/socket"
unshare -Un --map-current-user bash -eu <<'EOS'
"$PG_BIN/initdb" -D "$P/pg3" --no-locale -E UTF8 -A trust -U postgres
"$PG_BIN/pg_ctl" -D "$P/pg3" -o "-c listen_addresses='' -k $P/socket" -l "$P/pg3-server.log" -w start
trap '"$PG_BIN/pg_ctl" -D "$P/pg3" -m fast -w stop' EXIT
KOTODAMA_TEST_POSTGRES_DSN="postgresql://postgres@/postgres?host=$P/socket" python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux
EOS
```

## Related suites

With private TMPDIR and WORKSPACE_ROOT, `PYTEST_ADDOPTS=-rs`,
`unshare -Urn make test-r041 test-r042 test-art-png test-art-comfyui test-vlm-qa`
returned 0. Respectively 28, 27, 19, 13 and 12 passed. No skips.
`unshare -Urn python -m pytest tests/generation/test_r04_diagnostic.py tests/generation/test_media_policy.py -q -rs -p no:libtmux`
returned 0 with 46 passed and 15 warnings. These are offline checks.

## Measurement and scoring

- `unshare -Urn make test-r044-live` exit 0.
  [Actual collector exits](observations/exits.txt) were 0 for each
  of [fourth](observations/fourth.jsonl), [historical](observations/historical.jsonl),
  [design](observations/design.jsonl), [transfer](observations/transfer.jsonl).
  One fresh nested measurement per frame, no skips, cache hits,
  invalidated frames, retries or dropped calls. The six-case N replay
  above is separate. The other five stored N splits were scored offline.
- `unshare -Urn python -m tests.live.r044.score "$P/observations" "$H/results"`
  exit 1. `measurement_complete=True`, `recommend_addition=False`.
  Live evidence shows the same structured observations as the original
  N on 66 fourth and 20 historical frames after removing only health,
  elapsed time and peak device memory. The two paths on development
  panels use fresh calls, with the original N path shared within a frame.
- `unshare -Urn python -m tests.live.r044.score "$H/observations" "$P/rescored"`
  exit 1. `diff -r "$H/results" "$P/rescored"` exit 0 for the comparison,
  group statistics and frame table.
- `PYTEST_ADDOPTS=-rs unshare -Urn make test-r044` exit 0,
  19 passed in 0.31 s including both receipt checks, no skips.
  `ruff check tests/live/r044`, `ruff format --check tests/live/r044`
  and `bash -n tests/live/r044/rebuild.sh` each exited 0.

## Full offline run

With new private TMPDIR and WORKSPACE_ROOT after the last live frame,
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited **0** on the first attempt. The player-binding and ownership/preview
filters deselected 10 and 21 cases respectively. Full discovery included
them. The preview test logged the existing React error
`ReferenceError: document is not defined` and passed all 13 in its group.
No skipped Node tests. Actual tail follows.

```text
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2835 passed, 1 skipped, 1265 warnings in 195.92s (0:03:15)
Offline verification complete.
```
