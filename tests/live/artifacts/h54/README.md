# H54 · Static rocks in Godot 4.3 Web · 2026-12-30

## Selecting the material

In a GamePlan3D or GameIR v3, bind a static prop without a GLB by ID.
This example sets two repeats per world metre on the rock called `crag`.

```json
{
  "material_profile": {
    "name": "natural",
    "props": {"crag": {"kind": "rock", "quality": "triplanar"}},
    "stone": {
      "palette": ["#403A40", "#C9BFB0"],
      "roughness": 0.94,
      "metallic": 0,
      "noise": 0.9,
      "scale": 2
    }
  }
}
```

Omit `stone` for one repeat per metre. Its scale range is 0.25–4.
Ordinary `"stone"` props and GLB parts keep H53. Only rock visuals use
the shared bevelled mesh inside the existing box collision. Both qualities
use one [128 × 128 tile](rock.png) from the H53 periodic field and palette.
The H53 `bake` switch still controls the separate grayscale tile.

* `simple` is the rock default. One UV square covers each face at scale 1.
  A simple-only project omits the triplanar shader.
* `triplanar` samples the tile on ZY, XZ and XY. The [shader](../../../../backend/services/godot_v3/rock.gdshader)
  transforms normals by the inverse transpose and normalizes fourth-power
  weights per fragment. Object scale and UV charts do not set its density.
* The Web check uses the running canvas, a live WebGL 2 context and at least
  23 bits of high-float fragment precision. Missing shader or texture also
  selects StandardMaterial3D. A missing tile uses the palette midpoint.
  H33 high contrast and headless rendering still use the basic palette.
* On a slower device, reopen the exported HTML with `?rock_quality=simple`.
  This opt-out only lowers quality. The H44 budget is a measurement gate,
  with no automatic changes during play.

## What was measured

[The fixture](../../../fixtures/style_v3.py) uses the ordinary v3 builder,
the isolated worker and a single hardware Chromium session for all variants.
At 1280 × 720, DPR 1, the H21 top view shows nine rocks. Columns span
1.4, 2 and 2.4 m before rotation. The centre row has yaw 0°, 25° and −17°.
The other rows use relative dimensions 1 × 0.65 × 0.9, with pitch 35°
at the back and roll −50° at the front. Lighting and camera are fixed.

The [pixel test](../../ir3_style_metrics.py) projects 24 × 24 pixel patches
back to those planes. It samples the original tile at the expected world
coordinates and compares the predicted blend with the captured intensity.
Pearson correlation measures pattern alignment independently of lighting.
The smallest correlation over nine patches must exceed 0.98 for each density.
The offline negative control scores [two repeats/m](double.png) against
the one-repeat reference.

At each chart boundary the test compares 20 pairs of adjacent pixels
across the projected bevel midpoint. The mean absolute channel step
includes natural texture variation and lighting. Lower is smoother.

| Capture | 35° step | 50° step | Six-edge mean | Web ZIP (bytes) | Frame median / p95 (ms) |
|---|---:|---:|---:|---:|---:|
| [Simple](simple.png) | 4.70 | 45.01 | 24.86 | 8,338,112 | 16.665 / 16.67 |
| [Triplanar](triplanar.png) | 7.80 | 7.73 | 7.77 | 8,338,494 | 16.665 / 16.67 |

The largest improvement was on the 50° row where adjacent UV charts
sample different parts of the tile. The 35° row already wrapped to matching
UV edges and had a smaller step in simple mode. Minimum correlation across
the nine rocks was 0.9951 at one repeat/m and 0.9913 at two. With the
[shader removed](missing.png) the full screenshot matched simple byte for
byte. A separate restart with the URL opt-out selected simple on the same
triplanar ZIP. The normal run used hardware WebGL 2 on Radeon 8060S.

The [H44 observer](../../../generation/ir3_web_budget_live.js) records timestamps
in microseconds and WebGL draw counts. Per quality, exclude the first 120
intervals and require all three following 120-interval windows to meet
33.3 ms p95. See the [UV trace](simple.json.gz), [triplanar trace](triplanar.json.gz)
and [report](report.json). This measures browser frame delivery at 60 Hz.
It cannot resolve the GPU cost of the extra reads within one refresh.

## Reproduce

Use the [H44 worker and browser setup](../../../generation/ir3_web_budget.md#private-fedora-worker-used-for-this-profile)
with Godot 4.3, its single-thread Web templates, a private `GODOT_WORKER_SOCKET`,
Playwright and Chromium 161.0.8219.4 on PATH under X11. The H54 case alone
requires only the worker and loopback browser playback. No inference runs.
The full style target also needs the [H33/H53 setup](../h53/README.md#reproduce).

```sh
export GODOT_CORE_PATH="$PWD/godot_core"
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
/usr/bin/time -v python -m pytest tests/generation/ir3_materials_live.py::test_rocks -q -s -rs -p no:libtmux
/usr/bin/time -v make test-ir3-style-live
unshare -Urn make test-ir3-style
```

The live run writes to `IR3_ROCK_ARTIFACTS` or `workspace/ir3-rocks`.
The offline target reads the evidence committed here. See [verification](verification.txt)
for host details, selected output and the hash of the unmodified H44 observer.
