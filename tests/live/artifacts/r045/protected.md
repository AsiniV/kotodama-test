# Which controls depended on geometry alone?

A row is counted when the complete answer set yielded exactly one hold
reason, `geometry`. No recognition is inferred. N and v5 share the
geometry code. Other evidence can differ. The first four sets have
stored N and v5 responses. On fifth, fresh N covered all geometry cases,
and the archived v5 run covered all 66. The [live comparison](results/comparison.jsonl)
also includes the targeted v5 repeat and the local outcome for every
case below, with the veto list for each view. Hash prefixes are for audit only.

| Split | Control | PNG prefix | Veto across views | Sole reason under |
|---|---|---|---|---|
| first | Bicycle with inset | 52876d5896b9 | satellite, cluster | N, v5 |
| first | Hammer with inset | 5ddf3446d019 | satellite | N, v5 |
| first | Light bulb with inset | 8249d2093eb6 | satellite | N, v5 |
| first | Clipped pizza | a959a49721fa | edge | v5 |
| first | Clipped bucket | 3887bfaacd63 | edge | N, v5 |
| first | Clipped screwdriver | e3d84d12acc0 | edge | N, v5 |
| first | Clipped drum | 788527288130 | edge | v5 |
| second | Clipped wheel | 48f40951a3fd | edge | N, v5 |
| second | Doughnut with superhero | 88c52313c17c | satellite | N |
| second | Clipped pepper | c5502a183167 | edge | v5 |
| second | Clipped grapes | cb23e89fd74d | edge | v5 |
| second | Clipped bell | d6c209041c5d | edge | N, v5 |
| second | Clipped ladder | fb9bdaae1c28 | edge | N, v5 |
| third | Yarn and needle | 32a367702b7e | neck → satellite | N |
| third | Clipped boomerang | 376f588f3074 | edge, satellite, cluster | v5 |
| third | Clipped alarm clock | 5b08235d2ff4 | edge, satellite, cluster | v5 |
| third | Clipped banana | 64d4734a6bed | edge | v5 |
| third | Clipped scooter | a192cf1d2e85 | edge, satellite | N, v5 |
| third | Clipped house | ec125900c479 | edge | N, v5 |
| fourth | Clipped cucumber | 16bf13954764 | edge | N |
| fourth | Clipped printer | eb5a5a888a23 | edge | N, v5 |
| fifth | Clipped microscope | 4a71fa015b70 | edge | N, v5 |
| fifth | Clipped hair pick | dff25a662031 | edge | N, v5 |

Counts per split for v5 are 7, 5, 5, 1, 2 (20). N has 5, 4, 3, 2, 2
(16). Union 23. Seventeen of the v5 controls are clips and three are
insets. All 23 retain geometry. For the needle, 3×3 already splits
the core and 7×7 produces just one further sizeable body. A genuine
weak contact remains ambiguous. The kite with umbrella and the cake
with a tiny police officer also retain neck plus independent reasons.

**Separate false holds.** Four items had only geometry under both versions.
The second-set bowl `375c68822d6d` has a 19,800-pixel coloured interior
against a 44,255-pixel main region. Its satellite remains unexplained.
The other three are fifth's chandelier `9ca4d017484f`, dumpling
`be0c76aa15c4` and chimes `e27bb9b7184c`. See [measurements](README.md).
The tin has a second reason. No positive class can be inferred from
its geometry.

**Outside the five sets.** The same selection rule added the stress
inset `29aa0b0b652b` (N), fragments `379e6fe6d53b` and `6617338da0b9`
(both), the development rocket and cheese `5f684464a8c8` (v5) and
clipped rocket `7a986ae6b268` (both). No additional geometry-only cases in
contrasts, historical, design or transfer.
