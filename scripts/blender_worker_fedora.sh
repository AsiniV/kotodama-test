#!/usr/bin/bash
# Native API: BLENDER_WORKER_SOCKET=<new private directory>/blender.sock
# Run in the foreground with the unpacked official Blender 4.5 Linux x64 directory.
set -euo pipefail
if [[ $# != 2 || ! -x "$1/blender" || ! -d "$1/4.5" ]]; then
    echo "Usage: $0 BLENDER_4_5_DIRECTORY NEW_IPC_DIRECTORY" >&2
    exit 2
fi
root=$(realpath "$(dirname "$0")/..")
blender=$(realpath "$1")
mkdir -m 700 -- "$2"
ipc=$(realpath "$2")
exec systemd-run --user --scope --quiet -p MemoryMax=2G -p MemorySwapMax=0 -p TasksMax=128 -p CPUQuota=200% \
    /usr/bin/bwrap --unshare-all --unshare-user --as-pid-1 --disable-userns --die-with-parent --new-session --cap-drop ALL \
    --clearenv --setenv PATH /usr/bin --setenv LANG C.UTF-8 \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --proc /proc --dev /dev --size 67108864 --perms 0700 --tmpfs /tmp \
    --ro-bind "$blender" /opt/blender --bind "$ipc" /run/kotodama-blender \
    --ro-bind "$root/backend/services/godot_protocol.py" /opt/worker/backend/services/godot_protocol.py \
    --ro-bind "$root/backend/services/blender_protocol.py" /opt/worker/backend/services/blender_protocol.py \
    --ro-bind "$root/docker/worker_runtime.py" /opt/worker/docker/worker_runtime.py \
    --ro-bind "$root/docker/blender_worker.py" /opt/worker/docker/blender_worker.py \
    --ro-bind "$root/docker/blender_box.py" /opt/worker/docker/blender_box.py \
    --chdir /opt/worker --remount-ro / /usr/bin/python3 -Bum docker.blender_worker
