#!/usr/bin/env bash
# Run from the repository root in an isolated network namespace with a new private P.
set -eu
umask 077
: "${P:?}" "${B:?}"
F=tests/live/artifacts/r043
T=tests/live/artifacts/r042
E=tests/live/artifacts/r041
browser="$B/browser/bin/python"
mkdir "$P/all"
"$browser" -m tests.live.r043.holdout render "$P/final4" > "$P/final4.plan"
python -m tests.live.r043.holdout seal "$P/final4" < "$P/final4.plan" > "$P/final4.ref"
cmp "$F/reference.jsonl" "$P/final4.ref"
python -m tests.live.r043.separation ink "$P/final4" > "$P/final4.ink"
cmp "$F/ink.jsonl" "$P/final4.ink"
python -m tests.live.r043.inputs fresh "$P/final4" > "$P/locked-audit"
cmp "$F/fresh-audit.jsonl" "$P/locked-audit"
echo "Fourth known split verified"
"$browser" tests/live/r04/corpus.py "$P/panels" > "$P/old"
"$browser" tests/live/r041/holdout.py render "$P/former" > "$P/recipes"
python -m tests.live.r041.holdout seal "$P/former" < "$P/recipes" > "$P/refs"
cmp "$E/reference.jsonl" "$P/refs"
"$browser" tests/live/r041/stress.py "$P/stress" > "$P/stress-ref"
cmp "$E/stress-labels.jsonl" "$P/stress-ref"
"$browser" -m tests.live.r042.contrasts "$P/contrast-panels" > "$P/extra"
cmp "$T/contrasts.jsonl" "$P/extra"
"$browser" -m tests.live.r042.holdout render "$P/fresh" > "$P/recipes3"
python -m tests.live.r042.holdout seal "$P/fresh" < "$P/recipes3" > "$P/freshref"
cmp "$T/reference.jsonl" "$P/freshref"
"$browser" -m tests.live.r043.development "$P/development" > "$P/devlabels"
cmp "$P/devlabels" "$F/development.jsonl"
ln "$P"/{panels,former,stress,contrast-panels,development}/* "$P/all/"
ln "$P"/fresh/???????????????????????????????????????????????????????????????? "$P/all/"
for s in third second first stress contrasts; do
    python -m tests.live.r043.inputs "$s" "$P/all" > "$P/$s.check"
    cmp "$F/$s-audit.jsonl" "$P/$s.check"
done
python -m tests.live.r043.separation "$P/all" "$P/final4" > "$P/final4.near"
cmp "$F/nearest.jsonl" "$P/final4.near"
ln "$P"/final4/???????????????????????????????????????????????????????????????? "$P/all/"
for s in fresh pilot second first stress; do
    python -m tests.live.r042.prepare "$s" "$P/all" > "$P/$s.audit"
    cmp "$T/$s-audit.jsonl" "$P/$s.audit"
done
H=tests/live/artifacts/r044
"$browser" -m tests.live.r044.render "$P" > "$P/paired.plan"
python -m tests.live.r044.seal "$P" "$P/paired.plan" "$P/frozen"
diff -r "$H/frozen" "$P/frozen"
python -m tests.live.r044.overlap "$P" > "$P/coverage.jsonl"
cmp "$H/coverage.jsonl" "$P/coverage.jsonl"
python -m tests.live.r044.loss "$P" > "$P/loss.jsonl"
cmp "$H/loss.jsonl" "$P/loss.jsonl"
echo "Matched inputs, N views, layer coverage and loss traces verified"
