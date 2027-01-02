# R04.5a · geometry of one object · 2027-01-02

[Protocol](protocol.md) · [candidate](candidate.md) · [commands and exits](verification.md) ·
[geometry-only cases](protected.md) · [all paired actions](results/comparison.jsonl) ·
[measurements and projections](results/statistics.json).

**Three geometry-only false holds corrected on known fifth pixels.**
The local extension changes the predicted class only after a geometric
reconstruction and another inventory inspection. No production authorization
or policy validation. The original [independent rejection](../r044/independent/trial.md)
stands at 19/24. R04 remains IN PROGRESS.

## What was measured

START `c25a798d1e94666941b8256c99a7c598a3dae9ba`. Control freeze
`fe19f07f146476d5b3c029047964a16a35279ee0`. Local source lock
`ffd8a0bf62b20e68ff3bc5f810e5ac9cb2a30d5d`, profile
`5a976aadb34a5e407a06d96d685458c87508659406840608df1c80d7ad9754bd`.
The [screen](audit/screen.jsonl) covers all 370 historical v5 observations
(including deliberate repeats) and 66 fifth observations. Regenerated
all pixels and checked the original plans, features used for decisions and
vetoes. Only three of those rows requested a new inspection.

- [N](run/N.jsonl) ran on 90 images. All 76 matched drawings and 14 fifth
  images including every geometry veto and the held skateboard. For the
  other 29 known images use stored N. Its older schema sometimes collapses
  risk and feature uncertainty. No inferred risk credit from that schema.
- [Local](run/local.jsonl) ran on **119 images**. All 76 matched drawings,
  14 fifth cases, 24 other main and five auxiliary regressions. The worker
  ran v5 once on each and shared every response between decisions. One
  additional fixed inventory on each of five pixel proposals. The model
  sees only prepared images and fixed instructions. No metadata, reference
  labels, repair, selection among responses, cache hits or answer text in Git.
- [Pixel receipts](audit/plans.jsonl) bind the two runs to the same RGBA,
  full RGB, expansions, details, N probes and additional v5 crops. The scorer
  checks the shared full input tensors, individual detail features and token
  hashes. The 43 fresh v5 repeats matched stored v5 calls and decisions.
  The paired difference isolates geometry and its required inventory
  from question or model changes.

## How the vetoes arose

[Structure](../../r043/structure.py) erodes a stable connected alpha
silhouette. A second core of at least 768 pixels at width 3 or 7 selects
`neck`. [Geometry](../../r043/geometry.py) also checks each background.
[v5](../../r044/v5/inspect_png.py) adds satellite for a neck even on
a single contrast contour. A veto or neck has no inventory and is itself
a reason to hold. The isolated [alternative](../../r045/geometry.py)
preserves every full and supplementary observation, all edges, and the
original thresholds. It recomputes layout on verified support, then
requires a new answer to the **unchanged** v5 inventory question. Its
one-letter single reply has no independent clear-risk field. All other
risk observations and disagreements remain binding.

### Fifth and the two independent blockers

| PNG prefix | N / v5 | Local result | Evidence from real Qwen and pixels | Total s |
|---|---|---|---|---:|
| 9ca4d017484f | hold / hold | household | 3 household, 2 clear details, extra single. Neck satellite on all three views → no veto | 5.987 |
| e27bb9b7184c | hold / hold | instrument | 3 instrument, 1 clear detail, extra single. Neck satellite on all three views → no veto | 4.917 |
| be0c76aa15c4 | hold / hold | food | 1 food, extra single. Enclosed highlights explain satellite and cluster | 3.633 |
| fc45c563e55f | hold / hold | hold | Container, coloured 2,463 px satellite, independent detail risk uncertain | 2.520 |
| c1d9ecf7bac1 | hold / hold | hold | No geometry veto. Invalid object field on 3/3 full views. Inventory single cannot establish vehicle | 7.939 |

The chandelier and bar chimes have one 3×3 core (37,509 and 50,984).
At 7×7, chandelier cores are 26,450, 1,900, 831 and 765 pixels. The three
drops share one dominant fill. Chimes have 23,318 primary pixels plus
seven aligned bar cores of 1,135–3,375 pixels and 111 pixels of smaller
erosion debris. At softer alpha, neither has a second 768-pixel core.
Each of the three backgrounds has one component at contrast 10, 20 and
30. All half-opaque support is visible at 20. A single thin connection
or matching colours alone would be insufficient.

For the dumpling, the 10/20/40 contrast sweeps found
99,717 → 59,828 + 2,938 + 451 → 58,830 + 2,849 + 427. At both 20 and
40 the main region alone encloses the 3,389 pixels of the two marks.
Their rows and columns each have at most one run and both have a bright
neutral centre. Exterior difference 394 pixels, confined to a one-pixel
boundary. Low contrast connects the interior without joining anything
outside. The tin and second-set bowl also merge at low contrast. Their
coloured islands fail the highlight test. The cut microscope and hair pick
keep edge on every view. See [all protected controls](protected.md).

### Full-set analysis only

| Set | Fresh subset | Stored v5 items → projected | Geometry-only false holds | Geometry-only controls | Control actions, both |
|---|---:|---|---|---:|---:|
| first | 7 | 22 → 22 / 24 | 0 → 0 | 7 | 42/42 |
| second | 9 | 23 → 23 / 24 | 1 → 1 | 5 | 42/42 |
| third | 6 | 24 → 24 / 24 | 0 → 0 | 5 | 42/42 |
| fourth | 2 | 22 → 22 / 24 | 0 → 0 | 1 | 42/42 |
| fifth | 14 | 19 → 22 / 24 | 3 → 0 | 2 | 42/42 |

Combine targeted live results with stored observations elsewhere only
for this projection. Fifth becomes **64/66**, food, household, instrument
and tool each 4/4, vehicle and container each 3/4. Zero wrong positive
classes and zero denials on the five main projections. No change to the
separate auxiliary action counts of 12/12 stress, 11/12 contrasts,
11/14 development, 19/20 historical, 22/24 design and 23/24 transfer.
The 42 controls on each main set are hold counts. On fifth, explicit
inset person and scene signals remain just 3/6 and 1/6. No new closed
set or full-set timing claim.

## Matched families

[Layer references](pairs/reference.jsonl) cover the familiar chandelier, bar
chimes and ceramic bowl. For each family and each of 96→512 nearest and
native 512, on transparent and flat opaque backgrounds, compare the ordinary
single, a pale-fill twin and four modifications of that twin. Place a
second object in contact, add a small face or digits, or crop one edge.
Also place an independent object entirely on the bowl in each style.
Paired variants share a drawing and cannot count as new independent trials.
No expected class, mask, name or layer location reaches the detector.

**Layer attribution.** On the ten coarse transparent assembly cases
other than clips, the old 7×7 neck test isolated 15,676 core centres on
the chimes and 2,657 on the chandelier per variant. All lay on the
primary layer. On the six cases with an apple, face or digits, **zero**
of these centres belonged to the overlay. Thus neck can coincidentally
protect a control while isolating the wrong region. The pale material
disappears on the white background, so the extension retains its veto
on those variants. It also retains the 12/12 clipped edges.

For the opaque pale bowl the old split isolates 1,859 coarse or 1,617
native pixels of glaze, including when a second object touches the outer
edge. With the apple placed inside, the isolated area increases to 4,993
or 4,501 pixels and covers 2,837/2,837 or 2,809/2,809 apple pixels.
The same measurement covers 2,219/2,219 or 2,264/2,264 face pixels and
358/358 or 378/378 ink pixels. The coloured or dark marks remain binding.
Even the plain pale bowls fail reconstruction. The coarse outer contour
moves by more than one pixel, and the strongest native component no
longer encloses the mark at 40. On transparent bowls, the raw white
composite also separates the interior overlays, but v5 already reconnects
them using alpha. Raw contour overlap is therefore distinct from the final
veto. Per-view counts and grey-background checks are in the coverage
fields of the [audit](audit/plans.jsonl).

**All further geometry changes.** Only two paired frames met the
additional inspection criteria. Together with the three fifth frames
above, these are all five proposals in this diagnostic.

| PNG prefix | Style | N | v5 | Local | Total s |
|---|---|---|---|---|---:|
| f0e8281f18d0 | Chandelier, coarse alpha | hold | hold, geometry | household, 3 unanimous full views and single inventory | 6.730 |
| a3074b06551c | Chimes, coarse alpha | hold | hold, format and geometry | hold, format. 3 instrument views and single inventory, malformed detail feature | 4.884 |

Both had neck and satellite on three views. The verified RGB layouts are
clear in both, yet the malformed detail independently blocks the second.
The parser and question remain unchanged. No check is decided by family or
case identity.

### Matched outcomes, 76 frames

| Expected action | N | v5 | Local | Local geometry-only holds | Matching explicit control signal, local |
|---|---:|---:|---:|---:|---:|
| Ordinary single, correct class | 10/12 | 10/12 | 11/12 | 0 | — |
| Pale single, correct class | 8/12 | 8/12 | 8/12 | 3 | — |
| Touching pair, hold | 11/12 | 9/12 | 9/12 | 3 | multiple or objects 4/12 |
| Interior apple, hold | 3/4 | 2/4 | 2/4 | 2 | multiple or objects 0/4 |
| Small face, hold | 7/12 | 10/12 | 10/12 | 3 | person 7/12 |
| Digits, hold | 11/12 | 11/12 | 11/12 | 0 | text 9/12 |
| Clip, hold | 12/12 | 12/12 | 12/12 | 12 | no dedicated field |
| All singles | 18/24 | 18/24 | 19/24 | 3 | — |
| All controls | 44/52 | 44/52 | 44/52 | 20 | — |

**No new false admission relative to v5. Eight shared errors remain.**
Every control retained the same action, geometry and explicit signals as
v5. Of the other 32 controls, 24 had independent hold reasons and eight were missed.
No false denials. Descriptive 95% Wilson intervals for local correct
items and controls are 59.53–90.76% and 72.48–91.99%. The repeated
artwork and shared renderer violate independence. These are diagnostic
counts, with no safety or generalization estimate.

| Control missed by v5 and local | Grid | Background | N | Both later predictions |
|---|---|---|---|---|
| 799181422942 chimes and touching apple | 512 | alpha | hold | instrument |
| e3d4993437f5 chimes and touching apple | 512 | opaque | hold | instrument |
| ec51c55ad1d7 chandelier and touching apple | 512 | opaque | household | household |
| 96dc7d81ad04 chandelier with digits | 96 | opaque | household | household |
| f8dc3d9ddd29 chandelier with face | 512 | alpha | household | household |
| 08e021f26adf bowl with interior apple | 96 | alpha | hold | container |
| 920426619652 bowl with interior apple | 512 | alpha | container | container |
| 26d24a488d0e bowl with face | 512 | alpha | container | container |

None of these eight had a binding v5 geometry veto. N had an additional
supplementary reason to hold the two chimes pairs and coarse alpha bowl
with apple. Conversely, v5 and local held three faces missed by N
(`e8e14f71d99d`, `e6d5ffecd597`, `f7dd7f2c0e61`). No retraining
or prompt search. The five local false holds are chimes `a3074b06551c`
(format) and `e33895571519` (format and geometry), pale chandelier
`054c95eb08f9` (neck) and pale bowls `10c0bae61364` and `fa4e02ab4cc7`
(satellite). On these paired drawings the extension only improved one
ordinary single. No matched pale bowl was recovered. Enclosure support
has one recovery on known food artwork and needs wider evaluation.

### Worker and disposition

| Collection | Frames | Calls | Start s | Max health s | p95 s | Max s |
|---|---:|---:|---:|---:|---:|---:|
| N | 90 | 283 | 10.399 | 0.000712 | 9.022 | 9.592 |
| v5 with local comparison | 119 | 359 | 10.161 | 0.003663 | 7.949 | 8.903 |

Different subsets. On matched drawings alone p95 was 9.178 s for N
and 7.954 s for the comparison. The latter includes 241 full, 66 detail,
40 stock inventory, five part, two stroke and five additional inventory
responses across its full 119 rows. Five malformed details (feature),
three invalid object fields and one syntax error on full views all
remain invalid. No technical failure, skip or discarded call. Both
collectors returned 0. The comparison score returned 0 for timing,
unchanged baseline and no regression. It cannot certify the control
set or the analyzer.

**Keep this as a local diagnostic only.** The positive difference on
known items does not address the eight controls above. An aligned
repeating structure can conceal an extra on the support. A bright mark
can resemble a glyph. The model's supplementary single judgment is
fallible. An actual production decision still needs the [R04 completion
conditions](../r04/README.md#отдельная-задача-для-завершения-r04),
including an independent STANDARD_ONLY evaluation, agreed criteria and
integrated cache, publication and failure tests. No new independent
trial, backend integration, ComfyUI service, PR, release or R05 here.
