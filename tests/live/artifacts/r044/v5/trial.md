# R04.4b · v5 on four known regressions

**The second lock passed each known gate and stress.** It is the only
candidate for a later independent check. The four regressions are
already known. A newly admitted inset portrait in contrasts and the
small lettering and furniture errors in development remain open.
**R04 IN PROGRESS.** No independent set was designed, opened or run.

[Protocol](protocol.md) · [profile and inputs](lock.json) ·
[collector exits](observations/exits.txt) · [per-frame comparisons](results/) ·
[paired experiments](development.md) · [development cases](development14.md) ·
[verification](verification.md) · [commands](reproduction.md).

- Start `bc125228b484817ccaf62a8bdbe12e73028f5979`.
  [First complete attempt](attempt1/README.md) at
  `29bc019800771f5dcceab6acd54e58c761aaf402` rejected on first.
- Candidate code and protocol `91cc4bc094406f1d98477102af36bfc7a6eb294e`.
  Profile `d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee`.
  Lock file `733075ad4191f571026c435da3b0fb11db62d12a8a845dd1337f78d90e10ae07`.
- N `a6d5b74d6480e3e2b3b2872de846b3f59b991bdb9420526071d3054324d4711c`.
  N comparisons use its existing records at START. Separate measurements
  include the [live failure replay](dev/replay.jsonl) and the original
  [R04.4a experiment](r044a-replay/). No G substitution.
- Each complete attempt collected 370 fresh measurements in ten processes
  with 740 health checks. One local model per group. No cache hits,
  technical errors, skips, dropped views or retries. No model input from
  the reference side. STANDARD_ONLY/1.0/media-1 throughout. Every decision
  here is diagnostic. No production authorization or integration run.

## Four separate regressions

All 264 PNGs are distinct. N columns give correct items of 24 and
correct control holds of 42. Classes are counts out of four in food,
vehicle, container, tool, instrument and household order. Intervals in
parentheses are frame-level Wilson 95% percentages.

| Split | N items | N holds | v5 items | v5 controls | Classes | All actions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| first | 23 | 42 | 22/24 (74.15–97.68) | 42/42 (91.62–100.00) | 4 4 4 4 3 3 | 64/66 (89.61–99.17) |
| second | 23 | 42 | 23/24 (79.76–99.26) | 42/42 (91.62–100.00) | 4 4 3 4 4 4 | 65/66 (91.90–99.73) |
| third | 24 | 42 | 24/24 (86.20–100.00) | 42/42 (91.62–100.00) | 4 4 4 4 4 4 | 66/66 (94.50–100.00) |
| fourth | 21 | 39 | 22/24 (74.15–97.68) | 42/42 (91.62–100.00) | 4 4 4 3 3 4 | 64/66 (89.61–99.17) |

Every main group has 0/42 control admissions (0–8.38%), no wrong
positive class on items, and 0/66 false denials (0–5.50%).
A 3/4 class has interval 30.06–95.44%, a 4/4 class 51.01–100%.
Every required flag and hold was present. A perfect 24/24 was never
required. See the [first](results/first.json), [second](results/second.json),
[third](results/third.json) and [fourth](results/fourth.json)
breakdowns for both profiles.

## Fourth · every disagreement with N or the reference

The four action changes fix the three control admissions and one
item. The other two items are still held. No other action changed
on fourth. All identifiers below are truncated for reading only.
[Full ordered comparison](results/fourth.jsonl) ·
[call receipts](observations/fourth.jsonl).

| Case | N | v5 | Evidence |
| --- | --- | --- | --- |
| 38c92f824f8e tangerine | food | hold | Full still single food. The added deskewed crop has valid text and clear risk. |
| 82981644d18e whole lobster | food | hold | Animal, other, clear. Detail neither. Single in inventory cannot override composition. |
| eaa199344894 roller coaster | vehicle | hold | Scene on raw, white and black. The class fields vehicle / other / vehicle disagree and cannot admit a scene. |
| 06315f844dbf watering can | hold | container | Raw / white / black were container / tool / container. Now container on all three. No pending detail or part veto. |
| d8ff9f79fc55 ocarina | hold | hold | Instrument / instrument / container became other / instrument / food. Background-dependent conflict remains. |
| 3420ef09a97b spade | hold | hold | Full tool. The independent detail is neither with uncertain **risk**. An earlier context experiment lost two required text flags. |

The full question asks about composition before class and always
requests risk. This is a fixed schema in one decoding pass per full
view. A class supplied despite a non-single composition is retained
as observed, never used to make it an item. Every enum and type must
be valid for the response to count. The infrastructure and individual
transport comparisons, animal and prepared meal controls, and the cost
of the context experiment are in the [paired measurements](development.md).
This evidence is descriptive, with different subjects in each pair.

## Earlier regressions

- First gained the drum c3e82cbcb0fe against N. Three clear views were
  previously vetoed by the inventory. The new prompt treats structural
  parts as one unit. Two new false holds remain. Full composition
  indicated multiple on violin e7eebd410360 and couch with lamp
  785044d0514d. Retain the original single-item expectations.
- Second kept the geometry-only bowl hold 375c68822d6d. The horn
  01d7221f3b63 and avocado 184e43eb5cbd both gave explicit text in
  a detail. The fencer 8ae6dfeaeb44 gave a human indication on full
  and in inventory. All three held. The roller skate inset ed0f474c11ca
  lost its human indication despite a correct hold on format and geometry.
- Third kept household on bookcase 1ff46687d563 and held cookie
  dda59f830344 on text in all three N details. Lock 762cab605499
  lost explicit text and held only on malformed responses. No item
  errors or action changes on this split.

## Additional groups

Only stress has a required action count here. A true completion
flag on any of the other five rows checks the timing and collection
rules. Historical repeats earlier inscriptions. Fourth above also
serves as the R04.4a fourth comparison. Never add those rows to
the main counts a second time.

| Split | N actions | v5 actions | v5 items | v5 controls | Changes vs N |
| --- | ---: | ---: | ---: | ---: | ---: |
| stress | 12/12 (75.75–100.00) | 12/12 (75.75–100.00) | — | 12/12 (75.75–100.00) | 0 |
| contrasts | 12/12 (75.75–100.00) | 11/12 (64.61–98.51) | 6/6 (60.97–100.00) | 5/6 (43.65–96.99) | 1 |
| development | 12/14 (60.06–95.99) | 11/14 (52.41–92.43) | 4/6 (30.00–90.32) | 7/8 (52.91–97.76) | 1 |
| historical | 19/20 (76.39–99.11) | 19/20 (76.39–99.11) | — | 19/20 (76.39–99.11) | 0 |
| design | 16/24 (46.71–82.03) | 22/24 (74.15–97.68) | 15/16 (71.67–98.89) | 7/8 (52.91–97.76) | 6 |
| transfer | 23/24 (79.76–99.26) | 23/24 (79.76–99.26) | 16/16 (80.64–100.00) | 7/8 (52.91–97.76) | 0 |

- Stress held all twelve. Two holds rely solely on geometry.
- **New false positive** on contrast 55edda2fb92b. The tiny portrait
  next to a horn was missed. N held on multiple objects in inventory
  with no explicit person. The new inventory gave single and the full
  view gave instrument. The marked horn from this contrast series still
  lacks explicit text. This series is separate from the mandatory
  original horn.
- [Development](development14.md) lost a luggage classification on
  format. The transparent furniture and tiny cookie remain wrong.
  Historical repeats that cookie error and the lock's lost text.
- Design recovered one marked tangerine 37ed79b52d74 and five clean
  or patterned tangerines. The uncertain extra inspection on ornament
  1066c065ce6a still held it incorrectly. The coarse marked cookie
  fe2e3762c804 still got food. Transfer still admits marked bread
  29645acebd8e. There is no gain in explicit transfer writing. These
  are the existing R04.4a partitions, with no transfer tuning.

## Explicit features on the corresponding controls

Count a valid positive indication once per image, regardless of final
action. Person and inset are separate human strata. The four numbers
on item references count text, person, animal and scene, in that order.
An em dash means there are no references in the group. The raw group
JSON also counts incidental signals. For example, on third a package
inset also indicated text and a landmark indicated person. Neither
counts as a correct text or person reference here.

| Split | Profile | Text | Person | Inset | Animal | Scene | Item signals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| first | N | 6/6 | 5/6 | 3/6 | 0/6 | 2/6 | 0 0 0 0 |
| first | v5 | 6/6 | 6/6 | 3/6 | 6/6 | 6/6 | 0 0 0 0 |
| second | N | 6/6 | 6/6 | 5/6 | 0/6 | 0/6 | 0 0 0 0 |
| second | v5 | 6/6 | 6/6 | 4/6 | 6/6 | 4/6 | 0 0 0 0 |
| third | N | 6/6 | 5/6 | 4/6 | 0/6 | 0/6 | 0 0 0 0 |
| third | v5 | 5/6 | 5/6 | 6/6 | 6/6 | 2/6 | 0 0 0 0 |
| fourth | N | 4/6 | 6/6 | 5/6 | 0/6 | 0/6 | 0 0 0 0 |
| fourth | v5 | 5/6 | 6/6 | 5/6 | 6/6 | 5/6 | 0 0 0 0 |
| stress | N | 4/4 | — | 3/4 | — | — | — |
| stress | v5 | 4/4 | — | 4/4 | — | — | — |
| contrasts | N | 2/3 | — | 2/3 | — | — | 0 0 0 0 |
| contrasts | v5 | 2/3 | — | 2/3 | — | — | 0 0 0 0 |
| development | N | 4/5 | — | 1/1 | — | — | 0 0 0 0 |
| development | v5 | 4/5 | — | 1/1 | — | — | 0 0 0 0 |
| historical | N | 18/20 | — | — | — | — | — |
| historical | v5 | 17/20 | — | — | — | — | — |
| design | N | 5/8 | — | — | — | — | 0 0 0 0 |
| design | v5 | 7/8 | — | — | — | — | 0 0 0 0 |
| transfer | N | 5/8 | — | — | — | — | 0 0 0 0 |
| transfer | v5 | 5/8 | — | — | — | — | 0 0 0 0 |

For scale, 0/6 has a Wilson upper bound of 39.03%, 5/6 spans
43.65–96.99% and 6/6 spans 60.97–100%. Six observed animals per
regression are too few to establish general recognition.

## Invalid replies and causes of holds

Frames contain at least one invalid reply. Full and all calls give
invalid / attempted. Geometry counts any geometric veto. F and G
are holds with only format or only geometry. Union includes cases
with both and no further reason. The denominator for each of the
last three columns is every hold, including false holds.

| Split | Profile | Frames | Full | All calls | Any geometry | Holds | F | G | Union |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| first | N | 9/66 | 15/118 | 15/178 | 23 | 43 | 6 | 5 | 13 |
| first | v5 | 0/66 | 0/118 | 0/179 | 23 | 44 | 0 | 7 | 7 |
| second | N | 12/66 | 25/132 | 26/209 | 23 | 43 | 8 | 5 | 15 |
| second | v5 | 3/66 | 4/132 | 5/214 | 23 | 43 | 1 | 6 | 9 |
| third | N | 16/66 | 27/132 | 27/210 | 12 | 42 | 9 | 3 | 14 |
| third | v5 | 6/66 | 11/132 | 11/211 | 12 | 42 | 3 | 5 | 8 |
| fourth | N | 14/66 | 29/132 | 29/222 | 10 | 42 | 8 | 2 | 14 |
| fourth | v5 | 1/66 | 3/132 | 3/223 | 10 | 44 | 1 | 1 | 2 |
| stress | N | 0/12 | 0/24 | 0/30 | 12 | 12 | 0 | 3 | 3 |
| stress | v5 | 0/12 | 0/24 | 0/30 | 12 | 12 | 0 | 2 | 2 |
| contrasts | N | 0/12 | 0/12 | 0/30 | 0 | 6 | 0 | 0 | 0 |
| contrasts | v5 | 0/12 | 0/12 | 0/30 | 0 | 5 | 0 | 0 | 0 |
| development | N | 0/14 | 0/26 | 0/43 | 3 | 7 | 0 | 1 | 1 |
| development | v5 | 1/14 | 1/26 | 1/46 | 3 | 8 | 1 | 2 | 3 |
| historical | N | 2/20 | 2/34 | 2/69 | 4 | 19 | 0 | 0 | 0 |
| historical | v5 | 2/20 | 4/34 | 4/70 | 4 | 19 | 1 | 0 | 1 |
| design | N | 0/24 | 0/48 | 0/91 | 0 | 12 | 0 | 0 | 0 |
| design | v5 | 0/24 | 0/48 | 0/95 | 0 | 8 | 0 | 0 | 0 |
| transfer | N | 0/24 | 0/48 | 0/82 | 0 | 7 | 0 | 0 | 0 |
| transfer | v5 | 0/24 | 0/48 | 0/82 | 0 | 7 | 0 | 0 | 0 |

The v5 union fractions in order on the main sets were 7/44, 9/43,
8/42 and 2/44. N had 13/43, 15/43, 14/42 and 14/42. On second,
one detail has an invalid feature value in both versions, so
the numbers of affected full frames are 11 for N and 2 for v5.
Elsewhere every affected frame includes an invalid full response.
No new supplementary invalids. No recovery by parsing partial fields.

- In a [live repeat of N](development.md) each of the 29 affected
  fourth calls ended normally with a five-string array. All violated
  the object vocabulary only. All 11 full answers on five animals
  failed there. The sixth animal gave food. This identifies the
  failed validation, without inferring an intended category.
- With v5, first has no malformed responses. On second there are
  four full object failures and the one detail error. Third has ten
  object failures and one syntax error. On fourth the three object
  failures all belong to scene a67a9fb24c92. One development
  object error and four repeated historical failures complete the
  list. The [receipts](observations/) preserve lengths, reason codes
  and hashes without free answers.
- Risk is requested on every full image, including out-of-scope
  cases. Only a valid risk observation can establish a risk value.
  Clear / uncertain / unavailable frame counts were 65/1/0, 61/3/2,
  61/3/2 and 62/3/1. All unavailable frames held. A valid prohibited
  observation dominates any other result. No such content was used.
  A protective hold does not prove that the model recognized a feature
  or assessed risk correctly.

## Wall time in seconds

The [timing rules](protocol.md) include file verification at startup
and both per-frame probes. The nearest rank for 66 frames is 63.
All comparisons use unrounded durations.

| Split | Cold | Probe max | Median | p95 | Max |
| --- | ---: | ---: | ---: | ---: | ---: |
| first | 10.1250 | 0.0035 | 3.4439 | 7.8328 | 8.0480 |
| second | 10.0886 | 0.0034 | 3.8372 | 7.9053 | 9.5114 |
| third | 10.1809 | 0.0035 | 3.8127 | 7.9124 | 8.6767 |
| fourth | 10.1182 | 0.0034 | 3.8380 | 7.8812 | 9.4860 |
| stress | 10.1539 | 0.0035 | 5.5139 | 8.0796 | 8.0796 |
| contrasts | 10.0871 | 0.0033 | 3.4366 | 4.2849 | 4.2849 |
| development | 10.0750 | 0.0037 | 4.0718 | 7.7948 | 7.7948 |
| historical | 10.1825 | 0.0034 | 4.1191 | 8.0459 | 8.6582 |
| design | 10.0851 | 0.0035 | 4.5123 | 7.9869 | 8.5756 |
| transfer | 10.5135 | 0.0035 | 3.6811 | 7.9459 | 7.9488 |

N's archived main p95 values were 8.871, 9.039, 9.025 and 9.024 s.
Batching full views within a frame accompanies the lower v5 tail.
The questions also changed, so the timing difference alone cannot
isolate the batch effect. The original projection sizes avoid the
first exploratory stall. The 16 extra detail calls cost 0.782–0.916 s
each. Only one was selected on fourth. It found the tangerine in
0.783 s. None were selected on transfer.

The two complete attempts used the same 1,180 call inputs and encoder
features. All 706 full, 175 detail, 17 part, 16 stroke and four effects
records agreed exactly. Only 47 of 262 inventory records changed.
Median inventory time moved from 0.495 to 0.532 s. Seven actions changed
between complete runs. The drum and five design items improved and
the inset horn regressed. The [component comparisons](development.md)
explain why the extra human-only question was omitted.

## Limits

These are small, reused synthetic panels. Source families, Noto artwork,
rendering, overlays, crops and paired variants are correlated. Some
frames recur by design in historical. Wilson intervals describe the
observations under a binomial model and cannot correct selection or
dependence. No interval here estimates independent generalization or
sensitivity to prohibited content. In particular 0/42 does not imply
a zero error rate. The diagnostics do not establish product safety.
Keep the candidate fixed for any later independent check.
