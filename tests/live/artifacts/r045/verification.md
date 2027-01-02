# R04.5a · reproduction and exit ledger

From the repository root in the existing stand environments. Use a new private
directory on the home filesystem for each run. Order files contain PNG
digests only. Never invoke the former independent collector.

## START and recorded evidence

Clean `codex/r04-recovery`. Fetch 0. HEAD and upstream
`c25a798d1e94666941b8256c99a7c598a3dae9ba`, origin/main
`95a35dd467923493d4f0db741a26b5c4df541129`.
An initial status one directory above the worktree returned 128.
The following status and rev-parse in the selected worktree each returned 0.

```bash
git status --short --branch
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery
umask 077
export P="$(mktemp -d "$HOME/.cache/r045.XXXXXXXX")"
export B="$HOME/kotodama-41b" V="$HOME/.local/share/kotodama-r04"
export PATH="$B/venv/bin:$PATH" M="$V/ebb281ec70b05090aa6165b016eac8ec08e71b17" Q="$V/venv/bin/python"
export D=tests/live/artifacts/r044 A=tests/live/artifacts/r045 R=tests/live/r045
export TMPDIR="$P/tmp" WORKSPACE_ROOT="$P/workspace" PYTEST_ADDOPTS=-rs
mkdir "$TMPDIR" "$WORKSPACE_ROOT"
sha256sum -c "$D/independent/freeze.sha256" "$D/independent/receipts.sha256"
python -m tests.live.r044.v5.score "$D/v5/observations" "$P/known"
diff -r "$D/v5/results" "$P/known"
python -m tests.live.r044.independent.score "$D/independent/run" "$P/fifth"
diff -r "$D/independent/results" "$P/fifth"
```

Checksums 0, known score 0, diff 0, fifth score **1** (complete rejection,
61/66, p95 8.1439074 s), diff 0. Both comparisons empty. No saved result
was replaced. Old profile and instructions are checked separately by
both interpreters. Ten local Qwen3-VL-4B-Instruct files verified against
the [existing manifest](../../r04/model.sha256). Python 3.12.16 on
both sides. Radeon 8060S, BF16, ROCm 7.2, PyTorch 2.14.1+rocm7.2,
Transformers 5.27.1. Full versions and question hashes in the worker header.

## Rebuild the private rasters and plans

```bash
(cd "$M" && sha256sum -c -) < tests/live/r04/model.sha256
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 unshare -Urn "$Q" -I -c 'import torch; print(torch.__version__,torch.cuda.get_device_name(),torch.cuda.is_bf16_supported(),torch.cuda.mem_get_info())'
unshare -Urn "$B/browser/bin/python" -m tests.live.r044.independent.draw render "$P/set5" > "$P/plan"
unshare -Urn python -m tests.live.r044.independent.draw seal "$P/set5" < "$P/plan" > "$P/ref"
cmp "$D/independent/locked/reference.jsonl" "$P/ref"
unshare -Urn bash tests/live/r044/rebuild.sh
unshare -Urn python -m tests.live.r044.v5.known "$P/all" "$P/frozen-v5"
for f in "$P/frozen-v5/"*; do cmp "$f" "$D/v5/$(basename "$f")" || exit 1; done
unshare -Urn python -m tests.live.r044.independent.audit "$P/all" "$P/set5" "$P/ref" "$P/rebuilt"
diff -r "$D/independent/locked" "$P/rebuilt"
unshare -Urn "$B/browser/bin/python" -m tests.live.r045.pairs render "$P/pairs" > "$P/pairs.ref"
unshare -Urn python -m tests.live.r045.pairs seal "$P/pairs" < "$P/pairs.ref" > "$P/pairs.jsonl"
unshare -Urn python -m tests.live.r045.selection "$P" "$P/orders"
diff -r "$A/pairs" "$P/orders"
sha256sum -c "$A/pairs.sha256" "$A/candidate.sha256"
unshare -Urn python -m tests.live.r045.audit "$P" "$P/audit"
diff -r "$A/audit" "$P/audit"
```

Original reconstruction, known lock comparison, fifth comparison, rendering,
sealing, selection and CPU audit returned 0. The final drawing draft was
rendered twice and the reference comparison returned 0. The first selection
wrote the new pairs directory. The private destination above is for replays.
Keep all PNGs, layer rasters and service logs outside the repository.
The control lock preceded new inference. Candidate lock preceded local
inference. The CPU audit verifies the pre-existing plans and every changed
frame against the selection. Only the observer and evaluator see PNG digests.

## Separate real measurements

```bash
unshare -Urn make test-r045a-n-live
unshare -Urn make test-r045a-live
unshare -Urn python -m tests.live.r045.score "$P/run" "$P/audit" "$P/measured"
```

The N collection used the underlying command directly before the Make
wrapper existed. `unshare -Urn python -m tests.live.r043.evaluate "$P/inputs" "$A/pairs/N.sha256" > "$P/run/N.jsonl"`
returned 0, written to N.exit. Do not execute both forms in one directory.
The new targets use exclusive output files and preserve failed attempts.
No fresh ComfyUI traffic or product calls. The above score is a comparison
of paired decisions and timing, separate from independent validation.

## Offline replay and tests

```bash
sha256sum -c "$A/pairs.sha256" "$A/candidate.sha256" "$A/audit.sha256" "$A/receipts.sha256"
unshare -Urn python -m tests.live.r045.score "$A/run" "$A/audit" "$P/replay"
diff -r "$A/results" "$P/replay"
for t in help test-art-png test-art-comfyui test-vlm-qa test-r043 test-r044 test-r044b test-r044c test-r045a; do
    unshare -Urn make "$t"
    echo "$t $?"
done
ruff check "$R"
ruff format --check "$R"
mkdir -m 700 "$P/verify-tmp" "$P/verify-work"
TMPDIR="$P/verify-tmp" WORKSPACE_ROOT="$P/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline > "$P/verify.log" 2>&1
```

All prior targets above exited 0. Art PNG 19, art ComfyUI 13, VLM QA
12, R04.3 30, R04.4a 19, R04.4b 44 and R04.4c 24 passed with no
skips. The isolated suites include synthetic pixel fixtures, mocks and
recorded receipts. They do not measure real image generation or VLM
performance. New tests include exhaustive 3×3 component checks and
negative reconstruction, scope, parser, risk and integrity regressions.

During development Ruff check first returned 1 for C408 in the selection
writer, then 1 for F401 in the scorer and import ordering during an edit.
Fixed those issues. Final check and format check returned 0 with the
existing top-level lint settings warning. Test-r045a during development
returned 0 with 25 and then 26 tests. A second private build from the
frozen drawings, including selection, audit and both directory comparisons,
returned 0. The baseline command sequence repeated in another empty
directory returned 0, 0, 0, 1, 0 with 25 matching checksum entries.

Live N collector 0. Local Make and collector 0. Both recorded exit
files are inside [run](run/). The first R04.5a score used the archived
receipts and CPU plans with a new results directory. It returned 0 for
119 comparisons, four changed decisions and zero regressions. Replays
in two private destinations returned 0 with empty diffs. Final
`make test-r045a` returned 0 with 35 passes and no skips. All four
R04.5a manifests verified. A separate tree comparison with START was
empty for backend and all prior R04 versions. Raw views, prompts,
free replies, private paths and layer images are excluded from receipts.

### Aggregate tail

First and only verify-offline run returned **0**. Two targeted filters
deselected 10 and 21 tests included in aggregate discovery. No skipped
Node tests. The preview group passed 13/13 and still logged the existing
React `ReferenceError: document is not defined`. The Make recipe clears
the PostgreSQL DSN, leaving its one live integration test skipped. No
separate database service was started. Last five lines of the private log

```text
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2938 passed, 1 skipped, 1266 warnings in 285.16s (0:04:45)
Offline verification complete.
```
