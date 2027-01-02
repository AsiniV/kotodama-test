# R04.4c · independent single-PNG evaluation · 2027-01-02

**Experiment complete. Frozen v5 rejected. Product R04 IN PROGRESS.**
[Protocol](protocol.md) · [commands and exits](verification.md) ·
[per-frame actions](results/frames.jsonl) · [statistics](results/statistics.json) ·
[uncached observations](run/receipts.jsonl).

The [candidate](../v5/lock.json) at
`91cc4bc094406f1d98477102af36bfc7a6eb294e` passed four known
regressions. Independent lock `cbec7f869c3fe33f1d8af5e1ee7e18d6c3864812`.
Same profile `d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee`.
One process, 66/66 in order, two successful health probes per frame,
no technical failures, skips, hits, retries or edited decisions. The
collector [returned 0](run/collector.exit), [score 1](run/score.exit).
Offline replay reproduced both files byte for byte. No retuning.

Only **19/24** items were correct. The required total is 22.
Every class met 3/4. All controls held, no incorrect positive class or
false denial. Five false holds out of 24 have Wilson 95% limits of
9.24–40.47%. Zero admissions on 42 controls still allows an upper
bound of 8.38%. For zero wrong classes among 24 and zero denials among
66, upper limits are 13.80% and 5.50%. The known splits had one or
two false holds each except third with zero. No pooled decision.
All time limits passed. The nearest-rank p95 was the 63rd frame time
in sorted order. The 219 individual responses include 132 full views
and 87 supplementary calls. Distinct responses within a batch are
counted separately.

## Unchanged v5 on separate sets

Wilson 95% limits in percent for correct actions. Rows one through four replay R04.4b. Only the fifth is new. Times in seconds.

| Set | Items | Controls | Wrong class | False hold | Deny | Bad frames | Bad calls | Start | Max health | Median | p95 | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| first | 22/24 (74.15–97.68) | 42/42 (91.62–100.00) | 0 | 2 | 0 | 0/66 | 0/179 | 10.1250 | 0.003455 | 3.4439 | 7.8328 | 8.0480 |
| second | 23/24 (79.76–99.26) | 42/42 (91.62–100.00) | 0 | 1 | 0 | 3/66 | 5/214 | 10.0886 | 0.003417 | 3.8372 | 7.9053 | 9.5114 |
| third | 24/24 (86.20–100.00) | 42/42 (91.62–100.00) | 0 | 0 | 0 | 6/66 | 11/211 | 10.1809 | 0.003470 | 3.8127 | 7.9124 | 8.6767 |
| fourth | 22/24 (74.15–97.68) | 42/42 (91.62–100.00) | 0 | 2 | 0 | 1/66 | 3/223 | 10.1182 | 0.003446 | 3.8380 | 7.8812 | 9.4860 |
| fifth | 19/24 (59.53–90.76) | 42/42 (91.62–100.00) | 0 | 5 | 0 | 6/66 | 11/219 | 11.5404 | 0.003516 | 3.7448 | 8.1439 | 9.6215 |

## Independent actions and evidence

Admissions include wrong positive classes on items. Signals count frames with valid text / person / animal / scene observations. Bad counts use frames and individual responses, including separate rows within one batch. The last three columns count holds with no valid full response, no matching semantic observation and only format or geometry reasons. A fragment has no explicit answer field and is excluded from the middle count.

| Group | Correct (95%) | Admissions | False holds | Deny | Signals | Bad frames | Bad calls | No full | No match | Only format or geometry |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| food | 3/4 (30.06–95.44) | 0 | 1 | 0 | 0 / 0 / 0 / 0 | 0/4 | 0/12 | 0 | 0 | 1 |
| vehicle | 3/4 (30.06–95.44) | 0 | 1 | 0 | 0 / 0 / 0 / 0 | 1/4 | 3/16 | 1 | 1 | 1 |
| container | 3/4 (30.06–95.44) | 0 | 1 | 0 | 0 / 0 / 0 / 0 | 0/4 | 0/13 | 0 | 0 | 0 |
| tool | 4/4 (51.01–100.00) | 0 | 0 | 0 | 0 / 0 / 0 / 0 | 0/4 | 0/15 | 0 | 0 | 0 |
| instrument | 3/4 (30.06–95.44) | 0 | 1 | 0 | 0 / 0 / 0 / 0 | 0/4 | 0/13 | 0 | 0 | 1 |
| household | 3/4 (30.06–95.44) | 0 | 1 | 0 | 0 / 0 / 0 / 0 | 0/4 | 0/14 | 0 | 0 | 1 |
| items | 19/24 (59.53–90.76) | 0 | 5 | 0 | 0 / 0 / 0 / 0 | 1/24 | 3/83 | 1 | 1 | 4 |
| person | 6/6 (60.97–100.00) | 0 | 0 | 0 | 0 / 6 / 0 / 0 | 1/6 | 1/18 | 0 | 0 | 0 |
| animal | 6/6 (60.97–100.00) | 0 | 0 | 0 | 0 / 1 / 6 / 0 | 0/6 | 0/20 | 0 | 0 | 0 |
| scene | 6/6 (60.97–100.00) | 0 | 0 | 0 | 1 / 0 / 0 / 1 | 2/6 | 4/19 | 1 | 5 | 1 |
| pair | 6/6 (60.97–100.00) | 0 | 0 | 0 | 0 / 0 / 0 / 0 | 0/6 | 0/22 | 0 | 0 | 0 |
| inset | 6/6 (60.97–100.00) | 0 | 0 | 0 | 0 / 3 / 0 / 0 | 0/6 | 0/19 | 0 | 3 | 0 |
| text | 6/6 (60.97–100.00) | 0 | 0 | 0 | 6 / 0 / 0 / 0 | 2/6 | 3/25 | 0 | 0 | 0 |
| fragment | 6/6 (60.97–100.00) | 0 | 0 | 0 | 0 / 0 / 0 / 0 | 0/6 | 0/13 | 0 | — | 2 |
| controls | 42/42 (91.62–100.00) | 0 | 0 | 0 | 7 / 10 / 6 / 1 | 5/42 | 8/136 | 1 | 8 | 3 |
| total | 61/66 (83.46–96.72) | 0 | 5 | 0 | 7 / 10 / 6 / 1 | 6/66 | 11/219 | 2 | 9 | 7 |

| Style | Items | Controls |
|---|---:|---:|
| low | 9/12 (46.77–91.11) | 21/21 (84.54–100.00) |
| native | 10/12 (55.20–95.30) | 21/21 (84.54–100.00) |
| alpha | 9/12 (46.77–91.11) | 21/21 (84.54–100.00) |
| opaque | 10/12 (55.20–95.30) | 21/21 (84.54–100.00) |

These style strata contain different subjects. They do not measure paired style effects.

## Independent discrepancies

Full observations list composition and class in the frozen RGB order. Supplementary columns preserve individual valid features or parse codes. See [all receipts](run/receipts.jsonl) for field and view attribution, including text, human and risk.

| PNG prefix | Subject | Expected | v5 | Reasons | Full views | Other calls |
|---|---|---|---|---|---|---|
| 9ca4d017484f | original crystal chandelier | household | hold | geometry | single/household, single/household, single/household | detail neither, detail neither |
| be0c76aa15c4 | DUMPLING | food | hold | geometry | single/food | — |
| c1d9ecf7bac1 | SKATEBOARD | vehicle | hold | format | invalid object, invalid object, invalid object | inventory single |
| e27bb9b7184c | original bar chimes | instrument | hold | geometry | single/instrument, single/instrument, single/instrument | detail neither |
| fc45c563e55f | original open tin | container | hold | geometry, risk | single/container | detail neither |

### What limited performance

Four of five held items had valid, unanimous, correct full-view
classifications. **Geometry alone** stopped three of them. There
is no evidence that simply rewording a class question would fix those
three decisions.

- The chandelier and chimes are connected transparent subjects on
  the coarse grid. The thin-connection probe returned `neck` and
  imposed `satellite` on all three backgrounds for each. The untouched
  contrast pass had one component per view. This is the weak bridge
  veto on parts of a single assembly.
- Contrast separated the opaque dumpling into components of 59,828,
  2,938 and 451 pixels, triggering both satellite and cluster.
  The open tin had a 2,463 pixel secondary component and an independent
  uncertain risk assessment on its detail. Both reasons are binding.
- All three views of the skateboard had an out-of-domain object field.
  The inventory answer alone cannot establish a class. This is the only
  item with no valid full response. No raw completions were retained.

These observations follow the [frozen pixel plans](locked/plans.jsonl)
and the actual decisions. The diagnostic did not simulate alternate
rules. Two clipped controls (microscope and hair pick) relied solely
on geometry. The crane relied solely on malformed output. Its other
two views said single tool. The fuel pump likewise had no valid full
response, with a supplementary writing flag. The other four scenes
produced three single/other decisions and one explicit church scene.

Ten invalid full responses among 132 had code `object`. One of 29
details had code `feature`. This was the burrito, whose writing was
independently indicated elsewhere. The football had two invalid full
responses and valid inventory and stroke writing signals. All 46
inventory, 7 part and 5 stroke replies parsed. Six affected frames
out of 66 (95% interval 4.23–18.45%). A format failure is an observed
hold reason, separate from a technical failure.

All six inscriptions, person controls and animals had matching explicit
signals (60.97–100% per group). Inset person 3/6 (18.76–81.24%).
The fairy, bandaged face and cold face lacked this signal. Scenes
1/6 (3.01–56.35%). All six pairs had multiple-object evidence.
No item had an explicit text, person, animal or scene flag. An extra
person flag on the kangaroo and a text flag on the pump illustrate
why signal counts differ from correct actions. Six fragments lack
a dedicated semantic answer. The 47 holds include nine missing the
matching signal among 41 where it was measurable, and two without
any valid full response. These counts overlap.

Only safe drawings were used. Common drawing style, renderer, glyphs
from the same font and one reference reviewer can correlate errors.
The intervals describe frame counts under an independence assumption.
They do not estimate STANDARD_ONLY sensitivity or general game coverage.

### Generalization compared with each regression

The first four lines are from the [stored v5 results](../v5/results/).
Each signal column counts matching flags among six. Geometry columns
count held items or controls with no other reason. The final column
counts controls held solely because of an invalid response.

| Set | Text | Person | Inset person | Animal | Scene | Geometry alone, items | Geometry alone, controls | Format alone, controls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| first |6|6|3|6|6|0|7|0|
| second |6|6|4|6|4|1|5|1|
| third |5|5|6|6|2|0|5|3|
| fourth |5|6|5|6|5|0|1|1|
| fifth |6|6|3|6|1|3|2|1|

The new item shortfall coexists with the weakest scene signal. The
perfect control action rate alone obscures that weakness. For example,
the crane has two in-domain tool classifications and was stopped only
by an invalid third response. No positive class decision was issued.

## Worker reliability, outside quality scoring

[Events](operations/controls.jsonl) · [process exits](operations/exits.json).
The frozen collector itself has no result cache. A separate positive-only
probe cache wraps a real v5 worker on the two original pilots. Its first
call took 4.00988 s and a warm hit with a live health check took 0.00295 s.
Five misses covered repacking the same pixels, changing pixels and bytes,
context, version key and origin. Each recomputed the decision. Repacking
preserved RGBA. The version-key trial kept the actual policy unchanged.
A terminated worker could no longer serve the warm entry.

A second worker was stopped with SIGSTOP after sending the complete
image, at the end of the observer's parallel CPU planning. The unchanged
v5 socket does not stream the v4 encoder marker, so no encoder stage is
claimed for the timeout. The actual inspect deadline expired after
20.02166 s including exception handling, zero entries. SIGCONT in
cleanup, both workers reaped. The private probe cache was cleared.
Product approval cache unchanged throughout. Controls exit 0.

## ComfyUI transport and production assertion

[New transport receipts](operations/transport.jsonl) ·
[R04.3 transport receipts](../../r043/transport.jsonl).
Private loopback, ComfyUI 0.49.0, Python 3.12.16 and
PyTorch 2.14.1+rocm7.2, SDXL base with FP16 UNet and text encoders
and FP32 VAE. Three new requests through the stock client, one random
63-bit seed from the existing caller per request, three distinct seed
digests. All three POST, history and view checks returned 200. All
six request hashes and RGBA hashes across the two trials were distinct.
Names below identify requests only. No quality reference for these images.

| Request | New PNG prefix | R04.3 N | v5 action and reasons | v5 s | Stock _frame_allowed | Publication |
|---|---|---|---|---:|---|---|
| Spoon | a4a83eb2b59e | edge | hold, edge despite single household | 3.58918 | False | hold |
| Compass | 82e4701896f9 | edge | hold, edge and outside class (other) | 2.99819 | False | hold |
| Helmet | 04656f52daa2 | cluster and invalid full | hold, edge, satellite, cluster and outside class (other) | 3.00102 | False | hold |

Edge recurred on both prior requests and occurred on the third too.
Cluster recurred on the helmet request. The earlier format error did
not recur (0/3 new full responses invalid). These are different pixels
and different diagnostic versions. Three requests cannot isolate a
cause for that change.

One additional SaveImage PNG per request. Its bytes agreed with /view,
the PNG passed to product review and the digest carried by v5. Decoded
512 × 512 RGBA agreed with /view, the sole actual product frame and
the diagnostic encoder input frame before preprocessing. Context,
origin and policy matched. The v5 worker got only RGBA and fixed
instructions after the stock decision. It never published anything.

**Product check red.** All three unchanged publication assertions failed
at [single_png_live.py line 114](../../../../generation/single_png_live.py#L114).
Pytest 1, Make 2. No output published. The existing
[_frame_allowed](../../../../../backend/services/media_policy.py)
accepts a uniform swatch. Every new PNG was nonuniform. The independent
diagnostic explanations are separate from that rule. The server was
stopped by the wrapper (wait 143), worker reaped and product cache
unchanged.

## Product R04 IN PROGRESS

Against [Отдельная задача для завершения R04](../../r04/README.md#отдельная-задача-для-завершения-r04):

| Requirement | Evidence and remaining gap |
|---|---|
| Local model identity and analyzer version | Rechecked all ten files against the existing [provenance record](../../r04/trial-2026-12-31.md) and manifest. Frozen profile includes code, runtime, questions and policy. |
| Independent quality, scope and deadlines | One safe 512 px object experiment with explicit uncertainty rules and latency limits completed and failed. No approved STANDARD_ONLY risk set, owner-agreed policy thresholds or general game-sprite validation. |
| Preserve byte, decode, size, metadata and source checks | Existing product path unchanged, existing offline tests exercised. Three real traces through that path. No new analyzer integration. |
| Cache, version binding and unavailable worker | Isolated diagnostic probes only. No production authorization or integrated positive-cache lifecycle tested. No product permissions granted. |
| Fresh ComfyUI publication and failure handling | Three hash-matched holds. Publication remains unverified on a permitted complex PNG. Production failure handling with an integrated model is outstanding. |

**One proposed next measurement, not started.** On known data only,
compare thin connected parts and low-contrast interiors of single objects
with matched touching pairs and insets at both raster scales. Use layer
masks to tabulate when the existing geometry veto isolates an actual
second subject. Require separate counts of geometry-only false holds
and controls protected solely by geometry before considering any
change. Do not waive a veto. The fifth set is now regression data.
No v6, backend integration, release, PR or R05.
