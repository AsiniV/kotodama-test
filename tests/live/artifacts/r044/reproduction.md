# Reproduce R04.4a locally

Use the existing R04.3 backend Python environment as `python`. Set `B`
to the stand directory containing the existing renderer environment
`browser/`. Start at the repository root with a new private scratch
directory. No downloads or product writes. Use the same compiled
projection cache as R04.3.

## Frozen baseline

```bash
umask 077
export P="$(mktemp -d)"
export V="$HOME/.local/share/kotodama-r04"
export M="$V/ebb281ec70b05090aa6165b016eac8ec08e71b17" Q="$V/venv/bin/python"
export F=tests/live/artifacts/r043 H=tests/live/artifacts/r044
export B
mkdir "$P/tmp" "$P/workspace"
export TMPDIR="$P/tmp" WORKSPACE_ROOT="$P/workspace"
(cd "$M" && sha256sum -c -) < tests/live/r04/model.sha256
for split in first second third stress contrasts; do
  python -m tests.live.r043.score "$split" "$F/n-$split.jsonl"
  echo "$split $?"
done
python -m tests.live.r043.score fresh "$F/fresh.jsonl"
echo "fresh $?"
unshare -Urn bash tests/live/r044/rebuild.sh
```

The scores use saved v4 answers. Expect 0, 0, 0, 0, 0, 1.
The rebuild script restores the R04.3 renders, compares old CPU audits,
and re-renders 48 matched panels. It checks ordered digests, isolated
mask layers, N inputs, coverage and loss traces byte for byte. Historical
glyph overlays without a stored layer are re-rendered with the original
plan and accepted only if the complete PNG matches. Never reuse P for
a second collection.

## GPU only

```bash
unshare -Urn python -m tests.live.r043.evaluate "$P/final4" "$H/six.sha256" > "$P/replay.jsonl"
unshare -Urn python -c 'from pathlib import Path; import sys; from tests.live.r044.check import baseline, replay; print(len(replay(baseline(), Path(sys.argv[1]))))' "$P/replay.jsonl"
unshare -Urn make test-r044-live
unshare -Urn python -m tests.live.r044.score "$P/observations" "$P/results"
echo "recommendation $?"
```

The make target runs `python -m tests.live.r044.live "$P/all" "$H/frozen/$split.sha256"`
once per split in fourth, historical, design, transfer order. It writes
only private receipts and collector exits. Keep even partial attempts.
Score 1 with `measurement_complete=True` indicates a measured rejection.
A traceback or missing summary is a failed evaluation.

## CPU only

These commands exercise stored evidence and offline tests. No fresh
inference is implied. The score writes to a new directory.

```bash
unshare -Urn python -m tests.live.r044.score "$H/observations" "$P/rescored"
echo "stored recommendation $?"
diff -r "$H/results" "$P/rescored"
unshare -Urn make help
PYTEST_ADDOPTS=-rs unshare -Urn make test-r043
PYTEST_ADDOPTS=-rs unshare -Urn make test-r044
ruff check tests/live/r044
ruff format --check tests/live/r044
MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```
