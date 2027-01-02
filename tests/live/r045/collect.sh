#!/usr/bin/env bash
# Requires the regenerated order and the private inputs directory. Preserve partial attempts.
set -euC
umask 077
: "${P:?}" "${Q:?}" "${M:?}"
A=tests/live/artifacts/r045
sha256sum --quiet -c "$A/pairs.sha256" "$A/candidate.sha256"
mkdir -p "$P/run"
case "$1" in
    N) module=tests.live.r043.evaluate ;;
    local) module=tests.live.r045.live ;;
    *) exit 2 ;;
esac
test ! -e "$P/run/$1.jsonl" && test ! -e "$P/run/$1.exit" || exit 2
code=0
python -m "$module" "$P/inputs" "$A/pairs/$1.sha256" > "$P/run/$1.jsonl" || code=$?
echo "$code" > "$P/run/$1.exit"
exit "$code"
