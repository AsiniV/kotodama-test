#!/usr/bin/env bash
# Enter with unshare -Urn. Only loopback is configured in this private namespace.
set -eu
umask 077
: "${B:?}" "${P:?}" "${M:?}" "${Q:?}"
test "$(ip -o link show | wc -l)" -eq 1
ip link set lo up
mkdir "$P/input" "$P/output" "$P/temp" "$P/user"
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 "$B/comfy/bin/python" "$B/ComfyUI/main.py" \
    --listen 127.0.0.1 --port 8188 --offline --disable-auto-launch \
    --disable-all-custom-nodes --fp16-unet --fp16-text-enc --fp32-vae \
    --input-directory "$P/input" --output-directory "$P/output" \
    --temp-directory "$P/temp" --user-directory "$P/user" > "$P/server.log" 2>&1 &
server=$!
cleanup_comfy() {
    kill "$server" 2>/dev/null || true
    status=0
    wait "$server" || status=$?
    echo "$status" > "$P/server.exit"
}
trap cleanup_comfy EXIT
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
for i in {1..120}; do
    kill -0 "$server"
    if curl --silent --fail http://127.0.0.1:8188/system_stats > "$P/server.json"; then
        rc=0
        make test-r044c-transport-live > "$P/transport.log" 2>&1 || rc=$?
        echo "$rc" > "$P/transport.exit"
        exit "$rc"
    fi
    sleep 1
done
exit 124
