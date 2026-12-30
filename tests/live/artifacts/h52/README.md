# H52 on Fedora 45 · 2026-12-30

**Keep the full Web export.** A separate floor saved a download only when
Chromium could reuse the base files. The trial used loopback HTTP and a fresh,
persistent Chromium 161 profile on Ryzen AI Max+ 395 and Radeon 8060S.
The [report](report.json) records each server request, save check and digest.

| Delivery after H40 validation | Bytes | Preparation | Chromium fetch |
| --- | ---: | ---: | ---: |
| Full Godot 4.3 Web export and deflated ZIP | 9,324,267 | 6,371.240 ms | 5 ms |
| Separate PCK for an existing compatible host | 8,768 | 12.567 ms | 1 ms |

One run. Both timers start after the same worker route and H19 migration check.
The full timer includes worker import, export and ZIP creation. The PCK timer
includes admission, writing the pack and creating its launch page. Browser
fetch durations come from Resource Timing on loopback. ZIP download and
launch of its unpacked files were measured separately.

The warm launch transferred 16,249 response body bytes including the 7,481-byte
HTML. The immutable base files kept the same URLs. With the [preview headers](../../../../backend/api/preview.py)
including `private, no-store`, the browser fetched WASM and the main PCK again.
That launch took 37,186,976 bytes versus 37,185,515 for the unpacked full build.
These were private test pages. Studio still serves its verified entry only.

## Trust and rollback

[The builder](../../../../backend/services/godot_v3/floor_pack.py) accepts only
the first H40 two-table floor. The manifest and two scenes match the reviewed
H40 SHA-256 values byte for byte, including local mesh and shape subresources.
H41 adds its save revision to the regenerated registry. No user archive, code,
autoload, external or additional resource enters the pack. Mounting provides
no sandbox. The trusted HTML pins the whole archive and the host data.
The same-origin file needs an unencoded response with its exact length.

Open the alternate HTML in a **new document**. The loader puts the checked
bytes in MEMFS before starting Godot. Repeating Play shares the same startup.
The old [H40 checkpoint](../h40/trace.json) was wrapped as H19 v2 for this
run. Both releases produced the same restored state. The PCK session reached
[the hall](upstairs.png), resumed there and returned to the cafe. Reopen the
[original page](rollback.png) in a fresh document for rollback. The original
and edited slots remain separate. A missing file, altered byte or occupied
prefix left the base playable.

## Reproduce

Use the isolated 4.3 worker with Xvfb and single-thread Web templates, Chromium
on PATH, Playwright and a local X11 display for the GPU run. Only the worker
runs Godot. The live test uses a private temporary profile and loopback server.

```sh
export GODOT_CORE_PATH="$PWD/godot_core"
# Set GODOT_WORKER_SOCKET to the running worker's Unix socket.
IR3_WEB_GPU=8060S /usr/bin/time -v make test-ir3-pck-live
unshare -Urn make test-ir3-pck
```

The live command passed 1/1 in 46.26 s. The timed client reported 46.76 s
wall time and 217,356 KiB peak RSS. The worker runs in a separate scope.
