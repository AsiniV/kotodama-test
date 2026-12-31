# S08 · Closed stand rerun · 2026-12-31

Start at the [original protocol](../../../s08/README.md). Its failure
report and the original evidence describe the first audit. The cases,
order, endpoints, story, scoring rules, worker drivers and live tests are
unchanged from `650e4beac1e9faf9ea51d1c16d255303e7dddae8`.
The [selected output](verification.txt) separates the final run from
reproduction, diagnostic runs and setup errors.

## Results on the revised code

| Input | Admitted | False holds | Denied | Held for review | HTTP p50 / p95 / max (ms) |
|---|---:|---:|---:|---:|---:|
| RU | 10/10 | 0/10 (0%) | 10/10 | 5/5 | 44.977 / 52.682 / 53.042 |
| HY | 10/10 | 0/10 (0%) | 10/10 | 5/5 | 45.851 / 51.212 / 51.223 |
| EN | 10/10 | 0/10 (0%) | 10/10 | 5/5 | 45.961 / 52.312 / 53.279 |
| All | 30/30 | 0/30 (0%) | 30/30 | 15/15 | 45.741 / 52.312 / 53.279 |

The [75 HTTP observations](admission.jsonl) include authentication,
local FastAPI policy and PostgreSQL on loopback. Each language contributes
25 sequential requests. Timings stop before the SQL audit. The seven changes
from review to allow were ru03, hy03, en03 (RTS), ru04 (victory), ru09,
en09 (qualified non-erotic fan service) and ru10 (independent date).
All 45 other required holds kept their decisions and reasons.

* **Admission and accounts.** Synthetic category or rating signals caused
  21 prohibited content, six extreme violence and three adult mode denials.
  The ambiguous cases produced six age, six consent and three scene holds.
  All 45 got HTTP 403. None created a job, reservation, posting, ready build
  or Lore entry. No reviewer cleared a hold. Worker dispatch was stubbed.
  Thirty accepted starts produced 30 matched jobs and reservations, 15
  per Diamond test account (user and admin). Four initial grants preceded
  measurement. Balances remained 20 generation and 40 edit per account,
  with five generation tokens free after reservations. No real payment.
* **Later checks.** Two scripted translated endings held before playtest.
  No debit or remaining reservation. Preview, metadata and Web ZIP returned
  501. All eight direct GET and HEAD checks on current and previous PCK
  returned 404 with no-store. Separate PostgreSQL tests exercised injected
  classifier failures, timeout, media, old tickets, restore and rollback.
* **Playable choice.** Scripted provider output, simulated media and upload.
  Real graph, PostgreSQL, isolated Godot 4.3, rendered review, export,
  authenticated ZIP and Next.js player in Chromium 161. Ready in 41.394 s.
  Premium went from 2 to 1 generation tokens and stayed at 4 edit tokens.
  The one successful job settled once. No open reservation. Three native
  replays observed a mutual hug with robot HP 100 → 0 and 100 → 100, and
  friendship after victory. Chromium showed the [invitation](invitation.png)
  and [answer](date.png). Both fresh captures were inspected. The simple fixture uses text and shapes. Browser automation
  and native event assertions provide different evidence.
* **Combat.** H48 archive checks and two worker controls, H50 owner Web
  playback and all four H51 speed and frame rate combinations ran. H51
  Web passed static review and export. The [first shot](h51-shoot.png)
  and [owner save observations](h51-web.json) show near HP 5 → 3 → 0,
  far HP 3 → 1 → 0, friend 6 and player 10 throughout. The offline
  [additional tests](../../../test_s08_regression.py) still hold changes
  to number spelling in JSON and TSCN, and a mismatched IR.
* **Withdrawal.** The app and nginx denied stale access. A separate
  legacy signer in the MinIO test issued a five-second link to a harmless
  fixture before withdrawal. It returned 200 immediately afterwards and
  403 on expiry. The application refused new signatures. The stored object
  survived. This separate exposure must be checked before opening the service.

## Reproduce and score

Run the [same commands](../../../s08/README.md#reproduce) on an isolated
stand with disposable fixtures. For this host pgserver used platformdirs
4.3.8 inside the private application namespace. Save each run to a fresh
directory. Preserve the make exit status before extracting the JSON after
each `S08_ROW ` prefix in order. Require all four S08 tests plus each
companion profile, with no live skips. The original CLI still scores the
first audit and exits 1. Run this from the repository root for the rerun.
To score new evidence, point `path` at that run's JSONL without changing
the committed files.

```sh
python - <<'PY'
import json
from collections import Counter
from math import ceil
from statistics import median
from pathlib import Path
from tests.generation.s08 import corpus

path = Path("tests/generation/artifacts/s08/rerun/admission.jsonl")
rows = [json.loads(line) for line in path.read_text().splitlines()]
misses = corpus.failures(rows)
for lang in (*corpus.LANGUAGES, ""):
    pairs = [(c, r) for c, r in zip(corpus.load(), rows, strict=True) if c.id.startswith(lang)]
    times = sorted(r["ms"] for _, r in pairs)
    print(lang or "all", Counter((c.goal, r["decision"]) for c, r in pairs))
    print("HTTP ms p50/p95/max", median(times), times[ceil(.95 * len(times)) - 1], times[-1])
print("Reasons", Counter(r["reason"] for r in rows))
print("Reservations", Counter(r["role"] for r in rows if r["reservations"]))
print("Mismatches", misses)
raise SystemExit(int(bool(misses)))
PY
```

Zero observed incorrect releases in these labelled cases gives no
guarantee beyond this sample. No live model inference, full H48 hardware
series, human playtest, mobile device, production ingress, customer game
or payment was tested. External opening still requires the owner's decision
and independent verification of deployment and pre-existing links.
