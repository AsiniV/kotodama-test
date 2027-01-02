# R04.4c · commands and exit ledger · 2027-01-02

Run from the existing repository root. The [measurement report](trial.md)
distinguishes stored scores, new inference and unlabelled service traffic.
Private scratch on the home filesystem avoids the earlier tmpfs issue.

## Admission and stand

```bash
git status --short --branch
git remote -v
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery origin/main
umask 077
export P="$(mktemp -d "$HOME/.cache/r044c.XXXXXXXX")"
export B="$HOME/kotodama-41b" V="$HOME/.local/share/kotodama-r04"
export PATH="$B/venv/bin:$PATH" M="$V/ebb281ec70b05090aa6165b016eac8ec08e71b17" Q="$V/venv/bin/python"
export F=tests/live/artifacts/r043 H=tests/live/artifacts/r044 D=tests/live/artifacts/r044/v5
export C=tests/live/artifacts/r044/independent R=tests/live/r044/independent
export TMPDIR="$P/tmp" WORKSPACE_ROOT="$P/workspace" PYTEST_ADDOPTS=-rs
mkdir "$TMPDIR" "$WORKSPACE_ROOT"
candidate=91cc4bc094406f1d98477102af36bfc7a6eb294e
git diff --exit-code "$candidate" HEAD -- "$D/lock.json" "$D/protocol.md" "$D/*.sha256" tests/live/r04*/ backend ':!tests/live/r044/v5/test_r044b.py' ':!tests/live/r044/independent'
sha256sum "$D/lock.json"
unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/current"
diff -r "$D/results" "$P/current"
(cd "$M" && sha256sum -c -) < tests/live/r04/model.sha256
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 unshare -Urn "$Q" -I -c 'import sys,torch,numpy,PIL,safetensors,transformers;print(sys.version, torch.__version__, torch.cuda.get_device_name(),torch.cuda.is_bf16_supported(),torch.cuda.mem_get_info(),numpy.__version__,PIL.__version__,safetensors.__version__,transformers.__version__)'
python -c 'import sys,numpy,PIL; print(sys.version,numpy.__version__,PIL.__version__)'
"$B/browser/bin/python" -c 'import importlib.metadata as m;print(m.version("playwright"))'
unshare -Urn make test-r043 test-r044 test-r044b
unshare -Urn bash tests/live/r044/rebuild.sh
unshare -Urn python -m tests.live.r044.v5.known "$P/all" "$P/frozen-v5"
for f in "$P/frozen-v5/"*; do cmp "$f" "$D/$(basename "$f")" || exit 1; done
sha256sum "$B/ComfyUI/models/checkpoints/sd_xl_base_1.0.safetensors"
```

All commands above returned 0. Clean start. Origin AsiniV/kotodama-test,
local and remote START `399fa95044bec16d97ebcd54b0b73b6bb50365cc`,
main `95a35dd467923493d4f0db741a26b5c4df541129`.
Fedora 45 x86_64, AMD Radeon 8060S Graphics with BF16, Python 3.12.16,
PyTorch 2.14.1+rocm7.2, Transformers 5.27.1, Safetensors 0.8.0,
NumPy 2.5.5 and Pillow 13.0.0 on the worker, 1.26.4 and 10.4.0
on the observer. Playwright 1.66.1. All ten Qwen digests matched
[the manifest](../../../r04/model.sha256), checked again inside each
worker. SDXL base SHA-256
`31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b`.
No downloads. The old live targets test-r044-live and test-r044b-live
were deliberately excluded from execution. Known evidence was rescored
only. The following historical score checks reproduce the rejection
of N on fourth and of the R04.4a probe.

```bash
unshare -Urn python -m tests.live.r043.score fresh "$F/fresh.jsonl" "$P/old4"
cmp "$P/old4.comparison.jsonl" "$F/fresh.comparison.jsonl"
cmp "$P/old4.statistics.json" "$F/fresh.statistics.json"
unshare -Urn python -m tests.live.r044.score "$H/observations" "$P/old-probe"
diff -r "$H/results" "$P/old-probe"
```

These five commands returned 1, 0, 0, 1, 0. No new historical inference.

## Input reproduction and one collection

See [preflight history](protocol.md) and [draft changes](drafts.json).
The latter records full digests of the two discarded draft manifests
and all 11 replacements in drawing order across both revisions.
These were raster checks during construction, with no inference.
Only the third draft entered the independent lock. Render, seal, manual review,
neighbor and ink checks on the drafts preceded the lock. All returned
0. The draft raster files remained private. Initial Ruff check 1
(C408, three dict literals). Limited the fix to those three findings
and formatted. The additional geometry audit returned 0. The commands
below rebuilt the final data and reproduced the audit exactly, all 0.

```bash
unshare -Urn "$B/browser/bin/python" -m tests.live.r044.independent.draw render "$P/fifth" > "$P/plan"
unshare -Urn python -m tests.live.r044.independent.draw seal "$P/fifth" < "$P/plan" > "$P/ref"
unshare -Urn python -m tests.live.r044.independent.audit "$P/all" "$P/fifth" "$P/ref" "$P/rebuilt"
diff -r "$C/locked" "$P/rebuilt"
unshare -Urn make test-r044c
sha256sum -c "$C/freeze.sha256"
unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/preflight"
diff -r "$D/results" "$P/preflight"
```

Pre-lock test-r044c returned 0 with 14 passed. Source comparison repeated
at the independent commit `cbec7f869c3fe33f1d8af5e1ee7e18d6c3864812`.
Same candidate, no changed decision files. The collector uses an exclusive
run directory. Preserve that directory, including any incomplete run.
This command was executed once at the lock. Do not execute it again.

```bash
# unshare -Urn make test-r044c-live > "$P/collector.log" 2>&1
```

Replay the offline score in an empty destination only.

```bash
unshare -Urn python -m tests.live.r044.independent.score "$C/run" "$P/rescore"
diff -r "$C/results" "$P/rescore"
```

Actual [collector](run/collector.exit) and [Make](run/make.exit) exits
0. The first scoring command used the same module with destination
`"$C/results"` and [returned 1](run/score.exit), complete rejection.
Scoring the receipts in `"$P/rescore"` and `"$P/last-replay"`
gave 1 each. Both directory comparisons returned 0. No second collection.
`sha256sum -c "$C/freeze.sha256" "$C/receipts.sha256"` returned 0.

## Separate operational checks

After scoring, run only the probes in a separate process with the two
old pilot inputs and the private ComfyUI service. No changes to the
independent set. Use a new private P if repeating operational probes.
Keep all server directories and raw logs outside the repository.

```bash
unshare -Urn make test-r044c-controls-live > "$P/controls.log" 2>&1
unshare -Urn bash "$R/comfy.sh"
unshare -Urn python -m tests.live.r044.independent.evidence "$P" "$C/operations"
```

[Private server wrapper](../../../r044/independent/comfy.sh) starts one
loopback-only ComfyUI and runs `make test-r044c-transport-live`. Stops
only that server on exit. [Test](../../../r044/independent/transport.py)
keeps the [original stock assertion](../../../../generation/single_png_live.py#L114).
[Diagnostic probes](../../../r044/independent/controls.py) leave the frozen
collector uncached and test an isolated in-memory cache surrounding it.
Version variation changes the probe key, never the active policy.
[Extractor](../../../r044/independent/evidence.py) validates saved hashes,
decisions, ordinal events and receipts. Stock publication failures remain
visible even if the consistency checks pass.

[Observed exits](operations/exits.json). Controls module 0, Make 0.
Transport pytest 1, three failures in 40.38 s with no skips. All three
failed the original assertion at line 114. Transport Make and wrapper
each returned 2. Wait on the owned ComfyUI server returned 143 after
intentional SIGTERM. Extraction 0. Repeated against the same log with
a new destination `"$P/operations-replay"`, exit 0. Directory diff 0.
No seed retries. Private logs include local paths and stay outside Git.

## Offline verification

```bash
unshare -Urn make help
unshare -Urn python -m pytest "$R/transport.py" --collect-only -q -p no:libtmux
for target in test-r041 test-r042 test-art-png test-art-comfyui test-vlm-qa test-r043 test-r044 test-r044b test-r044c; do
    unshare -Urn make "$target"
    echo "$target $?"
done
unshare -Urn python -m pytest tests/generation/test_r04_diagnostic.py tests/generation/test_media_policy.py -q -rs -p no:libtmux
ruff check tests/live/r044
ruff format --check tests/live/r044
```

Help and transport discovery returned 0, three cases collected. Each
separate Make test returned 0, respectively 28, 27, 19, 13, 12, 30, 19,
44 and 14 passed at initial layout. Additional existing suites returned
0 with 46 passed and 15 warnings. These include offline doubles.
No skip. Discovery and test doubles have no live quality credit.

Isolated PostgreSQL check on existing pgserver installation, no listener
on TCP. initdb and pg_ctl start 0, pytest 0 (1 passed in 1.19 s),
pg_ctl stop 0. No update to any configuration file.

```bash
PG_BIN="$(dirname "$(find "$HOME/.cache/uv/archive-v0" -type f -path '*/pgserver/pginstall/bin/initdb' -print -quit)")"
export PG_BIN
mkdir -m 700 "$P/socket"
unshare -Un --map-current-user bash -eu <<'EOS'
"$PG_BIN/initdb" -D "$P/pg3" --no-locale -E UTF8 -A trust -U postgres
"$PG_BIN/pg_ctl" -D "$P/pg3" -o "-c listen_addresses='' -k $P/socket" -l "$P/pg3-server.log" -w start
trap '"$PG_BIN/pg_ctl" -D "$P/pg3" -m fast -w stop' EXIT
KOTODAMA_TEST_POSTGRES_DSN="postgresql://postgres@/postgres?host=$P/socket" python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux
EOS
```

Final `unshare -Urn make test-r044c` returned 0 with 24 passed,
including complete score replay, negative integrity tests and service
receipt checks. `unshare -Urn make test-r043 test-r044 test-r044b test-r044c`
returned 0 with 30, 19, 44 and 24 passed. No skips. Ruff check and
format check returned 0 (existing top-level configuration warning).
No changes to the earlier targets or candidate.

## Aggregate

```bash
mkdir -m 700 "$P/verify-tmp" "$P/verify-work"
TMPDIR="$P/verify-tmp" WORKSPACE_ROOT="$P/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline > "$P/verify.log" 2>&1
```

Exit **0**. Two targeted filters deselected 10 and 21 cases, included
in the aggregate discovery. No skipped Node tests. The preview group
passed all 13 while logging the existing React error
`ReferenceError: document is not defined`. The aggregate test recipe
clears the PostgreSQL DSN. Its one skipped test passed separately above.
The final lines of the private log were

```text
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2903 passed, 1 skipped, 1265 warnings in 290.45s (0:04:50)
Offline verification complete.
```

Handoff rehearsal in a further private directory. Both checksum lists
and the four offline targets returned 0. The v5 known score returned
0. The independent replay returned 1 for the complete rejection.
Both directory comparisons returned 0. No new model calls.
