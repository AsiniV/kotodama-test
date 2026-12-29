# H44 Web budget

Decision on 2026-12-29, before collecting H44. The two original [H27 runs](../live/artifacts/h27/)
weighed 8,340,115 and 8,340,088 bytes. First movement took 2,935.6 and
2,978.3 ms from Play. Median / p95 rAF was 50 / 66.67 ms, with a worst
unlabelled gap of 116.665 ms. Those traces do not identify the client GPU.
The [H33 replay of H27](../live/artifacts/h33/cost.json) on Radeon 8060S
measured 16.67 ms p95 and under 1.7 s to control at 1182×665.

Freeze [the profile](../fixtures/web_budget_v3.json) for both scenes and cache states.
Every measured run must pass all four inclusive limits. Allow 10 MiB for
the compressed owner ZIP (about 26% headroom for sound and models), 3.5 s
to first confirmed movement (about 0.5 s above H27), and 33.3 ms p95
for frames with WebGL work at 1280×720. Use 150 ms for the longest
transition pause, about 33 ms above H27's worst overall gap. This is a new
guardrail. H27 did not tag individual crossings. Retain all runs on failure.

## Reproduce

Run `make test-ir3-web-budget` offline. The test replays the planner,
Blender and Godot transports, including a real FastAPI start and owner
download. No GPU, local model process or IP socket is needed.

For live measurements use the target Fedora 45 desktop on mains power
with TuneD throughput-performance, a performance governor, X11/Xwayland,
and the repository Python environment with Playwright 1.66.1. Put
Chromium 161.0.8219.4 (Playwright build 1260) on PATH as `chromium`.
Reserve loopback port 8000 for the temporary API. Use a [private, same-user](#private-fedora-worker-used-for-this-profile)
Godot 4.3 worker with Web templates and Xvfb. Its host PID must expose
the worker socket, mount namespace and cgroup v2 counters under /proc.
The Blender fixture uses the existing Fedora scope and needs systemd-run,
bwrap, Assimp and an unpacked Blender 4.5 installation.

Start the model from local weights **before** timing. On this host the
integrated GPU is at 0000:c9:00.0. With this environment it is Vulkan0.
Check the mapping under the same environment as llama-server.

```sh
export DRI_PRIME=pci-0000_c9_00_0
llama-server --list-devices
llama-server -m "$QWEN_GGUF" -a qwen3-h44 --host 127.0.0.1 --port 18044 \
  -ngl 99 -dev Vulkan0 -c 16384 -np 1 -t 16 --no-webui
```

From the repository root with the worker socket, PID and BLENDER_DIR set, run

```sh
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
export GODOT_CORE_PATH="$PWD/godot_core"
export KOTODAMA_IR3_PLANNER_PORT=18044 LLM_DESIGNER_MODEL=qwen3-h44
/usr/bin/time -v make test-ir3-web-budget-live
```

Each call writes a fresh timestamped folder under `workspace/ir3-web-budget`
or `IR3_BUDGET_ARTIFACTS`. Keep both ZIPs locally. The compact evidence
contains package hashes and sizes, raw JSON gzip traces and a report.
A skipped live test cannot establish acceptance.

## What is timed

* The generator measures one plan warm-up and three calls to `start-prompt?plan_only=true`,
  then one independent start through automatic Web publication, including
  H10 and export. The latter is a single wall time. The dense test
  candidate uses that same validated IR with 18 table instances, the
  player and the three workers rigged through the model builder. It
  has separate assembly and export times. This is a trusted stress
  fixture outside H27 admission. Both builds retain ink, feedback,
  action sounds and mode music. Inference is idle during browser tests.
* The runner downloads both owner ZIPs, requires exact member names and
  bytes against the corresponding release, and serves the archive contents
  from memory over loopback. Nothing is extracted or modified. This measures
  local playback after download. It does not simulate WAN throughput.
* A fresh persistent headless Chromium profile has a 512 MiB disk cache.
  Each scene has four cold/warm pairs. Pair zero is excluded. Each page
  starts with empty local storage. Cold clears HTTP cache. Warm reuses
  it. Resource Timing must show the full JS, WASM and PCK decoded sizes
  and zero warm transfer for all three. OS caches and the driver persist.
* First control runs from navigation to the first saved player displacement
  after A. H19 writes movement checkpoints every 250 ms, so this is an
  upper bound. H27 drives and checks the same 26 steps on both packages.
  Reload and reopening check persistence outside the measured interval.
* rAF alone can continue without rendering. The Playwright observer also
  counts WebGL2 draws between callbacks. From the first A to the final
  counter, score gaps between callbacks with draws, including skipped
  frames. FPS is interval count divided by elapsed time. This measures
  browser frame delivery, not GPU execution time or display scanout.
* For each of eight E transitions retain the longest such gap from the
  preceding frame through the draw after H19 reports the new mode. Also
  record E to first observed new mode in a frame with draws. Report the
  median and nearest-rank p95 over pooled intervals and separately per run.
  A single failing run fails its profile. Save the original measurements
  before inspecting failures.
* Visible gameplay objects are an estimate at the top-down selection
  checkpoint from projected entity centres. Exclude the invisible entry
  marker, architecture, HUD and mesh parts. Draw calls are counted separately.
  Peak RSS sums Linux VmRSS every 200 ms across Chromium processes listed
  by CDP, including the GPU process. Shared pages can be double counted,
  short peaks missed and GPU allocations are not measured separately.
  The Python process peak from GNU time is a different metric.
* The worker is serial and network-isolated. The H10 deadline is 60 s,
  export and the wire deadline are capped at 300 s including import.
  Each direction allows 16,384 files and 512 MiB uncompressed. The worker's
  960×540 Xvfb / llvmpipe run is capped at 60 FPS. Cgroup peaks are
  lifetime readings of the private worker. Only WebGL observations enter
  the client budget.

## Private Fedora worker used for this profile

With Python 3.12 and X authentication tools installed, set
`GODOT_BIN` to the official 4.3 executable, `GODOT_TEMPLATES` to the
directory containing `4.3.stable/web_nothreads_release.zip`, and
`XVFB_DIR` to the directory containing Xvfb and xvfb-run. Use a fresh
shell in the repository root. This launches only the trusted worker.
The worker owns import, bot and export.

```bash
ipc=$(mktemp -d)
systemd-run --user --scope --quiet -p MemoryMax=2G -p MemorySwapMax=0 \
  -p TasksMax=256 -p CPUQuota=200% bwrap --unshare-all --as-pid-1 \
  --uid 10001 --gid 10001 --die-with-parent --new-session --cap-drop ALL \
  --ro-bind /usr /usr --tmpfs /usr/local --symlink usr/bin /bin \
  --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/ld.so.cache /etc/ld.so.cache \
  --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group \
  --proc /proc --dev /dev --size 1610612736 --tmpfs /tmp --tmpfs /dev/shm \
  --ro-bind "$GODOT_BIN" /usr/local/bin/godot \
  --ro-bind "$XVFB_DIR/Xvfb" /usr/local/bin/Xvfb \
  --ro-bind "$XVFB_DIR/xvfb-run" /usr/local/bin/xvfb-run \
  --ro-bind "$GODOT_TEMPLATES" /opt/templates \
  --ro-bind "$PWD/backend/services/godot_protocol.py" /opt/worker/backend/services/godot_protocol.py \
  --ro-bind "$PWD/docker/godot_worker.py" /opt/worker/docker/godot_worker.py \
  --ro-bind "$PWD/docker/worker_runtime.py" /opt/worker/docker/worker_runtime.py \
  --bind "$ipc" /run/kotodama --chdir /opt/worker --clearenv \
  --setenv PATH /usr/local/bin:/usr/bin:/bin --setenv LANG C.UTF-8 \
  --setenv HOME /tmp --setenv LIBGL_ALWAYS_SOFTWARE 1 python3.12 -Bum docker.godot_worker &
wrapper=$!
trap 'kill "$wrapper" 2>/dev/null || true' EXIT
export GODOT_WORKER_SOCKET="$ipc/godot.sock"
for i in {1..100}; do test -S "$GODOT_WORKER_SOCKET" && break; sleep 0.1; done
test -S "$GODOT_WORKER_SOCKET" || exit 1
export IR3_GODOT_WORKER_PID=$(pgrep -P "$wrapper" -f 'docker.godot_worker')
```
