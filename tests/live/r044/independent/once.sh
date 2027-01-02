#!/usr/bin/env bash
# One-shot barrier in this checkout, including a failed startup. No automatic retry.
set -eu
umask 077
: "${P:?}" "${Q:?}" "${M:?}"
C=tests/live/artifacts/r044/independent
test ! -e "$C/run"
python -c 'from tests.live.r044.independent.score import references; references()'
(cd "$P/fifth" && while read -r key; do echo "$key  $key"; done < /dev/stdin | sha256sum --check --quiet -) < "$C/locked/inputs.sha256"
mkdir "$C/run"
code=0
python -m tests.live.r044.v5.live "$P/fifth" "$C/locked/inputs.sha256" > "$C/run/receipts.jsonl" || code=$?
echo "$code" > "$C/run/collector.exit"
exit "$code"
