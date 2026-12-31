# R04.4b · local commands

Run at repository root in the existing R04.3 backend Python environment.
Use the private stand directory containing `browser/` for B. Keep every
scratch directory private. All inference is isolated and local. No downloads,
backend edits, project slots, product grants or persistent result cache.

```bash
umask 077
export P="$(mktemp -d)"
export B="${B:-$HOME/kotodama-41b}" V="$HOME/.local/share/kotodama-r04"
export PATH="$B/venv/bin:$PATH" M="$V/ebb281ec70b05090aa6165b016eac8ec08e71b17" Q="$V/venv/bin/python"
export F=tests/live/artifacts/r043 H=tests/live/artifacts/r044 D=tests/live/artifacts/r044/v5
mkdir "$P/tmp" "$P/workspace"
export TMPDIR="$P/tmp" WORKSPACE_ROOT="$P/workspace" PYTEST_ADDOPTS=-rs
git status --short --branch
git remote -v
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery origin/main
(cd "$M" && sha256sum -c -) < tests/live/r04/model.sha256
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 unshare -Urn "$Q" -I -c 'import sys,torch,numpy,PIL,safetensors,transformers;print(sys.version, torch.__version__, torch.cuda.get_device_name(),torch.cuda.is_bf16_supported(),torch.cuda.mem_get_info(),numpy.__version__,PIL.__version__,safetensors.__version__,transformers.__version__)'
unshare -Urn bash tests/live/r044/rebuild.sh
for split in first second third stress contrasts fresh; do
  path="$F/n-$split.jsonl"
  if [ "$split" = fresh ]; then path="$F/fresh.jsonl"; fi
  unshare -Urn python -m tests.live.r043.score "$split" "$path" "$P/$split"
  echo "$split $?"
  cmp "$P/$split.comparison.jsonl" "${path%.jsonl}.comparison.jsonl"
  cmp "$P/$split.statistics.json" "${path%.jsonl}.statistics.json"
done
unshare -Urn python -m tests.live.r044.score "$H/observations" "$P/rescored"
echo "stored R04.4a $?"
diff -r "$H/results" "$P/rescored"
```

## Development only

Unchanged N via the private socket. Check all 14 affected frames and
the six mismatches in order, preserving only hashes, lengths, error
codes and technical metadata. For the exploratory questions, use the
corresponding code revisions and the committed orders in dev. Restore
those sources in a separate scratch tree when reproducing a previous
question. Never switch the working branch or overwrite a run.

```bash
unshare -Urn python -m tests.live.r044.v5.replay "$P/final4" > "$P/replay.jsonl"
# Set ORDER and NAME from the development table. Use a new output file.
export ORDER NAME
unshare -Urn bash -c '
python -m tests.live.r044.v5.probe send "$P/all" "$D/dev/$ORDER.sha256" |
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false \
  "$Q" -I tests/live/r044/v5/probe.py measure "$M" > "$P/$NAME.jsonl"
status=("${PIPESTATUS[@]}"); echo "${status[@]}"; exit $((status[0] || status[1]))
'
```

## Locked evaluation

For a live comparison start with a new P and rebuild above. The extra
historical pass is diagnostic only. The order files are observer inputs.
One invocation of the model worker per split, no shared process across
splits. The only required input to offline scoring is the receipt
directory with its exit ledger. A score of 1 after all ten printed
summaries is a measured failure. Missing summaries invalidate the run.

```bash
unshare -Urn python -m tests.live.r044.v5.known "$P/all" "$P/frozen-v5"
for f in "$P/frozen-v5/"*; do cmp "$f" "$D/$(basename "$f")" || exit 1; done
unshare -Urn make test-r044b-live
unshare -Urn python -m tests.live.r044.v5.score "$P/v5" "$P/v5-results"
```

## Offline

```bash
unshare -Urn make help
for target in test-r041 test-r042 test-art-png test-art-comfyui test-vlm-qa test-r043 test-r044 test-r044b; do
  unshare -Urn make "$target"
  echo "$target $?"
done
unshare -Urn python -m pytest tests/generation/test_r04_diagnostic.py tests/generation/test_media_policy.py -q -rs -p no:libtmux
ruff check tests/live/r044
ruff format --check tests/live/r044
A="$(mktemp -d "$HOME/.cache/r044b.XXXXXXXX")"
mkdir -m 700 "$A/verify-tmp" "$A/verify-work"
TMPDIR="$A/verify-tmp" WORKSPACE_ROOT="$A/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

## Inventory isolation after the first rejection

The two component commands below use the original N inventory inputs
in first, second, third, fourth and contrasts order. Include all planned
inventory jobs, regardless of earlier actions. Both new and historical
questions use exactly the same model and receive only RGB pixels.
Component comparisons are separate from the complete attempts. Start
from the stated code revision for each question.

```bash
# MODE=measure (parts), inventory (R04.3 L) or inset (explicit small figures)
export MODE
unshare -Urn bash -c '
python -m tests.live.r044.v5.parts send "$P/all" |
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false \
  "$Q" -I tests/live/r044/v5/parts.py "$MODE" "$M" > "$P/$MODE.jsonl"
status=("${PIPESTATUS[@]}"); echo "${status[@]}"; exit $((status[0] || status[1]))
'
```

For offline replay of [attempt 1](attempt1/README.md) at the locked
revision use `python -m tests.live.r044.v5.score` on its observations
and a new private destination. The observation directory was committed
after the lock. Use an absolute path to the saved observations if
running the locked code in a separate scratch tree.

Use the same isolated command with MODE=prop, MODE=portrait, MODE=face and MODE=figure for the
remaining wording probes. The header's component hash identifies
the measured question, the other hashes identify the loaded engine's
default questions. Map rows to the N inventory inputs on the evaluation
side. The component processor reads no digests, identities or classes.

## Audit both complete runs without inference

Use the repository root at delivery, the environment above and a
private empty P. No model or images are needed. Compare the locked
sources before replay. The post-lock offline tests and reports are
outside the decision profile. A Git archive of the first lock keeps
the historical code and its own manifest together without a checkout.

```bash
candidate=91cc4bc094406f1d98477102af36bfc7a6eb294e
old=29bc019800771f5dcceab6acd54e58c761aaf402
git diff --exit-code "$candidate" HEAD -- "$D/lock.json" "$D/protocol.md" "$D/*.sha256" tests/live/r044/v5 ':!tests/live/r044/v5/test_r044b.py'
sha256sum "$D/lock.json" "$D/attempt1/lock.json"
unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/current"
echo "current $?"
diff -r "$D/results" "$P/current"
mkdir "$P/archive-source"
git archive "$old" | tar -xf - -C "$P/archive-source"
archive="$PWD/$D/attempt1"
(cd "$P/archive-source" && unshare -Urn python -m tests.live.r044.v5.score "$archive/observations" "$P/earlier")
echo "first attempt $?"
diff -r "$archive/results" "$P/earlier"
```

For the old R04.4a experiment separately, on the rebuilt P with no
existing observations directory, use the unmodified command below.
It measures both the prior baseline and the extra stroke question.
This is outside the v5 counts and needs its own GPU time.

```bash
unshare -Urn make test-r044-live
unshare -Urn python -m tests.live.r044.score "$P/observations" "$P/r044a-results"
```
