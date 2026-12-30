# H53 · Natural materials on WebGL 2 · 2026-12-30

On this scene the procedural option added 3,334 compressed bytes and kept
the same browser frame interval as ink. Use the optional bake for finer
detail. This run showed no frame-time gain from baking.

| Same room and build revision | Style sources (B) | PCK (B) | Web ZIP (B) | Frame median / p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| [H33 ink](ink-walk.png) | 7,491 | 1,333,904 | 9,250,710 | 16.665 / 16.67 |
| [Natural](procedural-walk.png) | 12,334 | 1,339,120 | 9,254,044 | 16.665 / 16.67 |
| [Natural with baked noise](baked-walk.png) | 21,036 | 1,347,408 | 9,262,072 | 16.665 / 16.67 |

Style sources sum the registry, shaders, profile data and optional PNG
listed in [report.json](report.json). H32 was primed once. Every build
used the same three GLB hashes. The local ZIP contents matched the
isolated worker export byte for byte.

## Data contract

Omit `material_profile` or use `"ink"` to keep H33. In a v3 plan or IR,
the following example assigns a plain static box named `desk` to wood.

```json
{
  "material_profile": {
    "name": "natural",
    "props": {"desk": "wood"},
    "seed": 53,
    "bake": false,
    "wood": {
      "palette": ["#632807", "#EFA252"],
      "roughness": 0.64,
      "metallic": 0,
      "noise": 0.93,
      "scale": 1
    }
  }
}
```

All surface overrides are optional. A supplied surface takes two sRGB
hex colors and roughness, metallic and noise depth in [0, 1]. Scale
defaults to 1 and ranges from 0.25 to 4. The seed is a 16-bit unsigned
integer. The trusted shader projects coordinates onto each box face.
The procedural path computes value noise. Baking substitutes a shared
128 × 128 grayscale tile with four periodic octaves computed once on CPU.
The two patterns intentionally differ.

Stations and oak use wood, steel uses metal and plain static props default
to stone. Explicit props must name static objects without recipes.
Validated models instead use each part's recipe kind. Other kinds keep
H33 color matching. The three-model planner also accepts the profile in
`models.material_profile`. High contrast and headless rendering keep the
existing basic fallback.

## What the browser verified

Wood, metal and stone run from left to right. The [fixture](../../../fixtures/style_v3.py)
uses equal 1.65 × 1.5 × 1.65 m boxes. Each view shares one sun and fill.
Walking and [RTS](procedural-rts.png) use imported models with identical
source colors. [Combat](procedural-combat.png) uses three instances of
one primitive mesh under the cool light. H19 checkpoints confirm each mode.
[Ink](ink-rts.png) produces three equal top faces. [Baked RTS](baked-rts.png)
and [baked combat](baked-combat.png) retain three distinct textures.

The [pixel checks](../../ir3_style_metrics.py) compare 40 × 40 interior
patches against the procedural build. Each row changes one input per face.
Values below are mean absolute channel differences on the 0–255 scale.

| Walk / RTS | Wood | Metal | Stone |
| --- | --- | --- | --- |
| [Surface](surface-walk.png) / [RTS](surface-rts.png) | Noise off 21.63 / 20.18 | Roughness 0.93 changed 40.11 / 5.35 | Metallic 0.9 changed 31.27 / 34.74 |
| [Detail](detail-walk.png) / [RTS](detail-rts.png) | Scale 0.5 changed 30.44 / 29.29 | Copper palette 67.89 / 86.30 | Unchanged 0 / 0 |
| [Seed 134](seed-walk.png) / [RTS](seed-rts.png) | 31.12 / 26.67 | 18.13 / 21.36 | 20.18 / 21.36 |

## Reproduce

Use the [H44 isolated Godot 4.3 worker and Blender setup](../../../generation/ir3_web_budget.md)
with single-thread Web templates, Chromium 161.0.8219.4 on PATH, Playwright
and an X11 display. Set `GODOT_WORKER_SOCKET` and `BLENDER_DIR`. For H33
run local Next.js on localhost port 3053 and leave 8000 free. The H53
test alone needs only loopback, the two workers and the browser.

```sh
export GODOT_CORE_PATH="$PWD/godot_core"
export DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
export KOTODAMA_PROMPT_UI_URL=http://localhost:3053
/usr/bin/time -v make test-ir3-style-live
unshare -Urn make test-ir3-style
```

Fedora 45, Ryzen AI Max+ 395, 128 GiB installed, Radeon 8060S, 1280 × 720
at DPR 1 under headless Gamescope. The H44 observer counted only callbacks
with WebGL draws. Each timed view used one warm-up and three consecutive
120-interval windows. The compressed traces contain timestamp in µs and draw
count. Frame p95 and ZIP size passed the H44 limits of 33.3 ms and 10 MiB.
These timings measure browser frame delivery at 60 Hz. GPU execution time,
first control and transition latency were outside this comparison.
