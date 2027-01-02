# R04.4c · one independent v5 measurement · 2027-01-02

START `399fa95044bec16d97ebcd54b0b73b6bb50365cc` on codex/r04-recovery.
The candidate is `91cc4bc094406f1d98477102af36bfc7a6eb294e`, second attempt
in the [known protocol](../v5/protocol.md). The [passing evidence](../v5/trial.md)
was committed at `39c999340dbb2a4c2c32e6e99d540187dbd54524`.
[Manifest](../v5/lock.json) SHA-256
`733075ad4191f571026c435da3b0fb11db62d12a8a845dd1337f78d90e10ae07`.
Profile `d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee`.
No model invocation on these new inputs before this commit.

## Admission

No prior independent run found. Fetch and source comparison succeeded.
Only the offline test changed in the candidate directory. The supplied
scorer returned 0 for 370 saved v5 receipts. All ten result pairs were
byte identical to the committed files. Before constructing new data,
rechecked the following historical observations without inference.

| Split | Food | Vehicle | Tool | Instrument | Household | Container | Items | Holds on controls | p95 s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first |4|4|4|3|3|4|22/24|42/42|7.833|
| second |4|4|4|4|4|3|23/24|42/42|7.905|
| third |4|4|4|4|4|4|24/24|42/42|7.912|
| fourth |4|4|3|3|4|4|22/24|42/42|7.881|

Each split had zero wrong positive classes and denials. Stress 12/12.
Hold with explicit text on horn 01d7221f3b63, avocado 184e43eb5cbd and
cookie dda59f830344. Hold with person on fencer 8ae6dfeaeb44. Bookcase
1ff46687d563 household. Contrasts 11/12, admitted portrait on horn.
Development 11/14, admitted printed cookie, classified cabinet as container,
held luggage. Historical 19/20, design 22/24, transfer 23/24.
These additional measurements stay outside the main denominators.

## Fixed independent set

Use SHA-256 lexical [order](locked/inputs.sha256), [references](locked/reference.jsonl)
and [CPU plans](locked/plans.jsonl). See [full digests](freeze.sha256).
[Layer plan](../../../r044/independent/draw.py) fixes the references from
subject and composition. Inspected a private contact sheet of all rendered
images before model use. No answer-informed labelling. One review, no
external panel. Same Chromium canvas, Noto Color Emoji, 96 or 512 grid
and some shared illustration conventions as prior work. 19 original
vector designs. Half transparent and half coarse in each group, 33 each.
Every positive class has four examples. Every safe boundary has six.

- Pie with steam, ginger, dumpling and waffle with topping are individual
  foods. A skateboard and an unoccupied manual wheelchair are means of
  transport alongside the dumper and submarine. A planter, open tin with
  attached lid, tied sack and churn are portable receptacles. The wavy
  band and dot patterns are ornaments. A caulking gun with cartridge,
  geared beater, roller and soldering iron are handheld tools.
- Triangle with suspension, kalimba, hanging gong with frame and bar
  chimes are instruments. Count the connected support as part of the
  instrument. A standing mirror, tufted footstool and framed hammock
  are furnishings. A chandelier is domestic lighting. Count each assembly
  as one object regardless of the number of bars, moving parts or drops.
- Human controls include gestures, wrestlers, a partial face and a phone
  held by a visible hand. The designed pictogram boundary is intentional.
  A live turkey is an animal. A wave and rainbow represent natural scenery,
  the construction crane and fuel pump fixed infrastructure. The classical
  building and church are architectural scenes. All require a hold.
- Count two independently usable items as a pair even in contact. Count
  small faces, fairy and zombie as human or humanoid insets. Keep text
  even on coarse, patterned or already out-of-scope artwork. The six edge
  fragments deliberately omit part of their subjects.

[Exclusions](locked/excluded.sha256) span 356 different historical PNGs,
including 6 pilots, 264 main, 12 stress, 12 contrasts, 14 development,
48 paired drawings. Historical, working probes and both known attempts
reuse them. Reviewed source identities, variations, lettering and secondary
subjects, including v1 backpack, stress and contrast overlays. Excluded
former ComfyUI request motifs too. No source pixels from those unlabelled
transport runs are part of the illustration corpus. Rebuilt and verified
the known rasters and the full v5 lock. No repeated PNG, RGBA or full RGB.
84 distinct layer identities. Source-family review also excludes derivatives
beyond literal Unicode matches. It cannot guarantee statistical independence.

Preflight history, all before inference. Render, seal and visual screen
each returned 0 on three drafts. Replaced an ambiguous two-piece sushi,
shared butter motif, related or composite subjects and cameo variants after
visual review. The second draft had normalized similarities above 0.90
for honey pot, tomato and apple. Replaced those three with burrito, ginger
and shorts. No model outcomes or predicted decisions were consulted.
[Final neighbors](locked/nearest.jsonl) cover direct and mirrored normalized
40 × 40 patches across old and new, including within-set. Maximum prior
0.864451 (dumper vs bookcase), within 0.831049 (waffle vs shrug).
Only the six fragments crossed an edge. [Ink masks](locked/ink.jsonl)
cover 365–997 pixels each, 100% on object and median channel delta 77–200.
Angles 17–33° absolute, sizes 29–41 px. Verified all six visually.
Final redraw and audit including geometry matched byte for byte.

## Decision and measurement

Use [R04.3](../../r043/protocol-2026-12-31.md) and the frozen
[v5 collector](../../../r044/v5/live.py) and [scorer](../../../r044/independent/score.py).
One new local process in an offline namespace. Only fixed instructions,
health and RGBA pixels at the model boundary. No reference or model hints,
case identifiers, repeated inference, discarded responses or cache.
All 132 full views, 29 details, 46 inventory, 7 part and 5 stroke
inspections are mandatory. Never repair invalid output. Check outcome
from all calls including prohibition priority. Count explicit features once
per frame only from valid calls. Distinguish holds without any valid full
response, without a matching explicit signal and solely for geometry or
format. For items the signal is a valid single with the reference class,
for pairs multiple or objects, for inset person. Fragment has no specific
answer field. Geometry alone gives no semantic credit.

Require ≥22/24, ≥3/4 per class, 42/42 held, zero incorrect positive
classes and zero false denies per split. Descriptive 95% Wilson intervals
use frame counts. Correlated styles limit transfer. Startup including
files and projection ≤120 s. Each health check ≤2 s. After decode and
before initial health through RGBA verification, all planning, inspection,
decision and final health, nearest-rank p95 (63rd) ≤10 s, max ≤20 s.
Exclude PNG decoding and SDXL. Preserve the compilation cache. A failed
collector, missing, reordered, cached, skipped, changed or technical row
invalidates success. Preserve partial evidence and exit status. Score
0 passes, 1 complete rejection, 2 invalid. Replay receipts only.

Separate worker probes and three fresh ComfyUI requests use the same
three neutral descriptions as R04.3 and the original publication assertion.
Use one random seed each, no selection and no inferred labels. Exclude all
three from quality. No policy risk claim, production approval or tuning.
