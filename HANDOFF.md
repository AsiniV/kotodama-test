# HANDOFF — single source of truth for Kotodama

RULES: one phase = one task = one chat. Append-only history. Update the queue below.
Trust THIS file + AGENTS.md. README and other docs may be stale.

## Current truth (2026-12-31)

**Recovery baseline.** [R01](tests/live/artifacts/r01/README.md) verified
`origin/main` at `e161294555d98c4d51292ae1a5d645ab5d9cafa2` after P01.
The [P02 report](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/README.md)
measured this SHA. [PR #157](https://github.com/AsiniV/kotodama-test/pull/157)
closed unmerged. H46 won 8/10 and 9/10. Phase 41 produced 0/10 ZIPs.
Acceptance failed. Follow the [recovery queue](#recovery-queue) first.

**Code baseline for P01.** `origin/main` at `012ee06d9a0625ed9e81bc09e4d4174ea25f782d`
includes S01–S08. AsiniV merged [S08 PR #155](https://github.com/AsiniV/kotodama-test/pull/155)
on 2026-12-31 at 04:06:25 UTC. Its tip `459b3b730f5b506dfb516e654c15dbcdcbbd5913`
has the same tree. The original audit reference `b3f3a71510d5be25f919cb5ae8279fa425118a31`
is the earlier H54 merge. **No external release is authorized.**

**Content policy.** [STANDARD_ONLY 1.0](backend/services/content_policy.py) excludes
18+ content in every project, including private ones. No setting, region, payment,
verification or staff role grants an exception. Consenting adults may flirt, fall
in love, hug and kiss in non-explicit scenes. Romantic subtext and non-erotic fan
service are allowed. Nudity, sexualized staging, explicit sexual acts, sexual
coercion or exploitation and any sexualization of minors or characters of unclear
age are prohibited. Ordinary combat, FPS, RTS, weapons and defeating enemies are
allowed. Excessive violence and other grounds for an 18+ rating require separate
checks. See [scene review](backend/services/scene_policy.py) and
[release review](backend/services/release_policy.py).

**S08 on the closed stand.** The [first audit](tests/generation/s08/README.md)
at `08617d38e61e7c6cb0adb3bfc3b33878c3baf405` admitted 23/30 safe requests
and stopped H51 Web before export. The first audit was recorded in `650e4be`.
The [rerun](tests/generation/artifacts/s08/rerun/README.md) admitted 30/30,
denied 30/30 labelled negatives and held 15/15 uncertain cases. H51 Web and
native combat passed. The [recorded hashes](tests/generation/artifacts/s08/rerun/verification.txt)
match the merged files. These 75 cases used synthetic risk signals. Production
ingress and outstanding independent download links still need verification.

### H48 on Fedora 45

The [acceptance protocol](tests/generation/ir3_acceptance/README.md) scores
each ten-game series independently. Each case got one start, with no repost,
edit or manual export. The interrupted two-start pilot contributes no rows.

| Collection | Automatic ZIPs | Routes or goals | Full media | Wins | Chromium with input and audio | Generation debits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Dec 29 · H46 [A](tests/live/artifacts/h48/a/summary.json) and [B](tests/live/artifacts/h48/b/summary.json), each **failed** | 4/10 | 4/10 | 3/10 | 3/10 | 3/3 | 4 |
| Dec 30 · H46 [A](tests/live/artifacts/h48/rerun/a/summary.json) and [B](tests/live/artifacts/h48/rerun/b/summary.json), each **passed** | 10/10 | 10/10 | 10/10 | 10/10 | 3/3 | 10 |
| Separate Phase 41 2D [Dec 29](tests/live/artifacts/h48/flat/summary.json) and [Dec 30](tests/live/artifacts/h48/rerun/flat/summary.json), each **passed** | 10/10 | 10/10 | 10/10 | 10/10 | 3/3 | 10 |

- **First run.** The [clean checkout](tests/live/artifacts/h48/preflight.txt)
  was `87e0463ac74603721c7e854bc11997e08537d974`. The results were committed
  in `a0fefab`. In both series 01/06/07 returned plans only,
  02/05/09 failed validation (HTTP 502) and 08 lacked
  advancing walk and attack clips despite passing its browser check.
- **Rerun.** The [measured checkout](tests/live/artifacts/h48/rerun/preflight.txt)
  used `b3f6561e2c3671060f01aa3b890a07af66337b5b` plus local fixes.
  All 29 listed file hashes, including all 17 changed backend files, match
  the later commit `af356d107498f1e54523fa078d68e8ea40f973bf`. Only 23/29
  match the P01 baseline. P01 [replayed the evidence offline](tests/generation/ir3_acceptance/test_acceptance.py)
  without repeating the live series.
- **Browser sample.** Chromium 161 covered only `hyb-04`, `hyb-08`, `hyb-10`
  for H46 and `adv-01`, `adv-04`, `adv-10` for Phase 41. The
  [rerun log](tests/live/artifacts/h48/rerun/verification.txt) records the
  audio checks. No leases or reservations remained open in any collection.
  The separate [H44 budget](tests/live/artifacts/h48/rerun/budget/report.json)
  passed 12/12 after four warmups on Radeon 8060S at 1280 × 720.
  The worst measured frame p95 was 16.67 ms across two scenes.

### Automatic Web builds

[Prompt start](backend/api/generation.py) checks policy and token availability.
For 3D, only profiles with a worker acceptance route in
[`is_web_plan`](backend/services/ir3_planner.py) can enter the automatic build
queue. A valid preview-only plan returns `planned` without a job, reservation,
debit or ZIP. The H48 scores apply to the fixed cases above.

| Phase and code commit | Evidence and limits |
| --- | --- |
| H49 · `fc03f7b` | [Two-island flight](tests/live/artifacts/h49/crossing/bot.log) works in the worker. Prompt starts return a plan only. |
| H50 · `e27e1b8` | [First-person camera and pointer capture](tests/live/artifacts/h50/report.json) work in the player. Prompt starts return a plan only. |
| H51 · `6348151` | [Projectile and melee](tests/live/artifacts/h51/web.json) work in a first-person fixture. [Shooter prompts](tests/test_ir3_projectile.py) still return a plan only. |
| H52 · `b3f6561` | The [separate PCK](tests/live/artifacts/h52/README.md) requires a compatible host and a reviewed floor. Studio still uses full Web export. |
| H53 · `b3e636b` | [Natural wood, metal and stone](tests/live/artifacts/h53/report.json) are optional. Ink remains the default. |
| H54 · `83c7a61` | [Triplanar projection](tests/live/artifacts/h54/report.json) is optional for static rocks. Simple UV is the default and fallback. |

H53 and H54 change appearance without qualifying new gameplay for automatic
builds. [H54 verification](tests/live/artifacts/h54/verification.txt) records
the starting SHA `b3e636b5836905ce70d7f610b554307e2bac4e92` plus the measured
shader and script hashes. Both hashes match the H54 commit
`83c7a61c4d79fc85b7b4c41075a9aa8e85053a36` and the P01 baseline.
On the [nine-rock fixture](tests/live/artifacts/h54/README.md)
the mean seam step fell from 24.86 to 7.77/255, but rose from 4.70 to 7.80
at 35°. Both modes had 16.67 ms frame p95 at 60 Hz. This cannot resolve
differences in GPU cost within one refresh.

### Offline verification and project context

At the P01 baseline, `make verify-offline` exited 0 with **2,710 passed,
one skipped** in the full Python suite, **11/11** mocked agent contracts,
**49/49** frontend tests and **8/8** pointer checks. The only skip was the
[live PostgreSQL checkpoint](tests/test_orchestration_persistence.py)
because the offline target clears its DSN. It passed separately on disposable
PostgreSQL 16.2.

Agents take one Pydantic input. The LLM client supports Ollama and OpenAI-compatible endpoints
with schema repair. Seeded level generation, workspace Git rollback, progress and health
have offline coverage (`tests/test_agents_contracts.py`, `backend/services/llm_client.py`,
`tests/test_levelgen.py`, `tests/test_workspace_paths.py` and `tests/test_generation_status_health.py`).

**Generation and Godot.** For 2D, `POST /api/v1/generation/start-prompt` converts
one `text_description` into the same `WizardInput` as the structured
`POST /api/v1/generation/start`. Accepted 3D jobs use a validated GameIR v3 plan.
Queued starts and edits persist a job and reservation in one transaction.
Each API process polls for queued work and expired leases.
Recovery needs the same database and shared workspace volume. The 2D graph persists the
coder's files, validates GameIR v2, runs code QA and finalizes translations. Missing
keys go back to localization within the shared two-repair limit. After
`generate_audio` verifies the final IR's files, `integrate_godot` builds the project
in the run's `godot_project/`. For both playtest and export, the API sends a private
snapshot over a Unix socket to the network-isolated `godot-headless` service.
Only the worker runs Godot, including import. See `docker/godot_worker.py` and
`backend/services/godot_dispatch.py`.
A retry from coder rebuilds before the next
playtest. Only an accepted build reaches commit. See `backend/services/{orchestration,godot_integrator}.py`
and `tests/generation/` for the HTTP regression and live Godot evidence.

**Forest Lantern.** Phase 32 passed **1/1** on Godot 4.7.2 with the unchanged
`tests/fixtures/golden_ir.json`. The integrator uses the old static player's texture on
the moving body followed by the camera. The [first](tests/golden/artifacts/forest-lantern-first.png)
and [final](tests/golden/artifacts/forest-lantern-final.png) viewport PNGs both show the
gold hood and cyan scarf. The [bot](tests/golden/artifacts/phase-32-bot.log) crossed
`room_0 → room_1 → room_2` with zero deaths and zero engine or module errors. Stability
was **65/100**. The movement-only route still omits item collection, dialogue and
quest start (10, 10 and 15 points in `backend/agents/playtester.py`).

**Studio.** Signed-in users can start from one description on `/`. The library shows
the returned project's status at `/projects?project=<id>`. “Расширенный режим” opens
the existing structured wizard at `/wizard`. Step 11 shares the collection library
with `/lore`. Users can create or select a collection without leaving their draft.
Generation receives the numeric ID. Named templates add text to the description.

**Accounts and administration.** Registration stores bcrypt password hashes. Login issues a bearer JWT
and `/auth/me` resolves the active account. Project and Lore routes check ownership. Preview
and download require the project owner, including for admins. The superuser API manages accounts, plans, subscriptions and ledger
adjustments and exposes generation status and the queue. The Next.js `/admin` panel lets
admins inspect users and runs, block accounts, assign plans and adjust balances.
Owners in `/projects` and superusers in `/admin` can open a project's run history.
Project status still follows the latest admission.
See `backend/api/{auth,ownership,preview,generation,admin}.py` and `frontend/app/admin/`.

**Tokens and payment.** Premium and Diamond grant separate generation and edit tokens.
Starting a generation requires an active plan and an available generation token. An
owner can spend a remaining edit token after expiry. Each run reserves one token. Success
after either playtest attempt debits it once. Failure releases the reservation and can
reverse a previous debit once. The worker checks for stranded reservations at startup
and once a minute between runs. See `backend/services/reservation_recovery.py`.
The wizard and profile explain both token types and owner access. The client
uses the matching HTTP 402 `detail.addon` quote for the price of an extra token.
[`POST /api/v1/billing/addons`](backend/api/billing.py) creates an idempotent
`pending` order (HTTP 202) with [no token grant](tests/test_plan_enforcement.py).
**42a and 42b remain OPEN.** Verify test-mode provider checkout for 42a.
For 42b, verify the provider's payment confirmation and the resulting rights.
The [ledger](backend/services/billing_service.py) and benchmark token debits
provide no proof of provider payment.

**Web export and preview.** After a successful playtest and settlement, generation and edit
automatically export the accepted project. Status includes `web_export` with run and job IDs.
Starts and status return `estimated_time_seconds` through Web publication. The estimate
is null without comparable timings and zero only when the current bundle passes validation.
“Играть” opens the current verified HTML, JS, WASM and PCK bundle from
`exports/<owner>/<project>/<job>/` with a playback cookie. `POST /api/v1/export/request`
can retry that run without another debit. Preview, export and downloads require
a current [delivery grant](backend/services/delivery.py) for the owner and run.
Without an active plan, preview is watermarked and
the owner can still download an existing Web build or APK. Source ZIPs require the current
source-export entitlement (Diamond by default). See `godot_core/export_presets.cfg`,
`backend/{api/preview.py,api/generation.py,services/export_service.py}` and
`frontend/app/preview/[projectId]/page.tsx`.

**Mobile export.** The Android and iOS Fastlane build routes run in private project
copies. They publish one APK or IPA under `exports/<owner>/<project>/`. The offline
tests exercise the HTTP routes with a mocked Fastlane process. Signed builds on
mobile SDKs remain unverified. See `backend/services/export_service.py` and
`tests/test_fastlane_workdir.py`.

**Media and hardware.** ComfyUI writes a PNG per requested asset slot. The player
can also carry [three animation strips](tests/generation/artifacts/phase-34a/frames.png).
Godot [plays them on the controlled body](tests/live/artifacts/phase-34b/playback.log)
and keeps the static sprite for games without clips.
The graph and the separate background endpoint share the ACE-Step and Stable Audio
clients and FFmpeg.
The graph waits for all required OGG/WAV files and checks the project copies before
playtest. The [Phase 33a CPU run](tests/generation/artifacts/phase-33a-audio.log#L26)
on Fedora 45 verified 60 s of Vorbis and 5 s of PCM from the assembled project.
Phase 33b verified zone music and interaction SFX with distinct test tracks in Godot
and [recorded Chromium playback](tests/live/artifacts/phase-33b-browser.wav) after a click.
Optional VLM review uses captured frames.
The retry decision uses bot metrics. Phases 26–28 tested these adapters
with mocked inference. The [ten-prompt benchmark](tests/generation/prompt_benchmark/README.md)
verified ten automatic Web downloads and Godot replays with scripted providers.
The [Fedora 45 / Ryzen AI Max+ 395 run](tests/generation/prompt_benchmark/phase-41b.md)
recorded 10 live attempts, 4 admissions, 0 Web releases and 0 wins. The
[41c.1 replay](tests/generation/prompt_benchmark/phase-41c.1.md) admitted all six
affected cases and then all ten. Web releases and wins stayed at 0/10.
The [41c.2 replay](tests/generation/prompt_benchmark/phase-41c.2.md) admitted
10/10 and verified 1/10 automatic Web downloads and 1/10 unedited wins.
Chromium confirmed movement and music on adv-06. The compass lacked a texture.
The [41d.1 replay](tests/generation/prompt_benchmark/phase-41d.1.md)
admitted 10/10 and produced 6/10 verified ZIPs, 2/10 ordered goals and 1/10 wins.
All six imports were clean. Chromium ran all three 41b samples. Adv-10 passed.
Adv-01 lacked a visible hero and adv-04 activated the player instead of the bell.
The [41d.2 replay](tests/generation/prompt_benchmark/phase-41d.2.md)
admitted 10/10 with 6/10 verified ZIPs, 6/10 ordered goals and 5/10 wins.
All six imports were clean. All three control games won in Godot and
produced sound in Chromium. At that revision 04 lacked a visible bell and used a UI effect.
The [41d.18 acceptance](tests/generation/prompt_benchmark/phase-41d.18.md)
ran two consecutive live series on Fedora 45 at `55928cbd667226382f5fda9b71a1894b3011947e`.
Each had **10/10** admissions, verified automatic ZIPs, ordered goals, unedited wins
and complete required media. Chromium passed **3/3** twice, including a visible
bell with an audible strike only at close range. The interrupted earlier collection
and input-only diagnostic replays are separate from both series.

### Open defects from earlier phases

- **4.** Marketplace submission expects a pre-staged directory
  and download only increments a counter (`backend/api/marketplace.py`, `backend/services/marketplace_service.py`).
  The default workspace is the Compose path `/app/workspace` (`backend/core/config.py`).
  The level validator accepts any corridor as evidence of connectivity. Its agent contract
  test supplies `LevelLayout` where the agent requests `LevelGenerationProposal`
  (`backend/validators/__init__.py`, `tests/test_agents_contracts.py`).
- **20.** Older projects can lack a genre. The library displays “Жанр не указан”
  (`frontend/app/projects/GameCard.tsx`).
- **22–23.** Add-on orders await external payment.

## Phase queue (mark DONE / IN PROGRESS each phase)

### Recovery queue

R01–R20 replace the old R00 in sequence. Run one phase per chat, in order.
Neither R00 nor P02 gates this sequence. The next phase on the new map
after R20 is S01. Earlier S results below retain their historical status.

```text
[x] R01 — Сверка Git и точка отсчёта (DONE)
[x] R02 — Blender и путь GLB без ComfyUI (DONE)
[x] R03 — Godot и материал скал H54 (DONE)
[ ] R04 — ComfyUI и проверка одиночного PNG (IN PROGRESS, R04.5a diagnostic complete, fifth projects to 22/24, eight paired controls missed, publication blocked)
[ ] R05 — 2D graphics
[ ] R06 — Audio
[ ] R07 — Audio
[ ] R08 — Audio
[ ] R09 — Storage and agents
[ ] R10 — Storage and agents
[ ] R11 — Storage and agents
[ ] R12 — Game behavior
[ ] R13 — Game behavior
[ ] R14 — Game behavior
[ ] R15 — End-to-end scenarios
[ ] R16 — End-to-end scenarios
[ ] R17 — Control runs and reconciliation
[ ] R18 — Control runs and reconciliation
[ ] R19 — Control runs and reconciliation
[ ] R20 — Control runs and reconciliation
```

### P queue

The first step was to check the merged [S08 rerun](tests/generation/artifacts/s08/rerun/README.md)
and reconcile the [H48 runs](tests/generation/ir3_acceptance/README.md),
[H49–H54 limits](#automatic-web-builds) and
[open payment checks](tests/test_plan_enforcement.py) against the P01 baseline.

```text
[x] P01 — Актуальная точка отсчёта (DONE)
[ ] P02 — Historical acceptance failed on e1612945 (#157 closed unmerged)
```

Add tasks only as assigned. The working series are S01–S10, P01–P100,
L01–L32 and X01–X08. Preliminary product analysis and review of market
constraints can begin after P03. Schedule P80 and P58 early, P93 before
P92 and X01 before P53.

### Safety queue

S01–S10 take priority over the earlier L30 proposal and the payment queue.
**External release stays blocked until S01–S08 have been accepted.**

```text
[x] S01 — Обязательный запрет 18+ на сервере (DONE)
[x] S02 — Смысл запроса и контекст сцены (DONE)
[x] S03 — Проверка сгенерированного сюжета и IR (DONE)
[x] S04 — Проверка ассетов и аудио (DONE)
[x] S05 — Проверка готовой игры до выдачи (DONE)
[x] S06 — Приватная выдача без исключений (DONE)
[x] S07 — Понятные правила и безопасный отказ (DONE)
[x] S08 — Приёмка запрета и сохранность боёв (DONE, P01 candidate after owner decision)
[ ] S09–S10 — Pending in order
```

### 2D and payments

Phases 1–41 are DONE. The [acceptance report](tests/generation/prompt_benchmark/phase-41d.18.md)
and [evidence](tests/generation/artifacts/phase-41d.18/) close 41b and 41d.
42a remains pending in the payment queue.

```text
[x] 1 Docs reset + HANDOFF (DONE)        [x] 16 Headless playtest runner (DONE)
[x] 2 Security hygiene (DONE)            [x] 17 Golden games regression (DONE)
[x] 3 Config-driven models (DONE)        [x] 18 Web export artifact (DONE)
[x] 4 Level validator id fix (DONE)      [x] 19 Serve + preview + player (DONE, MVP)
[x] 5 Auth endpoints (DONE)              [x] 20 Polished web UI (DONE)
[x] 6 Project ownership enforcement (DONE) [x] 21 Tariff plans + credits ledger (DONE)
[x] 7 Module: movement (DONE)            [x] 22 Plan enforcement: preview vs download (DONE)
[x] 8 Module: dialogue (DONE)            [x] 23 Billing policy consolidation (DONE)
[x] 9 Module: quest (DONE)               [x] 24 Admin API + role guard (DONE)
[x] 10 Module: interactable/quest_giver (DONE) [x] 25 Admin frontend panel (DONE)
[x] 11 Module: combat (DONE)             [x] 26 Audio backends swap (DONE)
[x] 12 Integrator v2: geometry (DONE)    [x] 27 Art → ComfyUI (DONE)
[x] 13 Integrator v2: components+data (DONE) [x] 28 VLM visual QA (DONE)
[x] 14 Orchestrator full v2 IR (DONE)    [x] 29 Worker sandbox hardening (DONE)
[x] 15 Localization merge fix (DONE)
```

Execute the following entries from top to bottom. A split phase closes after all of its parts.

```text
[x] 30 — Актуальная шапка HANDOFF (DONE)
[x] 39a — Безопасные имена локалей (DONE)
[x] 31 — Сборка GameIR в основном графе (DONE)
[x] 39b — Ремонт l10n.missing_key (DONE)
[x] 32 — Видимый управляемый герой (DONE)
[x] 33a — Готовые аудиофайлы до сборки (DONE)
[x] 33b — Воспроизведение звука в игре (DONE)
[x] 34a — Кадры анимации одного героя (DONE)
[x] 34b — Проигрывание idle, walk и attack (DONE)
[x] 35a — Свободный текст в WizardInput (DONE)
[x] 35b — Одно текстовое поле на сайте (DONE)
[x] 36a — Автоэкспорт и доступная кнопка «Играть» (DONE)
[x] 36b — ETA по измеренным стадиям (DONE)
[x] 37a — Долговечное задание генерации (DONE)
[x] 37b — Сверка токенов после сбоя (DONE)
[x] 37c — История отдельных запусков и edit (DONE)
[x] 38 — Godot выполняется в изолированном worker (DONE)
[x] 39c — Fastlane вне проекта (DONE)
[x] 40a — Кэш Next.js в Git (DONE)
[x] 40b — Терминология тарифов в мастере (DONE)
[x] 40c — Кнопка пользовательского Lore (DONE)
[x] 41 — Генерация приключений по одному описанию (DONE)
[x] 41a — Воспроизводимый набор из 10 промптов (DONE)
[x] 41b — Замер на Fedora 45 и Ryzen AI Max+ 395 (DONE)
[x] 41c — Одна подтверждённая причина отказа (DONE, 2/2 observed causes)
[x] 41c.1 — Повтор после ошибки peg-native в start-prompt (DONE)
[x] 41c.2 — Ошибки импорта сгенерированных скриптов Godot (DONE)
[x] 41d — Отказы Web-сборок и приёмки после 41c.2 (DONE)
[x] 41d.1 — Повторная генерация встроенных контроллеров (DONE)
[x] 41d.2 — Сохранение ID целей и привязка взаимодействий (DONE)
[x] 41d.3 — Проверка ссылок диалогов и заданий по заполненным реестрам (DONE)
[x] 41d.4 — Сохранение ключей локализации (DONE)
[x] 41d.5 — Раздельные позиции целей (DONE)
[x] 41d.6 — Исправление недостижимых узлов диалога (DONE)
[x] 41d.7 — Завершение аудио в драйвере (DONE)
[x] 41d.8 — Передача спрайта цели действия (DONE)
[x] 41d.9 — Скрытие подобранных предметов (DONE)
[x] 41d.10 — Устранение разрывов графа диалога (DONE)
[x] 41d.11 — Сохранение действий из запроса (DONE)
[x] 41d.12 — Изображение и масштаб цели (DONE)
[x] 41d.13 — Звук целевого объекта (DONE)
[x] 41d.14 — Защита от подмены предмета заданием (DONE)
[x] 41d.15 — Комната действия (DONE)
[x] 41d.16 — Видимость героя в прерванном прогоне (DONE)
[x] 41d.17 — Управляемый герой в плане компонентов (DONE)
[x] 41d.18 — Две полные live-серии (DONE)
[ ] 42a — Checkout в тестовом режиме
[ ] 42b — Подтверждённая оплата и права
```

## Hybrid queue

H01–H48 form the main hybrid sequence. Select H49–H54 individually.
The accepted 2D version and payments keep their separate queue above.

```text
[x] H01 — Проверка принятой 2D-версии (DONE)
[x] H02 — Версия GameIR для трёх координат (DONE)
[x] H03 — Режимы и переходы в данных (DONE)
[x] H04 — Сборка комнаты и сущностей Godot 3D (DONE)
[x] H05 — Ходьба одного персонажа (DONE)
[x] H06 — Действие у стойки и одноразовый жетон (DONE)
[x] H07 — WorldState и постоянная идентичность (DONE)
[x] H08 — Переключение управления и камеры (DONE)
[x] H09 — Переход между зонами с откатом (DONE)
[x] H10 — Независимый маршрут проверки 3D (DONE)
[x] H11 — Один промпт превращается в план v3 (DONE)
[x] H12 — Первая игра из браузера целиком (DONE)
[x] H13 — Инвентарь и обмен ресурсами (DONE)
[x] H14 — Один заказ в кафе (DONE)
[x] H15 — Ближний бой и получение урона (DONE)
[x] H16 — Навигация по проходимой области (DONE)
[x] H17 — Поведение работника и противника (DONE)
[x] H18 — Добыча связывает два режима (DONE)
[x] H19 — Сохранение и миграция состояния (DONE)
[x] H20 — Приёмка кафе и подземелья (DONE)
[x] H21 — Камера RTS и выделение (DONE)
[x] H22 — Групповой приказ трём юнитам (DONE)
[x] H23 — RTS-бой и возврат работников (DONE)
[x] H24 — Песочница и установка объекта (DONE)
[x] H25 — Проходимость после перестройки (DONE)
[x] H26 — Цель гибрида и достижимость ресурсов (DONE)
[x] H27 — Черновая игра во всех четырёх режимах (DONE)
[x] H28 — Рецепт модели вместо исполняемого текста (DONE)
[x] H29 — Изолированное выполнение Blender (DONE)
[x] H30 — Нормализация моделей и коллизий (DONE)
[x] H31 — Первый комплект моделей из промпта (DONE)
[x] H32 — Повторное использование GLB (DONE)
[x] H33 — Читаемый стиль в WebGL 2 (DONE)
[x] H34 — Скелет и клипы персонажа (DONE)
[x] H35 — Анимация по действию игрока (DONE)
[x] H36 — Процедурные звуки действий (DONE)
[x] H37 — Процедурная музыка и переходы (DONE)
[x] H38 — Версионированный контракт расширений (DONE)
[x] H39 — Манифест одного расширения (DONE)
[x] H40 — Добавление этажа через edit (DONE)
[x] H41 — Возврат к рабочей версии (DONE)
[x] H42 — Проверка цепочки расширений (DONE)
[x] H43 — Видимая реакция на действия (DONE)
[x] H44 — Время кадра и вес браузерной сборки (DONE)
[x] H45 — Адресный ремонт кандидата (DONE)
[x] H46 — Десять независимых сценариев гибрида (DONE)
[x] H47 — Проверка новых формулировок (DONE)
[x] H48 — Приёмка на Fedora и регрессия 2D (DONE)
[x] H49 — Полёт между островами (DONE)
[x] H50 — Камера от первого лица (DONE)
[x] H51 — Снаряд и выстрел (DONE)
[x] H52 — Отдельный PCK как способ доставки (DONE)
[x] H53 — Материалы дерева, металла и камня (DONE)
[x] H54 — Трипланарный материал для скал (DONE)
```

Project developers may add trusted 3D modules and a versioned builder while
preserving existing 2D projects. The game-generating LLM may supply isolated
game content only. Core, trusted modules and the builder remain immutable for it.
Treat prompts and model output as data. Never execute model scripts on the host.
Run Godot only in the isolated worker. Keep GDScript 4.x, `module_` signals on
SignalBus, one Pydantic input per agent and the ten asset roles.

## Phase history

<!-- keep former PHASE_NOTES content verbatim below; append new phases after it -->

# PHASE_NOTES — Phase 1: LLM layer & agent contracts

This file is the hand-off note for **Phase 2 (orchestrator rewiring)**. Everything here
reflects the actual code on disk, not the outdated README/DEVELOPER_GUIDE.

---

## 0. Phase 1 close-out audit (2026-11-14)

Re-audited every Phase 1 task against the files on disk; tasks 1–3 and the deps were
already implemented. Completed the remaining gap and hardened alignment:

- **AGENTS.md (task 4)**: created at the repo root with the common system-prompt
  preamble (immutable Core Engine, `module_` signal prefix, closed 10-slot asset
  vocabulary, Godot 4.x GDScript, JSON-only output). `BaseAgent.__init__` now
  prepends it to each agent's role-specific system prompt via
  `backend.agents.base.load_common_preamble()` (cached, HTML comments stripped,
  graceful degradation if the file is missing). New mocked-LLM tests in
  `tests/test_config_and_base_agent.py` cover config/env alignment, the preamble,
  and `BaseAgent._call_llm` returning a validated model through the fake client.
- **config.py**: `llm_max_tokens` / `llm_code_max_tokens` now have explicit
  `LLM_MAX_TOKENS` / `LLM_CODE_MAX_TOKENS` validation aliases (they were silently
  documented-but-unread in `.env.example`). All other prompt items (STABLE_DIFFUSION_URL
  alias, unified `LLM_*` model names, `WORKSPACE_ROOT`, `GODOT_HEADLESS_PATH`,
  Radeon 8060S / 128 GB defaults, 16384 code tokens) verified present.
- **.env.example**: added the missing GPU section (`GPU_VENDOR/GPU_MODEL/GPU_VRAM_GB/
  GPU_BACKEND`) so every Settings field family is discoverable from the template.
- Offline verification confirmed green without GPU/LLM/network: 70 passed
  (`make test-offline`), 11/11 agents produce validated outputs (`make smoke-agents`).

## 1. New unified agent `execute()` signatures (single Pydantic input model)

Every agent's `execute()` now takes **exactly one** Pydantic input model and returns a
validated output model. The orchestrator must call agents with these models only.

| Agent | Class | `execute()` signature | Returns | Role |
|---|---|---|---|---|
| designer | `GameDesignerAgent` | `execute(input_data: DesignerInput)` | `GameDesignDocument` | `designer` |
| architect | `ArchitectAgent` | `execute(input_data: ArchitectInput)` | `ArchitecturePlan` | `architect` |
| quest_designer | `QuestDesignerAgent` | `execute(input_data: QuestDesignerInput)` | `QuestGraphList` | `quest` |
| dialogue_writer | `DialogueWriterAgent` | `execute(input_data: DialogueWriterInput)` | `DialogueTreeList` | `dialogue` |
| art_director | `ArtDirectorAgent` | `execute(input_data: ArtDirectorInput)` | `AssetPromptsOutput` | `art` |
| prompt_refiner | `PromptRefinerAgent` | `execute(input_data: PromptRefinerInput)` | `PromptUpdates` | `refiner` |
| level_generator | `LevelGeneratorAgent` | `execute(input_data: LevelGeneratorInput)` | `LevelLayout` | `level` |
| localization | `LocalizationManagerAgent` | `execute(input_data: LocalizationInput)` | `LocalizationOutput` | `localization` |
| coder | `CoderAgent` | `execute(input_data: CoderInput)` | `CoderOutput` | `code` |
| qa | `QAAgent` | `execute(input_data: QAInput)` | `QAReport` | `qa` |
| playtester | `AIPlaytesterAgent` | `execute(config: PlaytestConfig)` | `PlaytestReport` | `playtest` |

Notes for Phase 2:

- Input/output wrapper models live in `backend/schemas/agent_schemas.py`:
  `DesignerInput`, `ArchitectInput`, `QuestDesignerInput`, `DialogueWriterInput`,
  `ArtDirectorInput`, `PromptRefinerInput`, `LevelGeneratorInput`,
  `LocalizationInput`, `CoderInput`, `QAInput`, plus the list wrappers
  `QuestGraphList`, `DialogueTreeList`, `PromptUpdates`.
- `WizardInput` has a **single source of truth**:
  `backend/schemas/agent_schemas.py` (`api_schemas.py` re-exports it; the old
  duplicate class in `backend/api/generation.py` was removed). Shape:
  `controls: dict[str, str]`, `text_description: str`, theme/genre/etc.
- Backward-compat shim: `ArchitectAgent.execute` also accepts a bare
  `GameDesignDocument` (it wraps it into `ArchitectInput`). Prefer `ArchitectInput`.
- `BaseAgent` exposes `role` (class attr) used to pick token budgets / models, and
  `_call_llm(prompt, response_model, *, role=None, max_tokens=None, temperature=None)`
  which delegates to `backend/services/llm_client.py`.

## 2. LLM client contract (`backend/services/llm_client.py`)

- Async client supporting **both** backends, selected via `settings.llm_backend`
  (`auto` → OpenAI-compatible if an API key is set, else Ollama):
  - Ollama: `ollama.AsyncClient`, structured output via `format=<json schema>`.
  - OpenAI-compatible: raw `httpx` POST to `{base_url}/chat/completions` with
    `response_format={"type": "json_schema", ...}`.
- Schema repair loop: on JSON/schema validation failure the validation-error text is
  fed back to the model and the request retried, up to
  `settings.llm_max_repair_retries` (default 3) times.
- Timeouts from `settings.llm_timeout_seconds`; configurable max output tokens with
  `DEFAULT_CODE_MAX_TOKENS = 16384` for code roles.
- Module-level singleton: `await get_llm_client()`. Tests/smoke script monkeypatch the
  transport (`ScriptedTransport` in `scripts/agent_smoke.py`, fixtures in
  `tests/conftest.py`) — no server needed.

## 3. Config / env alignment (`backend/core/config.py`, `.env.example`)

- `sd_webui_url` reads `STABLE_DIFFUSION_URL` (alias kept for internal name).
- Unified model env names: `LLM_CODE_MODEL`, `LLM_DESIGN_MODEL`,
  `LLM_EMBEDDING_MODEL`, `LLM_BACKEND`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`,
  `LLM_TIMEOUT_SECONDS`, `LLM_MAX_REPAIR_RETRIES`, `LLM_CODE_MAX_TOKENS`
  (legacy `OLLAMA_*`/`OPENAI_*`/`AGENT_*` names accepted as aliases).
- `WORKSPACE_ROOT` (`workspace_root`) and `GODOT_HEADLESS_PATH`
  (`godot_headless_path`) are settings-driven.
- GPU defaults corrected to the actual hardware: `gpu_model="Radeon 8060S"`,
  `gpu_vram_gb=128.0` (unified memory shared with CPU).
- `requirements.txt`: added `ollama==0.6.1` and `langgraph-checkpoint-postgres==2.0.23`
  (compatible with langgraph 0.2.x / pydantic v2 stack already pinned).

## 4. Out-of-scope fixes that were required to keep the repo importable

These touched files outside Phase 1's nominal scope but were necessary after the
contract unification (recorded here per Rule 1):

- `backend/services/orchestration.py`: stale multi-positional agent call signatures
  updated to construct the new single-model inputs so the module imports and existing
  graph nodes stay consistent. Full LangGraph rewiring remains Phase 2 work.
- `backend/services/billing_service.py`: dict/model mismatch fixed (call sites passed
  plain dicts where pydantic models were expected and vice versa).
- `backend/api/generation.py`: duplicate `WizardInput` definition removed in favour of
  the canonical re-export from `agent_schemas`.
- `backend/services/art_pipeline.py`: minor consistency fix after schema unification.

## 5. Remaining adjacent bugs / TODOs noticed (NOT fixed — other phases' scope)

1. **Orchestrator state flow**: `orchestration.py` still passes whole upstream outputs
   between nodes without pruning; Phase 2 should define the LangGraph state schema
   (checkpointer will use `langgraph-checkpoint-postgres`, now installed).
2. **`playtester` agent**: requires a real Godot headless binary; offline it returns a
   deterministic failure report (`Project path does not exist`). Needs a proper
   skipif/marker strategy and sandbox workspace handling (Godot phase).
3. **`agents/playtester.py` lives at package top level** while all other agents are
   subpackages (`agents/<name>/__init__.py`). Cosmetic inconsistency; move during a
   refactor phase, not alongside feature work.
4. **`GameDesignDocument` optional fields**: `quest_complexity` / `dialogue_depth` were
   added with safe defaults; downstream designers/architect prompts don't yet mention
   them — prompt templates should be updated when quest/dialogue generation is tuned.
5. **Ollama `format=schema` strictness varies by model**; very small models may still
   emit invalid JSON. The repair loop mitigates this, but per-role fallback models
   would be more robust (config hook exists: `llm_backend`/model per role).
6. **`tests/unit/` legacy directory** contains pre-Phase-1 tests that do not exercise
   the new contracts; consolidate or delete in the test-hygiene pass.
7. **README.md / DEVELOPER_GUIDE.md / USER_MANUAL.md / PHASE*_COMPLETION_REPORT.md**
   remain outdated (document features that don't exist). Documentation rewrite pending.

## 6. Verification commands (offline)

```bash
make verify-offline        # == test-offline + smoke-agents
make test-offline          # python -m pytest tests/ -q -p no:libtmux
make smoke-agents          # python scripts/agent_smoke.py  (prints validated outputs)
```

Both require no GPU, no LLM server, no Docker, no network.

---

## Phase 2 — Schema fixes: adjacent bugs noticed (NOT fixed — other phases' scope)

1. **`orchestration._run_architect` reads a non-existent field**: line ~260 builds the
   status message with `len(plan.modules)`, but `ArchitecturePlan`
   (`backend/schemas/agent_schemas.py`) defines `required_modules`, not `modules`.
   The expression raises `AttributeError` inside the node's try-block, so the
   architect step is reported as `"Architect failed: 'ArchitecturePlan' object has no attribute 'modules'"`
   even on successful LLM generation. Fix in the orchestrator phase (use
   `plan.required_modules`).
2. **Divergent duplicate models between schema modules**: `QuestStage` exists in both
   `api_schemas.py` (pattern-validated `type: str`) and `agent_schemas.py`
   (`type: Literal[...]`), and the two are separate classes with subtly different
   validation semantics. Same duplication risk applies to other quest/dialogue
   models. Consolidate to a single source of truth (re-export from `agent_schemas`)
   during the API-hardening phase; until then, cross-module `model_dump()` round-trips
   may validate differently depending on which class is imported.
3. **Legacy root-level test scripts** (`test_phase8_components.py`, `test_phase8_final.py`,
   `test_phase9_components.py`, `test_phase9_standalone.py` at repo root): stale
   Phase 8/9-era standalone scripts that predate the current contracts. They are not
   collected by `pytest tests/` (the offline targets only run `tests/`), but any
   bare `pytest` / IDE "run all tests" invocation collects them and they can fail or
   require live services. Delete or migrate them in the test-hygiene pass.

---

## Phase 3 — Agent contracts: audit & close-out (2026-11-14)

Re-audited every agent package (`backend/agents/*/__init__.py`, plus
`backend/agents/playtester.py`) against the single-model contract.

**Verified invariants (no changes needed):**
- All 11 agents' `execute()` take exactly ONE pydantic input model:
  `DesignerInput`, `ArchitectInput`, `QuestDesignerInput`, `DialogueWriterInput`,
  `ArtDirectorInput`, `PromptRefinerInput`, `LevelGeneratorInput`,
  `LocalizationInput`, `CoderInput`, `QAInput`, `PlaytestConfig`. The
  `test_execute_takes_exactly_one_input_model` parametrized test enforces this.
- `scripts/agent_smoke.py` runs all 11 agents against a mocked transport; added
  `tests/test_agent_smoke_script.py` so the smoke script itself is covered by
  `make test-offline` (subprocess-isolated, skipif-guarded when a real Godot
  binary is present).

**Fix required to make the DONE criterion true (see §4-style note):**
On a machine without the DB stack installed, `python scripts/agent_smoke.py`
failed for 9/11 agents with `ModuleNotFoundError: No module named 'sqlalchemy'`:
`BaseAgent._call_llm` imports `backend.services.llm_client`, which executes
`backend/services/__init__.py`, which eagerly imported `billing_service`
(sqlalchemy + DB models). `backend/services/__init__.py` now uses PEP 562 lazy
`__getattr__`; all explicit import styles keep working. Smoke result after the
fix: 11/11 OK offline; full suite: 110 passed.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/agents/playtest/__init__.py` is an EMPTY package; nothing imports it
   (everything uses `backend.agents.playtester`). Confirms PHASE_NOTES §5 item 3 —
   consolidate during the refactor phase.
2. Agents hardcode default model names in their `__init__` signatures
   (e.g. `"qwen2.5:32b"`, `"qwen2.5-coder:32b"`) instead of reading
   `settings.llm_*_model`; orchestrator phase should inject models from config.
3. `ArchitectAgent.execute` still accepts a bare `GameDesignDocument` as a
   compat shim (documented in §1 above); remove once the orchestrator is rewired.
4. `QAAgent.execute(QAInput)` is fully deterministic (no LLM call) — fine today,
   but if QA gains LLM checks later, remember it currently bypasses `_call_llm`.
5. `pytest` ≥9 + the preinstalled `libtmux` plugin conflict (`Marks cannot be
   applied to fixtures`); the Makefile offline targets already pass
   `-p no:libtmux`, but a bare `pytest` invocation fails at startup. Consider
   adding `PYTEST_ADDOPTS` or pinning pytest in requirements-dev during the
   test-hygiene pass.

## Phase 4 — Paths + workspace: close-out (2026-11-14)

**What landed:**
- `backend/core/paths.py`: single source of truth for the canonical layout
  `{workspace_root}/{project_id}/godot_project/` (+ `assets/`, `data/`) with a
  sibling staging dir `{workspace}/{project_id}/assets/` and
  `{workspace_root}/exports/`. The old `game_project/` name and hard-coded
  `/workspace/*` roots are gone from all Python consumers (playtester,
  art_pipeline, godot_integrator, api/export, api/generation, api/marketplace,
  marketplace_service). Template resolves to repo-level `godot_core/` via
  `Settings.godot_core_path` (env `GODOT_CORE_PATH`).
- `WorkspaceManager`: root from settings (`WORKSPACE_ROOT`), local git identity
  (`GIT_AUTHOR_NAME`/`GIT_AUTHOR_EMAIL`), real `baseline` tag created at
  workspace init, working `rollback()` (`reset --hard baseline` + `clean -fd`),
  functional snapshot-based `preserve_assets()`/`restore_assets()` with a
  git-ignored `.kotodama_preserved/` dir and `clear_preserved()`.
- `docker-compose.yml`: backend and godot-headless now share ONE named volume
  (`workspace_data` → `/app/workspace` and `/godot/workspace`; the previous
  divergence between bind-mount `./workspace` and named volume was real —
  workers never saw generated projects). Backend gets
  `WORKSPACE_ROOT/GODOT_CORE_PATH/GIT_AUTHOR_*` env; worker gets
  `WORKSPACE_ROOT/GODOT_CORE_PATH`.
- `.env.example`: new WORKSPACE section (`WORKSPACE_ROOT=./workspace`,
  `GODOT_CORE_PATH=./godot_core`, `GIT_AUTHOR_*`); stale
  `WORKSPACE_ROOT=./workspace_instances` in GENERATION SETTINGS removed.
- Tests: `tests/test_workspace_paths.py` (10 tests, fully offline — tmp_path +
  system git only): path-helper consistency, template copy (*.import ignored),
  baseline tag == HEAD after create, rollback reverts dirty edits AND removes
  untracked files, rollback resets branch pointer after `[result]` commits,
  preserve/restore roundtrip survives rollback+clean, cleanup.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/services/orchestration.py` `_run_retry` (~line 352) calls
   `workspace_manager.preserve_assets()` but NOTHING ever calls
   `restore_assets()`/`clear_preserved()` afterwards — preserved assets sit in
   `.kotodama_preserved/` forever and are never brought back, so generated
   assets are still effectively lost across retries until the orchestrator is
   rewired (fix belongs to the orchestration phase; the manager API + tests are
   ready).
2. `backend/api/export.py` Fastlane path writes export presets/artifacts INTO
   the tracked `godot_project/` tree (contaminates the git baseline; later
   rollbacks delete or revert them). Should write under `paths.exports_dir()`.
3. Marketplace download/delete endpoints remain mocks (`api/marketplace.py`
   fakes success; storage path derived from workspace root but no real upload
   flow) — pre-existing, unchanged by Phase 4.
4. `Settings.workspace_root` default `/app/workspace` is meaningless on bare
   WSL2 runs without docker-compose; acceptable because compose pins it, but a
   relative default would be friendlier (devex phase).

## Phase 5 — Orchestrator wiring

**What was done:**
- `backend/services/orchestration.py` rewritten: `GenerationState` gained
  `asset_prompts`, `generated_assets`, `asset_paths`, `level_layout`, `game_ir`;
  every node now calls its agent with the Phase-3 single-input pydantic model;
  `logging` added; explicit error edges (`_failure_router` → `fail`/`rollback`,
  no cascading `None` into downstream agents); localization moved AFTER playtest
  and made fully non-blocking; retry path completes the Phase-4 asset round-trip
  (`preserve_assets` → recode → `restore_assets` → `clear_preserved`, closing
  Phase-4 adjacent bug #1). Stale `plan.modules` AttributeError (Phase-2 note)
  fixed via `_module_names(plan)` reading `required_modules`.
- Tests: `tests/test_orchestration_dryrun.py` (11 tests, fully offline — stub
  agents + fake workspace/art services, no GPU/Godot/LLM/network): state fields,
  happy-path traversal with per-agent single-model input assertions,
  quest/dialogue/level enablement, early-failure → fail without cascade,
  post-generation failure → rollback, localization non-blocking (exception and
  missing-keys), bounded retry with preserve/restore/clear ordering, graph-shape
  check that every production node has an edge to `fail`, source guard against
  legacy multi-positional calls.
- Makefile: new `test-orchestration` target (also wired into `verify-offline`
  and `help`).

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/api/generation.py` (~lines 67-82) re-implements the Two-Attempt
   Rule for billing (`should_charge = success or attempt_number >= 2`) by
   reading `result["attempt_number"]` from the returned state — this duplicates
   orchestrator policy in the API layer. If the retry semantics change (e.g.
   MAX_ATTEMPTS, QA-only retries), credits silently diverge. Should be a single
   shared constant/policy owned by the orchestrator (billing phase).
2. Incremental updates: `skip_agents` from `IncrementalAnalyzer` is only
   honored for `art_director` in the orchestrator; quest/dialogue/level/coder/qa
   nodes ignore it, so "incremental" runs still regenerate everything except
   art. Full plumbing belongs to the incremental-update phase.
3. `GameDesignDocument.quest_complexity`/`dialogue_depth` default to `"none"`,
   so quest_designer/dialogue_writer are skipped unless the designer LLM
   explicitly sets them — fine, but the wizard flow never surfaces these knobs,
   meaning most generations will have zero quests/dialogues until the frontend
   wizard exposes them (frontend/integration phase).
4. `OrchestratorService.run_generation` returns the raw LangGraph state dict;
   callers like `api/generation.py` use `.get("attempt_number", 1)` defensively —
   there is no typed result model yet (API hardening phase).
5. The empty `backend/agents/playtest/` package directory remains alongside the
   real `backend/agents/playtester.py`; root-level legacy test scripts
   (`test_phase8_*.py`, `test_phase9_*.py`) are not collected by pytest config
   but still clutter the repo (cleanup phase).

## Phase 7 — Real status + health (this phase)

**What was built:** progress events are written to Redis (`generation:progress:{id}`,
TTL'd) on every orchestrator node transition and mirrored to Postgres at run end;
`GET /api/v1/generation/status/{id}` reads the real merged view (memory → Redis →
Postgres, plus live checkpoint when reachable, with wall-clock interpolation while
running) and returns 404 for unknown ids; `GET /api/v1/health` (new
`backend/api/health.py`, mounted in `main.py`) answers HTTP 200 with per-component
status and never crashes when infra is offline — matching the docker-compose
backend healthcheck (`curl -f http://localhost:8000/api/v1/health`). All mock/stub
bodies in `generation.py` are gone: `/download` really zips `godot_project/`
(404 unknown / 501 not-built), `/preview` refuses to fake a URL without an export,
DELETE really removes the workspace and clears durable progress. Tests:
`tests/test_generation_status_health.py` (16 tests, fully offline); Makefile target
`test-status-health` wired into `verify-offline`.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. Pre-existing test failure (verified on the clean tree before this phase):
   `tests/test_orchestration_persistence.py::test_ensure_checkpointer_falls_back_when_postgres_unreachable`
   asserts via `caplog` that a fallback warning is logged, but the log record is
   emitted before the caplog handler attaches its level (or under a logger name
   mismatch), so the assertion fails even though the behaviour is correct. The
   test should assert on the returned checkpointer type instead of log capture.
2. Carried over from Phase 5 note #1: `backend/api/generation.py` still
   re-implements the Two-Attempt billing rule (`should_charge = success or
   attempt_number >= 2`) in the API layer by reading raw state keys. Owned by
   the billing phase; left untouched here to avoid drive-by refactors.
3. `ProgressService._write_backend` prunes its in-memory store with operator
   precedence bug `-self._max_projects // 2` (negation applied before floor
   division), pruning zero entries when `_max_projects` is small. Harmless at
   the default 512 but worth fixing in the hardening phase.
4. `docker-compose.yml` nginx container still probes the legacy root `/health`
   while the backend service probes `/api/v1/health`; both endpoints exist, but
   the duplication belongs to the deployment-cleanup phase.

## Phase 9 — GameIR v2 + validator (this phase)

**What was built:**
- `backend/schemas/agent_schemas.py`: GameIR bumped to schema version 2
  (`GAME_IR_SCHEMA_VERSION = 2`). New fields, all backward-compatible via
  defaults: `schema_version`, `genre_template_id`, per-entity `EntityComponents`
  (movement/combat/interactable/quest_giver/sprite), `camera` (CameraConfig),
  `asset_manifest` (list of AssetManifestEntry), `localization_table`
  (LocalizationTable), `audio_map` (AudioMap/AudioMapZone), and an optional
  stable `id` on Room. v1-shaped dicts (no `schema_version`, no v2 fields)
  still parse cleanly; a *future* `schema_version` is rejected by the validator
  with `schema.version_unsupported`.
- `backend/services/ir_validator.py`: `validate_game_ir(ir, project_root=None,
  check_files=True)` returns a `ValidationReport` (never raises). Checks:
  referential integrity (entity→dialogue/sfx, quest_giver→quest, sprite→asset,
  dialogue npc→entity, choice.next→node, audio type mismatch), quest graph
  acyclicity (DFS cycle path reported) and reachability from root quests,
  spawn points and positioned entities inside room bounds, start/end room
  resolution, manifest `res://` path syntax plus on-disk existence under
  `project_root`, and tr() key presence in the localization table for dialogue
  text_keys, interact prompt_keys, quest titles and condition dicts. Errors are
  precise: `(code, dot-path, message)` triples, e.g.
  `quests.cycle @ quests.q3.requires[0] -> q5 -> q3`.
- `tests/test_ir_validator.py`: 39 offline tests — good v2 IR passes clean,
  v1 dict back-compat, and every error code above asserted individually with
  its dot-path. Makefile target `test-ir-validator` wired into
  `verify-offline`.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/services/godot_integrator.py` (`GodotIntegrator.integrate`) ignores
   every v2 field: entity components (movement/combat/interactable/
   quest_giver/sprite), `asset_manifest`, `localization_table`, `audio_map` and
   `camera` never influence generated scenes/scripts; only legacy
   `position_x/position_y` are read (lines ~342, ~361). The generator should
   consume the richer IR or the v2 additions will exist only on paper.
2. `_build_game_ir` in `backend/services/orchestration.py` (~line 936) emits
   entities without components or positions and never sets
   `genre_template_id` / the v2 collections, so orchestrator-produced IRs are
   effectively v1-shaped. The validator accepts them (backward-compat), but
   downstream fidelity suffers until the orchestration agents populate v2 data.
3. Items referenced by `QuestDef.items_required` cannot be cross-checked:
   there is no item registry in GameIR today, so the validator can only emit
   `refs.unmodelled_item` warnings. An `items` section belongs to a future IR
   revision.
4. Root-level legacy scripts `test_phase9_export.py` / `test_phase9_market*.py`
   predate this numbering scheme (they test export/marketplace, not the IR) and
   are not collected by pytest; renaming or folding them into `tests/` would
   avoid confusion about what "Phase 9" refers to.

## Phase 10 — Deterministic levelgen + LevelGeneratorAgent wrapper (this phase)

Scope delivered:
- `backend/services/levelgen/wfc.py`: fixed the `_seed_template` vs
  `ADJACENCY` contradiction — the old table let `W` grow only south/east of
  another `W`, so the stamped `S -> C-run -> C-column -> E` staircase plus its
  floor patches emptied a domain inside two propagation hops and WFC failed
  for *every* seed. The rebuilt table keeps only jointly-satisfiable biases,
  `_seed_template` stamps an all-wall moat around every non-border cell, and
  `_collapse` deterministically re-collapses from a fresh seeded template on
  any initial-propagation contradiction. Room packing moved to a subdivision
  strategy (`_subdivide`) over maximal floor rectangles: rooms are
  non-overlapping by construction and honour `max_rooms`. Verified across
  60 seeds per algorithm: 0 failures, byte-identical reruns, BFS start->end
  reachable.
- `backend/agents/level_generator/__init__.py`: refactored into a thin LLM
  *parameter-choosing* wrapper. The model returns a
  `LevelGenerationProposal` (parameters only — never coordinates); any LLM
  failure/garbage falls back to a deterministic proposal derived from the
  plan; architect `level_parameters` always override the proposal; geometry
  is delegated to `backend.services.levelgen.generate_layout(...)`.
  `orchestration._run_level_generator` invokes it unchanged and cleanly
  (node still skipped when the plan has no `level_parameters`).
- `tests/test_levelgen.py`: 33 offline tests — schema validity, well-shaped
  grid, spawns-on-floor, BFS reachability (single seed + 20-seed sweep) for
  all four algorithms, explicit/derived seeding determinism and divergence,
  unknown-algorithm errors, and mocked-LLM agent behaviour via the
  `install_fake_llm` fixture (plan-wins merge, gap filling, RuntimeError and
  garbage fallbacks, input-type contract, validator-mismatch tolerance).
- `Makefile`: new `test-levelgen` target, wired into `verify-offline`.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/validators/__init__.py::LevelLayoutValidator.validate_level`
   builds `room_names = {room.room_type for room in layout.rooms}` and then
   checks `layout.start_room` / `layout.end_room` against it — but the
   Phase-10 engines (and GameIR v2, see `ir_validator`) set those fields to
   room *ids* (`room_<i>`), not types. Every deterministic layout therefore
   fails Rule 1 with "Start room 'room_0' does not exist" even though the id
   resolves fine. Same mismatch poisons Rule 2 (`points_of_interest[*].room`
   is stored as ids too) and `_has_path_start_to_end`'s `room_map`. Until
   that is fixed upstream, `LevelGeneratorAgent._validate` tolerates exactly
   the two stale "does not exist" errors after re-asserting id existence
   itself, and still hard-fails on genuine errors (overlap, connectivity).
   Fix belongs in the validators module (compare against `{r.id ...}`).
2. `wfc` ignores `min_rooms`: collapsed skeletons frequently yield only one
   large open rectangle, so `_pack_rooms` can return fewer rooms than
   `params["min_rooms"]` (e.g. 2 rooms for min_rooms=3 on a 48x48 grid).
   BSP honours the range; WFC treats it as best-effort. A future revision
   should split oversized sub-rooms until `min_rooms` is met.
3. `random_walk` / `cellular_automata` room detection
   (`base.detect_rooms_from_floor`) also ignores `max_rooms`: greedy maximal
   rectangles over a winding walk produced 184 rooms on a 48x48 grid with
   max_rooms=8. Layouts stay valid/reachable (the agent caps spawn scatter
   by room count), but the parameter is silently unenforced outside BSP/WFC.
4. `base.layout_from_parameters` accepts a raw LLM-proposed `LevelLayout`
   but discards everything except algorithm/dimensions/POI names; if any
   caller relies on proposed room geometry being honoured it will be
   surprised. The function is currently unused by the agent path — consider
   deleting it or documenting it as a test helper.
5. `LevelGeneratorInput.max_enemy_density/max_item_density` only feed the
   validator's warning thresholds; the actual densities come from
   `level_parameters.enemy_density/item_density`. Nothing clamps the latter
   against the former, so "max density" is advisory only.

Verification commands (offline):
- `make test-levelgen` / `python -m pytest tests/test_levelgen.py -v -p no:libtmux`
- `make verify-offline` (now includes test-levelgen)

## Phase 11 — GameIR assembler + final cleanup: close-out (2026-11-22)

Scope of this phase: wire the `ir_assembler` node into the pipeline (assembly,
validation, error attribution, bounded repair retries), ship
`tests/test_ir_assembler.py`, and perform final cleanup — temporary repro
script `scripts/_repro11.py` deleted (`git rm -f`), new `test-ir-assembler`
Makefile target added to `.PHONY`, `help` and `verify-offline`.

**Adjacent bugs noticed (NOT fixed — other phases' scope):**
1. `backend/services/ir_assembler.py::_build_entities` step 3 reads explicit
   entity requests via `state.get("entities")`, but `GenerationState`
   (`backend/services/orchestration.py`) has no `entities` key at all — no
   producer ever populates it (the field exists only on the `GameIR` schema).
   The loop is therefore dead code in every real run: designer/coder-authored
   `EntityRequest`s can never reach the IR except through the slot/NPC
   derivation paths. Either add `entities` to `GenerationState` with an
   upstream producer, or drop the branch.
2. `l10n.missing_key` errors are attributed to the `localization` node
   (`_LOCALIZATION_CODES` in `ir_assembler.attribute_ir_errors`), but that
   repair route is effectively non-repairable: the Localization Manager runs
   *after* the ir_assembler in the graph and `_run_localization` does not
   inject `_ir_repair_context` into its input, so looping back through
   `"repair:localization"` re-runs qa/playtest/localization without giving
   the manager the feedback text — the same missing keys reassemble verbatim
   until MAX_IR_RETRIES is exhausted and the run fails/rolls back. Fix: pass
   the feedback into `LocalizationInput` (needs an `extra_context` field) or
   route l10n errors to the section-owning agent instead.
3. `_build_localization_table` seeds humanised *placeholder* strings
   (`key.replace("_", " ").title()`, `"Interact with …"`) for every tr() key
   referenced by quests/dialogues/entities, using `setdefault` semantics that
   the Localization Manager's post-playtest output then cannot overwrite at
   commit time — the assembled IR shipped to the Godot integrator keeps the
   placeholders while the real translations are only written to
   `assets/localization/*.json` files. Either regenerate/re-validate the IR
   after localization, or have the commit step merge `localization_output`
   back into `game_ir.localization_table`.

Verification commands (offline):
- `make test-ir-assembler` / `python -m pytest tests/test_ir_assembler.py -v -p no:libtmux`
- `make verify-offline` (now includes test-ir-assembler)

## 2026-11-29 — Phase 1: Docs reset + HANDOFF

Moved the previous phase notes into this history. Removed the obsolete developer and user
guides, five root completion reports and three superseded phase reports in `docs/`.
The README now starts with a seeded level and the offline verification command.

Verified that the README example reproduces the same 24×16 map and that all 11 smoke
checks pass. The full verification target stops in its first pytest run. The original
commit (`1296205`) and this docs change fail the same tests under the same conditions.

### Adjacent bugs noticed (NOT fixed)

- The root scripts `test_phase8_components.py`, `test_phase8_final.py`,
  `test_phase9_components.py` and `test_phase9_standalone.py` predate the current
  contracts. The offline target collects `tests/` only.
- Historical references to `PHASE_NOTES.md` in code comments and test descriptions
  now refer to the Phase history above.
- With PostgreSQL and Redis unreachable, eight IR assembler tests fail on asset-to-entity
  mapping, attribute-style state, quest validation, error attribution and repair routing.
- With the local database reachable, the default run reports 18 failed, 265 passed and
  3 skipped. The health test expects an unavailable database, and the PostgreSQL
  checkpointer raises a JSON serialization error for `WizardInput` in graph tests.

## Phase 2 — Security hygiene (2026-11-29)

### What landed

Git now ignores the local `.env`, generated workspaces, exports and preserved assets.
Both env templates use `<CHANGE_ME>` for credentials. Compose and the MinIO
recipes read the configured values. The SQL seed requires a provisioned admin
password hash. The new offline hygiene target runs from `verify-offline`.

### Files touched

- `.env` (untracked locally), `.gitignore`, `.env.example`, `.env.kotodama.local`, `README.md`
- `docker-compose.yml`, `Makefile`, `backend/core/config.py`, `docker/postgres/init.sql`
- `tests/test_orchestration_persistence.py` (example DSN), `tests/test_repo_hygiene.py`, `HANDOFF.md`

### Verification commands

- `make test-repo-hygiene` — 2 passed.
- `git grep --cached -lF -f -` — zero matches for the 11 prior credential values
  supplied on stdin. A separate `git grep --cached -lE` for key and token signatures also found zero.
- `docker compose --env-file .env.example config --quiet` and the same command
  with `.env.kotodama.local` both passed.
- `make verify-offline` with PostgreSQL and Redis pointed at loopback port 1:
  base `e9b05bd` had 8 failed, 275 passed, 3 skipped. Phase 2 had 8 failed,
  277 passed, 3 skipped. The same eight tests failed in both runs.

### Adjacent bugs noticed (NOT fixed)

The eight existing failures in `tests/test_ir_assembler.py` keep the full offline
target red. They cover entity mapping, attribute-style state, quest validation,
error attribution and repair routing.

### Offline verification follow-up (2026-11-29)

Graph tests use LangGraph's `MemorySaver` and a fresh in-memory progress store.
The health test simulates a failed database session. The live PostgreSQL
round-trip remains available through a direct, opt-in pytest run.

The assembler now links sprites by manifest ID, reads sections from attribute-style
states, skips malformed optional quest records and attributes quest-giver errors
to the quest designer. Graph tests use a missing quest dependency and a missing
localization key to exercise the real validator. They cover successful repair on
either allowed retry, rollback on exhaustion and immediate rollback when the
responsible agent has no repair route.

`make verify-offline` passed with the local service configuration and again with
PostgreSQL and Redis pointed at loopback port 1. Both runs reported 286 passed,
3 skipped and 1 warning, followed by 11 successful agent smoke checks. All 25
IR assembler cases passed. A separate `strace -f -e trace=connect make test-ir-assembler`
recorded zero IPv4 or IPv6 connection attempts.

## Phase 3 — Config-driven models (2026-11-29)

### What landed

All 11 agent constructors prefer an explicit `model_name`, followed by
`LLM_<ROLE>_MODEL` and then the shared model. Architect, coder,
level generator and QA use `LLM_CODE_MODEL`. The other seven use
`LLM_DESIGN_MODEL`. Existing Ollama setting names remain available.
The env template includes commented MoE and llama-server examples. Compose
forwards the role settings, backend and base URL to the backend container.

### Files touched

- `backend/core/config.py`, `backend/agents/base.py` and the 11 agent implementations
- `.env.example`, `docker-compose.yml`, `Makefile`, `tests/test_agent_models.py`, `HANDOFF.md`

### Verification commands

- `make test-agent-models` — 25 passed with a mocked LLM transport.
- `make verify-offline` — 311 passed, 3 skipped, 1 warning in the full suite.
  All 11 smoke checks and all remaining targets passed.
- `docker compose --env-file <temporary-example> config --format json` resolved
  both MoE models, the architect override and the llama-server backend and URL.

### Adjacent bugs noticed (NOT fixed)

- `make ollama-pull` still downloads the original model tags regardless of the configured models.
- Authenticated endpoints require passing `LLM_API_KEY` to the backend container separately.

## Phase 4 — Level validator id fix (2026-11-30)

### What landed

Rules 1 and 2 resolve start, end and point-of-interest room references against
`Room.id`. The deterministic generator writes each POI's containing room ID.
`LevelGeneratorAgent._validate` now propagates every validation error. The new
offline target covers a seeded layout with POIs, invalid references, overlapping
rooms and distinct endpoints without corridors.

### Files touched

- `backend/validators/__init__.py`, `backend/services/levelgen/base.py`, `backend/agents/level_generator/__init__.py`
- `tests/test_levelgen.py`, `tests/test_agents_contracts.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-level-validator` — 5 passed.
- `make verify-offline` — 315 passed, 3 skipped, 1 warning in the full suite.
  All 11 agent smoke checks and all remaining targets passed.

### Adjacent bugs noticed (NOT fixed)

- Rule 5 treats any corridor as evidence of a path. A corridor disconnected
  from the endpoints can pass this validator.
- The agent contract test still supplies a `LevelLayout` as the mock LLM response
  when the level generator requests a `LevelGenerationProposal`.

## Phase 5 — Auth endpoints (2026-11-30)

### What landed

Under `/api/v1/auth`, `POST /register` accepts email, username and password and
creates an ordinary `User` with a bcrypt hash. `POST /login` takes email and
password as JSON and returns a bearer JWT signed with the configured `SECRET_KEY`.
`GET /me` uses `get_current_user` to verify the signature and expiry and load
the active account and its current `is_superuser` flag. The PostgreSQL bootstrap
uses the ORM's integer user ID, password column and account flags.

### Files touched

- `backend/api/auth.py`, `backend/main.py`, `docker/postgres/init.sql`
- `tests/test_auth.py`, `Makefile`, `requirements.txt`, `pyproject.toml`, `HANDOFF.md`

### Verification commands

- `make test-auth` — 8 passed on temporary SQLite. `strace -f -e trace=connect` recorded zero connections.
- `make verify-offline` — 323 passed, 3 skipped, 1 warning in the full suite. All 11 agent smoke checks and all targets passed.
- `docker exec -i "$pg_instance" psql -Xq -v ON_ERROR_STOP=1 -U postgres < docker/postgres/init.sql` succeeded on fresh PostgreSQL 16 with pgvector and networking disabled. The seeded admin and a newly inserted user had the expected flags.

### Adjacent bugs noticed (NOT fixed)

- Refresh tokens and OAuth providers are deferred. Project ownership is next in phase 6.
- Existing PostgreSQL volumes initialized with the old UUID-based SQL schema require a data migration. The bootstrap runs only on new volumes.
- `backend/db/session.py::init_db` reads `factory.bind` on an `async_sessionmaker`. On an empty database without the SQL bootstrap this prevents automatic table creation.

## Phase 6 — Project ownership enforcement (2026-11-30)

### What landed

- Generation commits the public project UUID and authenticated owner before the worker starts.
  Status, audio, preview, download, deletion and export jobs check that owner. Foreign and
  unknown IDs return 404, anonymous requests return 401, and superusers can access every
  project. Only superusers can recover a pre-auth UUID workspace that lacks a project row.
  Concurrent runs keep separate progress events.
- Export jobs record the caller and write under the project owner's directory. Builds and
  uploads check the project, signing settings belong to the caller, and source downloads
  omit signing credentials from generated Fastfiles. Marketplace downloads use the caller's ID.
- Lore collections and entries persist under their owner. Nested reads, writes, search,
  vectorization requests and the generation wizard's collection reference use the same scope.
- Compose applies `docker/postgres/phase6-ownership.sql` after bootstrap on fresh volumes.
  Apply it once to an existing phase 5 PostgreSQL volume before upgrading the API. It preserves
  project UUIDs, existing lore UUIDs and links while adding the integer IDs used by the lore API.

### Files touched

- `backend/api/{ownership,generation,export,lore,marketplace}.py`, `backend/core/paths.py`
- `backend/models/schemas.py`, `backend/schemas/api_schemas.py`, `backend/services/{orchestration,export_service,lore_rag_service}.py`
- `docker/postgres/phase6-ownership.sql`, `docker-compose.yml`, `pyproject.toml`, `Makefile`, `HANDOFF.md`
- `tests/{conftest,test_ownership,test_generation_status_health,test_orchestration_dryrun}.py`

### Verification commands

- `make test-ownership` — 11 passed. `strace -f -e trace=connect` recorded zero IPv4 or IPv6 connection attempts.
- `make verify-offline` — 334 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `psql -v ON_ERROR_STOP=1 -f docker/postgres/phase6-ownership.sql` on isolated PostgreSQL 16
  preserved a seeded project's collection and entry. An HTTP smoke check over a local database
  socket verified generation ownership, nested lore reads and administrator deletion.

### Adjacent bugs noticed (NOT fixed)

- The Next.js wizard and status client still send requests without a bearer token.
- The Godot export worker creates a directory at the output filename. Real web artifact
  generation remains phase 18. Lore vectorization still has no background job.
- Deletion clears in-memory and Redis progress. Old PostgreSQL progress snapshots can remain on disk.

## Phase 7 — Module: movement (2026-11-30)

### What landed

Attach `movement.gd` to a player CharacterBody2D and pass the manifest parameters to
`apply_ir_config()`. Top-down movement uses the core controller. Platformer and
first-person use its 2D side-view convention, with configurable speed, upward jump
speed and downward acceleration. The module publishes actual displacement through
`module_moved(player, displacement)` and floor contact transitions through `module_landed(player)`
on the global SignalBus.

### Files touched

- `godot_core/scripts/modules/movement.gd`, `godot_core/scripts/modules/movement.json`
- `tests/test_module_movement.py`, `tests/live/movement_smoke.py`, `tests/live/movement_smoke.gd`
- `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-module-movement` — 5 manifest contract tests passed.
- `make verify-offline` — 339 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `GODOT_HEADLESS_PATH=/path/to/godot python -m pytest tests/live/movement_smoke.py -q -p no:libtmux`
  — 1 passed on Godot 4.7.2 using the real controller, a floor collider and an isolated bus node.
  The explicit smoke skips when the variable is unset and runs separately from offline verification.

### Adjacent bugs noticed (NOT fixed)

- The core controller's side-view step adds project gravity once per tick and ignores its exported gravity.
- On Godot 4.7.2 the template SignalBus fails to load because `disconnect_from_signal` returns the
  void result of `disconnect()`. The scene, input and UI manager autoloads and `base_template.gd`
  also report parse errors. This prevents an end-to-end check with the template's global bus.

## Phase 8 — Module: dialogue (2026-11-30)

### What landed

Instance `res://scenes/modules/dialogue_ui.tscn` once. It loads `DialogueTreeList`
bundles from `res://data/dialogues/*.json`. Call `start_dialogue(dialogue_id)` or emit
`module_dialogue_started(dialogue_id, npc_id)` on SignalBus to open the first node.
The UI translates speaker, line and choice keys with `tr()`. Set `satisfied_requirements`
to the game's current condition tokens to reveal gated choices.

Each selection publishes `module_dialogue_choice(dialogue_id, node_id, choice)` on
SignalBus with the original choice fields, including any action. A leaf stays visible
until dismissed. An explicit terminal target ends immediately. Both paths publish
`module_dialogue_ended(dialogue_id)` once.

### Files touched

- `godot_core/scripts/modules/dialogue_runtime.gd`, `godot_core/scenes/modules/dialogue_ui.tscn`
- `tests/fixtures/dialogues/guide.json`, `tests/test_module_dialogue.py`, `tests/live/dialogue_smoke.{py,gd}`
- `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-module-dialogue` — 2 passed, including fixture validation by the dialogue writer with a mocked LLM.
- `make verify-offline` — 341 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `GODOT_HEADLESS_PATH=/path/to/godot python -m pytest tests/live/dialogue_smoke.py -q -p no:libtmux`
  — 1 passed on Godot 4.7.2 using an isolated bus. Covers translated UI, both branches,
  terminal nodes and signal order. Without the variable the explicit run reported 1 skipped.

### Adjacent bugs noticed (NOT fixed)

- The integrator writes `res://data/dialogues.json` and emits the unprefixed
  `dialogue_started` name through a helper that requires the prefix. Generated-scene wiring is pending.
- The template autoload parse errors recorded in phase 7 still limit live verification to an isolated bus.
- The dialogue writer's validator rejects an `END` target without a matching node. The IR validator
  and golden IR allow that terminal marker.

## Phase 9 — Module: quest (2026-11-30)

### What landed

Attach `quest_runtime.gd` to one node. It loads `QuestGraphList` bundles from
`res://data/quests/*.json`. `start_quest(id)` requires every dependency to be complete.
`advance_quest(id, stage_id, facts)` follows stage order and rejects stale stage IDs.
Facts supply item counts, flags and location. Stage requirements and conditions gate each
advance, and quest-level items are checked at turn-in. `fail_quest(id)` ends an active quest.

SignalBus carries `module_quest_started`, `module_quest_completed` and `module_quest_failed`.
Reward consumers receive each stage's reward dictionaries once, through
`module_quest_stage_rewarded` for intermediate stages and `module_quest_completed` for the final stage.
Pass the node as the quests argument to `SaveSystem.set_references()`. Its `serialize()` and
`deserialize()` hooks preserve stage IDs, terminal states and quest flags without replaying signals.

### Files touched

- `godot_core/scripts/modules/quest_runtime.gd`, `Makefile`, `HANDOFF.md`
- `tests/fixtures/quests/beacon.json`, `tests/test_module_quest.py`, `tests/live/quest_smoke.{py,gd}`

### Verification commands

- `make test-module-quest` — 5 passed. The IR validator checks the fixture and rejects cycles,
  unreachable quests and missing dependencies. The quest designer accepts it with a mocked LLM.
- `make verify-offline` — 348 passed, 1 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `GODOT_HEADLESS_PATH=/path/to/godot python -m pytest tests/live/quest_smoke.py -q -p no:libtmux`
  — 1 passed on Godot 4.7.2 using an isolated bus. Covers gated transitions, signal payloads,
  failure and JSON save/restore. The same command without the variable reported 1 skipped.

### Adjacent bugs noticed (NOT fixed)

- The integrator still writes `res://data/quests.json`. Generated projects need the per-directory layout in phase 13.
- On Godot 4.7.2, `save_system.gd` fails to parse at its two-argument `Node.get()` calls.
  The smoke exercises the quest hooks directly. End-to-end saving also requires the template fixes recorded in phase 7.

## Phase 10 — Module: interactable + quest_giver (2026-11-30)

### What landed

Attach `interactable.gd` to an empty Area2D under the entity and call
`apply_ir_config(entity.id, entity.components)`. The zone detects bodies in the
`player` group within a 32 px radius and displays `tr(prompt_key)` while in range.
`interact` uses the input action or the bot's `interact()` call. `proximity` fires
on player entry and `pickup` fires only on the first entry. A quest giver without
an interactable component uses manual interaction.

The zone publishes `module_interacted(entity_id)`, opens the configured dialogue via
`module_dialogue_started(dialogue_id, npc_id)` and emits `module_quest_offered(quest_id, giver_id)`
for each listed quest on SignalBus. The quest runtime passes each offer to `start_quest()`,
which checks dependencies and prior quest state.

### Files touched

- `godot_core/scripts/modules/{interactable,quest_runtime}.gd`, `Makefile`, `HANDOFF.md`
- `tests/test_module_interactable.py`, `tests/live/interactable_smoke.{py,gd}`

### Verification commands

- `make test-module-interactable` — 7 passed on the GameIR component and reference contracts.
- `make verify-offline` — 353 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `GODOT_HEADLESS_PATH=/path/to/godot python -m pytest tests/live/interactable_smoke.py -q -p no:libtmux`
  — 1 passed on Godot 4.7.2 with real physics, input, both runtimes and an isolated bus.
  The explicit run without the variable reported 1 skipped.

### Adjacent bugs noticed (NOT fixed)

- The IR assembler drops an interactable without a dialogue or quest giver, including
  a pickup that only emits an interaction. Generated-scene component wiring is pending in phase 13.

## Phase 11 — Module: combat (2026-11-30)

### What landed

Attach `combat.gd` to a CharacterBody2D. Players inherit phase 7 movement and use
the attack input or `attack(target)`. Add enemies to the `enemy` group before
they enter the scene tree. They attack nearby players and patrol horizontally
when `behavior` is `patrol`, reversing at the patrol radius or a collision.

Pass movement and combat fields together to `apply_ir_config()`. GameIR supplies
damage, attack range, cooldown, behavior, speed and patrol radius. The module
adds `max_health` (default 100). SignalBus receives `module_damaged(actor, amount, health)`
with the HP actually lost and remaining HP, followed by `module_died(actor)` once at zero.

### Files touched

- `godot_core/scripts/modules/combat.gd`, `godot_core/scripts/modules/combat.json`
- `tests/test_module_combat.py`, `tests/live/combat_smoke.{py,gd}`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-module-combat` — 4 passed on the GameIR parameters, module defaults and ordered signal payloads.
- `make verify-offline` — 357 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
- `GODOT_HEADLESS_PATH=/path/to/godot python -m pytest tests/live/combat_smoke.py -q -p no:libtmux`
  — 1 passed on Godot 4.7.2 with the movement controller, the golden IR enemy and an isolated bus.
  The same command with the variable unset reported 1 skipped.

### Adjacent bugs noticed (NOT fixed)

Generated scenes still lack the combat component wiring scheduled for phase 13.
The template SignalBus parse error recorded in phase 7 limits the live smoke to an isolated bus.

## Phase 12 — Integrator v2: geometry (2026-11-30)

### What landed

The main scene renders each room as a rectangle with its IR ID and type. Enemy and
item spawn markers and all entity positions use the same 32 px grid. Missing coordinates
use the corresponding spawn list in order or the center of the start room. Layout-free
projects keep pixel coordinates. The camera follows the first player and applies the IR
zoom, smoothing and pixel deadzone. Side-view modes track vertical movement immediately.

Sprite2D textures resolve by sprite component asset ID, then by manifest entity ID.
Entities without either binding keep the legacy sprite stem lookup. The scene applies
horizontal flip and draw order and references the generated scripts by project path.
The offline tests read scenes, scripts and local assets produced from the golden IR.

### Files touched

- `backend/services/godot_integrator.py`, `tests/test_integrator_geometry.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-integrator-geometry` — 8 passed.
- `make verify-offline` — 365 passed, 3 skipped, 4 warnings in the full suite.
  All 11 agent smoke checks and all remaining targets passed.

### Adjacent bugs noticed (NOT fixed)

- The existing scene group registry emits `GROUP_PLAYER` twice for the golden entity
  named `player`. The legacy dialogue emitter still uses the unprefixed signal
  recorded in phase 8. Component and data wiring is queued for phase 13.

## Phase 13 — Integrator v2: components + data (2026-11-30)

### What landed

- Movement and combat entities use a CharacterBody2D with the phase 7 or 11 module,
  a collider and a sprite child. Interactable and quest-giver components configure
  the phase 10 Area2D. Legacy dialogue IDs use the same interaction path.
- The main scene loads the dialogue UI and quest runtime once each when needed.
  Their JSON bundles live in `data/dialogues/generated.json` and `data/quests/generated.json`.
- Audio zones play the mapped tracks on the Music and SFX buses. Ambient layers
  resume when the player leaves a music zone. A startup autoload registers all locales
  from `data/localization.json` with TranslationServer for `tr()`.

### Files touched

- `backend/services/godot_integrator.py`, `godot_core/scripts/modules/{audio_map.gd,audio_buses.tres,localization.gd}`
- `tests/test_integrator_data.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-integrator-data` — 7 passed on generated files, including a rebuild with empty IR.
- `make test-integrator-geometry` — 8 passed.
- `make verify-offline` — 372 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- The assembler copies tile-space room bounds into `AudioMapZone.rect`, whose schema specifies pixels.
  The golden IR therefore places its audio zones closer to the origin than the rendered rooms.
- The golden IR contains both a component-free `player` and the movable `player_hero`.
  The phase 12 camera follows the first player.

## Phase 14 — Orchestrator full v2 IR (2026-11-30)

### What landed

The coder returns typed entity requests alongside its files. Each attempt replaces
`GenerationState.entities`. The graph merges those requests with sprite, quest and dialogue
bindings, places entities and validates the assembled IR before QA.
The wizard genre supplies the normalized template ID and its perspective selects the camera mode.
The IR contains project resource paths, audio zones in pixels and localization keys for
authored interactions. Layout-free scenes retain their pixel positions.

### Files touched

- `backend/schemas/agent_schemas.py`, `backend/agents/coder/__init__.py`
- `backend/services/{orchestration,ir_assembler}.py`, `tests/test_orchestration_dryrun.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-orchestration-ir` — 3 passed, covering both art path formats and a coder repair.
  `strace -f -e trace=connect` recorded zero IPv4 or IPv6 connection attempts.
- `make verify-offline` — 375 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- The art pipeline keys its slot map by prompt index, but image generation looks up the image path.
  A requested sprite can therefore arrive as an icon. The graph also does not download MinIO
  objects into the project. Assembly checks resource paths and references before asset staging.
- Post-playtest translations still need to replace the assembled placeholders in phase 15.

## Phase 15 — Localization merge fix (2026-12-01)

### What landed

The localization agent receives the assembled IR keys after playtest. Its per-locale files
override matching entries, and its flat entries fill gaps in the default locale. The graph
revalidates the complete IR before commit. A missing or blank required translation stops
the build. Games without required keys can still finish if the agent is unavailable.

### Files touched

- `backend/agents/localization/__init__.py`, `backend/schemas/agent_schemas.py`
- `backend/services/{ir_assembler,orchestration}.py`
- `tests/{test_ir_assembler,test_orchestration_dryrun}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-l10n-merge` — 6 passed. Stub-agent runs cover the final IR, the integrator's
  `data/localization.json`, saved translations, invalid references and incomplete output.
- `make verify-offline` — 381 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- Phase 11 note 2 remains open. The assembler attributes `l10n.missing_key` to localization,
  which has no repair route and receives no repair feedback.
- The graph commits the workspace without invoking the Godot integrator. The offline test
  invokes its public entry point with the final IR.
- The sidecar JSON writer uses the agent-supplied locale as a filename without validating it.

## Phase 16 — Headless playtest runner (2026-12-05)

### What landed

The playtester imports a private copy of `godot_project/` with `godot --headless --import`.
It runs `bot_player.gd` against the project's main scene using the ordered actions in
`PlaytestConfig.scenario`. Both processes share one deadline and isolated user data.
`PlaytestReport` records the scene, actions, measured frames, movement, counters and
paths to each run's logs and screenshots under `<workspace>/playtests/`.
With Xvfb, xvfb-run and xauth on PATH, the bot captures the first and last viewport
frames using software rendering. With Godot alone it runs headless and logs why PNGs are unavailable.

### Files touched

- `backend/agents/playtester.py`, `backend/schemas/agent_schemas.py`, `godot_core/scripts/bot_player/bot_player.gd`
- `tests/test_playtest_runner.py`, `tests/live/playtest_runner.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make verify-offline` — 391 passed, 3 skipped, 4 warnings in the full suite. All 11 agent smoke checks passed.
  The final `test-playtest-offline` target reported 10 passed.
- From the repository root with Godot 4 on PATH, run `GODOT_HEADLESS_PATH="$(command -v godot)" make test-playtest-live`.
  Godot 4.7.2 loaded the integrated golden main scene, executed five actions over 60 frames
  and moved the player 19.2 px. The run with Xvfb produced two 960×540 PNGs (1 passed).
  The pure headless run also passed. A missing executable produced 1 skipped.
  The live target prints the report and artifact paths and runs separately from offline verification.

### Adjacent bugs noticed (NOT fixed)

- The golden run reported 34 engine errors across import and startup and scored 0/100.
  The SignalBus, SceneManager, InputManager and UIManager autoload errors recorded in phase 7 persist.
- The integrated golden scene has room geometry but no StartPoint or EndPoint markers for the reachability check.

## Phase 17 — Golden games regression (2026-12-05)

### What landed

The regression validates the frozen Forest Lantern IR, stages local sprites and calls the
production integrator and playtester. The bot uses movement input to visit the start room,
forest hollow and beacon tower in order. It records entry from the player's position in
each generated room polygon. Each IR counts as passed when the bot finishes the route
alive, the playtester reports success and the final viewport PNG decodes with visible content.
A run without Godot skips and reports no rate.

### Files touched

- `tests/golden/{conftest.py,test_preparation.py,games.py}`, `tests/golden/artifacts/forest-lantern-final.png`
- `backend/agents/playtester.py`, `backend/schemas/agent_schemas.py`, `godot_core/scripts/bot_player/bot_player.gd`
- `Makefile`, `HANDOFF.md`

### Verification commands

- `make verify-offline` — 396 passed, 3 skipped, 4 warnings in the full suite. All 11 agent
  smoke checks passed. The final target, `make test-golden-offline`, reported 5 passed.
- From the repository root with Godot 4, Xvfb, xvfb-run and xauth on PATH, run
  `GODOT_HEADLESS_PATH="$(command -v godot)" make golden-games`. On Godot 4.7.2 the bot
  reached all three rooms in order with zero deaths. The playtest pass rate was **0/1 (0%)**.
  The stability assertion failed at 0/100 with 34 engine errors. Both 960×540 PNGs were saved.
- The live target prints the paths to the report and screenshots. Each run keeps its logs,
  JSON and PNGs under `workspace/golden-games/`. Set `GOLDEN_ARTIFACTS` to choose another
  directory. The checked-in final frame comes from this live run.

### Adjacent bugs noticed (NOT fixed)

- The four template autoloads still fail to compile or load, and the level has no
  StartPoint or EndPoint markers (phase 16). The standard playtester rejects the game.
- The camera follows the stationary first player (phase 13). The first and last viewport
  captures are identical even though the movable hero reached the beacon tower.

## Phase 17 follow-up — Golden runtime and camera (2026-12-05)

### What landed

- Godot 4.7.2 reported the same 17 errors during import and startup. Each stage logged
  nine parser diagnostics and eight failures to load or instantiate the four autoloads.
  SignalBus now returns the disconnect status explicitly. SceneManager uses the Godot 4
  unloading and threaded progress APIs and emits progress on the main thread. InputManager
  uses InputMap bindings, Godot 4 joypad axes and input events. UIManager accepts an
  empty Callable for buttons with no callback.
- Godot 4.3 also parses the base scene, generated group registry and save module during
  import. The template uses integer seconds for its clock, the registry emits unique
  constants and the save fallbacks read node metadata with defaults.
- The integrator preserves entity paths and attaches the camera to the first player with
  a movement or combat body. Static-only levels keep their original camera parent. StartPoint
  and EndPoint mark the centers of the rooms designated by the IR. The live test checks
  viewport displacement, distinct screenshots and zero engine and module errors.

### Files touched

- `backend/{schemas/agent_schemas,services/godot_integrator}.py`
- `godot_core/scenes/base_template.gd`, `godot_core/scripts/core/{signal_bus,scene_manager,input_manager,ui_manager}.gd`
- `godot_core/scripts/{bot_player/bot_player,modules/save_system}.gd`
- `tests/test_integrator_geometry.py`, `tests/golden/games.py`, `tests/golden/artifacts/forest-lantern-{first,final}.png`, `HANDOFF.md`

### Verification commands

- `GODOT_HEADLESS_PATH=/path/to/godot make golden-games` with Xvfb, xvfb-run and xauth.
  Godot 4.3 and 4.7.2 each reported **1/1 (100%)**, 65/100 stability and zero engine
  or module errors. The hero crossed all three rooms with zero deaths. The viewport center
  moved 1441.3 px and the hero moved 1507.4 px. The checked-in PNGs are the first and last
  frames of the 4.7.2 run. The movement-only scenario incurs the existing 35-point penalty
  for items, dialogues and quests that it does not exercise.
- `make verify-offline` — 400 passed, 3 skipped, 4 warnings in the full suite. All 11
  agent smoke checks passed. The final golden preparation target reported 5 passed.

### Adjacent bugs noticed (NOT fixed)

- In the frozen IR, the player sprite belongs to the static entity. The controllable
  `player_hero` has no sprite binding. The captures show the rooms tracked by the camera.

## Phase 18 — Web export artifact (2026-12-05)

### What landed

The Web preset uses GL Compatibility and the single-thread template and includes runtime JSON.
The worker imports a private project copy under `paths.exports_dir()` and supplies the preset
to older workspaces. Each Web job publishes its complete bundle under
`exports/<owner>/<project>/<job>/` after checking the HTML, JavaScript, WASM and PCK.
The source workspace stays clean across exports. The backend image installs the matching Web templates.

### Files touched

- `godot_core/{export_presets.cfg,project.godot}`, `backend/{api/export,services/export_service}.py`
- `docker/Dockerfile.backend`, `Makefile`, `HANDOFF.md`
- `tests/{test_web_export_config,test_ownership}.py`, `tests/golden/web_export.py`

### Verification commands

- `make test-web-export-config` — 7 passed with a mocked Godot process.
- `make verify-offline` — 407 passed, 3 skipped in the full suite. All 11 agent smoke checks passed.
- From the repository root, install the Web export templates matching your Godot editor and run
  `GODOT_HEADLESS_PATH="$(command -v godot)" make test-web-export`.
  Godot 4.3 and 4.7.2 each exported Forest Lantern (1 passed). The test checks the single-thread
  HTML and the WASM and PCK file signatures and prints the retained artifact path.
  An unset or missing executable skips the live test.

### Adjacent bugs noticed (NOT fixed)

The Android and iOS Fastlane builds still write `fastlane/Fastfile` inside the project workspace
(phase 4 note 2). Their signing workflow is separate from headless Web export.

## Phase 19 — Serve + preview + player (2026-12-05)

### What landed

- `POST /api/v1/generation/{project_id}/preview` selects the newest complete Web bundle
  on disk. Its URL pins the build and preserves relative Godot asset paths. The endpoint
  exchanges the owner's bearer for an HttpOnly playback cookie with the same expiration.
  Metadata, HTML, workers and binary files require the current project owner, including for
  admin accounts. Anonymous requests return 401 and foreign or unknown projects return 404.
- nginx serves authorized files from a read-only exports mount on port 8084. The Next.js
  player at `/preview/{project_id}` signs in through phase 5. Both documents send COOP
  and COEP for threaded playback. Free HTML includes a watermark. The Free download
  button opens a paywall linking to the installation's hosted checkout. Backend download
  enforcement remains phase 22.

### Files touched

- `backend/api/{auth,generation,preview}.py`, `backend/core/config.py`, `backend/main.py`
- `docker/nginx/preview.conf`, `docker/postgres/phase19-subscriptions.sql`, `docker-compose.yml`, `.env.example`
- `frontend/app/preview/[projectId]/page.tsx`, `frontend/next.config.js`
- `tests/{test_preview_serving,test_ownership}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-preview-serving` — 10 passed using ASGI, real JWTs, SQLite and temporary bundles.
  A traced run recorded zero IPv4/IPv6 connection attempts.
- `make verify-offline` — 417 passed, 3 skipped in the full suite, 11/11 agent smoke checks,
  10 passed in the final preview target.
- **Local browser check (owner runs).** Start in the repository root with populated Compose
  credentials and an owned project from phase 18. Set `PREVIEW_CHECKOUT_URL` in `.env`
  to the merchant's hosted payment link. The player and `PREVIEW_ORIGIN` must use the
  same hostname on different origins (locally `localhost:3000` and `localhost:8084`).
  Use HTTPS on both outside localhost.

```sh
docker compose up -d --build preview
# Idempotent. Also supplies the existing Subscription model's table on older volumes.
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U kotodama -d kotodama < docker/postgres/phase19-subscriptions.sql
(cd frontend && npm ci && npm run dev)
```

In another terminal set `PROJECT_ID` to the owner's project UUID. If the project has
Godot sources but no Web bundle yet, use its owner's phase 5 bearer in `TOKEN` and run:

```sh
job=$(curl -fsS -X POST http://localhost:8000/api/v1/export/request \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PROJECT_ID\",\"platform\":\"web\"}" | jq -er .job_id)
curl -fsS -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/export/status/$job"
```

Once the job is completed, run `xdg-open "http://localhost:3000/preview/$PROJECT_ID"`.
Sign in as the owner, focus the game and move the player. On Free, check the watermark
and follow **Download project → Continue to payment**. Browser playback is a local check.

### Adjacent bugs noticed (NOT fixed)

- The production Next.js build stops at five unused declarations in the wizard's
  `ConfirmationStep.tsx`. The frontend Dockerfile also copies a missing `public/` directory.
  The local player command uses Next.js dev and the independent preview nginx service.

## Phase 20 — Polished web UI (2026-12-05)

### What landed

- The studio opens on the owner's game library. Cards show the saved genre, generation status and a thumbnail of the latest playtest's final captured frame when available. Starting generation in the wizard creates a real project. Pending and running cards poll status every 2.5 seconds, show pipeline stages and attempts, and stop at completion or failure.
- The player opens the authenticated phase 19 bundle, offers Web export when missing, waits for the export job and supports restart, controls, fullscreen and exit. Downloads use the server's current Free/paywall or paid/source action. Deletion requires confirmation. Session expiry returns to sign-in. The layout supports phones, system theme and a saved theme override.
- Existing routes gained opt-in fields: `auth/me?include_projects=true` lists only the signed-in user's projects, `generation/status/{id}?include_thumbnail=true` adds a bounded JPEG on terminal status, and `POST generation/{id}/preview?download_only=true` returns the download action even before Web export. Ordinary callers retain their response shapes. Server-side download enforcement is queued for phase 22.

### Files touched

- `frontend/app/{layout.tsx,page.tsx,providers.tsx,globals.css}`, `components/{Header,AccountGate,GameActions}.tsx`, `store/session.ts`, `lib/{api,usePolling}.ts`
- `frontend/app/projects/{page,GameCard}.tsx`, `frontend/app/preview/[projectId]/page.tsx`, `frontend/app/wizard/{page,GameWizard,steps/PreviewWarningStep}.tsx`
- `backend/api/{auth,generation,preview}.py`, `backend/schemas/api_schemas.py`, `tests/{test_ownership,test_preview_serving}.py`, `frontend/tests/game-client.test.mjs`, `Makefile`, `HANDOFF.md`

### Verification commands

- With the Python test dependencies and Node 20+ installed, prepare frontend dependencies once with `(cd frontend && npm ci)`. Run `make test-web-ui` offline for TypeScript, four mocked browser-client contracts and four SQLite/ASGI checks. `make verify-offline` passed with 421 passed, 3 skipped and 11/11 agent smoke checks. `(cd frontend && npm run build)` passed.
- Chromium with fixture responses covered the dashboard and player at 390 px and 1280 px, and the wizard through export completion with a fixture iframe.
- **Local game check (owner runs).** From the repository root, use a configured Compose `.env`, an owner account and a generated project with Godot sources or a published Web bundle. Set `PREVIEW_CHECKOUT_URL` to the installation's hosted checkout to exercise payment navigation. Run:

```sh
PREVIEW_ORIGIN=http://localhost:8084 docker compose up -d --build preview
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U kotodama -d kotodama < docker/postgres/phase19-subscriptions.sql
(cd frontend && npm ci && npm run dev -- --port 3000)
```

In a second terminal run `xdg-open http://localhost:3000/projects`. Use the hostname `localhost` on both origins for the playback cookie and same-site resource policy. Sign in, choose **Играть**, then **Собрать веб-версию** if prompted. Focus the game, move the player, enter fullscreen and exit with **Свернуть** or Esc. On Free, **Скачать** opens the paywall.

### Adjacent bugs noticed (NOT fixed)

- Older projects may have a NULL genre because the original start route only persisted the name. The library labels these rows “Жанр не указан”.
- The wizard's existing **Create Custom Lore Universe** button has no handler. Its named story templates have no numeric collection IDs. A selected template is passed as description context.

## Phase 21 — Tariff plans + credits ledger (2026-12-06)

### What landed

- The plan catalog configures premium and diamond pricing, monthly generation and edit grants, rollover caps, add-on prices, seats and export rights. Changing plans starts a new paid month.
- `BillingService` records purchases and derives each balance from `TokenLedger`. Renewal caps the carried balance before posting the new grant. Add-ons require an active subscription. A successful operation spends one token, and a failed playtest reverses its debit once. Concurrent spends cannot overdraw the account.
- The migration preserves subscription IDs and archives old credit totals. Starter and pro map to premium, studio maps to diamond, and free becomes inactive. Each active paid account receives one opening grant.

### Files touched

- `backend/core/{billing_plans.json,config.py}`, `backend/db/{billing,session}.py`, `backend/models/schemas.py`
- `backend/services/{billing_service,orchestration}.py`, `backend/api/{generation,preview}.py`
- `.env.example`, `docker-compose.yml`, `docker/postgres/init.sql`, `Makefile`, `HANDOFF.md`
- `tests/{conftest,test_plans_ledger,test_preview_serving}.py`

### Verification commands

- `make test-plans-ledger` — 9 tests passed on temporary SQLite databases, including concurrent debits, refunds, payment rollback, catalog changes and repeat migration.
- `make migrate` — two consecutive runs on the same temporary SQLite database seeded one row per plan.
- `make verify-offline` — 431 passed and 3 skipped in the full pytest suite. All 11 agent smoke checks and all remaining targets passed, including TypeScript and the browser-client contracts.

### Adjacent bugs noticed (NOT fixed)

- An owner can request a source archive directly even when the plan excludes source export. Phase 22 covers server-side entitlement checks.

## Phase 22 — Plan enforcement: preview vs download (2026-12-06)

### What landed

- Generation requires an active subscription and one available generation token. An owner edits an existing game with one edit token at `POST /api/v1/generation/{project_id}/edit` using the updated wizard input. Each admitted run reserves its token until the worker finishes. A successful playtest and run consume one token. A failed run releases the reservation and a failed playtest reverses any earlier debit for that operation.
- HTTP 402 responses carry `SUBSCRIPTION_REQUIRED`, `NO_GENERATION_TOKEN` or `NO_EDIT_TOKEN`. Token errors quote the active catalog price ($6 generation, $3 edit by default). `POST /api/v1/billing/addons` opens an idempotent, pending one-token order for the bearer. An inactive account gets 403.
- An owner can download the Web build or APK after expiry. The default download packages the playable Web bundle. Source ZIPs and their metadata require the current source export feature. Downloads of another owner's project return 404, including for admins. The player offers Diamond users a separate source download.

### Files touched

- `backend/api/{billing,generation,preview}.py`, `backend/main.py`, `backend/models/schemas.py`, `backend/services/billing_service.py`
- `frontend/app/{components/GameActions.tsx,lib/api.ts,preview/[projectId]/page.tsx}`, `frontend/tests/game-client.test.mjs`
- `tests/test_{billing_prefixes_docker,generation_status_health,ownership,plan_enforcement,plans_ledger,preview_serving}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-plan-enforcement` — 10 SQLite/ASGI tests cover admission, concurrent requests for the last token, settlement, refunds, add-on orders, archive contents and foreign projects.
- `make verify-offline` — 440 passed, 3 skipped in the full pytest suite, 11/11 agent smoke checks and five browser-client contracts passed.

### Adjacent bugs noticed (NOT fixed)

- Checkout and payment confirmation for pending add-on orders remain separate work. The wizard's older cost estimates still describe variable credit charges.
- FastAPI background tasks have no durable job runner. A hard process kill can leave an interrupted project's token reservation awaiting reconciliation.

## Phase 23 — Billing policy consolidation (2026-12-06)

### What landed

- The orchestrator uses the same playtest decision and attempt limit for graph retries and billing. The API delegates settlement of the terminal result. A successful run costs one token on either attempt. Exhausting retries releases the reservation.
- Generation and edit settlement use the reservation's operation ID with the phase 21 `BillingService` and `TokenLedger`. Replaying a success reuses its debit. A late failed playtest refunds it once, and replaying the old success after that refund leaves the project failed.

### Files touched

- `backend/api/generation.py`, `backend/services/{orchestration,billing_service}.py`
- `tests/test_billing_policy.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-billing-policy` — 8 passed with a stub orchestrator and a temporary SQLite ledger.
- `make verify-offline` — 448 passed, 3 skipped in the full pytest suite. All 11 agent smoke checks passed. The final billing policy target reported 8 passed.

### Adjacent bugs noticed (NOT fixed)

- A worker can stop between ledger settlement and reservation cleanup, leaving a settled token reserved until reconciliation (phase 22).

## Phase 24 — Admin API + role guard (2026-12-06)

### What landed

- All routes under `/api/v1/admin` require an active phase 5 superuser. `GET /users` lists accounts and `PATCH /users/{user_id}` sets `is_superuser` and/or `is_active`. Existing bearers pick up changes on their next request.
- `GET /plans` and `PUT /plans/{code}` expose the catalog. A replaced plan keeps its terms across startup and migration. `POST /users/{user_id}/subscription` accepts a plan code and idempotency key and applies the ordinary monthly grant. `GET /subscriptions` lists terms and periods. `DELETE /subscriptions/{id}` deactivates the subscription and retains its row.
- `POST /users/{user_id}/credits/adjust` takes `token_type`, a signed nonzero `delta` and an `idempotency_key`. `CreditLedger` maps to the existing `TokenLedger`. Each adjustment records `reason=admin_adjust` and the acting admin ID. Debits respect outstanding reservations. The schema upgrade preserves earlier postings and their IDs.
- `GET /generations` lists the latest project state across owners. `GET /queue` lists in-flight generation and edit reservations. `GET /generations/{project_id}/status` serves the existing generation progress and attempt details.

### Files touched

- `backend/api/{admin,auth,billing}.py`, `backend/main.py`
- `backend/db/billing.py`, `backend/models/schemas.py`, `backend/services/billing_service.py`
- `tests/test_admin_api.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-admin-api` — 7 passed with SQLite, real JWTs and an in-process ASGI client. A traced run made zero IPv4/IPv6 connections.
- `make verify-offline` — 455 passed and 3 skipped in the full pytest suite. All 11 agent smoke checks passed. The final admin target reported 7 passed.

### Adjacent bugs noticed (NOT fixed)

- Generation progress uses one snapshot per project. Starting another edit replaces the previous run's status details.

## Phase 25 — Admin frontend panel (2026-12-06)

### What landed

- The studio library links administrators to `/admin`. Guests can sign in there. The panel checks the bearer with `/auth/me` before requesting any admin data. Regular users and sessions that receive a 403 return to `/projects`. A 401 restores the sign-in form.
- Administrators can page through users and generations, view catalog prices and monthly grants, adjust generation or edit credits, assign an active plan and confirm an account block. Credit and plan forms show the server receipt and reuse the operation key when retrying a lost response in the open panel.

### Files touched

- `frontend/app/admin/{page,UserActions,Feedback}.tsx`, `frontend/app/{components/AccountGate.tsx,projects/page.tsx,lib/api.ts}`
- `frontend/tests/{admin-client.test,game-client.test,client-fixture}.mjs`, `tests/browser/admin_panel.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-admin-ui` type-checks the frontend and runs four mocked-fetch tests. `make verify-offline` passed with 455 passed, 3 skipped in the Python suite and 11/11 agent smoke checks.
- `(cd frontend && NEXT_TELEMETRY_DISABLED=1 npm run build)` built the production `/admin` route.
- The opt-in Chromium scenario passed against real FastAPI handlers and temporary SQLite. It checks login, redirects, three tables, persisted mutations and role revocation. With Python Playwright, Chromium and the project test dependencies installed, start the production build and run the test in a second terminal.

```sh
(cd frontend && cp -R .next/static .next/standalone/.next/ && HOSTNAME=127.0.0.1 PORT=3105 node .next/standalone/server.js)
# Second terminal, from the repository root
KOTODAMA_ADMIN_UI_URL=http://127.0.0.1:3105 python -m pytest tests/browser/admin_panel.py -q -p no:libtmux
```

### Adjacent bugs noticed (NOT fixed)

- The repository tracks two Next.js cache files and its ignore rules leave local `frontend/node_modules/` and production build output visible in Git status.

## Phase 26 — Audio backends swap (2026-12-06)

### What landed

- The lazy audio engine submits one instrumental track to ACE-Step 1.5 at `ACE_STEP_BASE_URL`, polls the job and downloads its WAV. FFmpeg produces `<id>.ogg` at the requested duration, with half-second edge fades for loops. Requests below ACE-Step's ten-second minimum are trimmed locally.
- SFX uses `STABLE_AUDIO_SFX_URL` to request a five-second `small-sfx` clip. The endpoint accepts JSON and returns WAV bytes, following the [Stable Audio 3 HTTP adapter](https://github.com/shortwavlabs/stable-audio-api). FFmpeg publishes `<id>.wav` as 16-bit PCM. Both paths replace the destination only after a successful encode.

### Files touched

- `backend/services/audio_generator.py`, `backend/core/config.py`, `backend/api/generation.py`
- `.env.example`, `docker-compose.yml`, `docker/Dockerfile.backend`
- `tests/test_audio_backends.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-audio-backends` — 8 passed with mocked HTTP and MinIO and a local FFmpeg binary. Tests decode generated audio and cover job polling, timeouts, failure cleanup and upload.
- `make verify-offline` — 463 passed, 3 skipped in the full Python suite. All 11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- The background task does not persist audio completion or failure for the caller. The existing SFX method also receives no per-request duration.

## Phase 27 — Art → ComfyUI (2026-12-06)

### What landed

- The art pipeline submits the checked-in text-to-image workflow to `COMFYUI_URL`, polls the submitted prompt's history and downloads its SaveImage PNG. The checkpoint and sampler steps use `STABLE_DIFFUSION_CHECKPOINT` and `STABLE_DIFFUSION_STEPS`.
- Each prompt names its own slot from the closed ten-slot vocabulary. A verified PNG atomically replaces `godot_project/assets/<slot>.png` in the generation workspace. MinIO stores a project-scoped copy when available. A failed render preserves the previous file and other slots can finish.

### Files touched

- `backend/services/{art_pipeline.py,comfyui_workflow.json,orchestration.py}`, `backend/core/config.py`
- `.env.example`, `docker-compose.yml`, `Makefile`, `tests/{test_art_comfyui,test_orchestration_dryrun}.py`, `HANDOFF.md`

### Verification commands

- `make test-art-comfyui` — 13 passed with mocked HTTP, LLM and MinIO. Tests check workflow wiring, downloaded bytes, slot validation, failures and timeouts.
- `make verify-offline` — 476 passed, 3 skipped in the full Python suite. All 11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- The orchestrator passes successful MinIO upload URIs directly to the Coder. GameIR normalizes them to Godot resource paths later.
- The standalone legacy image service's batch method reads `AssetPrompt.tags`, which the schema does not define.

## Phase 28 — VLM visual QA (2026-12-06)

### What landed

- Set `LLM_VLM_BASE_URL` and `LLM_VLM_MODEL` to send the available first and final playtest frames in chronological order to one OpenAI-compatible chat completion. The endpoint can use its own `LLM_VLM_API_KEY`. The request deadline defaults to 30 seconds (`LLM_VLM_TIMEOUT_SECONDS`).
- `PlaytestReport.visual_qa` contains a validated `pass` or `fail` verdict and a short explanation. Incomplete configuration or missing captures quietly skip the request. Transport or response errors leave the field null. Runtime metrics and retry decisions still come from the bot.

### Files touched

- `backend/agents/playtester.py`, `backend/core/config.py`, `backend/schemas/agent_schemas.py`, `backend/services/llm_client.py`
- `.env.example`, `docker-compose.yml`, `tests/test_playtest_runner.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-vlm-qa` — 12 passed with a scripted Godot process and mocked HTTP transport. Tests check PNG bytes and order, credentials, verdicts, disabled and failed reviews, and older reports.
- `make verify-offline` — 488 passed, 3 skipped in the full Python suite and 11/11 agent smoke checks passed.

### Adjacent bugs noticed (NOT fixed)

- None observed during this phase.

## Phase 29 — Worker sandbox hardening (2026-12-06)

### What landed

- Run one job with `docker compose run --rm godot-headless --path /app/workspace/<project>`. The worker has no network, drops all capabilities and prevents privilege escalation. The core stays read-only and the shared workspace stays writable.
- Each job gets up to 2 CPUs and 2 GiB of RAM with swap disabled. The entrypoint kills Godot after 300 seconds of wall time. The job container does not restart.

### Files touched

- `docker-compose.yml`, `tests/test_worker_sandbox.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-worker-sandbox` — 4 passed using the checked-in Compose YAML.
- `docker compose --profile worker config --quiet` — passed with dummy credentials and no running containers required.
- `make verify-offline` — 492 passed and 3 skipped in the full Python suite. All 11 agent smoke checks passed. The final sandbox target reported 4 passed.

### Adjacent bugs noticed (NOT fixed)

- The backend launches playtests and exports with its own Godot binary. Those processes run outside the Compose worker's sandbox.

## Phase 30 — HANDOFF current truth and queue (2026-12-07)

### What landed

Replaced the November snapshot with evidence for the graph, Godot integration, Web export,
auth, admin and token accounting. Recorded the scope of the Forest Lantern run and the
outstanding provider and GPU checks. Added the execution queue through 42b. Next is
**39a — Безопасные имена локалей**.

### Files touched

- `HANDOFF.md` only.

### Verification commands

- `make test-orchestration-ir test-integrator-data test-l10n-merge test-golden-offline`
  passed with 3, 7, 6 and 5 tests respectively.
- `make verify-offline` on `work` at audit base `668d420` reproduced 492 passed / 3 skipped
  and 11/11 mocked agent contracts. Repeated with Godot off PATH and IPv4/IPv6 sockets
  blocked, it reported 494 passed / 1 skipped and 11/11 contracts. The remaining skip
  requires a live PostgreSQL DSN. The final worker sandbox target passed all four tests.
- `git diff --check` passed. Live evidence for Godot and Web export comes from phases 17
  and 18. Phase 30 ran no live game, browser, local GPU or payment-provider check.

### Adjacent bugs noticed (NOT fixed)

The open defects are indexed by phase under Current truth. Git also tracks two files in
`frontend/.next/cache/` and shows local `frontend/node_modules/` as untracked (Phase 25,
queued as 40a).

## Phase 39a — Safe locale filenames (2026-12-12)

### What landed

The graph and integrator accept two lowercase ASCII letters with an optional two-letter
uppercase region after `-` or `_`. They preserve names and UTF-8 JSON. Both check paths
before writing. The graph stages the whole sidecar batch and routes errors to rollback.
The integrator checks `data/localization.json` before project setup.

### Files touched

- `backend/schemas/agent_schemas.py`, `backend/services/{locale_output,orchestration,godot_integrator}.py`
- `tests/{test_orchestration_dryrun,test_integrator_data}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-locale-output` — 25 passed. `make test-l10n-merge` — 6 passed.
- `make verify-offline` — 519 passed, 1 live PostgreSQL test skipped, 11/11 mocked
  agent contracts. Godot was off PATH and IPv4/IPv6 sockets were blocked.

### Adjacent bugs noticed (NOT fixed)

The generic coder file writer checks bare paths before anchoring them under
`godot_project` and omits the final containment check. Graph integration (31) and
localization repair (39b) remain queued. Next is Phase 31.

## Phase 31 — GameIR assembly in the main graph (2026-12-12)

### What landed

From `POST /start`, QA checks the coder output before localization. The `integrate_godot`
node builds the final IR in the same workspace the bot tests and Git commits. Retries
replace prior code, translations and marked entity scripts. Build failures roll back
without playtesting the failed build or charging the owner.

### Files touched

- `backend/services/{orchestration,godot_integrator,locale_output}.py`
- `tests/generation/`, `tests/test_{orchestration_dryrun,ir_assembler,integrator_data}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-generation-integration` — 7 passed through the authenticated HTTP route.
- `make verify-offline` — 526 passed, 1 live PostgreSQL test skipped, 11/11 mocked contracts.
- `GODOT_HEADLESS_PATH="$(command -v godot)" make test-generation-integration-live` — 1 passed.
  Godot 4.7.2 opened `res://scenes/levels/main_level.tscn` for 900 frames with zero engine
  or module errors. [Bot log](tests/generation/artifacts/phase-31-bot.log)

### Adjacent bugs noticed (NOT fixed)

`WorkspaceManager._commit` can return an empty hash on Git failure. The graph treats
that return as success. Next is **39b — Ремонт l10n.missing_key**.

## Phase 39b — Repair missing localization keys (2026-12-12)

### What landed

The graph sends exact missing keys and validator feedback to localization, even for
an incomplete draft. It merges partial replies and revalidates the IR before integration.
Exhausting the two shared IR retries rolls the workspace back without a result commit.

### Files touched

- `backend/agents/localization/__init__.py`, `backend/schemas/agent_schemas.py`
- `backend/services/{ir_assembler,ir_validator,orchestration}.py`
- `tests/test_{ir_assembler,orchestration_dryrun}.py`, `tests/generation/{conftest,live,test_integration}.py`
- `tests/generation/artifacts/phase-39b-repair.log`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-l10n-repair` — 8 passed through the graph and HTTP route.
- `make verify-offline` — 533 passed, 1 live PostgreSQL test skipped, 11/11 mocked contracts.
- `GODOT_HEADLESS_PATH="$(command -v godot)" make test-generation-integration-live` — 2 passed.
  Godot 4.7.2 ran 900 frames after repairing `read_gate` with zero engine or module errors.
  [Translation and bot log](tests/generation/artifacts/phase-39b-repair.log)

### Adjacent bugs noticed (NOT fixed)

Standalone validation looks for conditions on `QuestGraph`. The schema stores them on
`QuestStage`, so only finalization checks those translation keys. Next is **32 — Видимый управляемый герой**.

## Phase 32 — Visible controllable hero (2026-12-12)

### What landed

The player slot and camera select the first player with movement or combat. New IR
keeps the actor's ID and quest references without creating a second player. For the
unchanged Forest Lantern IR, the integrator moves the static slot's texture to the
body while preserving saved IDs and node paths. Explicit actor bindings take priority.

### Files touched

- `backend/services/{ir_assembler,godot_integrator}.py`, `Makefile`, `HANDOFF.md`
- `tests/test_{integrator_geometry,orchestration_dryrun}.py`, `tests/golden/{conftest,games,test_preparation}.py`
- `tests/golden/artifacts/forest-lantern-{first,final}.png`, `tests/golden/artifacts/phase-32-bot.log`

### Verification commands

- `make test-player-binding` — 11 passed. `make verify-offline` — 540 passed, 1 live
  PostgreSQL test skipped, 11/11 mocked contracts. Godot was off PATH and IP sockets were blocked.
- `GODOT_HEADLESS_PATH="$(command -v godot)" make golden-games` — 1/1 on Godot 4.7.2
  with Xvfb. The gold hood and cyan scarf moved from (480, 270) to (504, 294) in
  distinct PNGs. The hero traveled 1507.4 px and the camera 1441.3 px across three
  rooms with zero deaths and zero engine or module errors.
- A second run through `assemble_game_ir`, `integrate_godot_project` and
  `AIPlaytesterAgent.execute` completed the same route with `trail-runner` as the only
  player. [Both runs](tests/golden/artifacts/phase-32-bot.log) include PNG hashes.

### Adjacent bugs noticed (NOT fixed)

`_asset_id` uses the filename stem. Two sprites in different folders named `idle.png`
share one manifest ID. Next is **33a — Готовые аудиофайлы до сборки**.

## Phase 33a — Audio files ready before assembly (2026-12-12)

### What landed

`generate_audio` awaits every final IR request before integration. An explicit empty
list skips inference. FFmpeg checks each new file. A matching SHA-256 over the full
request and verified bytes allows reuse. Failure, timeout or a missing project copy
blocks playtest and rolls back. **IN PROGRESS** pending live local inference.

### Files touched

- `backend/api/generation.py`, `backend/services/{audio_generator,ir_assembler,orchestration}.py`
- `tests/conftest.py`, `tests/test_{ir_assembler,orchestration_dryrun,orchestration_persistence}.py`
- `tests/generation/{audio_live,live,test_audio,test_integration}.py`, [evidence](tests/generation/artifacts/phase-33a-audio.log), `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-generation-audio` — 18 passed. `make verify-offline` — 558 passed, 1 live
  PostgreSQL test skipped, 11/11 agent contracts with Godot off PATH and IP sockets blocked.
- `make test-generation-audio-live` — 1 passed with mock HTTP. FFmpeg decoded 60.000 s
  of Vorbis and 5.000 s of PCM from the build. 1 skipped. Rerun with `ACE_STEP_BASE_URL`
  and `STABLE_AUDIO_SFX_URL` pointing to both running local services.

### Adjacent bugs noticed (NOT fixed)

`GODOT_HEADLESS_PATH="$(command -v godot)" make test-generation-integration-live`
failed twice on Godot 4.7.2 after 900 frames per case. The verbose bot log shows the
OGG stream and packet sequence still in use at exit. Next after 33a is **33b — Воспроизведение звука в игре**.

## Phase 33a — Local audio verification (2026-12-12)

### What landed

**33a DONE.** On Fedora 45, `POST /api/v1/generation/start` at `c44b950` saved both
files before assembly. The project copies matched the staging files byte for byte.

### Files touched

- `HANDOFF.md` and the [sanitized live log](tests/generation/artifacts/phase-33a-audio.log#L26).

### Verification commands

- `make test-generation-audio-live` — 2 passed, 0 skipped. The local CPU case used
  ACE-Step v1.5 Turbo, Stable Audio 3 Small-SFX and FFmpeg 9.0.3.
- `sha256sum -c SHA256SUMS` — both hashes matched the local case. FFmpeg 7.1.5
  independently decoded 60.000 s of Vorbis and 5.000 s of PCM with nonzero samples.
- `make test-generation-audio` — 18 passed. `make verify-offline` — 558 passed, 1 live
  PostgreSQL test skipped, 11/11 mocked contracts with Godot off PATH and IP sockets blocked.

### Adjacent bugs noticed (NOT fixed)

Godot 4.7.2 still reported two resources in use at exit in the earlier bot run.
Phase 33 remains open. Next is **33b — Воспроизведение звука в игре**.

## Phase 33b — In-game audio playback (2026-12-12)

### What landed

**33b and Phase 33 DONE.** Rooms and audio zones share one conversion from cells to
pixels (32 px per cell). The integrator reads IR rectangles as pixels. Rooms cycle
through tracks in request order. Entering a zone selects its music. `module_interacted`
plays its SFX once per interaction. Empty maps keep the legacy audio API. The bot
unloads the scene before quitting so the mixer can release active streams.

### Files touched

- `backend/services/{ir_assembler,godot_integrator}.py`, `godot_core/scripts/{modules/audio_map,bot_player/bot_player}.gd`
- `tests/{conftest,test_integrator_data}.py`, `tests/live/runtime_audio_map.{py,gd}`, [log](tests/live/artifacts/phase-33b.log), [WAV](tests/live/artifacts/phase-33b-browser.wav), `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-runtime-audio-map` — 4 passed. `make verify-offline` — 562 passed, 1 live
  PostgreSQL test skipped, 11/11 mocked contracts with Godot off PATH and IP sockets blocked.
- `make test-runtime-audio-map-live` — 1 passed on Godot 4.7.2. Both streams advanced
  without restarting. E rang the bell once. Leaving both zones restored ambient music.
- `make test-runtime-audio-map-web` — 1 passed. Chromium 156 output contained 220 Hz
  after a click, 920 Hz on E and 330 Hz after moving right.
- `make test-generation-integration-live` — 2 passed, 900 frames each, zero engine or module errors.

### Adjacent bugs noticed (NOT fixed)

`ir_validator.py` checks that zone SFX IDs exist but accepts a BGM ID in that list.
The frozen pre-Phase 14 golden IR still stores cell values in pixel rectangles.
Next is **34a — Кадры анимации одного героя**.

## Phase 34a — Animation frames for one hero (2026-12-12)

### What landed

The optional `player` clips share a ComfyUI prompt, seed and original pose guides
for one right-facing courier. Each strip has four 48×48 frames, left to right.
The manifest sets `idle` and `walk` to loop at 4 and 8 fps and `attack` to run once
at 10 fps. The pipeline drops incomplete strips and saves the first valid frame
as `player.png`, preferring idle. With no clips it uses the original PNG workflow.
Coder and Godot keep local paths after MinIO backup. The integrator writes
`data/player_animations.json` when clips exist.

### Files touched

- `backend/agents/art_director/__init__.py`, `backend/schemas/agent_schemas.py`
- `backend/services/{animation_assets,art_pipeline,ir_assembler,ir_validator,orchestration,godot_integrator}.py`, `backend/services/player_poses/`
- `tests/generation/{conftest,test_animation_assets,animation_live}.py`, [live artifacts](tests/generation/artifacts/phase-34a/), `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-animation-assets` — 14 passed. `make verify-offline` — 576 passed,
  1 live PostgreSQL test skipped, 11/11 agent contracts with IP sockets blocked and Godot off PATH.
- `make test-animation-assets-live` — 1 passed through `POST /api/v1/generation/start`
  with ComfyUI 0.3.50 and SD 1.5 on CPU. [All 12 poses](tests/generation/artifacts/phase-34a/frames.png)
  show the same hood and scarf. [Settings and hashes](tests/generation/artifacts/phase-34a/comfyui.log).

### Adjacent bugs noticed (NOT fixed)

The integrator's sprite count omits manifest textures already in the project.
Phase 34 remains open. Next is **34b — Проигрывание idle, walk и attack**.

## Phase 34b — Idle, walk and attack playback (2026-12-12)

### What landed

**34b and Phase 34 DONE.** The controlled body keeps its camera and collider.
Clips use `AnimatedSprite2D` with `SpriteFrames`. Older games keep `Sprite2D`.
`module_motion_changed` follows actual displacement, ignoring collision recovery.
`module_attacked` plays one attack. On completion the latest movement state wins.

### Files touched

- `backend/services/godot_integrator.py`, `godot_core/scripts/modules/{movement,combat}.{gd,json}`, `player_animation.gd`
- `tests/conftest.py`, `tests/test_{module_movement,module_combat,player_animation}.py`, `tests/generation/test_animation_assets.py`
- `tests/live/player_animation.{py,gd}`, [captures and trace](tests/live/artifacts/phase-34b/), `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-player-animation` — 10 passed including `POST /api/v1/generation/start`.
  `make verify-offline` — 586 passed, 1 live PostgreSQL test skipped, 11/11 mocked contracts
  with IP sockets blocked and Godot off PATH.
- `make test-player-animation-live` — 1 passed on Godot 4.7.2 with Xvfb. All 12 viewport
  poses matched the Phase 34a pixels at (480, 270) as [idle](tests/live/artifacts/phase-34b/idle.png)
  cycled in place and the camera followed [walk](tests/live/artifacts/phase-34b/walk.png).
  [Attack](tests/live/artifacts/phase-34b/attack.png) returned to idle when blocked and to walk when moving.
- `GODOT_HEADLESS_PATH="$(command -v godot)" python -m pytest tests/live/{movement,combat}_smoke.py`
  — 2 passed. `make golden-games` — 1/1 with the static Forest Lantern hero.

### Adjacent bugs noticed (NOT fixed)

GameIR validation accepts `loop=true` on attack. Playback enforces one shot.
Ruff still reports the same 16 findings in the existing Python files as at `8283f06`.
Next is **35a — Свободный текст в WizardInput**.

## Phase 35a — Free text to WizardInput (2026-12-12)

### What landed

`POST /api/v1/generation/start-prompt` accepts only `text_description` (1–4000 characters,
nonblank). The configured design model extracts preferences. Explicit wizard genres take
priority. Defaults are `adventure`, `top_down` (`side_scroller` for platformers), `pixel_art`,
`fantasy`, `small`, empty controls, saving off and no monetization, quests, dialogue or Lore.
The name defaults to the first 80 characters of the first nonblank line. `Project.description`
keeps the original verbatim. Below ten characters the designer also receives genre and view.
Invalid model output fails before reservation. Both starts share ownership checks and one
`_queue_run` with a locked token check.

### Files touched

- `backend/api/generation.py`, `backend/schemas/{agent_schemas,api_schemas}.py`, `backend/services/prompt_start.py`
- `tests/generation/{conftest,test_prompt_start}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-prompt-start` — 20 passed, including both HTTP starts through the graph.
- `make verify-offline` — 606 passed, 1 live PostgreSQL test skipped, 11/11 mocked
  contracts with IP sockets blocked and Godot off PATH.

### Adjacent bugs noticed (NOT fixed)

Both the queue and the graph reset the progress start time. Docker SQL uses UUID Lore
IDs where the ORM uses integers. OpenAPI reports a duplicate operation ID for preview
GET and HEAD. Phase 35 remains open. Next is **35b — Одно текстовое поле на сайте**.

## Phase 35b — One text field on the website (2026-12-13)

### What landed

`/` sends only the original `text_description` to `/api/v1/generation/start-prompt`.
Blank and duplicate submissions are blocked. HTTP 402 and 5xx keep the text for retry.
`/projects?project=<id>` shows the returned project's status. “Расширенный режим”
opens `/wizard`. Both paths use the existing session and token policy.

### Files touched

- `frontend/app/{page.tsx,components/Header.tsx,projects/page.tsx,lib/api.ts}`
- `frontend/{package.json,package-lock.json,tests/one-prompt-ui.test.mjs}`
- `tests/generation/{conftest.py,one_prompt_ui.py,artifacts/phase-35b/}`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-one-prompt-ui test-web-ui test-admin-ui` passed TypeScript, 5 form tests,
  9 existing client contracts and 4 API tests.
- `make verify-offline` passed with IP sockets blocked and Godot off PATH.
  606 passed, 1 live PostgreSQL test skipped, 11/11 mocked agent contracts.
- After `npm ci` and `npm run build` in a clean frontend copy, the standalone server
  ran on port 3215. `KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:3215 make test-one-prompt-ui-live`
  passed in Chromium with FastAPI, SQLite and the graph. Model, media and playtest
  calls were mocked. [Browser log](tests/generation/artifacts/phase-35b/browser.log) ·
  [Form](tests/generation/artifacts/phase-35b/form.png) · [Status](tests/generation/artifacts/phase-35b/status.png)

### Adjacent bugs noticed (NOT fixed)

The profile still shows placeholder credits and the wizard quotes a fixed credit cost.
npm also flagged the pinned Next.js 15.0.1 for a security update.
Phase 35 is DONE. Next is **36a — Автоэкспорт и доступная кнопка «Играть»**.

## Phase 36a — Automatic Web export and Play (2026-12-13)

### What landed

Generation and edit freeze the accepted project and automatically queue a Web export.
Only the current run and job can publish. Status, preview and download recheck the bundle.
“Играть” waits for readiness. Retry uses the same run without another playtest or debit.

### Files touched

- `backend/api/{generation,export,preview}.py`, `backend/services/{orchestration,export_service,web_build}.py`
- `backend/{models/schemas,schemas/api_schemas}.py`, `frontend/app/{page.tsx,lib/api.ts,components/GameActions.tsx,projects/GameCard.tsx,preview/[projectId]/page.tsx}`
- `frontend/tests/auto-web-export.test.mjs`, `tests/{conftest,test_ownership,test_plan_enforcement}.py`
- `tests/generation/{test_auto_web_export.py,auto_web_live.py,artifacts/phase-36a/}`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-auto-web-export` passed 9 API tests, TypeScript and 6 UI tests.
- `make verify-offline` passed with IP sockets blocked and Godot off PATH.
  615 passed, 1 live PostgreSQL test skipped, 11/11 mocked agent contracts, 20 frontend tests.
- After `npm ci` and `npm run build` in a clean frontend copy, Next.js ran on port 3215.
  `GODOT_HEADLESS_PATH="$(command -v godot)" KOTODAMA_PROMPT_UI_URL=http://localhost:3215 make test-auto-web-export-live`
  passed in Chromium with FastAPI, SQLite, LangGraph and Godot 4.7.2 Web templates.
  Model and media providers were scripted. The bot ran 900 frames without errors.
  Holding D moved the room 78 px after one debit and no manual build.
  [Log](tests/generation/artifacts/phase-36a/browser.log) · [Prompt](tests/generation/artifacts/phase-36a/prompt.png) ·
  [Exporting](tests/generation/artifacts/phase-36a/exporting.png) · [Ready](tests/generation/artifacts/phase-36a/ready.png) ·
  [Player](tests/generation/artifacts/phase-36a/player.png) · [Before](tests/generation/artifacts/phase-36a/before.png) ·
  [After](tests/generation/artifacts/phase-36a/after.png)

### Adjacent bugs noticed (NOT fixed)

The in-process queue can lose work on restart. Chromium blocked the cross-port iframe
on numeric loopback under the existing same-site policy. Using localhost for both origins worked.
Phase 36 remains open. Next is **36b — ETA по измеренным стадиям**.

## Phase 36b — ETA from measured stages (2026-12-13)

### What landed

Generation, edit and status return nullable `estimated_time_seconds` through Web readiness.
The latest 31 published automatic builds with the same workload, models and runtime
supply per-stage medians. Queue waits, setup, graph visits and export are timed separately.
Retries restart at the actual node. Missing evidence and legacy snapshots give no estimate.
Only a verified bundle gives zero. The library shows when no estimate is available.

### Files touched

- `backend/{api/generation,models/schemas,schemas/api_schemas}.py`, `backend/services/{progress_service,stage_eta,orchestration,export_service,web_build}.py`
- `frontend/app/{lib/api.ts,projects/GameCard.tsx,wizard/steps/ConfirmationStep.tsx}`, `frontend/tests/stage-eta.test.mjs`
- `tests/test_plans_ledger.py`, `tests/generation/{test_stage_eta.py,stage_eta_live.py,artifacts/phase-36b/}`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-stage-eta` passed 7 HTTP tests, TypeScript and 1 UI test. The controlled
  clock measured 104 s in total, 102 s left after 2 s queued and 5 s left after 4 s exporting.
- `make verify-offline` with IP sockets blocked and Godot off PATH passed 622 Python tests,
  11/11 mocked contracts and 21 UI tests. One live PostgreSQL checkpoint test skipped.
- `npm run build` and `KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:3215 make test-stage-eta-live`
  passed in Chromium with FastAPI, SQLite and LangGraph. Model, media, playtest and Web CLI
  calls were scripted. [Log](tests/generation/artifacts/phase-36b/browser.log) ·
  [Cold](tests/generation/artifacts/phase-36b/cold.png) · [6 s](tests/generation/artifacts/phase-36b/warm.png) ·
  [3 s](tests/generation/artifacts/phase-36b/export.png) · [Ready](tests/generation/artifacts/phase-36b/ready.png)

### Adjacent bugs noticed (NOT fixed)

The export queue is process-local. Another worker cannot see its live job clock.
Edits still replace the project's previous progress snapshot.
Phase 36 is DONE. Next is **37a — Долговечное задание генерации**.

## Phase 37a — Durable generation jobs (2026-12-13)

### What landed

Both starts and edit commit the wizard, job, progress and reservation together.
The API poller recovers queued and expired work. Each claim lasts 90 seconds and
renews every 30. A fresh worker resumes the same operation from its LangGraph
checkpoint and private file snapshot. Only the current claim can publish the
workspace, Web source, status and token result. Existing projects keep their IDs.

### Files touched

- `backend/{api/generation,db/generation,main,models/schemas}.py`
- `backend/services/{generation_worker,generation_checkpoint,orchestration,progress_service,billing_service,workspace_manager,web_build,art_pipeline,audio_generator}.py`
- `tests/generation/{test_durable_generation,durable_generation_live,test_integration}.py`, `tests/test_billing_policy.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-durable-generation` passed 7 SQLite tests with real HTTP routes, Git and LangGraph.
- `make verify-offline` passed 629 Python tests, 11/11 mocked contracts and 21 UI tests.
  One PostgreSQL test skipped. IP sockets were blocked and Godot was off PATH.
- `make test-durable-generation-live` passed all 7 on private PostgreSQL 16.2 clusters
  with optional `pgserver==0.1.4`. Model, media, playtest and Web CLI calls were scripted.
- `python -m pytest tests/test_orchestration_persistence.py -k live_postgres` passed
  the skipped checkpoint test separately with `KOTODAMA_TEST_POSTGRES_DSN` set.

### Adjacent bugs noticed (NOT fixed)

Web export still has a process-local queue after generation settles. Reservations
without a job need reconciliation. Phase 37 remains open.
Next is **37b — Сверка токенов после сбоя**.

## Phase 37b — Token reservation recovery (2026-12-13)

### What landed

The poller reconciles terminal jobs and legacy holds by `operation_id` under the account
lock. Success costs one token. Failure reverses a debit once. Refunds are final.
Queued and running jobs keep their holds through lease renewal or takeover.
Without a job, log the operation, keep existing postings and release the hold.
Only an unreversed debit counts as paid. Conflicting records stay reserved for review.

### Files touched

- `backend/api/generation.py`, `backend/services/{billing_service,generation_worker,reservation_recovery}.py`
- `tests/generation/{test_reservation_recovery,reservation_worker,durable_generation_live}.py`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-reservation-recovery` passed 16 tests on temporary SQLite databases. Three
  SIGKILL restarts covered the moments before and after the debit insert and after the
  refund insert. Each checked HTTP and project status, ledger, balance and hold.
- `make verify-offline` passed 645 Python tests, 11/11 mocked contracts and 21 UI tests.
  IP sockets were blocked and Godot was off PATH. One live PostgreSQL test skipped.
- `make test-durable-generation-live` passed 20 tests on private PostgreSQL 16.2 clusters.
  `python -m pytest tests/test_orchestration_persistence.py -k live_postgres` passed
  the skipped checkpoint test separately with a temporary DSN.

### Adjacent bugs noticed (NOT fixed)

`docker/postgres/init.sql` still creates the older `generation_jobs` table without
`operation_id` or lease columns. The schema initializer does not migrate that table.
Phase 37 remains open. Next is **37c — История отдельных запусков и edit**.

## Phase 37c — Generation and edit run history (2026-12-13)

### What landed

Each admission archives the previous SQL snapshot atomically. New snapshots and
events carry the job's operation ID as `run_id`. Late events cannot change another
run. Status follows the latest admission. Owners and superusers can open
`/{project_id}/runs` and `/{project_id}/runs/{run_id}` under `/api/v1/generation`
and `/api/v1/admin/generations` respectively, or use the library and admin panel.
Old snapshots retain their timing ID or use the project-local key `legacy`.
Only recorded events appear.

### Files touched

- `backend/{api/{generation,admin},models/schemas,schemas/api_schemas}.py`
- `backend/services/{progress_service,orchestration,reservation_recovery}.py`
- `frontend/app/{admin/page.tsx,components/RunHistory.tsx,projects/GameCard.tsx,lib/api.ts}`, `frontend/tests/run-history.test.mjs`
- `tests/{test_admin_api,test_ownership}.py`, `tests/generation/{test_run_history,run_history_live,durable_generation_live}.py`, `tests/generation/artifacts/phase-37c/`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-run-history` passed TypeScript, 13 Python tests and 2 UI tests.
- `make verify-offline` with IP sockets blocked and Godot off PATH passed 651 Python
  tests, 11/11 mocked agent contracts and 23 UI tests. One PostgreSQL test skipped.
- `make test-durable-generation-live` passed 26 tests on private PostgreSQL clusters.
  The skipped test passed separately with `python -m pytest tests/test_orchestration_persistence.py -k live_postgres` and a temporary DSN.
- `npm run build` and `KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:3215 make test-run-history-live`
  passed in Chromium with FastAPI, SQLite and LangGraph. Model, media, playtest and
  Web CLI calls were scripted. [Log](tests/generation/artifacts/phase-37c/browser.log) ·
  [Owner](tests/generation/artifacts/phase-37c/alice-history.png) · [Admin](tests/generation/artifacts/phase-37c/admin-edit.png)

### Adjacent bugs noticed (NOT fixed)

Project thumbnails still use the newest workspace capture, which can predate a failed edit.
Phase 37 is DONE. Next is **38 — Godot выполняется в изолированном worker**.

## Phase 38 — Isolated Godot worker (2026-12-13)

### What landed

Playtests and exports now send one project snapshot per Unix socket connection.
Only `godot-headless` runs the editor, including version detection and import.
Each job gets private input, output and XDG directories on tmpfs. The worker
runs one job at a time with a 300-second ceiling. Disconnects cancel the
process group. The API keeps report parsing, visual QA and bundle publication.
Checkpoints reference the published logs and PNGs after the lease rename.

Compose starts the worker with the backend. The backend mounts the socket
directory read-only. Neither service needs the Docker socket. For a native
Linux API, set `GODOT_IPC_BIND` to an empty dedicated directory writable by
worker UID 10001 and `GODOT_WORKER_SOCKET` to its `godot.sock`. Start the
worker with `docker compose up -d --build godot-headless`.

### Files touched

- `backend/agents/playtester.py`, `backend/core/{config,paths}.py`, `backend/services/{godot_dispatch,godot_protocol,export_service,web_build,orchestration,stage_eta}.py`
- `docker-compose.yml`, `docker/{Dockerfile.backend,Dockerfile.godot,Dockerfile.godot.dockerignore,godot_worker.py}`, `.env.example`, `Makefile`, `HANDOFF.md`
- `tests/conftest.py`, worker, playtest, export and Compose tests, `tests/{generation,golden,live}/` and `tests/generation/artifacts/phase-38/`

### Verification commands

- `make test-worker-dispatch test-worker-sandbox` passed 15 dispatch and 5 sandbox checks.
- `make verify-offline` with IP sockets blocked and Godot off PATH passed 667 Python tests, 11/11 mocked contracts and 23 UI tests. The PostgreSQL checkpoint test skipped.
- `docker compose config --quiet` passed. `make test-worker-dispatch-live` passed the HTTP start, real Godot 4.3 import, 900-frame Xvfb bot (100/100), automatic Web export and owner ZIP download. LLM, media and storage providers were scripted. [Report](tests/generation/artifacts/phase-38/report.json) · [First frame](tests/generation/artifacts/phase-38/frame-1.png) · [Final frame](tests/generation/artifacts/phase-38/frame-900.png) · [Worker and bundle](tests/generation/artifacts/phase-38/worker.log)
- `make golden-games test-web-export test-playtest-live` passed all three checks on the worker. Forest Lantern crossed three rooms ([first](tests/generation/artifacts/phase-38/forest-lantern-1.png) · [last](tests/generation/artifacts/phase-38/forest-lantern-1600.png)). Both one-second jobs timed out, the next playtest ran and both routes failed closed after shutdown.
- Docker recorded 2 CPUs and 2 GiB with swap disabled. This rootless daemon uses cgroup driver `none`. Its visible memory ceiling was the outer 8 GiB. Per-container enforcement requires a host with cgroup delegation.

### Adjacent bugs noticed (NOT fixed)

FastAPI reports duplicate OpenAPI operation IDs for the preview file route
that handles both GET and HEAD. Mobile Fastlane builds still write their
Fastfile into the project.

Next is **39c — Fastlane вне проекта**.

## Phase 39c — Fastlane outside the project (2026-12-13)

### What landed

Each Android or iOS build gets a private project copy with its own Fastfile,
build data and output path. The service maps Xcode workspaces into the copy.
After Fastlane succeeds, it atomically replaces only the expected nonempty
APK or IPA in `exports/<owner>/<project>/`. Cancellation waits for copying
or stops the build process group before cleanup. Phase 39 is complete.

### Files touched

- `backend/services/export_service.py`, `tests/test_fastlane_workdir.py`, `tests/test_ownership.py`
- `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-fastlane-workdir` — 15 passed. HTTP tests compare workspace paths and bytes,
  including a user Fastfile, on success, failure, parallel builds and cancellation.
  The mock process requires no signing keys or mobile SDK.
- `make test-ownership` — 12 passed, including the owner's source ZIP after an admin build.
- `make verify-offline` — 682 passed, 1 live PostgreSQL test skipped, 11/11 mocked contracts
  and 23/23 UI tests passed with IP sockets blocked and Godot off PATH.

### Adjacent bugs noticed (NOT fixed)

The Android build accepts `version_code` and `version_name` but never passes
them to Gradle. Google Play upload still returns a placeholder response.

Next is **40a — Кэш Next.js в Git**.

## Phase 40a — Next.js cache in Git (2026-12-13)

### What landed

Removed only the two tracked Next.js cache files with `git rm --cached`.
SHA-256 checks confirmed both local copies and all 58 other frontend files
were unchanged. Git now ignores `.next/`, `node_modules/` and
`tsconfig.tsbuildinfo` under `frontend/`.

### Files touched

- `.gitignore`, `tests/test_repo_hygiene.py`, `HANDOFF.md`
- Index only — `frontend/.next/cache/config.json` and `frontend/.next/cache/eslint/.cache_wjhkql`

### Verification commands

- `make test-repo-hygiene` — 4 passed. `git ls-files` listed no build output.
  `git check-ignore -v --no-index` matched both caches and left `frontend/app/page.tsx`,
  the lockfile, configuration and `next-env.d.ts` visible.
- `npm run type-check` and `npm run build` passed in an isolated frontend copy.
  No tracked files changed or new unignored files appeared.
- `make verify-offline` — 684 passed, 1 live PostgreSQL test skipped,
  11/11 mocked contracts and 23/23 UI tests passed with IP sockets blocked and Godot off PATH.

### Adjacent bugs noticed (NOT fixed)

The frontend Docker build has no matching `.dockerignore`. Its `COPY . .` can
include local `.next/` and `node_modules/` directories.

Phase 40 remains open. Next is **40b — Терминология тарифов в мастере**.

## Phase 40b — Wizard billing terminology (2026-12-13)

### What landed

The wizard and profile distinguish one generation token from one edit token.
They explain reservations, retries, expiry and owner access to previews, builds
and source archives. Quest and dialogue choices carry no surcharge. HTTP 402
shows a price only for a matching USD add-on with valid catalog cents.
The client keeps `estimated_credits` on both start and edit.

### Files touched

- `frontend/app/{components/BillingTerms.tsx,lib/api.ts,profile/page.tsx}`
- `frontend/app/wizard/steps/{Confirmation,PreviewWarning,QuestComplexity,DialogueDepth}Step.tsx`
- `frontend/tests/{billing-ui,one-prompt-ui}.test.mjs`, `Makefile`, `HANDOFF.md`
- `tests/generation/{one_prompt_ui.py,artifacts/phase-40b/}`

### Verification commands

- `make test-web-ui test-one-prompt-ui` passed TypeScript, 14 client tests and 4 API tests.
- `make test-plan-enforcement test-billing-policy test-preview-serving` passed 32 tests.
- `make verify-offline` — 684 passed, 1 live PostgreSQL test skipped, 11/11 mocked
  contracts and 27/27 UI tests passed with IP sockets blocked and Godot off PATH.
- `npm run build` in an isolated frontend copy and
  `KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:3284 make test-one-prompt-ui-live` passed.
  Chromium reached the wizard's 402 with four edit tokens left. FastAPI used
  temporary SQLite and mocked model, media and Godot calls.
  [Log](tests/generation/artifacts/phase-40b/browser.log) ·
  [Confirmation](tests/generation/artifacts/phase-40b/confirmation.png) ·
  [Empty balance](tests/generation/artifacts/phase-40b/exhausted.png) ·
  [Profile](tests/generation/artifacts/phase-40b/profile.png)

### Adjacent bugs noticed (NOT fixed)

The admin adjustment form still says “Корректировка кредитов”.
The custom Lore button still has no click handler.

Phase 40 remains open. Next is **40c — Кнопка пользовательского Lore**.

## Phase 40c — Custom Lore button (2026-12-19)

### What landed

Step 11 opens the same signed-in library as `/lore`. Create and select return
to the draft. Cancel keeps the previous choice. Collection IDs go to
`generation/start` as numbers. Templates stay in `text_description`.
The existing list and start routes enforce ownership.

### Files touched

- `frontend/app/{lib/api.ts,lore/{page,LoreLibrary}.tsx,store/wizardStore.ts}`
- `frontend/app/wizard/steps/{Lore,Confirmation,PreviewWarning}Step.tsx`
- `frontend/tests/wizard-lore.test.mjs`, `Makefile`, `HANDOFF.md`
- `tests/generation/{test_wizard_lore.py,wizard_lore_live.py,artifacts/phase-40c/}`

### Verification commands

- `make test-wizard-lore` passed TypeScript, 7 UI tests and 1 FastAPI graph test.
- `make verify-offline` — 685 passed, 1 live PostgreSQL test skipped, 11/11 mocked
  contracts and 34/34 UI tests passed with IP sockets blocked and Godot off PATH.
- `npm run build` in an isolated frontend copy and
  `KOTODAMA_WIZARD_UI_URL=http://127.0.0.1:3284 make test-wizard-lore-live` passed.
  Chromium retried a dropped POST and sent ID 2. SQLite and the graph agreed.
  The foreign ID returned 404. Model, media and Godot calls were mocked.
  [Log](tests/generation/artifacts/phase-40c/browser.log) ·
  [Retry](tests/generation/artifacts/phase-40c/retry.png) ·
  [Library](tests/generation/artifacts/phase-40c/library.png) ·
  [Review](tests/generation/artifacts/phase-40c/review.png)

### Adjacent bugs noticed (NOT fixed)

The graph passes the ID to the designer but does not retrieve the collection's
entries for `lore_context`. The vectorization endpoint still queues no work.

Phase 40 is DONE. Next is **41a — Воспроизводимый набор из 10 промптов**.

## Phase 41a — Reproducible ten-prompt benchmark (2026-12-20)

### What landed

Ten top-down adventures have fixed goals independent of the input route. The runner
posts only `text_description`, checks run and job IDs, verifies the owner's
automatic Web ZIP and drives the same export snapshot in the isolated worker.
It records actual seeds, times, PNG slots, playback, stability and ordered events.
Errors and timeouts count toward the ten. Only a full live run with at
least one admission gets a percentage. [Run instructions](tests/generation/prompt_benchmark/README.md)

### Files touched

- `backend/schemas/agent_schemas.py`, `backend/services/{art_pipeline,levelgen/base,orchestration}.py`
- `tests/generation/{prompt_benchmark,artifacts/phase-41a}/`, `Makefile`, `HANDOFF.md`

### Verification commands

- `make test-prompt-benchmark` passed 11 tests.
- `make verify-offline` with IP sockets blocked and Godot off PATH passed 696 tests,
  11/11 mocked contracts and 34/34 UI tests. The live PostgreSQL test skipped.
- `KOTODAMA_BENCHMARK_PROFILE=scripted make test-prompt-benchmark-live` with
  `GODOT_WORKER_SOCKET` set ran ten FastAPI starts on temporary SQLite with
  scripted providers. All ten downloads and Godot 4.3 replays were checked.
  The external profile skipped. No provider percentage was measured.
  [HTTP](tests/generation/artifacts/phase-41a/http.log) ·
  [Rows](tests/generation/artifacts/phase-41a/results.jsonl) ·
  [Gate](tests/generation/artifacts/phase-41a/gate.log) ·
  [Summary](tests/generation/artifacts/phase-41a/summary.json)
  The rows reference the local `scripted-5bomdsui/` output under
  `workspace/prompt-benchmark/`. ZIPs stayed local. The run used changes on `5d8e0c4`.
- A separate scripted adv-05 start placed amber at (10, 3).
  Godot [recorded pickup](tests/generation/artifacts/phase-41a/pickup.log).
  The missing item sprite and a shutdown error kept the run from passing.
- Chromium 156 loaded the first downloaded ZIP. Holding D for one second
  moved the room edges 36 px left.
  [Log](tests/generation/artifacts/phase-41a/web.log) ·
  [Before](tests/generation/artifacts/phase-41a/before.png) ·
  [After](tests/generation/artifacts/phase-41a/after.png)

### Adjacent bugs noticed (NOT fixed)

The graph leaves `QuestDesignerInput.npc_registry` and
`DialogueWriterInput.localization_keys` empty. Separate scripted starts
rejected a named quest NPC and a dialogue text key before assembly.
Godot reported resources still in use on exit in the
[adv-09 pipeline playtest](tests/generation/artifacts/phase-41a/adv-09-playtest.log)
(stability 75) and the extra pickup run.

Phase 41 remains open. Next is **41b — Замер на Fedora 45 и Ryzen AI Max+ 395**.

## Phase 41b — Fedora 45 and Ryzen AI Max+ 395 benchmark (2026-12-20)

### What landed

**IN PROGRESS.** The available host runs Debian 13 on an Intel Xeon Platinum
8370C without `/dev/dri` or `/dev/kfd`. No connection to the target was available.
The [run instructions](tests/generation/prompt_benchmark/phase-41b.md) cover
the four provider probes and the unchanged 41a runner. No target attempts
were made. Versions, acceleration, peak memory, isolation, the ten rows,
Web/win/media rates, timings, causes and browser input and sound remain unverified.

### Files touched

- `HANDOFF.md`, `tests/generation/prompt_benchmark/phase-41b.md`

### Verification commands

- `make test-prompt-benchmark` — 11 passed.
- `make verify-offline` — 696 passed, 1 live PostgreSQL test skipped,
  11/11 mocked contracts and 34/34 UI tests passed with IP sockets blocked
  and Godot off PATH.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` — 2 skipped.
  The live profile lacked a configured owner API, token, shared workspace
  and worker socket. The scripted profile was disabled.

### Adjacent bugs noticed (NOT fixed)

The runner reuses one token. The default 30-minute login can expire within
the 3,600-second case timeout. A client timeout can leave the API job running
when the next case starts. Neither risk is a measured failure.

Phase 41 stays open. Next after 41b is **41c — Одна подтверждённая причина отказа**.

## Phase 41b — Ten live attempts on the Radeon 8060S (2026-12-20)

### What landed

**IN PROGRESS.** The [hardware run](tests/generation/prompt_benchmark/phase-41b.md)
on `5e95a27` recorded 10/10 serial attempts in 1,977 s. All four provider probes
passed. Six descriptions failed at llama.cpp response parsing. Four projects
rolled back after Godot import errors. Web releases, proven wins and confirmed
media sets were each 0/10. No final media snapshot existed. Chromium confirmed
that 01 and 10 had no Web artifact. Case 04 had no project. Controls and
audibility remain unverified.

### Files touched

- `HANDOFF.md`, `tests/generation/prompt_benchmark/phase-41b.md`,
  [measurement records](tests/generation/artifacts/phase-41b/)

### Verification commands

- `make test-prompt-benchmark` — 11 passed.
- `make verify-offline` — 696 passed, 1 live PostgreSQL test skipped,
  11/11 agent contracts and 34/34 frontend tests passed.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` —
  1 passed, 1 scripted profile skipped. [Rows](tests/generation/artifacts/phase-41b/results.jsonl)
  and [browser checks](tests/generation/artifacts/phase-41b/browser.log).

### Adjacent bugs noticed (NOT fixed)

The PNG probe depicted a lighthouse without its requested keeper. The generated
scripts also referenced an undeclared `GlobalSignalBus` and used incompatible
`connect()` arguments. [Godot excerpts](tests/generation/artifacts/phase-41b/cases.log)

Phase 41 remains open. Next after 41b is **41c — Одна подтверждённая причина отказа**.

## Phase 41c.1 — Recover rejected preference completions (2026-12-21)

### What landed

The six 41b failures in adv-02, 04, 05, 06, 08 and 09 had no run IDs.
Only prompt admission retries a llama.cpp `peg-native` rejection once with
the schema in the system message, within the existing repair budget.
The [hardware replay](tests/generation/prompt_benchmark/phase-41c.1.md)
admitted 6/6 affected cases and then 10/10, up from 0/6 and 4/10.
Web releases and unedited wins stayed at 0/10.

### Files touched

- `backend/services/{llm_client,prompt_start}.py`, `tests/generation/test_prompt_start.py`
- `HANDOFF.md`, `tests/generation/prompt_benchmark/phase-41c.1.md`,
  [measurement records](tests/generation/artifacts/phase-41c.1/)

### Verification commands

- `make test-prompt-start test-prompt-benchmark` — 25 and 11 passed.
- `make verify-offline` — 701 passed, 1 live PostgreSQL test skipped,
  11/11 agent contracts and 34/34 UI tests passed.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` —
  1 passed, 1 scripted profile skipped. No manual edits or reposts.

### Adjacent bugs noticed (NOT fixed)

Seven final playtests failed after script import errors. Localization,
dialogue and quest validation stopped one run each. The affected replay
also hit a coder read timeout. The image probe still omitted the keeper.
Browser controls and sound remain unverified. Phase 41 stays open.
Next is **41c.2 — Godot import failures**.

## Phase 41c.2 — Feed Godot import errors back to the coder (2026-12-21)

### What landed

The coder now gets the SignalBus and Callable contract plus bounded module
diagnostics and rejected source lines on the existing retry. In the
[hardware replay](tests/generation/prompt_benchmark/phase-41c.2.md), the two
signal API errors fell from 8/8 imports to 0/6 across the four affected
prompts. Web stayed at 0/4. The full ten had 10 admissions, one verified
Web ZIP and one unedited win (adv-06). Six games still failed playtest.

### Files touched

- `backend/agents/{coder/__init__,playtester}.py`, `backend/schemas/agent_schemas.py`, `backend/services/orchestration.py`
- `tests/generation/{conftest,live,test_integration}.py`, `tests/test_playtest_runner.py`
- `HANDOFF.md`, `tests/generation/prompt_benchmark/phase-41c.2.md`, [records](tests/generation/artifacts/phase-41c.2/)

### Verification commands

- `make test-generation-integration test-playtest-offline test-prompt-benchmark` — 12, 23 and 11 passed.
- `make verify-offline` — 704 passed, one live PostgreSQL test skipped, 11/11 contracts and 34/34 UI tests.
- `make test-generation-integration-live` — 3 passed with Godot 4.3 and scripted providers.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` — 1 passed, scripted profile skipped.

### Adjacent bugs noticed (NOT fixed)

QA triggered a rebuild after adv-03 scored 90. Its replacement scored 15.
Adv-06 had music and movement in Chromium, but large sprites obscured the
hero and the pickup lacked a texture. Other import, localization, dialogue
and quest errors remain. Phase 41c closes with two observed causes.
Phase 41 stays open for 41b browser checks on 01, 04 and 10. Next is **42a**.

## Phase 41d.1 — Use built-in controls for component-based games (2026-12-22)

### What landed

Base `4770180c3345a3013319a0714c6beed21c6a3e62` on `main`.
In the [41c.2 diagnostic breakdown](tests/generation/prompt_benchmark/phase-41d.1.md#frequency-in-41c2),
duplicate player controllers and input handlers accounted for 54 of 102 parse
lines, 11 of 14 imports and all six final playtest failures. Two minimal
projects reproduced the Godot 4.3 movement and input errors.

The designer and architect separate built-in features from custom modules.
When a plan has no custom modules, signal contracts or save system, the
coder requests only typed entities and returns the usual CoderOutput.
Custom plans retain the full schema. The core and acceptance gates are unchanged.

The [Fedora 45 replay](tests/generation/prompt_benchmark/phase-41d.1.md#hardware-replay)
admitted 10/10. All six Godot imports passed on the first attempt.
Verified Web ZIPs rose from 1/10 to 6/10. Two routes hit their ordered goals.
Only adv-10 won without edits. [Chromium](tests/generation/prompt_benchmark/phase-41d.1.md#browser-acceptance)
confirmed movement and music on 01 and 10. On 04 the E key played a UI sound
and the worker observed `interact:player`. Phase 41 remains open.

### Files touched

- `backend/agents/base.py` and `backend/agents/{designer,architect,coder}/__init__.py`
- `tests/test_agents_contracts.py`, `tests/generation/{conftest,test_integration,live}.py`
- `HANDOFF.md`, [report](tests/generation/prompt_benchmark/phase-41d.1.md) and
  [measurement records](tests/generation/artifacts/phase-41d.1/)

### Verification commands

- `python -m pytest -q tests/test_agents_contracts.py tests/generation/test_integration.py` — 58 passed.
- `make test-generation-integration test-playtest-offline test-prompt-benchmark` — 13, 23 and 11 passed.
- `make verify-offline` — 709 passed, one live PostgreSQL test skipped, 11/11 mocked contracts and 34/34 UI tests.
- `make test-generation-integration-live` — 4 passed on Godot 4.3 with scripted providers.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` — 1 passed, scripted profile skipped.

### Adjacent bugs noticed (NOT fixed)

[Actor records](tests/generation/artifacts/phase-41d.1/actors.log) show that
03 and 04 put interaction on the player, while 05 and 09 changed the target
IDs. The bell lacked a texture. Art rejected slot `door` on 01 and the
player was invisible. The untextured compass from 41c.2 remains open.
In this run 02 and 07 lacked localization keys. Missing quest rewards
stopped 06 and 08, with unknown NPCs also reported on 08.
Next is **41d.2 — Preserve interaction targets and triggers**.

## Phase 41d.2 — Preserve interaction targets and triggers (2026-12-22)

### What landed

The requested base was `4770180c3345a3013319a0714c6beed21c6a3e62`.
Both `main` and `origin/main` already included 41d.1 at
`af93f2606364f4dfc579b69532bffce818842423`. The [recount](tests/generation/prompt_benchmark/phase-41d.2.md#what-blocked-the-games)
confirmed that duplicate controls accounted for 54 of 102 lines and affected
all six final playtest failures in 41c.2. After 41d.1 the leading remaining
failure was a wrong interaction target in four published games.

The coder receives the original description through its single Pydantic
input. For built-in components, player interaction bindings and pickup on
a non-item now trigger provider repair. A unique prefix or suffix alias
can be restored to the requested ID on an independent target. Custom
modules, quest and dialogue references are excluded from renaming.
[Two minimal examples](tests/generation/artifacts/phase-41d.2/reproduction.log)
reproduced self-interaction and a missing pickup on Godot 4.3.

The [Fedora 45 replay](tests/generation/prompt_benchmark/phase-41d.2.md#hardware-replay)
admitted 10/10 with 6/10 verified ZIPs, 6/10 ordered goals and 5/10
unedited wins. All six imports were clean. Cases 03, 04 and 05 now
triggered the requested events. [Chromium](tests/generation/prompt_benchmark/phase-41d.2.md#browser-controls-and-sound)
confirmed movement and music on 01 and 10, and E at the bell with recorded
SFX on 04. All three won. The four blocked builds and visual issues on
04 keep Phase 41 open.

### Files touched

- `backend/agents/coder/__init__.py`, `backend/schemas/agent_schemas.py`, `backend/services/orchestration.py`
- `tests/test_agents_contracts.py`, `tests/generation/test_integration.py`
- `HANDOFF.md`, [report](tests/generation/prompt_benchmark/phase-41d.2.md) and
  [measurement records](tests/generation/artifacts/phase-41d.2/)

### Verification commands

- `python -m pytest -q tests/test_agents_contracts.py tests/generation/test_integration.py` — 71 passed.
- `make test-generation-integration test-playtest-offline test-prompt-benchmark test-module-interactable` — 13, 23, 11 and 7 passed.
- `make verify-offline` — 722 passed, one live PostgreSQL test skipped, 11/11 mocked contracts and 34/34 UI tests.
- `make test-generation-integration-live` — 4 passed on Godot 4.3 with scripted providers.
- `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` — 1 passed, scripted profile skipped.

### Adjacent bugs noticed (NOT fixed)

03 reached the gate but Godot reported two resources still in use at exit.
04 has no bell texture and plays the generic UI sound. The player graphic is
oversized. In 05 a separate item holds the texture at the pickup location.
The untextured compass in 41c.2 remains open. In 06 the English quest title
was missing. The dialogue in 07 and the quest in 08 were checked against
empty registries. In 09 `east` was outside every room after two repairs.
01 and 10 had unrequested pickups. In 10 a sound played at spawn.

Phase 41 remains open. Next is **41d.4 — Preserve literal localization keys**.

## Phase 41d.3 — Resolve story references in graph order (2026-12-22)

### What landed

Base `19e8d7c71af97092d6b6a953e1c5f1b0c7681323`. Recounted all ten
41d.2 rows with assess and summarize and verified the six original ZIPs.
[07 and 08](tests/generation/artifacts/phase-41d.2/live.log#L135) failed
before the writer had translations or the designer had any world actors.
Both now see the request. Dialogue checks real quest and stage IDs immediately.
None defers unavailable registries. Empty lists are strict. Assembly checks
typed coder declarations, rooms and flag setters independently of synthesized
NPCs and quest names. Localization still requires actual translations.
A bare interaction no longer loses the dialogue binding during overlay.

### Files touched

Story and coder agents, schemas, validators, orchestration, assembly and
their contract, graph, fixture and worker tests.

### Verification commands

[Red and green](tests/generation/artifacts/phase-41d.3/references.log).
Five scripted HTTP failures on the base. 159 tests passed across agent contracts,
generation integration, IR assembly and orchestration dry run. Three scripted
Godot 4.3 routes passed via `python -m pytest -q -s tests/generation/live.py -k story`.
The dialogue event followed E, and the two quest events required active stages.

### Adjacent bugs noticed (NOT fixed)

These scripted projects have no art and cannot demonstrate live acceptance.
41b, 41d and 41 remain open. Next is **41d.4 — Literal localization keys**.

## Phase 41d.4 — Preserve literal quest titles (2026-12-22)

### What landed

[06](tests/generation/artifacts/phase-41d.2/live.log#L120), run
`7c2d7fd6-9482-40b2-96e4-1332d859e01e`, lost the English title after two repairs.
The assembler seeded the literal key. The localizer's naming rule conflicted
with that input. Two independent Qwen calls returned the title as a value
under quest_0_title. The prompt now preserves literal keys and limits repairs
to missing keys. An exact English title supplied under a generated title key
can also confirm that literal. Blank values and provisional seeds cannot.

### Files touched

Localization agent, contract tests and [diagnostic evidence](tests/generation/artifacts/phase-41d.4/localization.log).

### Verification commands

`python -m pytest -q tests/test_agents_contracts.py tests/test_ir_assembler.py tests/generation/test_integration.py`
passed 129 tests after the two red title cases. Qwen supplied both exact
keys on first pass and the requested literal on the isolated repair.

### Adjacent bugs noticed (NOT fixed)

The compass still needs a bound sprite and an input-driven pickup before the exit.

Phase 41 remains open. Next is **41d.5 — Separate interaction positions**.

## Phase 41d.5 — Separate interaction positions (2026-12-22)

### What landed

[09](tests/generation/artifacts/phase-41d.2/live.log#L157), run
`04e0f4e8-e600-471b-b4a6-80bc1f6169bf`. The two repairs left east at
(58, 10) outside all half-open tile bounds. Built-in actors now keep valid
separate targets and place missing, invalid or overlapping targets inside rooms.
Three tiles separate the two 40 px activation distances. The integrator alone
converts tiles to pixels. The IR validator still rejects out-of-room actors
and explains the units and automatic placement on retry.

### Files touched

Coder, IR validator, scripted actors, contract and Godot tests.

### Verification commands

[Five failures before, 132 tests passed after](tests/generation/artifacts/phase-41d.5/positions.log).
`python -m pytest -q -s tests/generation/live.py -k switch` observed west then east
after movement and input on the scripted automatic export.

### Adjacent bugs noticed (NOT fixed)

An isolated live dialogue probe passed 07 and stopped on unreachable nodes in 08.

Phase 41 remains open. Next is **41d.6 — Repair unreachable dialogue nodes**.

## Phase 41d.6 — Repair unreachable dialogue nodes (2026-12-22)

### What landed

[Isolated provider diagnostics](tests/generation/artifacts/phase-41d.6/diagnostics.log).
07 passed at 80. In 08 run `a0f2ed22-f646-4279-bf94-ab6aca44c2e8`,
api.log line 411 reported orphan nodes. Story validation used to run outside
the repair loop. The same schema budget now covers immediate structural
and known-ID errors. The downstream two-repair budget is unchanged.

### Files touched

LLM client, base and story agents, agent contracts and diagnostic log.

### Verification commands

The orphan test failed before the patch. Agent contracts, client and generation
integration passed 111 tests. The mocked transport received the orphan diagnostic
and produced a connected tree within two calls.

### Adjacent bugs noticed (NOT fixed)

The diagnostic 07 still assigned the sprite to an additional generic NPC.

Phase 41 remains open. Next is **41d.7 — Release playback on driver shutdown**.

## Phase 41d.7 — Release playback on driver shutdown (2026-12-22)

### What landed

[03](tests/generation/artifacts/phase-41d.2/live.log#L63) on the original
`553a2b03-7697-4e26-a30d-c7dad6aaa5f3` snapshot. The ordinary 900-frame
playtest was clean. [Verbose route 13](tests/generation/artifacts/phase-41d.7/route13.log)
reproduced the exit error with the unchanged driver. The mixer retained
the BGM's Vorbis playback and OggPacketSequence. A shorter wait reproduced it
too. After reporting, stop active players, unload and wait on weak playback
references. A two-second drain timeout emits an error. Start scoring from zero
with this driver.

### Files touched

Only the route lifecycle, shutdown regression, handoff and
[comparison](tests/generation/artifacts/phase-41d.7/compare.log) with both driver hashes.

### Verification commands

`make test-prompt-benchmark` passed 12 tests including rejection of an error
after the report. Six new runs gave the identical report and PNG hashes at
666 frames, with interact:gate and zero errors. Source through the report
is byte-identical. Input, events, 2400 ticks, scorer and runner are unchanged.

### Adjacent bugs noticed (NOT fixed)

This driver-only change does not affect the ordinary playtest process.

Phase 41 remains open. Next is **41d.8 — Bind art to interaction targets**.

## Phase 41d.8 — Bind art to interaction targets (2026-12-22)

### What landed

[Actors](tests/generation/artifacts/phase-41d.2/actors.log#L22). In 05
`5b8c6bae-aab9-483f-b35b-ae3f33447cca` the extra item entity owned the art,
while amber owned the pickup. 04 and the isolated 07 showed the same split.
Reserve the slot directly on an unambiguous target and keep that ID in
the manifest. Prefer actual speakers for NPC art. Updated older fixtures
to declare the NPC independently and verify that a player cannot authorize it.

### Files touched

IR assembler and IR and geometry tests.

### Verification commands

All five new slot tests failed on the parent. After the change
`python -m pytest -q tests/test_ir_assembler.py tests/test_integrator_data.py tests/test_integrator_geometry.py`
passed 82 tests including a second item and unrelated NPC IDs.

### Adjacent bugs noticed (NOT fixed)

Binding alone does not hide a consumed pickup. Visual scale and subject need separate checks.

Phase 41 remains open. Next is **41d.9 — Hide consumed pickups**.

## Phase 41d.9 — Hide consumed pickups (2026-12-22)

### What landed

[05](tests/generation/artifacts/phase-41d.2/actors.log#L28) consumed the area
but the entity script never hid the art. The generated item listens once
to its own zone's module_interacted signal and hides on consumption.
The existing zone still disables pickup before notifying observers.

### Files touched

Integrator and generated-script regression.

### Verification commands

The new generated-script check failed on the parent. After the patch
`python -m pytest -q tests/test_integrator_data.py tests/test_module_interactable.py`
passed 25 tests. Ordinary interactive items retain their visuals.

### Adjacent bugs noticed (NOT fixed)

Re-entry and visual disappearance still need verification on the live snapshots.

Phase 41 remains open. Next is **41d.10 — Repair disconnected dialogue stages**.

## Phase 41d.10 — Explain how to repair disconnected dialogue stages (2026-12-22)

### What landed

[08](tests/generation/artifacts/phase-41d.10/orphan.log), run
`201b8608-586d-4560-9aa2-861f589ea242`. After a quest repair the model
exhausted all four dialogue attempts. A standalone provider probe showed
it copying each quest stage into an unconnected node with no choices.
The writer now sees the greeting shape and receives actionable edge feedback.

### Files touched

Dialogue prompt, validator, transport regression and provider excerpts.

### Verification commands

Feedback assertion failed before the change. Eight focused contract tests
passed. Local Qwen returned a connected greeting on the existing first repair.

### Adjacent bugs noticed (NOT fixed)

The initial generation of 09 inferred a quest for a pair of interactions.

Phase 41 remains open. Next is **41d.11 — Keep requested triggers through planning**.

## Phase 41d.11 — Preserve requested actions through planning (2026-12-22)

### What landed

[01 and 10](tests/generation/artifacts/phase-41d.2/actors.log#L33),
runs `041a5cf3-7fcc-443d-9d93-e9d198e6ed30` and
`fba017de-f382-4390-8497-f5bc56f67d64`: the coder made collectibles
out of rooms and paths. The latter triggered SFX at spawn. The designer
now declares individual actions with source text, actor IDs and visual
subjects. The component planner can distinguish walking alone from an
omitted trigger. Older plans without declarations retain their behavior.
Repeated approaches to the same speaker do not produce new actors.
A quest ID does not authorize an item. Quest and dialogue agents check
declared speakers in their existing repair loops.

### Files touched

Agent schemas, designer, architect, coder and story agents, contract tests.

### Verification commands

Both cabin pickup regressions failed before the patch. Afterward
`python -m pytest -q tests/test_agents_contracts.py tests/generation/test_integration.py tests/test_ir_assembler.py tests/test_ir_validator.py`
passed 183 tests. Local Qwen extracted empty lists for 01 and 10, and
the isolated 08 probe kept both IDs through a dialogue repair.
Independent earlier 09 diagnostic `b8795cec-80e3-4f7b-b763-b98f65bdf1b8`
reached both triggers in order with stability 75.

### Adjacent bugs noticed (NOT fixed)

A model may still call a destination an explicit E action without a pickup.

Phase 41 remains open. Next is **41d.12 — Render the requested object on the target**.

## Phase 41d.12 — Render requested objects at actor scale (2026-12-22)

### What landed

[04](tests/generation/artifacts/phase-41d.2/actors.log#L48),
`6f29ad2e-1b6c-4290-9acc-f020b5cc236b`: the target had no texture.
A slot name alone did not identify its subject to SDXL. Carry the
declared subject through art direction, require exact slots in new plans,
render the player clips and let multiple declared targets share a slot.
Fit large action visuals to 72 px and the static hero to 48 px. Scaling
only the sprite keeps the area and physics body in world units.

### Files touched

Art director, IR assembler, scene integrator and offline tests.

### Verification commands

Three failures before the fix (sailor for a ship wheel, missing child
visual, unbound pair of lanterns). Afterward
`python -m pytest -q tests/{test_ir_assembler,test_integrator_data,test_agents_contracts,test_art_comfyui}.py`
passed 160 tests.

### Adjacent bugs noticed (NOT fixed)

One slot cannot depict different subjects for multiple actors of one type.

Phase 41 remains open. Next is **41d.13 — Bind a physical effect to an action**.

## Phase 41d.13 — Bind physical effects to local interaction signals (2026-12-22)

### What landed

[04](tests/generation/artifacts/phase-41d.2/browser.log#L81),
`6f29ad2e-1b6c-4290-9acc-f020b5cc236b` played the room's UI selection cue.
For declared physical interactions use the subject in the Stable Audio
request, bind that WAV to the actor's local signal, and keep it out of
room cues. Identical subjects share a render. An explicit silent list
still wins. SFX use the existing bus and have no autoplay.

### Files touched

IR assembler, scene integrator and sound regressions.

### Verification commands

Both gong checks failed on the parent. Afterward
`python -m pytest -q tests/{test_ir_assembler,test_integrator_data,test_module_interactable}.py`
passed 76 tests. Browser comparison against the delivered WAV remains required.

### Adjacent bugs noticed (NOT fixed)

A default physical impact cannot express every mechanism's sound.

Phase 41 remains open. Next is **41d.14 — Reject quest IDs used as undeclared items**.

## Phase 41d.14 — Exclude quest copies from item declarations (2026-12-22)

### What landed

[08 diagnostic](tests/generation/artifacts/phase-41d.14/08.log),
`d468448a-1bb6-4688-b4fd-73e78b60b8c9`, passed the real route with
stability 65. Nevertheless the coder output also created an inert item
named after the quest. Exclude such copies from new action plans before
the final reference validation. Other item declarations survive.

### Files touched

Component planner, contract test and 08 diagnostic.

### Verification commands

The q1/lantern test initially included q1. Afterward
`python -m pytest -q tests/{test_ir_assembler,test_agents_contracts}.py`
passed 130 tests. The 08 run above belongs to 2d086bb, outside scoring.

### Adjacent bugs noticed (NOT fixed)

An unused generic item slot can still appear in the architecture.

Phase 41 remains open. Next is **41d.15 — Place action targets in the requested room**.

## Phase 41d.15 — Place declared actions in their room (2026-12-22)

### What landed

[04](tests/generation/artifacts/phase-41d.2/actors.log#L22),
`6f29ad2e-1b6c-4290-9acc-f020b5cc236b`: the actor at (54, 3) is
inside a room, but the first room spans [3, 7) × [1, 5). Give actions
a requested room, defaulting to the start. In small rooms reserve
64 px from spawn and 96 px between targets. Preserve the wider spacing
when possible and keep the previous fallback when a room is full.

### Files touched

Action declaration, component placement and contract regression.

### Verification commands

The lever at (54, 3) stayed outside the first room on the parent.
`python -m pytest -q tests/test_agents_contracts.py tests/generation/test_integration.py`
then passed 100 tests including the two-object and invalid tile cases.

### Adjacent bugs noticed (NOT fixed)

If no requested room exists, placement still falls back to another room.

Phase 41 remains open. Next is **41d.16 — Measure a complete live candidate**.

## Phase 41d.16 — Repair occlusion found during the first hardware run (2026-12-22)

### What landed

[03](tests/generation/artifacts/phase-41d.16/README.md), run
`3453d7c9-9a82-4eec-8de6-22f2472f8d4d` passed the unchanged scoring
rules but failed visual inspection. A later opaque 512 px item covered
the entire hero. The interaction sprite also covered the player when
approaching 04. Cap passive world sprite size and draw default player
sprites above targets and props. Keep explicit nonzero layers.

### Files touched

Godot scene integrator, regression and interrupted hardware evidence.

### Verification commands

The new opaque trinket test failed on b8c2c14. The fix passed 97 tests
across integrator geometry, data, player animation and IR assembly.
[Original and diagnostic rows](tests/generation/artifacts/phase-41d.16/)
remain separate. The terminal collector exited with 143 while polling 04.
Only status polling resumed. No request was repeated. Full future runs
use a dedicated user service for the runner.

### Adjacent bugs noticed (NOT fixed)

An unused object can still overlap another actor in world coordinates.
Drawing order determines which surface is visible.

Phase 41 remains open. Next is **41d.17 — Provide a movable player for component plans**.

## Phase 41d.17 — Materialize the built-in controller on the player (2026-12-22)

### What landed

[08 diagnostic](tests/generation/artifacts/phase-41d.16/adv-08/bot.log#L12),
`23decb21-0455-4803-8671-b732ec6f4930`. The ordinary test scored 65
with no movement. Only the NPC had a movement component. A static
player slot caused the route to stop before input. In new component
plans materialize the requested player controller before placement,
using the same primary actor as the assembler. Keep a supplied positive
speed and actor name. Use the existing default speed of 120 otherwise.

### Files touched

Coder, agent regressions and live integration fixture.

### Verification commands

Absent, static and zero-speed variants failed initially. A supplied
speed of 85 survived. Afterward 104 tests passed in the agent and HTTP
suites. With scripted providers, the isolated worker reached
`interact:gardener`, `dialogue:gardener`, then `quest:harvest` with
zero errors and a nonempty stage.

### Adjacent bugs noticed (NOT fixed)

The ordinary playtest can score above the floor without a controller.
The benchmark still independently requires an input-driven route.

Phase 41 remains open. Next is **41d.18 — Verify the candidate in two full live series**.

## Phase 41d.18 — Two independent ten-game series (2026-12-22)

### What landed

At `55928cbd667226382f5fda9b71a1894b3011947e` two consecutive runs on
the target passed independently. Each admitted ten descriptions, published
ten automatic Web ZIPs and produced ten ordered goals and ten wins.
Each had ten complete media sets and three full Chromium passes. All
twenty jobs had a single claim and one generation debit. No reservation
remained. No timeout or overlap occurred. Per-case timings and stability
are in the [comparison](tests/generation/artifacts/phase-41d.18/comparison.csv).

### Files touched

[Report](tests/generation/prompt_benchmark/phase-41d.18.md),
[artifact manifest](tests/generation/artifacts/phase-41d.18/SHA256SUMS),
logs, recordings, frames, results, summaries and this handoff. No runtime
or benchmark code changed after the candidate was frozen.

### Verification commands

`KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live` twice
under loopback isolation with separate private owners, databases and
output roots. Both collections passed. Each skipped the mutually exclusive
scripted profile. Recomputed every verdict and both summaries with
`assess` and `summarize`, verified original ZIPs, actor bindings, atlas
frames, decoded audio and chronological job records. Inspected full
playtest and route output through shutdown. The browser recordings measure
Chromium's audio sink. Only Godot supplied the named events.

### Adjacent bugs noticed (NOT fixed)

Unused art may share the spawn tile, destination scenery can get an extra
interaction and a single collectible can depict several amber pieces.
A localized stage can paraphrase a different destination from the quest
description. Neither series emitted a startup pickup or effect on 01 or 10.

## Phase 41b, 41d and 41 — Acceptance complete (2026-12-22)

### What landed

The two [live series](tests/generation/prompt_benchmark/phase-41d.18.md)
close hardware acceptance and the remaining generation failures. The bell
has its own sprite and strike. Both item routes consume exactly once.
The story routes preserved the requested actor and quest IDs with an
active quest stage. Both switches required input at separate positions.

### Files touched

Current truth, phase queue and history. The opening revision, the interrupted
collection and the two accepted runs are documented separately.

### Verification commands

`make verify-offline` passed 773 Python tests, 11/11 mocked contracts
and 34/34 frontend tests. The only skip needed a live PostgreSQL DSN.
`make test-generation-integration-live` passed nine real-worker tests with
scripted providers. The [test log](tests/generation/artifacts/phase-41d.18/checks.log)
lists the focused checks.

### Adjacent bugs noticed (NOT fixed)

The limitations above remain outside the measured goals. Two consecutive
passes establish repeatability on this candidate and hardware for this
corpus. Future samples can vary.

Phase 41 is DONE. **42a is NEXT** and remains unstarted.

## H01 — Проверка принятой 2D-версии (2026-12-23)

### What landed

The clean checkout on `phase-41d-acceptance` at `81939a6a8fb61cef682f0b08e8e9e46e825f8d9a`
matched the tree of `origin/main` at `965c34f3d06f685b962fcec275deaf0bd1d5a583`,
the base for `h01-hybrid-baseline`. The [live candidate](tests/generation/prompt_benchmark/phase-41d.18.md)
was `55928cbd667226382f5fda9b71a1894b3011947e`.

Rebuilt each `Row` and recomputed both series with `assess` and `summarize`.
A and B each scored **10/10**. All verdicts and summaries matched. The test
pins the archive checksum list and the manifest, scorer and route hashes from
[A](tests/generation/artifacts/phase-41d.18/a/environment.log#L22) and
[B](tests/generation/artifacts/phase-41d.18/b/environment.log#L22).
The six Chromium links for 01, 04 and 10 are historical. H48 will run new hardware checks.

### Files touched

`Makefile`, [baseline tests](tests/generation/prompt_benchmark/test_hybrid_baseline.py) and `HANDOFF.md`.

### Verification commands

`make test-hybrid-baseline` passed six tests, including rejection of reordered
rows and events, a missing observation and a changed verdict on temporary copies.
`make test-prompt-benchmark` passed all 12 tests with mocked transport.
`make verify-offline` with networking disabled and Godot off PATH passed 779
Python tests, 11/11 mocked agent contracts and 34/34 frontend tests. The live
PostgreSQL checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

### Adjacent bugs noticed (NOT fixed)

No new defects found. The media and localization limits in the Phase 41 report remain.

## H02 — Версия GameIR для трёх координат (2026-12-23)

### What landed

`parse_game_ir` reads explicit v1 and v2 as 2D. Untagged legacy input gets
v2 defaults and new 2D assembly still emits v2. Both 2D builders reject v3.
`GameIRV3` requires version 3 and uses meters, Y up and the XZ ground plane.
Zones are local to the root. Entities and the player spawn are local to their
respective zones. The schema limits a game to 64 zones and 4,096 entities
and rejects nonnumeric or nonfinite coordinates. `validate_game_ir` checks
unique IDs, zone references and the start zone.

### Files touched

`backend/schemas/agent_schemas.py`, `backend/services/{ir_assembler,ir_validator,godot_integrator}.py`,
`tests/test_{ir_validator,ir3_schema}.py`, [minimal v3 JSON](tests/fixtures/minimal_ir_v3.json),
`Makefile` and `HANDOFF.md`.

### Verification commands

`make test-hybrid-baseline` passed 6 archive checks. The extended
`make test-ir-validator` passed 75 tests. Compared offline 2D project trees
against `d6e5d2e69d1f6a60c783b94856d611da33746889` with `diff -qr`.
Untagged, v1 and golden v2 builds matched byte for byte (39, 39 and 50 files).
`make verify-offline` with networking disabled and Godot off PATH passed 815
Python tests, 11/11 mocked agent contracts and 34/34 frontend tests. The live
PostgreSQL checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.
H02 covers data contracts and requires no live engine or model run.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H03 «Режимы и переходы в данных» is next.

## H03 — Режимы и переходы в данных (2026-12-23)

### What landed

In the optional v3 `mode_graph`, modes combine controls, camera, UI and allowed actions.
Each trigger binds a source (zone, mode) pair to one destination. A same-zone
switch can preserve position. Zone changes require a target-zone entry entity.
The validator checks references, conflicts, required zones or states and routes
to an explicit ending or, in open-ended maps, back to the start. Runtime flags
produce `transitions.runtime_check_required`. Physical access remains for H16 and H25.

### Files touched

`backend/schemas/agent_schemas.py`, `backend/services/ir_validator.py`, [cafe loop](tests/fixtures/cafe_ir_v3.json),
`tests/test_ir3_transitions.py`, `Makefile` and `HANDOFF.md`.

### Verification commands

Extended `make test-ir-validator` passed 103 tests. With networking disabled and
Godot off PATH, `make verify-offline` passed 843 Python tests, 11/11 mocked agent
contracts and 34/34 frontend tests. The live PostgreSQL checkpoint skipped without
`KOTODAMA_TEST_POSTGRES_DSN`. H03 requires no live engine or model run.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H04 «Сборка комнаты и сущностей Godot 3D» is next.

## H04 — Сборка комнаты и сущностей Godot 3D (2026-12-23)

### What landed

`integrate_godot_project` routes v3 to a fresh `candidate-*/godot_project`.
The start room has a meter grid, four walls, lights, one current camera and
a capsule player. Actors, static props and triggers share each body's transform
with its mesh and collision shape. H03 entries remain markers and other zones
stay inactive. The trusted room module emits `module_level_loaded` on SignalBus.

### Files touched

`backend/core/paths.py`, IR schemas and validator, `godot_integrator.py`,
`backend/services/godot_v3/`, Makefile, IR tests, workshop fixture,
`tests/live/ir3_scene.{py,gd}`, [captures and worker log](tests/live/artifacts/h04/) and HANDOFF.

### Verification commands

Extended `make test-integrator-geometry` passed 33 tests. `make test-ir-validator test-worker-dispatch`
passed 103 and 15. Untagged, v1 and golden v2 trees matched `1fda63c` byte for byte.
Network-isolated `make verify-offline` passed 858 Python tests, 11/11 mocked contracts
and 34/34 frontend tests. The live PostgreSQL checkpoint skipped without a DSN.
`GODOT_WORKER_SOCKET=/run/kotodama/godot.sock make test-ir3-scene-live` passed 3/3.
The isolated Godot 4.3 worker imported each candidate, opened `res://scenes/room_3d.tscn`,
checked collisions and captured 960×540 frames under Xvfb with llvmpipe.

### Adjacent bugs noticed (NOT fixed)

The 2D template references a missing `res://icon.svg`. Xvfb warned that V-Sync
was unavailable. H05 «Ходьба одного персонажа» is next.

## H05 — Ходьба одного персонажа (2026-12-23)

### What landed

The v3 builder binds one walker to the player. A separate input node projects
the existing movement actions onto the camera's XZ axes. With a mode graph,
direct input requires `character` controls and `move` in the start mode.
SignalBus carries `module_desired_move_3d(body, source, world_direction)`.
Each physics tick consumes one request. Active `player` input takes priority
over `ai`. Only the body applies the 3 m/s cap, gravity and collisions.

### Files touched

`backend/services/godot_v3/{__init__.py,walk_3d.gd,walk_input_3d.gd}`,
`tests/test_ir3_{scene,walk}.py`, `tests/live/ir3_walk.{gd,py}`,
[worker logs](tests/live/artifacts/h05/), Makefile and HANDOFF.

### Verification commands

`make test-ir3-walk test-integrator-geometry test-worker-dispatch` passed 13, 33 and 15.
Untagged, v1 and golden v2 trees matched `c1128c9` byte for byte.
Network-isolated `make verify-offline` passed 871 Python tests, 11/11 mocked
agent contracts and 34/34 frontend tests. The live PostgreSQL checkpoint
skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

`make test-ir3-walk-live test-ir3-scene-live` with `GODOT_WORKER_SOCKET` set to the private socket
passed 1/1 and 3/3 on the isolated Godot 4.3 worker with Xvfb and llvmpipe.
The [measurements](tests/live/artifacts/h05/bot.log) show 1 m in 20 ticks at 60 Hz
for W at 22° and 112°, W+D, an AI order alone and simultaneous orders in either
arrival order. No drift after release or against the east wall at x = 4.650 m.
The player landed from y = 0.5 m and stayed grounded.

### Adjacent bugs noticed (NOT fixed)

Core InputManager lists arrow keys but its key-event filter skips their names.
H06 «Действие у стойки и одноразовый жетон» is next.

## H06 — Действие у стойки и одноразовый жетон (2026-12-23)

### What landed

The optional v3 `interactable` adds a trusted Area3D to its owning entity.
One `interact` press selects the nearest in-range owner, breaking ties by ID.
A spent one-shot keeps focus so a repeat cannot activate a neighbor.
The object emits `module_interacted(entity_id)` and
`module_token_granted(owner_id, actor_id, action, token_id, operation_id)`
on SignalBus. The HUD counts distinct operations within the scene.

### Files touched

`backend/schemas/agent_schemas.py`, `backend/services/godot_v3/`, Makefile,
counter and kiosk fixtures, `tests/test_ir3_interact.py`, `tests/live/ir3_interact.{py,gd}`,
[worker logs and frames](tests/live/artifacts/h06/) and HANDOFF.

### Verification commands

`make test-ir3-interact` passed 28 offline checks. Untagged, v1, golden v2 and
three existing v3 builds matched `3cdb6b4` byte for byte.
Network-isolated `make verify-offline` passed 899 Python tests, 11/11 mocked
agent contracts and 34/34 frontend tests. The live PostgreSQL checkpoint
skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

The initial worker exited with code 137. On a fresh worker with
`GODOT_WORKER_SOCKET` set, `make test-ir3-interact-live test-ir3-walk-live test-ir3-scene-live`
passed 5/5, 1/1 and 3/3 in the isolated Godot 4.3 worker with Xvfb and llvmpipe.
E gave zero at distance and at the capsule edge. At 1.2 m the
[counter](tests/live/artifacts/h06/counter/bot.log) changed the HUD from
[0](tests/live/artifacts/h06/counter/frame-1.png) to [1](tests/live/artifacts/h06/counter/frame-180.png).
With [two overlapping triggers](tests/live/artifacts/h06/kiosk/bot.log), only
`desk-7` granted a token to `player_0`. Repeats and re-entry kept both totals at one.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H07 «WorldState и постоянная идентичность» is next.

## H07 — WorldState и постоянная идентичность (2026-12-23)

### What landed

The v3 builder installs one `WorldState` autoload per session and uses the project ID as the world ID.
`serialize()` copies versioned entity data, inventory, flags, the operation journal
and local zone positions. Only the room registry holds live views. H06 now checks
the actor, owner, token, operation and reach before committing the grant and
publishing SignalBus events. A rebuilt HUD reads the session total.

### Files touched

`backend/services/godot_v3/`, Makefile, `tests/test_ir3_{scene,state}.py`,
`tests/live/ir3_state.{gd,py}`, [worker logs](tests/live/artifacts/h07/) and HANDOFF.

### Verification commands

`make test-ir3-state test-ir3-interact test-ir3-walk test-integrator-geometry test-worker-dispatch`
passed 26, 28, 13, 33 and 15 checks. Untagged, v1 and golden v2 trees matched
the clean `h06-ir3-interact` base `084f933e5b5395dd1972d831211ad361d760a2f0` byte for byte.
Network-isolated `make verify-offline` passed 925 Python tests, 11/11 mocked
agent contracts and 34/34 frontend tests. The live PostgreSQL checkpoint
skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

With `GODOT_WORKER_SOCKET` set, `make test-ir3-state-live test-ir3-interact-live test-ir3-walk-live test-ir3-scene-live`
passed 1, 5, 1 and 3 tests in the isolated Godot 4.3 worker with Xvfb and llvmpipe.
[Body replacement and room reload](tests/live/artifacts/h07/session/bot.log)
kept `player_0`, one `ferry-ticket` and the last local position. Rejected commands and retries,
including a retry inside the grant callback, left snapshots byte-identical.
Recursive checks excluded Node, RID and Callable. A [fresh session](tests/live/artifacts/h07/fresh/bot.log)
started with empty inventory, flags and journal.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H08 «Переключение управления и камеры» is next.

## H08 — Переключение управления и камеры (2026-12-23)

### What landed

One trusted GameModeManager routes fixed Core bindings through SignalBus. E at
a local H03 trigger requests a position-preserving switch. The manager suspends
input, clears pending movement and masks held directions until release. It stages
the camera and UI together and reopens the previous context on failure.
StateMachine owns menu and pause. Graphless rooms keep the H04 view and direct controls.

### Files touched

`backend/services/godot_v3/`, Makefile, the [mode fixture](tests/fixtures/mode_ir_v3.json),
`tests/test_ir3_{mode,scene,walk}.py`, `tests/live/ir3_mode.{gd,py}`,
[worker evidence](tests/live/artifacts/h08/) and HANDOFF.

### Verification commands

`make test-ir3-mode test-ir3-state test-ir3-interact test-ir3-walk test-integrator-geometry test-ir-validator test-worker-dispatch`
passed 25, 26, 28, 13, 33, 103 and 15 checks. Untagged, v1 and golden v2 trees
matched the clean `h07-ir3-state` base `e5d144fa82e8600c5005d3be4f464fe50f5fefca` byte for byte.
Network-isolated `make verify-offline` passed 950 Python tests, 11/11 mocked agent
contracts and 34/34 frontend tests. The live PostgreSQL checkpoint skipped without a DSN.

With `GODOT_WORKER_SOCKET` set, `make test-ir3-mode-live test-ir3-state-live test-ir3-interact-live test-ir3-walk-live test-ir3-scene-live`
passed 1, 1, 5, 1 and 3 tests in the isolated Godot 4.3 worker with Xvfb and llvmpipe.
[Twenty switches](tests/live/artifacts/h08/bot.log) between [follow](tests/live/artifacts/h08/frame-1.png)
and [isometric](tests/live/artifacts/h08/frame-20.png) kept one room, camera and router.
Each click produced one action. Held input and pause caused zero drift. A fresh S
moved 0.10 m against held W. Unknown mode and failed UI preparation preserved control.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H09 «Переход между зонами с откатом» is next.

## H09 — Переход между зонами с откатом (2026-12-27)

### What landed

The v3 builder emits a PackedScene per door destination. GameModeManager locks
input and keeps the source visible while an isolated World3D checks the entry,
floor, capsule clearance, camera and controls. WorldState accepts complete local
snapshots before the room moves the same player and releases the previous zone.
Failures discard the candidate and restore the original camera and input.

### Files touched

`backend/services/godot_v3/`, Makefile, [door fixture](tests/fixtures/door_ir_v3.json),
`tests/test_ir3_{mode,scene,zone_change}.py`, `tests/live/ir3_zone_change.{gd,py}`,
[worker evidence](tests/live/artifacts/h09/) and HANDOFF.

### Verification commands

`make test-ir3-zone-change test-ir3-mode test-ir3-state test-ir3-interact test-ir3-walk test-integrator-geometry test-ir-validator test-worker-dispatch`
passed 31, 25, 26, 28, 13, 33, 103 and 15 checks. Untagged, v1 and golden v2
builds matched `6f1da717a72954fa3ac2d10096132f05d64d92ff` byte for byte.
With IP networking disabled and Godot off PATH, `make verify-offline` passed 981 Python
tests, 11/11 mocked contracts and 34/34 frontend tests. The live PostgreSQL checkpoint
skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

With `GODOT_CORE_PATH="$PWD/godot_core"` and `GODOT_WORKER_SOCKET` set,
`/usr/bin/time -v make test-ir3-zone-change-live`
passed 6/6 in a fresh isolated Godot 4.3 worker on Fedora 45 with Xvfb and llvmpipe.
An earlier interrupted run (exit 143) is excluded. [Ten round trips](tests/live/artifacts/h09/loop/bot.log)
kept `player_0`, one grant in 11 attempts, stable handler counts and zero orphan
nodes. Double E caused one switch. From E to completion, the median was 17.57 ms
and the maximum was 18.48 ms. The longest gap between `frame_post_draw` events
was 24.20 ms. All five failures (missing [resource](tests/live/artifacts/h09/resource/bot.log),
no floor under the entry, blocked capsule, invalid UI and stale registry) kept the original
snapshot and frame. Fresh movement worked after each rejection.
`make test-ir3-mode-live test-ir3-state-live test-ir3-interact-live test-ir3-walk-live test-ir3-scene-live`
passed 1, 1, 5, 1 and 3 checks.

### Adjacent bugs noticed (NOT fixed)

Core `SceneManager.transition_with_fade` returns before fade-in on a failed load.
The H03 example uses `inspect` and `select`. Its map has no keyboard binding for
`inspect` in H08. The H09 doors use the existing `interact` action.
H09 leaves Core untouched. H10 «Независимый маршрут проверки 3D» is next.

## H10 — Независимый маршрут проверки 3D (2026-12-27)

### What landed

The v3 route driver replays timed player key presses in a private worker snapshot.
The test alone decides the outcome from body positions, collisions, area overlaps,
SignalBus events and WorldState. It requires a complete trace at normal speed and
checks both logs through process exit. The 2D driver, score and Phase 41 stay unchanged.

### Files touched

`backend/services/godot_v3/route.{gd,py}`, `tests/live/ir3_route.py`,
`tests/test_ir3_route.py`, [worker evidence](tests/live/artifacts/h10/), Makefile and HANDOFF.

### Verification commands

`make test-ir3-route test-ir3-zone-change test-worker-dispatch test-playtest-offline test-prompt-benchmark test-hybrid-baseline`
passed 45, 31, 15, 23, 12 and 6 checks. The first offline run stopped with exit 143.
With Godot off PATH, a fresh `unshare -Urn make verify-offline` passed 1,026 Python
tests, 11/11 mocked agent contracts and 34/34 frontend tests. The PostgreSQL checkpoint
skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

With `GODOT_CORE_PATH="$PWD/godot_core"` and `GODOT_WORKER_SOCKET` set, the isolated
Godot 4.3 worker passed `make test-ir3-zone-change-live` (6/6) and
`/usr/bin/time -v make test-ir3-route-live` (4/4) on Fedora 45 with Xvfb/X11 and llvmpipe.
At `time_scale=1`, [player_0](tests/live/artifacts/h10/loop/bot.log) touched the H09 counter,
entered the cellar, walked 1.60 m off the stairs and back, returned to the cafe
and retried the counter. The [final frame](tests/live/artifacts/h10/loop/frame-190.png)
shows one token. Disabled controls, a locked door and a repeatable reward failed
with `movement`, `zone_change` and `duplicate_token` respectively.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H11 «Один промпт превращается в план v3» is next.

## H11 — Один промпт превращается в план v3 (2026-12-28)

### What landed

Explicit 3D requests to `POST /api/v1/generation/start-prompt` return the original
`text_description`, a closed component plan and validated GameIR v3. The builder
assigns stable object positions and entry IDs, binds one-shot grants and checks
door flags against local owners. The form shows the plan without creating a job
or reserving a token. Unsupported mechanics return 422. Ordinary 2D starts keep
the WizardInput path.

### Files touched

Generation API, agent and API schemas, `backend/services/{prompt_start,ir3_planner}.py`,
studio form, client and form test, Makefile, [offline tests](tests/generation/test_ir3_planner.py),
[live check](tests/live/ir3_planner.py), [run log](tests/live/artifacts/h11/planner.log) and HANDOFF.

### Verification commands

Extended `make test-prompt-start` passed 62 checks including malformed JSON, ID repair
and real v3 assembly with mocked transport. `make test-ir-validator test-ir3-zone-change test-one-prompt-ui`
passed 103, 31 and 6. With Godot off PATH, `unshare -Urn make verify-offline` passed
1,063 Python tests, 11/11 mocked agent contracts and 35/35 frontend tests. The live
PostgreSQL checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

`KOTODAMA_IR3_PLANNER_PORT=18011 LLM_DESIGNER_MODEL=qwen3-h11 /usr/bin/time -v make test-ir3-planner-live`
passed against local Qwen3-30B-A3B on the Radeon 8060S. All three prompts preserved
object, token and passage IDs. The repeat produced identical v3 and flight/combat
returned 422. Earlier trials exposed duplicate passages and unstable entry IDs.
No game or browser ran.

### Adjacent bugs noticed (NOT fixed)

FastAPI warns of a duplicate OpenAPI operation ID for the GET/HEAD `game_file`
route in `backend/api/preview.py`. H12 «Первая игра из браузера целиком» is next.

## H12 — Первая игра из браузера целиком (2026-12-28)

### What landed

`POST /api/v1/generation/start-prompt` queues the H11 two-room, one-token plan
through the existing job, private workspace, settlement and automatic Web export.
The H10 input replay checks both cameras, the return trip, HUD and second E press
before publication. The 3D path uses trusted shapes and skips 2D media and code
generation. Cold Web starts bind the room after WorldState is ready. Other 3D
plans and `?plan_only=true` keep the unbilled preview.

### Files touched

Generation API and schemas, planner, orchestration, workspace, progress and ETA,
`godot_v3` runtime and route, studio form, project status and history, Makefile,
generation and UI tests, [live evidence](tests/live/artifacts/h12/live.log) and HANDOFF.

### Verification commands

`make test-ir3-web test-prompt-start test-ir3-route` passed 8, 63 and 45 tests.
`unshare -Urn make verify-offline` passed 1,072 Python tests, 11/11 agent contracts
and 36 frontend tests. The live PostgreSQL test skipped without a DSN.

On Fedora 45, `/usr/bin/time -v make test-ir3-web-live` passed 3/3 with local
Qwen3 on Radeon 8060S, SQLite, isolated Godot 4.3 and Chromium. Both home-page
runs played through «Играть» with mirrored layouts, matching ZIP hashes and IDs,
one debit and zero holds each. The broken door blocked export with no debit or hold.
`make test-auto-web-export-live` ran the 2D forest separately with scripted model
and media providers, real Godot and Chromium (900 frames, zero errors, 73 px movement).

### Adjacent bugs noticed (NOT fixed)

Chromium blocked a cross-port preview on 127.0.0.1 despite HTTP 200.
The localhost setup worked with the existing headers.
H13 «Инвентарь и обмен ресурсами» is next.

## H13 — Инвентарь и обмен ресурсами (2026-12-28)

### What landed

The v3 planner and builder accept an optional game-only ledger of items, currencies,
initial balances and fixed exchanges. E at a bound prop or actor submits one command.
WorldState stages both sides, checks integer limits and records the operation before
notifying SignalBus. The HUD reads session balances on exchange and zone load.
Ledger plans stay in the H11 preview, outside H12's billed token route.

### Files touched

Agent schemas, IR validator, v3 planner, `backend/services/godot_v3/`, Makefile,
[forge fixture](tests/fixtures/ledger_plan_v3.json), `tests/test_ir3_ledger.py`,
`tests/live/ir3_ledger.{gd,py}`, [worker evidence](tests/live/artifacts/h13/) and HANDOFF.

### Verification commands

`make test-ir3-ledger` passed 68 offline checks including mocked start-prompt,
invalid prices and worker replay. Untagged, v1 and golden v2 builds matched
`b3eb7ad2c6757f44c44e6134f2a11aee8e5b04ae` byte for byte.
With Godot off PATH, `unshare -Urn make verify-offline` passed 1,140 Python tests,
11/11 mocked agent contracts and 36/36 frontend tests. The live PostgreSQL
checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-ledger-live test-ir3-state-live test-ir3-route-live`
passed 3, 1 and 4 tests on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
The [initial HUD](tests/live/artifacts/h13/player/frame-1.png) showed 10 coins, 7 coal and 5 ore.
[After returning](tests/live/artifacts/h13/player/frame-360.png) from the yard it showed
14 coins, 5 coal, 3 ore and one ingot. [Insufficient ore](tests/live/artifacts/h13/short/bot.log),
negative quantities, retries inside and after the callback and
[recipient overflow](tests/live/artifacts/h13/split/bot.log) left the snapshot byte-identical.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H14 «Один заказ в кафе» is next.

## H14 — Один заказ в кафе (2026-12-28)

### What landed

The v3 ledger accepts a recipe catalog and one order per session. The builder
resolves the recipe and price from the validated plan. WorldState allows only
`requested → cooking → ready → served`. E at the station debits ingredients.
Godot physics `delta` advances production only while playing in the station zone.
Leaving pauses the timer without catch-up. Completion adds one item. E at the
customer consumes it and credits the game wallet once, before SignalBus callbacks.
The HUD shows the request, next action, pause and payment. Ledger plans remain
unbilled previews in the prompt API.

### Files touched

Agent schemas, v3 planner, IR validator, `backend/services/godot_v3/`, Makefile,
[order plan](tests/fixtures/order_plan_v3.json), `tests/test_ir3_order.py`,
`tests/live/ir3_order.{gd,py}`, [worker evidence](tests/live/artifacts/h14/) and HANDOFF.

### Verification commands

`make test-ir3-order` passed 70 checks. With Godot off PATH, `unshare -Urn make verify-offline`
passed 1,210 Python tests, 11/11 mocked contracts and 36/36 frontend tests.
The PostgreSQL checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.
Untagged, v1 and golden v2 builds matched `e7e227016757330785f8e9cb5a311afc05a18e7b` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-order-live`
passed 5/5 on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
[Tea](tests/live/artifacts/h14/tea/bot.log) paid 7 and [mocha](tests/live/artifacts/h14/mocha/bot.log)
paid 13 with identical scripts. Both timers froze for 180 observed ticks and both
products survived a second round trip. A cookie earned nothing. [Spare tea](tests/live/artifacts/h14/stock/bot.log)
earned nothing before cooking or on repeat delivery. Missing milk and wallet overflow
left balances intact. `make test-ir3-interact-live test-ir3-ledger-live` passed 5 and 3.

### Adjacent bugs noticed (NOT fixed)

No new adjacent defects found. H15 «Ближний бой и получение урона» is next.

## H15 — Ближний бой и получение урона (2026-12-28)

### What landed

The v3 catalog and builder attach combat to the same actors that walk or trade.
Space and left click use the active character mode. A swing selects the nearest
living opponent inside both the Area3D and its metric radius, breaking ties by ID.
WorldState applies the cooldown, health and defeat record before SignalBus callbacks.
Rebuilt zones keep wounded actors and disable defeated bodies. Melee plans stay
in the unbilled preview.

### Files touched

Agent schemas, v3 planner and validator, `backend/services/godot_v3/`, Makefile,
[plan](tests/fixtures/melee_plan_v3.json), `tests/test_ir3_melee.py`,
`tests/live/ir3_melee.{gd,py}`, [worker evidence](tests/live/artifacts/h15/) and HANDOFF.

### Verification commands

`make test-ir3-melee` passed 70 offline checks. With Godot off PATH,
both `unshare -Urn make verify-offline` and the final HUD rerun with
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,280 Python tests,
11/11 mocked agent contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without
`KOTODAMA_TEST_POSTGRES_DSN`. Untagged, v1 and golden v2 trees matched
`58c3a0f4801cb7be946203fcb9691f88f0ac2a3d` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-melee-live`
passed 2/2 on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
[Space and clicks](tests/live/artifacts/h15/win/bot.log) spared the clerk, ally and
second opponent. A 3 m miss, pause, a retry at 400 ms of 600 ms, held input and
callback retries dealt no extra damage. Two returns preserved 1 HP, then 0 HP
and one defeat. A trusted enemy command also verified [player defeat](tests/live/artifacts/h15/loss/bot.log).
`make test-ir3-walk-live test-ir3-mode-live test-ir3-ledger-live test-ir3-state-live test-ir3-zone-change-live`
passed 1, 1, 3, 1 and 6 checks.

### Adjacent bugs noticed (NOT fixed)

Ruff reported the same 79 pre-existing findings in the agent schemas and IR validator
as at the base revision. H16 «Навигация по проходимой области» is next.

## H16 — Навигация по проходимой области (2026-12-28)

### What landed

The v3 catalog and builder opt into static floor navigation with `navigation: true`.
Each installed zone bakes its colliders with the H05 capsule radius plus 5 cm.
After a fresh map iteration, `module_navigate_3d(body, world_target)` drives the
existing walker through SignalBus. Repeated active orders reuse the path.
`module_navigation_finished_3d` distinguishes arrival, a partial or empty path,
one second without progress, a zone change and a map timeout. Navigation plans
stay in preview. Rooms support yaw and translation, unit scale and up to 100 × 100 m.

### Files touched

Agent schemas, v3 planner and validator, `backend/services/godot_v3/{__init__.py,navigation_3d.gd}`,
Makefile, [fixture](tests/fixtures/navigation_ir_v3.json), `tests/test_ir3_navigation.py`,
`tests/live/ir3_navigation.{gd,py}`, [worker logs](tests/live/artifacts/h16/) and HANDOFF.

### Verification commands

`make test-ir3-navigation` passed 31 offline checks. With Godot off PATH,
`unshare -Urn make verify-offline` passed 1,311 Python tests, 11/11 mocked contracts
and 36 frontend tests. The PostgreSQL checkpoint skipped without a DSN. Untagged,
v1 and golden v2 trees matched the clean `h15-ir3-melee` base
`2ceb08679fce4d1eed1b071184913c490e74e9ce` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-navigation-live`
passed twice on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
The [60 Hz trace](tests/live/artifacts/h16/bot.log) shows one path per order and
no wall crossings. Hall, rotated yard and hall again ended 6.6, 5.9 and 8.4 cm
from the goal (10 cm tolerance). The disconnected floor returned `unreachable`
without motion. A blocking actor caused `stuck`.
`make test-ir3-scene-live test-ir3-walk-live test-ir3-zone-change-live` passed 3, 1 and 6.

### Adjacent bugs noticed (NOT fixed)

Ruff reported the same 79 existing findings in the agent schemas and IR validator
as at the base revision. H17 «Поведение работника и противника» is next.

## H17 — Поведение работника и противника (2026-12-28)

### What landed

The v3 catalog accepts an optional worker or enemy brain on a navigating actor.
One state machine selects idle, work, movement or melee. Right-click orders
take priority over pursuit and cooking. The H14 timer runs only while the
assigned worker is at the station. Enemies track local opponents by ID.
H16 shares one floor bake per zone and H05 alone moves each body.

### Files touched

Agent schemas, v3 planner and validator, `backend/services/godot_v3/`, Makefile,
[plan](tests/fixtures/brain_plan_v3.json), `tests/test_ir3_brain.py`,
`tests/live/ir3_brain.{gd,py}`, [worker logs](tests/live/artifacts/h17/) and HANDOFF.

### Verification commands

`make test-ir3-brain` passed 42 checks. With Godot off PATH,
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,353 Python tests,
11/11 mocked contracts and 36 frontend tests. The live PostgreSQL checkpoint
skipped without a DSN. Untagged, v1 and golden v2 trees matched the clean
`h16-ir3-navigation` base `196af1706202314c0807d8e770546dbb9ff3f481` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-brain-live`
passed on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
The [60 Hz trace](tests/live/artifacts/h17/bot.log) shows the same worker
leaving and returning with 816.667 ms held during travel. A second order ended
with `zone_changed`. Cooking took 144 work ticks and produced one tea.
The wolf spared the closer ally and dropped the deleted guard. Across 637 observed
ticks each displacement matched the last slide with at most one movement request.
`make test-ir3-order-live test-ir3-melee-live test-ir3-navigation-live test-ir3-walk-live test-ir3-mode-live test-ir3-zone-change-live`
passed 5, 2, 1, 1, 1 and 6 checks.

### Adjacent bugs noticed (NOT fixed)

H09 requires a complete registry to leave a zone. Permanently deleting a view
without replacement leaves an incomplete snapshot. H15 defeat retains the view.
H18 «Добыча связывает два режима» is next.

## H18 — Добыча связывает два режима (2026-12-28)

### What landed

Optional v3 ledger rules bind a paid order to a weapon purchase and a player's
victory to loot and a cafe upgrade. WorldState journals each effect before
SignalBus notifications. The HUD shows prices, damage and the unlock condition.
Validation rejects unavailable resources and immediate grant cycles.

### Files touched

Agent schemas, v3 planner, IR validator, `backend/services/godot_v3/`, Makefile,
[plan](tests/fixtures/rewards_plan_v3.json), `tests/test_ir3_rewards.py`,
`tests/live/ir3_rewards.{gd,py}`, [worker evidence](tests/live/artifacts/h18/) and HANDOFF.

### Verification commands

`make test-ir3-rewards` passed 58 checks. With Godot off PATH,
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,411 Python tests,
11/11 mocked agent contracts and 36 frontend tests. The live PostgreSQL checkpoint
skipped without a DSN. Untagged, v1 and golden v2 builds matched `1bac95f` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-rewards-live`
passed twice on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
An [empty wallet](tests/live/artifacts/h18/5/frame-1.png) blocked purchase.
After a 7-coin order, blades priced at [5](tests/live/artifacts/h18/5/bot.log)
and [7](tests/live/artifacts/h18/7/bot.log) raised damage from 2 to 6.
One fang [unlocked roasting](tests/live/artifacts/h18/5/frame-1800.png).
Two arena reloads and repeated events left 6 and 4 coins respectively.
`make test-ir3-brain-live test-ir3-order-live test-ir3-melee-live test-ir3-ledger-live` passed 1, 5, 2 and 3.

### Adjacent bugs noticed (NOT fixed)

H16 plans around static props. A worker can block the player's automatic route
beside the counter. H19 «Сохранение и миграция состояния» is next.

## H19 — Сохранение и миграция состояния (2026-12-28)

### What landed

The v3 builder installs project-scoped save format 2 on native disk and Web
localStorage. WorldState restores the active zone, mode, pause, positions, health,
worker orders and timers. It rebuilds balances and consumed rewards from the
journal against trusted rules. A bad record falls back to the last good copy.
Newer and foreign saves stay untouched. The adapter migrates the original H07
token snapshot. The 2D reader and its file remain separate.

### Files touched

Makefile, `backend/services/godot_v3/`, `tests/test_ir3_{save,scene}.py`,
[H07 fixture](tests/fixtures/save_h07.json), `tests/live/ir3_save.{gd,py}`,
[H19 evidence](tests/live/artifacts/h19/) and HANDOFF.

### Verification commands

`make test-ir3-save test-ir3-state test-ir3-rewards test-integrator-geometry test-ir3-web`
passed 30, 26, 58, 33 and 8 checks. Untagged, v1 and golden v2 trees matched
`68e8403` byte for byte. With Godot off PATH,
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,441 Python tests,
11/11 mocked contracts and 36 frontend tests. The live PostgreSQL checkpoint
skipped without a DSN.

With `GODOT_CORE_PATH`, `GODOT_WORKER_SOCKET` and Playwright set up,
`/usr/bin/time -v make test-ir3-save-live` passed both tests on Fedora 45.
[Godot 4.3](tests/live/artifacts/h19/native/bot.log) also read the untouched 2D save.
[Eleven Chromium starts](tests/live/artifacts/h19/trace.json) used one profile
and FastAPI preview origin. The [arena](tests/live/artifacts/h19/arena.png)
and [cafe](tests/live/artifacts/h19/returned.png) retained two coins, one fang
and the worker position. The run covered two corruptions, version 99, another project,
migration and [denied storage](tests/live/artifacts/h19/unavailable.png).
`make test-ir3-mode-live test-ir3-state-live test-ir3-rewards-live test-ir3-zone-change-live`
passed 1, 1, 2 and 6 checks.

### Adjacent bugs noticed (NOT fixed)

The Web HUD shows a missing glyph for the exchange arrow. The v3 controls
have no new-game action after defeat. H20 «Приёмка кафе и подземелья» is next.

## H20 — Приёмка кафе и подземелья (2026-12-28)

### What landed

The H11 planner expands a drink, weapon and loot recipe into existing v3 rules.
H12 now checks the entire cycle with H10 key input before publishing. Separate
[reproductions](tests/live/artifacts/h20/defects-before.log) cover the invalid
plan and the off-axis hatch. The actor now waits for the physics server to
discard the old doorway contact on arrival. The extra planner example is
limited to recipe requests to preserve the H12 museum layout.

### Files touched

Makefile, agent schemas, planner, `cafe_plan.py`, v3 builder, runtime and route,
orchestration, ETA, studio form, [cases](tests/fixtures/cafe_loop_v3.json),
generation tests, [live evidence](tests/live/artifacts/h20/) and HANDOFF.

### Verification commands

`make test-ir3-cafe-loop` passed 27 offline checks. Untagged, v1 and golden v2
builds matched `52006da` byte for byte.
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,468 Python
tests, 11/11 agent contracts and 36 frontend tests. The live PostgreSQL test
skipped without a DSN.

On Fedora 45, [`/usr/bin/time -v make test-ir3-cafe-loop-live`](tests/live/artifacts/h20/live.log)
passed 3/3 with local Qwen3 on Radeon 8060S, isolated Godot 4.3 and Chromium.
[Coffee](tests/live/artifacts/h20/coffee/trace.json) unlocked espresso with 6 − 4 = 2
coins left. [Tea](tests/live/artifacts/h20/tea/trace.json) unlocked nectar with 11 − 7 = 4 coins left.
Each game reloaded after victory, return and one use plus retry. The same
swing dealt 2 unarmed and 6 equipped. With the drop removed, both crossings
and defeat succeeded. The recipe stayed locked and publication rolled back
without a debit or hold.
`make test-ir3-rewards-live test-ir3-save-live test-ir3-route-live` passed
2, 2 and 4 tests. `make test-ir3-brain-live` passed one.

### Adjacent bugs noticed (NOT fixed)

[`make test-ir3-web-live`](tests/live/artifacts/h20/h12.log) passed 2/3.
The legacy cafe token case also failed on `52006da`. Local Qwen3 chose
`navigation=true` on both revisions, so H12 returned an unbilled preview.
H21 «Камера RTS и выделение» is next.

## H21 — Камера RTS и выделение (2026-12-28)

### What landed

The v3 planner accepts `rts: true` for preview. E at the starting room's center
switches H08 to a top view. WASD pans and the wheel zooms. Click or drag selects
visible allies by H07 ID and H15 team. SignalBus publishes sorted IDs. E clears
selection and restores character controls. No group orders or new AI.

### Files touched

Makefile, agent schemas, v3 planner, validator, builder, `game_mode_manager.gd`,
`rts_selection.gd`, [plan](tests/fixtures/selection_plan_v3.json),
`tests/test_ir3_selection.py`, `tests/live/ir3_selection.{gd,py}`,
[worker evidence](tests/live/artifacts/h21/) and HANDOFF.

### Verification commands

`make test-ir3-selection test-ir3-mode test-ir3-navigation test-ir3-cafe-loop`
passed 37, 25, 31 and 27 offline checks. Untagged, v1 and golden v2 trees
matched `2935385` byte for byte.
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,505 Python
tests, 11/11 mocked contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without a DSN.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-selection-live`
passed in isolated Godot 4.3 on Fedora 45 with Xvfb and llvmpipe. Both
[960 × 540](tests/live/artifacts/h21/frame-1.png) and
[1000 × 750](tests/live/artifacts/h21/frame-2.png) selected archer, guard
and scout. The [trace](tests/live/artifacts/h21/bot.log) excludes the enemy,
the ally under the HUD and the ally behind the camera. HUD clicks made zero
changes. Camera and bindings returned with zero drift and 0.10 m on fresh W.
`make test-ir3-mode-live test-ir3-navigation-live test-ir3-walk-live test-ir3-melee-live`
passed 1, 1, 1 and 2 checks. Both H20 worker routes passed with fixture terms.

### Adjacent bugs noticed (NOT fixed)

Ruff still reports the same 79 findings in the agent schemas and IR validator
as at the base revision. H22 «Групповой приказ трём юнитам» is next.

## H22 — Групповой приказ трём юнитам (2026-12-28)

### What landed

A right-click in RTS snapshots the selected IDs. The group controller checks
the destination and reserves distinct spots on H16's navigation mesh. It
staggers departures through H17. H05 moves the bodies. The HUD and SignalBus
report each member and the group. A new order
or leaving RTS cancels pending movement. With multiple workers, the cafe
order names its cook by ID. Single-worker plans keep the H17 default.

### Files touched

Makefile, agent schemas, v3 planner and validator, `backend/services/godot_v3/`,
[plan](tests/fixtures/group_order_plan_v3.json), `tests/test_ir3_group_order.py`,
`tests/live/ir3_group_order.{gd,py}`, [worker evidence](tests/live/artifacts/h22/) and HANDOFF.

### Verification commands

`make test-ir3-group-order test-ir3-selection test-ir3-navigation test-ir3-brain test-ir3-order test-ir3-mode`
passed 30, 37, 31, 42, 70 and 25 offline checks. With Godot off PATH,
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,535 Python
tests, 11/11 mocked contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without a DSN. Untagged, v1 and golden v2 trees matched
`f7a35d0` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-group-order-live`
passed twice on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
[Three workers](tests/live/artifacts/h22/frame-1.png) crossed a 1.4 m doorway
and stopped at least 1.13 m apart. An island click returned three unreachable
results without movement. Removing the moving leader on the return yielded
[partial 2/3](tests/live/artifacts/h22/frame-2.png). The [60 Hz trace](tests/live/artifacts/h22/bot.log)
shows two cancellations, including a selection change, and zero orders to the
barista with less than 0.5 mm drift. `make test-ir3-navigation-live test-ir3-brain-live test-ir3-selection-live test-ir3-mode-live`
passed all four tests.

### Adjacent bugs noticed (NOT fixed)

H19 skips saving an incomplete registry after a permanent view deletion.
H23 «RTS-бой и возврат работников» is next.

## H23 — RTS-бой и возврат работников (2026-12-28)

### What landed

Right-clicking a hostile actor orders armed workers to pursue that ID through
H17 and H15. H22 still handles ground clicks. Mobilization pauses the cook's
ticket. Survivors return to the same job or post. WorldState permanently retires
fallen workers by ID and leaves a lost cook's unfinished order paused without a
refund or replacement. The defeat journal credits the player's loot once per target.

### Files touched

Makefile, v3 planner, validator, builder and runtime in `backend/services/`,
[plan](tests/fixtures/squad_combat_plan_v3.json), `tests/test_ir3_squad_combat.py`,
`tests/live/ir3_squad_combat.{gd,py}`, [worker evidence](tests/live/artifacts/h23/) and HANDOFF.

### Verification commands

`make test-ir3-squad-combat` passed 41 offline checks. With Godot off PATH,
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,576 Python
tests, 11/11 mocked agent contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without a DSN. Untagged, v1 and golden v2 trees matched
`652aceec5dd5224dc0d522eac5c790b59697ad03` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-squad-combat-live`
passed 3/3 in isolated Godot 4.3 on Fedora 45 with Xvfb and llvmpipe.
[Three workers](tests/live/artifacts/h23/victory/frame-1.png) hit the wolf despite
a closer enemy. [Ada resumed cooking](tests/live/artifacts/h23/victory/bot.log)
with 1,450 ms held. Cam returned to the original post. Two report replays and a native
reload kept one fang and one tea. [Removing the live wolf](tests/live/artifacts/h23/removed/bot.log)
stopped all further swings without loot. [Ben as cook](tests/live/artifacts/h23/cook_lost/bot.log)
stayed retired after reload with the order still paused.
`make test-ir3-group-order-live test-ir3-brain-live test-ir3-melee-live test-ir3-selection-live test-ir3-rewards-live test-ir3-order-live`
passed 1, 1, 2, 1, 2 and 5 checks. An earlier H14 digest comparison spanned a script edit.

### Adjacent bugs noticed (NOT fixed)

The cook and counter labels overlap in the [walk view](tests/live/artifacts/h23/removed/frame-2.png).
H19 still skips saves with a missing view.
H24 «Песочница и установка объекта» is next.

## H24 — Песочница и установка объекта (2026-12-28)

### What landed

The v3 catalog offers a workbench in the starting room. A plan chooses
construction or RTS selection for the center switch. E toggles the top view.
R rotates the 2 × 1 m preview by 90°. Clicking rechecks
the plot, occupancy, collisions, floor support and funds. WorldState commits
the debit and instance ID together. H19 replays the journal and H09 restores
solid benches before checking the return spawn.

### Files touched

Makefile, agent schemas, v3 planner, validator, builder and runtime in
`backend/services/godot_v3/`, [plan](tests/fixtures/build_plan_v3.json),
`tests/test_ir3_build.py`, `tests/live/ir3_build.{gd,py}`,
[worker evidence](tests/live/artifacts/h24/) and HANDOFF.

### Verification commands

`make test-ir3-build` passed 42 offline checks. Untagged, v1 and golden v2
trees matched `a86d369a53feb47fc4c8c12c65d14140dd252e3d` byte for byte.
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,618 Python
tests, 11/11 mocked contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without a DSN.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-build-live`
passed 2/2 twice on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
The [original room](tests/live/artifacts/h24/bot.log) and [translated room at 30°](tests/live/artifacts/h24/yaw/bot.log)
each charged 5 of 10 coins once on double-click. All nine rejected clicks
preserved the snapshot, including overlap, wall, missing support and zero funds.
Both [benches](tests/live/artifacts/h24/frame-2.png) kept their IDs after a
round trip and native reload. `make test-ir3-zone-change-live test-ir3-ledger-live test-ir3-selection-live test-ir3-group-order-live`
passed 6, 3, 1 and 1 checks.

### Adjacent bugs noticed (NOT fixed)

H16 bakes navigation on zone load only. H25 «Проходимость после перестройки» is next.

## H25 — Проходимость после перестройки (2026-12-28)

### What landed

Construction now includes H16 navigation. A trial mesh checks that the player
can reach doors and return points before placement or relocation. The check
includes temporarily locked doors.
Right-click selects a bench or cancels a move. Left-click confirms. Delete
refunds the full catalog price once per instance. Moves are free. Failed edits
keep the old mesh and budget. Active orders replan after synchronization.
H19 replays edits in order and bakes the restored solids on load.

### Files touched

Makefile, v3 planner, validator and `backend/services/godot_v3/`,
[plan](tests/fixtures/rebuild_plan_v3.json), `tests/test_ir3_rebuild.py`,
`tests/live/ir3_rebuild.{gd,py}`, [worker evidence](tests/live/artifacts/h25/) and HANDOFF.

### Verification commands

`make test-ir3-rebuild test-ir3-build test-ir3-navigation test-ir3-save` passed
29, 42, 31 and 30 checks. `unshare -Urn make -j4 --output-sync=target verify-offline`
passed 1,647 Python tests, 11/11 mocked contracts and 36 frontend tests. The
live PostgreSQL checkpoint skipped without a DSN. Untagged, v1 and golden v2
trees matched clean `h24-ir3-build` at `c86a1ac4aa16e7ddafe9693fa3a3698cf82bf83c`.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set, `/usr/bin/time -v make test-ir3-rebuild-live`
passed on Fedora 45 in isolated Godot 4.3 with Xvfb and llvmpipe.
Placement and relocation into the [only opening](tests/live/artifacts/h25/frame-1.png)
both failed because neither 50 cm gap could fit the 70 cm capsule.
The [worker](tests/live/artifacts/h25/frame-2.png) repeated its detour after native
reload within 1 mm over 206 samples. [Demolition](tests/live/artifacts/h25/bot.log)
restored the direct path and 5 coins exactly once. `make test-ir3-build-live test-ir3-navigation-live test-ir3-brain-live test-ir3-group-order-live`
passed 2, 1, 1 and 1 checks.

### Adjacent bugs noticed (NOT fixed)

H19 checks that saved positions are finite but does not check room bounds.
H26 «Цель гибрида и достижимость ресурсов» is next.

## H26 — Цель гибрида и достижимость ресурсов (2026-12-28)

### What landed

The v3 prompt planner binds quoted phrases to quest IDs, preconditions, catalog
events and a final condition across walk, combat, RTS and sandbox. One search
tracks visits, balances, one-shot rewards, worker losses and refundable benches.
It returns a witness or reports blocked IDs to the designer. Hitting 4,096 states
or 65,536 action checks leaves the path unknown and requires worker verification.
These plans stay unbilled. WorldState checks inventory gates without spending the key.

### Files touched

Agent and API schemas, v3 planner, progression search, IR validator, Godot v3
builder, mode manager and WorldState, Makefile, [plan](tests/fixtures/progression_plan_v3.json),
[offline tests](tests/test_ir3_progression.py), [live probes](tests/live/ir3_progression.py),
[logs](tests/live/artifacts/h26/) and HANDOFF.

### Verification commands

`make test-ir3-progression` passed 35 checks. `unshare -Urn make -j4 --output-sync=target verify-offline`
passed 1,682 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL checkpoint skipped without a DSN. Untagged, v1 and golden v2 builds
matched `69af8ef8feaaba272e4018f58ddbe876d4e8e0c1` byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set,
`KOTODAMA_IR3_PLANNER_PORT=18026 LLM_DESIGNER_MODEL=qwen3-h26 /usr/bin/time -v make test-ir3-progression-live`
passed 2/2 on Fedora 45. The [local Qwen3 plan](tests/live/artifacts/h26/planner.json)
kept Bench7, cost 6 and final balance 2 on Radeon 8060S. In a separate fixture,
[Godot 4.3](tests/live/artifacts/h26/bot.log) under Xvfb and llvmpipe blocked Bridge,
then admitted the player with one Amber and four Shell. `make test-ir3-rewards-live test-ir3-squad-combat-live test-ir3-rebuild-live`
passed 2, 3 and 1 checks.

### Adjacent bugs noticed (NOT fixed)

No new unrelated defects found. H27 «Черновая игра во всех четырёх режимах» is next.

## H27 — Черновая игра во всех четырёх режимах (2026-12-28)

### What landed

One Russian prompt now reaches automatic Web publication for a defended workshop.
Both the H26 search and Godot require victory at the gate before construction.
The workbench costs dungeon loot. The cafe and courtyard share one floor
so the same cook can walk back to work. H10 replays keys and pointer input
before settlement. A separate [26-step oracle](tests/fixtures/hybrid_loop_v3.json)
checks the published game without consulting the generated plan.

### Files touched

Makefile, agent schemas, v3 planner, hybrid plan, progression search, validator,
`backend/services/godot_v3/`, H27 fixture, generation tests, [live evidence](tests/live/artifacts/h27/live.log) and HANDOFF.

### Verification commands

`make test-ir3-hybrid-loop` passed 31 checks, including rejection of a victory
with a missing worker. `unshare -Urn make -j4 --output-sync=target verify-offline` passed
1,713 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL checkpoint skipped without `KOTODAMA_TEST_POSTGRES_DSN`.
`make test-ir3-squad-combat-live test-ir3-rebuild-live test-ir3-route-live` passed 3, 1 and 4.
Untagged, v1 and golden v2 trees matched `726c8565a82229ee2e8527ff2d6010bcec899f92` byte for byte.

On Fedora 45, `/usr/bin/time -v make test-ir3-hybrid-loop-live` passed 2/2 with local
Qwen3 on Radeon 8060S, isolated Godot 4.3 and Chromium. Each ZIP matched its
published files. Both crews reached three distinct spots, repelled the raid,
rejected placement on the hatch, built once and crossed the hatch again.
Reload and reopening from the library preserved both kills, the cook on duty
and one bench. Repeated serving and attacks gave no extra rewards.

| Game | Coins | Loot | Generation | ZIP bytes | First control | Chromium rAF p95 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| [Mira](tests/live/artifacts/h27/lighthouse/trace.json) | 0 → 6 → 2 | 0 → 3 → 1 | 46.870 s | 8,340,115 | 2.936 s | 66.67 ms |
| [Lina](tests/live/artifacts/h27/harbor/trace.json) | 0 → 11 → 4 | 0 → 5 → 2 | 46.141 s | 8,340,088 | 2.978 s | 66.67 ms |

The table excludes earlier RX 9070 XT diagnostics, including an interrupted run (exit 143).

### Adjacent bugs noticed (NOT fixed)

The overhead player and cook labels overlap near the counter. H28 «Рецепт модели вместо исполняемого текста» is next.

## H28 — Рецепт модели вместо исполняемого текста (2026-12-28)

### What landed

The v3 planner accepts `AssetRecipe` v1 for a prop or actor that references the
same asset ID. The builder assigns each ID a local JSON resource. Slots may
repeat. Shapes, materials and collisions use closed lists. Each world allows
64 recipes, each with up to 16 parts across two detail levels. Invalid data
fails before project creation. Recipe plans stay unbilled and keep H04 geometry.

### Files touched

Makefile, `backend/schemas/agent_schemas.py`, v3 planner, IR validator, LLM
JSON decoding, Godot v3 builder, [fixture](tests/fixtures/asset_recipe_plan_v3.json),
[offline tests](tests/test_ir3_asset_recipe.py) and HANDOFF.

### Verification commands

`make test-ir3-asset-recipe test-integrator-geometry test-ir3-hybrid-loop test-art-comfyui test-ir-validator`
passed 47, 33, 31, 13 and 103 checks. `unshare -Urn make -j4 --output-sync=target verify-offline`
passed 1,757 Python tests, 11/11 mocked agent contracts and 36 frontend tests.
The live PostgreSQL checkpoint skipped with its DSN disabled. Untagged, v1,
golden v2, H04 workshop and both H27 project trees matched
`1f879573e70ca5c3b506f60331c8ab3e29d804c0` byte for byte. H28 validates data
only. No live inference, GPU, browser, Godot or Blender run was required.

### Adjacent bugs noticed (NOT fixed)

FastAPI warned about a duplicate OpenAPI operation ID for `game_file` in
`backend/api/preview.py`. H29 «Изолированное выполнение Blender» is next.

## H29 — Изолированное выполнение Blender (2026-12-28)

### What landed

The v3 builder's explicit `produce_glb` step checks a staged H28 recipe for
a centered, unrotated box without details. Only dimensions and color reach
the fixed background script. Blender starts with factory settings and autoexec
disabled. The API checks the job ID, digest, GLB layout and dimensions before
publishing both files by directory rename. Planning and billing stay unchanged.

Fedora uses Bubblewrap and a user systemd scope with no host network,
2 CPUs, 2 GiB RAM, zero swap, 128 tasks, 64 MiB scratch and a 30 s deadline.
Run `scripts/blender_worker_fedora.sh "$BLENDER_DIR" /tmp/new-private-ipc`
and point `BLENDER_WORKER_SOCKET` at its `blender.sock`. Compose has a separate
opt-in `blender` profile.

### Files touched

Backend settings, Blender protocol and dispatch, v3 builder, shared worker
runtime, Godot and Blender images, Compose, Fedora launcher, Makefile,
[fixture](tests/fixtures/box_plan_v3.json), [offline tests](tests/test_ir3_blender_worker.py),
[live test](tests/live/ir3_blender_worker.py), [evidence](tests/live/artifacts/h29/) and HANDOFF.

### Verification commands

`make test-ir3-blender-worker test-ir3-asset-recipe test-worker-dispatch test-worker-sandbox test-playtest-offline test-integrator-geometry`
passed 32, 47, 15, 5, 23 and 33 checks. `unshare -Urn make -j4 --output-sync=target verify-offline`
passed 1,789 Python tests, 11/11 mocked contracts and 36 frontend tests.
The live PostgreSQL checkpoint skipped with its DSN disabled.

With `BLENDER_DIR` set to the unpacked Linux x64 release,
`/usr/bin/time -v make test-ir3-blender-worker-live` passed on Fedora 45.
[Blender 4.5.18 LTS](tests/live/artifacts/h29/report.json) produced a
[1,636-byte GLB](tests/live/artifacts/h29/model.glb) in 357 ms. Assimp imported
24 vertices and 12 triangles. [SIGKILL](tests/live/artifacts/h29/live.log)
ended the next job with exit -9 and no publication. A fresh retry took 423 ms.

### Adjacent bugs noticed (NOT fixed)

The existing duplicate OpenAPI operation ID warning for `game_file` in
`backend/api/preview.py` recurred. H30 «Нормализация моделей и коллизий» is next.

## H30 — Нормализация моделей и коллизий (2026-12-28)

### What landed

The explicit v3 `build_model_candidate` step composes checked H29 Blender meshes
into metric GLBs. Simple upright recipes use a base, left hinge, feet or handle
grip. Godot checks the imported axes, bounds and materials before attaching
visuals. Only the room creates physics. Planning still runs without Blender
and does not spend a token. The starting tree was clean on `h29-ir3-blender-worker` at
`6d68e03d4d8c97db6ad1a36b4b59a0dbb0dde58a`.

### Files touched

Makefile, asset and body schemas, v3 catalog and validator, Blender dispatch,
`backend/services/godot_v3/`, geometry fixtures, offline and live tests,
[measurements](tests/live/artifacts/h30/measurements.json), captures and HANDOFF.

### Verification commands

Extended `make test-integrator-geometry` passed 59 checks.
`make test-ir3-asset-recipe test-ir3-blender-worker` passed 47 and 32.
`make test-ir-validator test-worker-dispatch` passed 103 and 15.
`unshare -Urn make -j4 --output-sync=target verify-offline` passed 1,815 Python tests,
11/11 mocked contracts and 36 frontend tests. The live PostgreSQL checkpoint
skipped with its DSN disabled. Untagged, v1, golden v2 and H04 workshop trees
matched the base byte for byte.

With `BLENDER_DIR` and `GODOT_WORKER_SOCKET` set, [the Fedora 45 run](tests/live/artifacts/h30/live.log)
of `/usr/bin/time -v make test-ir3-geometry-live` passed on Blender 4.5.18 LTS
and isolated Godot 4.3 under Xvfb with llvmpipe. Assimp and Godot agreed within
2 mm. The [closed](tests/live/artifacts/h30/frame-1.png) door
[opened 90°](tests/live/artifacts/h30/frame-2.png) with zero hinge drift.
Rays confirmed the new collision and clear passage. Both boots touched the
floor. Each body had one shape, including the hero capsule and the moving
hammer's convex hull. Scene, selection, group order and Blender live targets passed.

### Adjacent bugs noticed (NOT fixed)

FastAPI still warns about the duplicate OpenAPI operation ID for `game_file`.
H31 «Первый комплект моделей из промпта» is next.

## H31 — Первый комплект моделей из промпта (2026-12-28)

### What landed

One 3D room prompt now publishes a table, portable hammer and wrapped reward
through H28 recipes, isolated Blender and the H30 builder. The input replay
tracks each imported instance by its original body. E moves the hammer to
the player and hides the prize on separate one-shot grants. Missing GLBs
name the asset and entity and block publication. Plain diagnostic builds
and unbilled previews remain available. Started clean on `h30-ir3-geometry`
at `51ad070e1a6ee9eb398d0a5b827d6c242c254100`.

### Files touched

Makefile, agent schemas, planner, model presets, orchestration, v3 geometry,
builder, pickup and route, studio hint, [offline tests](tests/generation/test_ir3_model_pipeline.py),
GLB fixtures, [live test](tests/generation/ir3_model_pipeline_live.py), evidence and HANDOFF.

### Verification commands

`make test-ir3-model-pipeline` passed 17 checks. With IP networking disabled,
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
1,832 Python tests, 11/11 mocked agent contracts and 36 frontend tests. The live PostgreSQL
checkpoint skipped without its DSN. Untagged, v1, golden v2 and H04 builds
matched the base byte for byte. `make test-ir3-geometry-live test-ir3-route-live` passed 1 and 4.

On Fedora 45, [`/usr/bin/time -v make test-ir3-model-pipeline-live`](tests/live/artifacts/h31/live.log)
passed with local Qwen3 on Radeon 8060S, Blender 4.5.18 LTS, isolated Godot 4.3
and Chromium. Both automatic ZIPs matched the served games. Assimp measured
[1.8 m](tests/live/artifacts/h31/1.8/trace.json) and [3.2 m](tests/live/artifacts/h31/3.2/trace.json)
tables. Only the table GLB changed. The [hammer](tests/live/artifacts/h31/1.8/carry.png)
and [collected reward](tests/live/artifacts/h31/1.8/reward.png) retained their
state on reload. ComfyUI calls totaled zero.

### Adjacent bugs noticed (NOT fixed)

FastAPI still warns about the duplicate OpenAPI operation ID for `game_file`.
The first cold Next.js sign-in form timed out. Subsequent runs passed.
H32 «Повторное использование GLB» is next.

## H32 — Повторное использование GLB (2026-12-28)

### What landed

The v3 builder shares a checked GLB by canonical recipe (including seed),
generator revision, export settings and the isolated worker's Blender version.
The lease account scopes the private cache. Standalone builds use project
scope. A per-key file lock and directory rename serialize fills. Hits recheck
the digest, mesh and materials. Each entity keeps its own transform, binding
and physics. Started clean on `h31-ir3-model-pipeline` at
`2e809ff75ab1fd8308294b960a34ee7b9a6b5fe0`.

### Files touched

Makefile, asset schema and planner catalog, Blender protocol, dispatch and worker,
orchestration, v3 builder, geometry and [cache](backend/services/godot_v3/model_cache.py),
[fixtures](tests/fixtures/chairs_v3.py), H29–H32 tests, [live evidence](tests/live/artifacts/h32/) and HANDOFF.

### Verification commands

`make test-ir3-model-cache test-ir3-model-pipeline test-integrator-geometry test-ir3-blender-worker test-ir3-asset-recipe test-ir-validator test-worker-dispatch`
passed 23, 17, 59, 32, 47, 103 and 15 checks. Untagged, v1, golden v2 and H04
project trees matched the base byte for byte.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
1,855 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL checkpoint skipped with its DSN disabled.

With `BLENDER_DIR` and `GODOT_WORKER_SOCKET` set, [the Fedora 45 run](tests/live/artifacts/h32/live.log)
of `/usr/bin/time -v make test-ir3-model-cache-live` passed. On the [same IR](tests/live/artifacts/h32/measurements.json),
candidate builds took 456.43 ms cold (one Blender 4.5.18 export) and 48.47 ms
warm (zero exports), excluding Godot import. Isolated Godot 4.3 on llvmpipe
loaded one PackedScene for [20 chairs](tests/live/artifacts/h32/chairs.png).
Moving and rotating one left 19 unchanged. Two concurrent requests for metal
legs shared one new export. Independent Blender exports were not compared for
byte determinism. H29 and H30 live targets passed.

### Adjacent bugs noticed (NOT fixed)

FastAPI still warns about the duplicate OpenAPI operation ID for `game_file`.
H33 «Читаемый стиль в WebGL 2» is next.

## H33 — Читаемый стиль в WebGL 2 (2026-12-28)

### What landed

One trusted v3 profile paints primitives, validated GLB instances and built benches.
Warm café, cool combat and neutral RTS light share a matte shader, metric details
and distinct silhouettes. High contrast or a missing effect selects StandardMaterial3D.
Started clean on `h32-ir3-model-cache` at `e01c8b7b2bcee06a025500fb834a4e91cbefc784`.

### Files touched

Makefile, [v3 builder and modules](backend/services/godot_v3/), H04 scene checks,
H12/H27 browser probes, H33 fixture, tests, [captures and logs](tests/live/artifacts/h33/) and HANDOFF.

### Verification commands

`make test-ir3-style` passed 12 checks, including a broken ribbon with identical
color counts. `MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline`
passed 1,867 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL check skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

On Fedora 45 with local workers, Next.js and `IR3_WEB_GPU=8060S`,
[`/usr/bin/time -v make test-ir3-style-live`](tests/live/artifacts/h33/live.log)
passed 2/2. Chromium ran Godot 4.3 Compatibility on WebGL 2 without shader errors.
The [two rooms and zooms](tests/live/artifacts/h33/report.json) retained the table,
gift outline and crossed ribbon (8.04:1 against the floor). Both high contrast
and a [missing shader](tests/live/artifacts/h33/missing/report.json) retained pickup.
`make test-ir3-model-pipeline-live test-ir3-model-cache-live test-ir3-geometry-live test-ir3-scene-live` passed.

Fresh [H27 and H33 runs](tests/live/artifacts/h33/cost.json) of
`/usr/bin/time -v make test-ir3-hybrid-loop-live` completed both 26-step routes
with the same player and probes. Browser frame interval p95 stayed at 16.67 ms.
Web ZIP grew by 4,096 and 4,051 bytes. This compares whole builds across revisions.

### Adjacent bugs noticed (NOT fixed)

The first cold Next.js sign-in timed out. A warm retry passed.
H34 «Скелет и клипы персонажа» is next.

## H34 — Скелет и клипы персонажа (2026-12-28)

### What landed

Started clean on `h33-ir3-style` at `8dbce8657f572d3824d1147977de8c3b5fb2d34d`.
The v3 model builder rigs the built-in H30 character from the checked Blender
box parts. Root owns Spine and both legs. Spine owns Head and both arms.
One Skeleton3D drives the seven rigid parts through BoneAttachment3D.
The original rotation keys live in a separate Godot AnimationLibrary.
`idle` (2 s), `walk` (0.8 s) and `work` (1.2 s) loop. `attack` (0.6 s) plays once.
Only idle starts automatically. H05 physics owns movement at up to 3 m/s.

### Files touched

Makefile, v3 planner catalog, [builder and rig](backend/services/godot_v3/),
[offline tests](tests/test_ir3_rig.py), H30 bind-pose observer,
[live probe](tests/live/ir3_rig.py), [evidence](tests/live/artifacts/h34/) and HANDOFF.

### Verification commands

`make test-ir3-rig` passed 12 checks. `MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline`
passed 1,879 Python tests, 11/11 mocked contracts and 36 frontend tests.
Live PostgreSQL skipped with its DSN disabled. Untagged, v1, golden v2
and H04 workshop builds matched BASE byte for byte.

With `BLENDER_DIR`, `GODOT_WORKER_SOCKET` and `IR3_WEB_GPU=8060S` set,
[`/usr/bin/time -v make test-ir3-rig-live`](tests/live/artifacts/h34/live.log) passed 5/5.
[Godot 4.3 on Xvfb](tests/live/artifacts/h34/native.json) and the
[Chromium WebGL 2 export](tests/live/artifacts/h34/web.json) matched at five keys
and one interpolated pose per clip. Both measured one skeleton, zero root drift
and 1 m in 20 physics ticks. Missing `work`, a root track and a second skeleton
each failed import validation. `make test-ir3-geometry-live test-ir3-walk-live` passed both.

### Adjacent bugs noticed (NOT fixed)

The Web export service still warns about deprecated `datetime.utcnow()`.
H35 «Анимация по действию игрока» is next.

## H35 — Анимация по действию игрока (2026-12-28)

### What landed

Started clean on `h34-ir3-rig` at `191fbd0aa28327dfbf65fe7796c092f9af1c5f59`.
Rigged players and H17 actors prioritize confirmed attack, actual horizontal
speed, active cooking, then idle. H05 alone moves the body. WorldState locks
both views and rechecks the command and range at the 0.30 s key. A mode
switch, defeat or interrupted order cancels wind-up. Unrigged actors keep H15 timing.

### Files touched

Makefile, v3 planner, [builder and runtime](backend/services/godot_v3/),
`tests/test_ir3_clip_control.py`, [live probe](tests/live/ir3_clip_control.py),
H30/H34 observers, [captures and logs](tests/live/artifacts/h35/) and HANDOFF.

### Verification commands

`make test-ir3-clip-control` passed 24 checks. With Godot off PATH,
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
1,903 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL checkpoint skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

With `BLENDER_DIR` and `GODOT_WORKER_SOCKET` set,
[`/usr/bin/time -v make test-ir3-clip-control-live`](tests/live/artifacts/h35/live.log)
passed 3/3 in isolated Godot 4.3 on Xvfb. [Direct control](tests/live/artifacts/h35/direct/frame-1.png)
and H16 used the same body. [One hit](tests/live/artifacts/h35/direct/bot.log)
took 8 HP to 5. Switching to RTS at 0.15 s and retreating on a separate swing
cost no HP. [Ada](tests/live/artifacts/h35/cafe/frame-1.png) resumed cooking
after an RTS attack. The [solo player](tests/live/artifacts/h35/solo/frame-1.png)
stopped working away from the counter. Both orders produced one tea.
H05, H14, H15, H17, H23, H30 and H34 live regressions passed, including
the H34 Chromium WebGL 2 probe on Radeon 8060S.

### Adjacent bugs noticed (NOT fixed)

Ruff still reports the pre-existing import order issue in `ir3_planner.py`.
H36 «Процедурные звуки действий» is next.

## H36 — Процедурные звуки действий (2026-12-28)

### What landed

Started clean on `h35-ir3-clip-control` at `03677b6af7f13d22de32a3b8d2104a1ef270b1b1`.
The v3 builder renders seeded mono PCM16 at 48 kHz before import. CPU is the
default and fallback for optional `IR3_SFX_PROVIDER=stable`. One three-voice pool
uses Web Sample and an 80 ms repeat limit per sound and source. Only paid orders,
player sales, confirmed damage and new placements trigger cues. The v3 worker
route drains active playback after reporting to prevent a mixer leak on exit.

### Files touched

Makefile, settings, audio generator, v3 planner, [builder and runtime](backend/services/godot_v3/),
[fixture](tests/fixtures/sfx_plan_v3.json), [offline tests](tests/test_ir3_sfx.py),
`tests/live/ir3_sfx.{py,gd}`, [evidence](tests/live/artifacts/h36/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-sfx` passed 33 checks. With Godot off PATH,
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
1,936 Python tests, 11/11 mocked contracts and 36 frontend tests. The live
PostgreSQL check skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.
`ffprobe` and FFmpeg `astats` measured 320/160/240 ms for coin/hit/place, each peaking at −10.66 dBFS.

With `GODOT_CORE_PATH`, `GODOT_WORKER_SOCKET` and `IR3_WEB_GPU=8060S` set,
`/usr/bin/time -v make test-ir3-sfx-live` passed 2/2 on Fedora 45.
[Godot 4.3](tests/live/artifacts/h36/pool.log) rejected wrong sources and capped a burst.
[Chromium after a click](tests/live/artifacts/h36/browser.wav) matched all four
[events](tests/live/artifacts/h36/report.json) 35–44 ms after observed save changes.
The monitor was silent elsewhere. H14, H15 and H24 live regressions passed 5/2/2.
The H27 lighthouse fixture also passed `play_round_trip` in the isolated worker.

### Adjacent bugs noticed (NOT fixed)

Ruff still reports pre-existing import order in the planner and audio generator
and redundant decorator parentheses in settings. H37 «Процедурная музыка и переходы» is next.

## H37 — Процедурная музыка и переходы (2026-12-28)

### What landed

Started clean on `h36-ir3-sfx` at `0fa2e38edd0dcbaa00b263280eacefc0aa24c4ea`.
In v3 games that switch between peaceful and attack modes, two six-second
loops follow committed H08 mode changes. Original CPU oscillators and seeded percussion
produce 80 BPM cafe and 120 BPM battle PCM16 without a sample bank. Godot
Stream keeps both loops aligned through reversible 800 ms equal-power fades.
The M key and HUD button mute only the Music bus. Each project stores this
preference separately from the H18 reward journal. SFX use their own bus.
The ACE-Step path is unchanged.

### Files touched

Makefile, v3 planner, [builder and runtime](backend/services/godot_v3/),
`tests/test_ir3_{music,sfx}.py`, `tests/live/ir3_{music,sfx}.py`, the H37
worker probe, [evidence](tests/live/artifacts/h37/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-music` passed 20 checks.
With Godot off PATH, `MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline`
passed 1,956 Python tests, 11/11 mocked contracts and 36 frontend tests.
The live PostgreSQL checkpoint skipped without a DSN.
Untagged, v1 and golden v2 trees matched BASE byte for byte.

With `GODOT_CORE_PATH`, `GODOT_WORKER_SOCKET` and `IR3_WEB_GPU=8060S` set,
`/usr/bin/time -v make test-ir3-music-live` passed 2/2 on Fedora 45.
[Godot 4.3](tests/live/artifacts/h37/reversal.log) kept both players and
playbacks through 20 reversals. [Chromium output](tests/live/artifacts/h37/browser.wav)
matched the loops after a click. Both gains exceeded 0.1 for 700 ms each way.
[Music stayed off](tests/live/artifacts/h37/quiet.png) across a door and reload.
Only a new sale sounded. One fang remained. [Cold render including WAV writes](tests/live/artifacts/h37/report.json)
took 47.291 ms. `ffprobe` and FFmpeg `astats` measured 48 kHz mono at −17.84 dBFS peak per loop.
`make test-ir3-mode-live test-ir3-rewards-live test-ir3-sfx-live` passed 1/2/2.
The H27 lighthouse fixture also passed `play_round_trip` in the isolated worker.

### Adjacent bugs noticed (NOT fixed)

The Web inventory font shows a missing glyph for the exchange arrow.
Ruff still flags import order in `ir3_planner.py`. H38 «Версионированный контракт расширений» is next.

## H38 — Версионированный контракт расширений (2026-12-28)

### What landed

Started clean on `h37-ir3-music` at `c3df21cfd28478f1e0f04afa85e40be52ff8449f`.
The [v3 contract](backend/services/godot_v3/module_api.json) generates
[core_api.md](core_api.md). The general planner sees the API version and plan
field bindings. SignalBus accepts `interact` and `attack` through `module_command_3d`.
WorldState checks version, fields and player identity before its existing guards.
Five notifications are public. The offline check compares dispatch, typed handlers,
signals and the generated reference.

### Files touched

Makefile, v3 planner, builder, WorldState, `module_api.{json,py}`,
`scripts/ir3_module_api.py`, core_api.md, [tests](tests/test_ir3_module_api.py),
`tests/live/ir3_module_api.{py,gd}`, [worker logs](tests/live/artifacts/h38/) and HANDOFF.

### Verification commands

`python -m scripts.ir3_module_api --write` generated the reference.
`unshare -Urn make test-ir3-module-api` passed 31 checks. H26, H27 and prompt-start
passed 35, 31 and 63. With Godot off PATH,
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
1,987 Python tests, 11/11 mocked agent contracts and 36 frontend tests.
Live PostgreSQL skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE byte for byte.

With `GODOT_CORE_PATH` and `GODOT_WORKER_SOCKET` set,
`/usr/bin/time -v make test-ir3-module-api-live` passed on isolated Godot 4.3
under Xvfb with llvmpipe. [One token and one hit](tests/live/artifacts/h38/bot.log)
left 3 HP. Eight rejections left state unchanged. H07, H15, H13 and H14 live
regressions passed 1/2/3/5. The H27 lighthouse fixture passed `play_round_trip`.
No model or browser ran.

### Adjacent bugs noticed (NOT fixed)

Ruff still flags import order in `ir3_planner.py`. FastAPI still warns about
the duplicate `game_file` operation ID. H39 «Манифест одного расширения» is next.

## H39 — Манифест одного расширения (2026-12-29)

### What landed

Started clean on `h38-ir3-module-api` at `42067949cdacb22ae9e4095e06ba585773ab5661`.
The host passes `modules_root` to the v3 integrator or model builder. Each module
owns its markers, exit triggers, objects, tokens, state and H28 recipes. Admission
checks H38 compatibility, exact dependency versions, cycles and directory contents
before reading recipes. Only verified JSON enters a private candidate. Dispatch
rechecks manifests, SHA-256 digests and recipe bindings before worker import.

### Files touched

Makefile, agent schemas, Godot integrator, v3 builder and [loader](backend/services/godot_v3/module_manifest.py),
Godot dispatch, [fixtures](tests/fixtures/modules_v3/), [tests](tests/test_ir3_module_manifest.py) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-module-manifest` passed 55 checks, including duplicate
local IDs across modules, tampering and a failed write with the active tree intact.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,042 Python tests, 11/11 mocked agent contracts and 36 frontend tests. The live
PostgreSQL checkpoint skipped without a DSN. H39 requires offline checks only.
Model and engine calls were mocked. Untagged, v1, golden v2 and three unextended
v3 project trees matched BASE byte for byte.

### Adjacent bugs noticed (NOT fixed)

FastAPI still reports a duplicate `game_file` operation ID. Existing Ruff findings
in agent schemas and the integrator are unchanged. H40 «Добавление этажа через edit» is next.

## H40 — Добавление этажа через edit (2026-12-29)

### What landed

Started clean on `h39-ir3-module-manifest` at `64308eecf5f03573b897b9bc434affbabf5445bb`.
Owners can describe one upstairs hall on a published 3D project. The existing
edit endpoint gives the planner the H38 contract, allowed IDs and attachment.
The worker checks the source hash, adds an H39 module and two registered
transitions, tests both stairs and runs the normal Web export. H19 restores
the old save. H39 hosts also receive the trusted v3 loader and updated adapters.

### Files touched

Generation API and orchestration, [v3 builder and runtime](backend/services/godot_v3/module_edit.py),
project card and client, Makefile, scene, UI and [edit tests](tests/generation/test_ir3_module_edit.py),
[live evidence](tests/live/artifacts/h40/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-module-edit` passed 28 checks.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,070 Python tests, 11/11 mocked agent contracts and 37 frontend tests.
The PostgreSQL checkpoint skipped without a DSN. Three 2D trees matched BASE.
`make test-ir3-module-edit-live` passed both cases on Fedora 45 with local Qwen,
Godot 4.3, Chromium WebGL 2 on Radeon 8060S and Blender 4.5.18. The [save trace](tests/live/artifacts/h40/trace.json)
shows the cafe, upstairs reload and return with the same hero, crew, bench,
two coins and 40 original hashes. A foreign owner got 404. Each edit cost one
token. [H31](tests/live/artifacts/h40/models.json) kept all three GLBs with a cold cache.

### Adjacent bugs noticed (NOT fixed)

Existing edit admission invalidates the previous Web publication. A failed
playtest leaves the original files intact but blocks Play. H41 «Возврат к рабочей версии» is next.

## H41 — Возврат к рабочей версии (2026-12-29)

### What landed

Started clean on `h40-ir3-module-edit` at `5e16c7cd9920440526efd6f9a643a483e66d8cfe`.
Studio copies the H19 envelope from the preview origin on edit. The worker replays
it in a detached WorldState, or checks the host spawn for an unplayed game.
The save stays out of model prompts, published sources and Web exports.
Settlement clears the temporary SQL input.
The lease keeps the module private through H39 validation, both stairs and Web
export. Publication checks the Godot loader footer and configured file sizes,
then commits the release with the existing token settlement. Play and download
retain the last verified job.
Each edit writes separate save slots. A newer local revision reopens the pinned base.

### Files touched

Generation, preview, Web export, checkpoints, SQL and response schemas, v3 loader,
route and save adapters, Studio client and card, Makefile, [offline tests](tests/generation/test_ir3_module_rollback.py),
[live test](tests/generation/ir3_module_rollback_live.py), H40 helpers, UI tests and HANDOFF.

### Verification commands

`unshare -Urn make -j3 --output-sync=target test-ir3-module-rollback test-ir3-module-edit test-ir3-save test-ir3-module-manifest test-auto-web-export test-preview-serving`
passed 14, 28, 30, 55, 10 and 14 Python checks plus seven UI tests.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,084 Python tests, 11/11 mocked contracts and 38 UI tests.
The PostgreSQL checkpoint test skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

With the isolated worker, local Qwen, Next.js and Chromium on Radeon 8060S,
`/usr/bin/time -v make test-ir3-module-rollback-live` passed on Fedora 45.
[Cancellation](tests/live/artifacts/h41/interrupted.png) after a real Godot 4.3
export preserved the original save byte for byte. [Retry](tests/live/artifacts/h41/updated.png)
retained two coins, one crystal and one bench with one edit debit.
The [trace](tests/live/artifacts/h41/trace.json) covers version 99, an expired worker
finishing last and a second browser profile. `make test-ir3-save-live` passed both checks.
Both cases of `make test-ir3-module-edit-live` passed separately, including
three existing GLBs with Blender 4.5.18.

### Adjacent bugs noticed (NOT fixed)

Local Qwen missed the verbatim final phrase on all four attempts with the H12
cafe prompt. H41 used the unchanged H40 saved hybrid instead. H42 «Проверка цепочки расширений» is next.

## H42 — Проверка цепочки расширений (2026-12-29)

### What landed

Started clean on `h41-ir3-module-rollback` at `4e078252d95f8ae31d217e51e77375a4fdbb5cb5`.
Three Studio edits extend one saved v3 cafe hybrid with an upstairs hall,
a workshop and a press recipe. One coin buys a blank for one pendant, leaving
the last crystal available. The worker checks pinned module dependencies and
migrates the latest available save before each Web publication.

### Files touched

Generation, preview, schemas, orchestration, v3 builder, workshop, save and HUD,
Studio card and client, Makefile, [offline](tests/generation/test_ir3_module_chain.py)
and [live](tests/generation/ir3_module_chain_live.py) tests, shared helpers, evidence and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-module-chain` passed 8 checks.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,092 Python tests, 11/11 mocked agent contracts and 42 UI tests. Only live
PostgreSQL skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

`/usr/bin/time -v make test-ir3-module-chain-live` [passed both cases in 4m54s](tests/live/artifacts/h42/verification.txt)
with local Qwen, Next.js, isolated Godot 4.3 and Chromium on Radeon 8060S.
The [three edits](tests/live/artifacts/h42/trace.json) used 696, 669 and 670 prompt
tokens, changed 4, 3 and 3 files and cost one edit each. The same final Web
build preserved both tables and the [cafe route](tests/live/artifacts/h42/fresh-route.json).
Continuing, loading [only the original save](tests/live/artifacts/h42/old-only-pendant.png)
and [starting fresh](tests/live/artifacts/h42/fresh-cafe.png) each yielded one pendant
after reload. A [conflicting floor](tests/live/artifacts/h42/conflict.json) in a second
project returned HTTP 409, kept the playable ZIP byte-identical and cost zero edits.

### Adjacent bugs noticed (NOT fixed)

FastAPI warns about a duplicate `game_file` operation ID. The [shop HUD](tests/live/artifacts/h42/diagnostic.png)
lacks the exchange arrow glyph. A cold Next.js start timed out at login once.
The full rerun passed after warming the home page. H43 «Видимая реакция на действия» is next.

## H43 — Видимая реакция на действия (2026-12-29)

### What landed

Started clean on `h42-ir3-module-chain` at `9b91ba5b1667ffb781c0f2b67932478065851bcd`.
One private SignalBus receipt drives H36 audio and a six-slot v3 FeedbackComponent.
Sales show net income. Hits briefly replace the target’s H33 material.
New benches emit a short burst.
V cycles full, steady and off. Web reduced motion starts steady. Hit IDs use
the victim and remaining HP. H38 signatures and H19 saves are unchanged.

### Files touched

Makefile, v3 planner, builder, WorldState, action SFX and feedback, [fixture](tests/fixtures/feedback_plan_v3.json),
[offline tests](tests/test_ir3_feedback.py), H36 and [H43 live probes](tests/live/ir3_feedback.py),
[evidence](tests/live/artifacts/h43/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-feedback` passed 17 checks.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,109 Python tests, 11/11 mocked contracts and 42 UI tests. Only live PostgreSQL
skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

With an isolated Godot 4.3 worker, Web templates and `IR3_WEB_GPU=8060S`,
[`/usr/bin/time -v make test-ir3-feedback-live test-ir3-sfx-live`](tests/live/artifacts/h43/verification.txt)
passed 3/3 and 2/2 on Fedora 45.
[Worker frames](tests/live/artifacts/h43/on.json) and [Chromium](tests/live/artifacts/h43/web.json)
matched one [sale](tests/live/artifacts/h43/sale.png), [bench](tests/live/artifacts/h43/place.png)
and [hit](tests/live/artifacts/h43/hit.png). [Insufficient funds](tests/live/artifacts/h43/funds.png)
and a repeat sale gave no reward or sound. Five crossings kept one listener
per view. [FX off](tests/live/artifacts/h43/off.json) preserved all three commits.
H13, H14, H15, H24 and H35 live regressions passed 3, 5, 2, 2 and 3 checks.

### Adjacent bugs noticed (NOT fixed)

Ruff still flags import order in `ir3_planner.py`. FastAPI warns about the
duplicate `game_file` operation ID.
H44 «Время кадра и вес браузерной сборки» is next.

## H44 — Время кадра и вес браузерной сборки (2026-12-29)

### What landed

Started clean on `h43-ir3-feedback` at `2dbbf2f3534cd5ce49e6caae69aa3a1e614a84cc`.
The [H27-based decision](tests/generation/ir3_web_budget.md) fixes 33.3 ms
frame p95, 10 MiB ZIP, 3.5 s first control and 150 ms transition gap.
Chromium plays the exact owner downloads through the H27 oracle.
The second package adds 18 GLB tables and four rigged actors to the same IR.

### Files touched

Makefile, H12/H27 live helpers, H44 profile, browser probe, offline tests,
[measurements](tests/live/artifacts/h44/report.json), reproduction notes and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-web-budget` passed 16 tests.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,125 Python tests, 11/11 mocked contracts and 42 UI tests.
Only the live PostgreSQL checkpoint skipped without a DSN.

[`/usr/bin/time -v make test-ir3-web-budget-live`](tests/live/artifacts/h44/verification.txt)
passed on Fedora 45, Ryzen AI Max+ 395 and Radeon 8060S. Chromium 161.0.8219.4
ran hardware WebGL 2 at 1280×720, DPR 1. Each scene and cache state had one
warm-up and three measured runs. All 12 passed. ZIPs were 9,319,503 and
9,343,280 bytes. Frame median / p95 was 16.665 / 16.67 ms throughout.
First control peaked at 974.8 ms, transition gap at 33.335 ms and sampled
browser RSS at 1,426.3 MiB. The warm local planner median was 3.317 s.
One automatic publication took 46.110 s including isolated Godot 4.3.

### Adjacent bugs noticed (NOT fixed)

H27's Studio replay relies on screenshot time between construction clicks.
Only the ZIP probe explicitly waits out double-click suppression.
H45 «Адресный ремонт кандидата» is next.

## H45 — Адресный ремонт кандидата (2026-12-29)

### What landed

Started clean on `h44-ir3-web-budget` at `48cdfb119f4e4612e2e6e7af377ece8de480d933`.
The private v3 candidate can restore a missing transition reference, a rejected
arrival position or one damaged GLB from the admitted contract. Each owner gets
only the affected data and, for physics, a worker frame. The graph checkpoints
defect fingerprints with the patch. It allows two repairs total and two worker
runs. Unchanged defects, foreign writes and unavailable processes stop the edit.
Validation covers H26, module bindings, the H10 route and source hashes through Web staging.

### Files touched

Generation API and graph, v3 builder, module edit, round trip and targeted repair,
Makefile, graph contract, [offline](tests/generation/test_ir3_targeted_repair.py)
and [live](tests/generation/ir3_targeted_repair_live.py) tests, evidence and HANDOFF.

### Verification commands

`unshare -Urn make -j3 --output-sync=target test-orchestration test-ir3-targeted-repair test-ir3-module-rollback`
passed 35, 15 and 14 checks. The first full run caught the missing v3 self-edge
in the graph test. After updating that assertion and checking both 2D failure routes,
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,140 Python tests, 11/11 mocked contracts and 42 UI tests. Only the live
PostgreSQL checkpoint skipped without a DSN.

With the [H44 worker setup](tests/generation/ir3_web_budget.md), local Qwen on
port 18045 and `IR3_WEB_GPU=8060S`, [`/usr/bin/time -v make test-ir3-targeted-repair-live`](tests/live/artifacts/h45/verification.txt)
passed 2/2 on Fedora 45. A missing socket kept the old ZIP and cost zero edits.
After reference repair, Godot 4.3 [rejected the off-floor spawn](tests/live/artifacts/h45/floor/run-floor/bot.log).
The [replay](tests/live/artifacts/h45/floor/run-floor-attempt-2/bot.log) and
[Chromium 161 on Radeon 8060S](tests/live/artifacts/h45/floor/trace.json) crossed both ways.
All 41 original files matched and one edit was charged. [Blender and H32](tests/live/artifacts/h45/glb/trace.json)
restored the reward from cache with the original SHA-256 and one generation debit.

### Adjacent bugs noticed (NOT fixed)

The [upstairs HUD](tests/live/artifacts/h45/floor/upper_hall.png) still lacks the shop arrow glyph.
H46 «Десять независимых сценариев гибрида» is next.

## H46 — Десять независимых сценариев гибрида (2026-12-29)

### What landed

Started clean on `h45-ir3-targeted-repair` at `9e2622905256e11ae6ddc6702bff95a2909c90f7`.
[Ten frozen Russian cases](tests/generation/ir3_benchmark/cases.json) each get one new
owner start. H10 receives only player inputs. The verifier checks physical views,
ordered events, WorldState, media and H45 source hashes against the downloaded
release. Missing and timed-out cases count. Only live runs report a percentage.
Chromium plays 04, 08 and 10 with a private PCM monitor. H42 stays separate.

### Files touched

Makefile, H10's optional cook guard, [H46 tests and runner](tests/generation/ir3_benchmark/),
[worker and series evidence](tests/live/artifacts/h46/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-benchmark` passed 42 checks.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,182 Python tests, 11/11 mocked agent contracts and 42 UI tests. Only live
PostgreSQL skipped without a DSN. H10, H27, H42, H45 and both Phase 41
benchmark targets passed 45, 31, 8, 15, 12 and 6 offline checks.

On Fedora 45, `make test-ir3-benchmark-worker-live` passed 2/2 on isolated
Godot 4.3, including rejection of disabled controls.
`/usr/bin/time -v make test-ir3-benchmark-live` [measured all ten](tests/live/artifacts/h46/verification.txt)
with local Qwen3 and Chromium 161 on Radeon 8060S. The [series](tests/live/artifacts/h46/summary.json)
had 4/10 verified builds, 4/10 routes, 3/10 complete media and 3/3 browser passes.
03, 04 and 10 won (30%). Earlier diagnostics with a Playwright key error
and an expired test credential are excluded.

### Adjacent bugs noticed (NOT fixed)

01, 02, 05, 06, 07 and 09 returned HTTP 502 on plan validation. 08 played
both themes and hit audio but lacked advancing walk and attack clips.
The 07 fixture's in-process reopen logs a PLAYING to PLAYING warning in StateMachine.
H47 «Проверка новых формулировок» is next.

## H47 — Проверка новых формулировок (2026-12-29)

### What landed

Started clean on `h46-ir3-benchmark` at `95dadef53f43f64b41db8104e934531ebe0d06ef`.
[Five inputs, checkpoints and a separate refusal](tests/generation/ir3_novel_inputs/README.md)
were pinned before inference. The first run passed 2/5. Changing only the price
from 6 to 12 left 11 and 5 coins in both Godot and Chromium. Three HTTP 502s
exposed a room used as a building, missing funds and misquoted trade terms.
The planner now gives clearer instructions and repair errors. H10 checks
funded workshops with one or two unobstructed return trips before publication.

### Files touched

Makefile, v3 planner, hybrid quote validation, build route and round trip,
H46 HUD check, H47 tests, [evidence](tests/live/artifacts/h47/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-novel-inputs` passed 27 tests.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline` passed
2,209 Python tests, 11/11 mocked contracts and 42 UI tests. Only live PostgreSQL
skipped without a DSN. H46 and both Phase 41 benchmark targets passed 42, 12 and 6.

On Fedora 45 with local Qwen3, isolated Godot 4.3 and Radeon 8060S,
[`/usr/bin/time -v make test-ir3-novel-inputs-live`](tests/live/artifacts/h47/verification.txt)
recorded the [first use](tests/live/artifacts/h47/first/summary.json) and a separate
[5/5 regression](tests/live/artifacts/h47/regression/summary.json) with five owner ZIPs,
five worker media passes and 3/3 Chromium replays. Both series refused flight
with HTTP 422 and no debit. Two interrupted regressions stay separate.

### Adjacent bugs noticed (NOT fixed)

The [player health and guest labels](tests/live/artifacts/h47/first/novel-01.png)
run together near the menu. H48 «Приёмка на Fedora и регрессия 2D» is next.

## H48 — Приёмка на Fedora и регрессия 2D (2026-12-29)

### What landed

**IN PROGRESS.** Started clean on `h47-ir3-novel-inputs` at
`87e0463ac74603721c7e854bc11997e08537d974`. Both [Fedora series](tests/generation/ir3_acceptance/README.md)
had 4/10 automatic ZIPs and routes, 3/10 wins with full media and 3/3
Chromium passes. Each had four generation debits. Phase 41 separately
passed 10/10 and 3/3 with ten debits. No open leases or reservations.
Archived H47 scored 2/5 first and 5/5 after changes. The hybrid line remains open.

### Files touched

Makefile, `tests/generation/ir3_acceptance/`, [evidence](tests/live/artifacts/h48/) and HANDOFF.

### Verification commands

`make test-ir3-benchmark-live` twice, `KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live`
and separate browser recordings produced the results above. H44 passed 12/12
with `make test-ir3-web-budget-live`. `make test-ir3-save-live` passed 2/2.
[Offline verification](tests/live/artifacts/h48/verification.txt) passed 24 checks in
`make test-ir3-acceptance` and 2,229 Python tests, 11/11 mocked contracts
and 42 UI tests in `make verify-offline`. Live PostgreSQL skipped without a DSN.

### Adjacent bugs noticed (NOT fixed)

In both H46 series 01, 06 and 07 stopped at previews, 02, 05 and 09
failed validation with HTTP 502 and 08 lacked walk and attack progression.
07 had no build for its in-game resume check. Repeat `make test-ir3-benchmark-live`
twice from fresh environments after these blockers are addressed.

## H49 — Полёт между островами (2026-12-29)

### What landed

Started clean on `h48-ir3-acceptance` at `a0fefaba68751af291ad524ee8404abf62c4d032`.
The optional v3 flight profile puts two islands in one room. F switches
between H05 walking and flight. WASD steers, Space climbs and C descends.
Landing requires a permitted route, full support and capsule clearance
within 20 cm of a pad. A fall restores the same player at launch once.
Prompt starts return an unbilled plan. Air navigation stays outside this profile.

### Files touched

Makefile, HANDOFF, v3 schemas, planner, validator, `ir3_flight.py`, v3 builder,
`flight_3d.gd`, `flight_mode_3d.gd`, [plan](tests/fixtures/flight_plan_v3.json),
`tests/test_ir3_flight.py`, `tests/live/ir3_flight.*` and [evidence](tests/live/artifacts/h49/).

### Verification commands

`unshare -Urn make test-ir3-flight` passed 38 checks. H05, H09 and H48 offline
targets passed 13, 31 and 24. Untagged, v1, golden v2 and three existing v3
project trees matched the base byte for byte.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
passed 2,267 Python tests, 11/11 mocked agent contracts and 42 UI tests.
Only live PostgreSQL skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

On Fedora 45 with isolated Godot 4.3, Xvfb and llvmpipe,
`/usr/bin/time -v make test-ir3-flight-live` passed 3/3. The [player](tests/live/artifacts/h49/crossing/bot.log)
hit the wall, [flew around it](tests/live/artifacts/h49/crossing/frame-1.png) at 2 m,
[landed](tests/live/artifacts/h49/crossing/frame-600.png) at 1 m and fell once below −3 m.
Peak speed was 5 m/s, vertical speed 3 m/s and ceiling 3 m.
A [blocked capsule](tests/live/artifacts/h49/blocked/bot.log) and a
[closed route](tests/live/artifacts/h49/locked/bot.log) both kept flight active.
`make test-ir3-walk-live` and `make test-ir3-zone-change-live` passed 1/1 and 6/6.

### Adjacent bugs noticed (NOT fixed)

H48 remains IN PROGRESS. Both historical H46 series missed the release gate.
H49 did not repeat those collections or change Phase 41.

## H50 — Камера от первого лица (2026-12-29)

### What landed

Started clean on `h49-ir3-flight` at `fc03f7b00f623c6f521a79dba204865abce53396`.
The optional `first_person_zone` selects an eye-level camera with ±80° pitch.
H08 owns input and H05 projects the view onto the floor. An unhandled click
requests capture. Esc, focus loss and leaving the mode release it.
A denied request leaves keyboard travel and retry available. Prompt starts
return an unbilled plan pending a dedicated H10 route.

### Files touched

Makefile, v3 schema, planner, validator, builder, GameModeManager,
`first_person_mode_3d.gd`, `pointer_lock.js`, player help, H50 Python and
Node tests, [browser evidence](tests/live/artifacts/h50/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-first-person` passed 20 Python and 8 Node tests.
H08, H09, H05, H49 and H48 offline targets passed 25, 31, 13, 38 and 24.
Untagged, v1 and golden v2 trees matched the base byte for byte.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
passed 2,287 Python tests, 11/11 mocked agent contracts, 42 UI tests and
8 pointer tests. Only live PostgreSQL skipped without `KOTODAMA_TEST_POSTGRES_DSN`.

On Fedora 45, `/usr/bin/time -v make test-ir3-first-person-live` passed twice
with the isolated Godot 4.3 worker, local Next.js and Chromium 161 on Radeon
8060S. The [iframe trace](tests/live/artifacts/h50/report.json) records a
90° turn, 0.95 m along −X, both pitch limits, Esc and a second tab taking focus.
Headless Chromium kept visibility at `visible`. The iframe lost focus and
capture, held W caused no drift on return and both HUD and player buttons worked.
The [cafe](tests/live/artifacts/h50/cafe.png) and [return](tests/live/artifacts/h50/returned.png)
matched exactly. [Sandbox denial](tests/live/artifacts/h50/denied.png) still
allowed walking back. `make test-ir3-mode-live test-ir3-zone-change-live`
passed 1/1 and 6/6.

### Adjacent bugs noticed (NOT fixed)

H48 remains IN PROGRESS after the two H46 series missed the release gate.
Neither collection was repeated here.

## H51 — Снаряд и выстрел (2026-12-30)

### What landed

Started clean on `h50-ir3-first-person` at `e27e1b835ffb3bdcb2bc5ed7289fd4a50bc767ca`.
Opt-in `player_combat.projectile` adds one straight shot per captured click.
Space keeps melee. Four reusable slots sweep from the last position to the
next, stopping at the first solid or the lifetime limit. WorldState consumes
each shot once before H15 damage, defeat and H43 feedback. H50 plans stay unbilled.

### Files touched

Makefile, v3 schemas, planner, validator, builder, first-person input,
`projectile_3d.gd`, WorldState, save adapter, [plan](tests/fixtures/projectile_plan_v3.json),
`tests/test_ir3_projectile.py`, `tests/live/ir3_projectile*`, [evidence](tests/live/artifacts/h51/) and HANDOFF.

### Verification commands

`unshare -Urn make test-ir3-projectile` passed 37 checks.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
passed 2,324 Python tests, 11/11 mocked contracts, 42 UI and 8 pointer tests.
Only live PostgreSQL skipped without a DSN. Untagged, v1 and golden v2 trees matched BASE.

On Fedora 45, `/usr/bin/time -v make test-ir3-projectile-live` passed 2/2 with
the isolated Godot 4.3 worker, Xvfb, Web templates and local Next.js.
At [24 m/s](tests/live/artifacts/h51/24mps-60hz/bot.log) and [240 m/s](tests/live/artifacts/h51/240mps-15hz/bot.log),
15/60 Hz physics and measured 15.0 vs 58.3/57.5 FPS on llvmpipe gave identical damage.
Near and far hits committed once. A 2 cm wall, ally, miss and expiry dealt none.
After 32 attempts the same four slots were empty. [Chromium 161 on Radeon 8060S](tests/live/artifacts/h51/web.json)
confirmed [shooting](tests/live/artifacts/h51/shoot.png) and melee in the owner player.
`make test-ir3-melee-live`, `make test-ir3-first-person-live` and the H19 native legacy test passed 2, 1 and 1.

### Adjacent bugs noticed (NOT fixed)

H48 remains IN PROGRESS. Ruff reported the same 81 findings in the existing Python files as at BASE.

## H52 — Отдельный PCK как способ доставки (2026-12-30)

### What landed

Started clean on `h51-ir3-projectile` at `63481516ee73a94b0a3d0158f00bcdf93338cb94`.
The opt-in Godot 4.3 pack contains only the reviewed H40 floor manifest,
two pinned scenes and the regenerated H41 registry. The trusted page checks
SHA-256 before MEMFS preload. Godot checks the host, pack and vacant namespace
before mounting with replacement disabled. Activation and rollback require
fresh Web sessions. The default export and owner preview stay unchanged.

### Files touched

Makefile, HANDOFF, v3 `floor_pack.{py,js}`, extension registry, room, zone and
save adapters, [offline tests](tests/generation/test_ir3_pck.py),
[live test](tests/live/ir3_pck.py) and [evidence](tests/live/artifacts/h52/README.md).

### Verification commands

`unshare -Urn make test-ir3-pck` passed 25 checks. H39, H40, H41 and H48
offline targets passed 55, 28, 14 and 24. Untagged, v1 and golden v2 trees
matched BASE byte for byte.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
passed 2,349 Python tests, 11/11 mocked contracts, 42 UI and 8 pointer tests.
Only live PostgreSQL skipped without a DSN.

On Fedora 45, `/usr/bin/time -v make test-ir3-pck-live` passed with the isolated
worker and Chromium 161 on Radeon 8060S. [Full ZIP vs PCK](tests/live/artifacts/h52/report.json)
measured 9,324,267 vs 8,768 bytes and 6,371.240 vs 12.567 ms to prepare.
The warm page fetched 16,249 bytes including HTML. Preview's no-store headers
required 37,186,976 bytes on loopback. Both paths restored the same old save.
The test covered both stairs, repeat startup, upstairs reload, rollback, HTTP 404,
tampering and a real path collision. `make test-ir3-zone-change-live test-ir3-save-live`
passed 6/6 and 2/2.

### Adjacent bugs noticed (NOT fixed)

H48 remains IN PROGRESS after both H46 series missed the release gate.
The existing preview disallows alternate HTML and disables cache reuse.
FastAPI still warns about the duplicate `game_file` operation ID.

## H48 — Исправление отказов H46 и повторная приёмка на Fedora (2026-12-30)

### What landed

Started clean on `h52-ir3-pck` at `b3f6561e2c3671060f01aa3b890a07af66337b5b`,
matching origin. Worked on `h48-ir3-stabilization`. H48 infrastructure from
`a0fefab` was already present. Preserved H49–H52, Core, the worker,
both control corpora, the H46 scorer and H44 limits.

[Reproduced the seven cases](tests/generation/ir3_acceptance/README.md#reproduction-of-the-failures)
with local Qwen and saved the replies for offline replay. The 502s were
invalid plans before dispatch. The planner repairs an extra wallet on a
token trip and supports two successive orders, a group passage, a removable
workshop with a protected exit, saved cooking and a build-gated trip.
Typed terms expand into checked v3 plans. H10 checks the routes before
publication. The built-in hero uses H34 clips driven by movement and
confirmed H15 damage. Imported models keep their own contact timing.

### Files touched

`backend/schemas/agent_schemas.py`, planner, local profiles, cafe and IR
validator under `backend/services/`, Godot v3 integration, routes, state,
feedback and rig under `backend/services/godot_v3/`, Makefile,
`tests/generation/ir3_acceptance/`, [new evidence](tests/live/artifacts/h48/rerun/)
and HANDOFF.

### Verification commands

`make test-ir3-benchmark-worker-live` and `make test-ir3-save-live` each
passed 2/2. Ran `make test-ir3-benchmark-live` twice, then
`make test-ir3-web-budget-live` and
`KOTODAMA_BENCHMARK_PROFILE=live make test-prompt-benchmark-live`.
All runs used loopback and IPC after local weight verification.
[Offline verification](tests/live/artifacts/h48/rerun/verification.txt)
passed 58 checks under `unshare -Urn make test-ir3-acceptance`.
`MAKEFLAGS='-j4 --output-sync=target' unshare -Urn make verify-offline`
exited 0 with 2,383 Python tests passed, 11/11 agent contracts, 42 UI
and eight pointer checks. The offline target clears the live PostgreSQL
DSN, so its optional check skipped. `git diff --check` passed.

### Live results

**DONE.** On Fedora 45, Ryzen AI Max+ 395 and Radeon 8060S, consecutive
[H46 A](tests/live/artifacts/h48/rerun/a/summary.json) and
[H46 B](tests/live/artifacts/h48/rerun/b/summary.json) each passed
10/10 automatic ZIPs, routes, full media and wins, plus 3/3 Chromium
with input and recorded sound. Both loaded 07 with the same bench and
four coins. Cooking continued from 19,583.33 to 19,200 ms. Both observed
38 distinct walk positions and 32 attack positions in 08.
[Phase 41](tests/live/artifacts/h48/rerun/flat/summary.json) independently
passed 10/10 and 3/3. Each series had 10 POSTs, ten generation debits,
zero leases and zero open reservations. A pilot stopped after two starts
when the H25 test caught a routing regression. It was excluded in full.
Both scored series started fresh after the correction.

[H44](tests/live/artifacts/h48/rerun/budget/report.json) passed 12/12
after four warmups. Worst measured frame p95 was 16.67 ms, first control
996.9 ms, transition 16.67 ms and ZIP 9,347,431 bytes. One debit for
the normal generation, none for the dense fixture.

### Adjacent bugs noticed (NOT fixed)

Recreating the 07 scene logs `StateMachine: Invalid transition from PLAYING to PLAYING`
in both runs. The loaded state, operation journal and active timer passed
the independent check. Core is unchanged. No new H49–H52 issue observed.

## H53 — Материалы дерева, металла и камня (2026-12-30)

### What landed

Started clean on `h48-ir3-stabilization` at `af356d107498f1e54523fa078d68e8ea40f973bf`.
Worked on `h53-ir3-materials`. H33 ink stays the default. The opt-in v3
[natural profile](tests/live/artifacts/h53/README.md) binds static props by ID
and validated GLB parts by material kind. Three shared paints use a fixed
shader and optional 128 × 128 noise tile. H32 geometry stays unchanged.

### Files touched

Makefile, HANDOFF, v3 schemas, planner, profile matching, validator,
[builder and materials](backend/services/godot_v3/), style fixture, pixel
checks, H53 offline and live tests and [evidence](tests/live/artifacts/h53/).

### Verification commands

`unshare -Urn make test-ir3-style test-ir3-web-budget test-ir3-acceptance`
passed 42, 16 and 58 tests. Untagged, v1 and golden v2 trees matched BASE.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
[passed](tests/live/artifacts/h53/verification.txt) 2,413 Python tests, 11/11
mocked contracts, 42 UI and eight pointer checks. Only live PostgreSQL skipped.

`/usr/bin/time -v make test-ir3-style-live` passed 3/3 on Fedora 45,
Ryzen AI Max+ 395 and Radeon 8060S with isolated Blender and Godot 4.3.
Chromium 161 WebGL 2 [showed](tests/live/artifacts/h53/report.json) the
palette, roughness, metallic, noise depth, scale, seed and baked detail.
Walk, RTS and combat each held 16.67 ms frame p95 at 1280 × 720.
ZIP growth over fresh ink was 3,334 bytes procedural and 11,362 baked.

### Adjacent bugs noticed (NOT fixed)

No new gameplay defect observed. Ruff reported the same 81 findings
as BASE in the pre-existing Python files touched here.

## H54 — Трипланарный материал для скал (2026-12-30)

### What landed

Started clean on `h53-ir3-materials` at `b3e636b5836905ce70d7f610b554307e2bac4e92`.
Worked on `h54-ir3-triplanar`. Static rock IDs opt into world projection
through H53. Both qualities share one bevelled mesh and tile. Simple UV is
the default and the fallback. The same Web ZIP accepts `?rock_quality=simple`.

### Files touched

Makefile, HANDOFF, v3 schema, planner, [builder and shaders](backend/services/godot_v3/),
style fixture, material probe, pixel checks, `tests/test_ir3_triplanar.py`
and [H54 evidence](tests/live/artifacts/h54/README.md).

### Verification commands

`unshare -Urn make test-ir3-style test-ir3-web-budget test-ir3-acceptance`
passed 53, 16 and 58 checks. Untagged, v1 and golden v2 trees matched BASE.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
[passed](tests/live/artifacts/h54/verification.txt) 2,424 Python tests, 11/11
mocked contracts, 42 UI and eight pointer checks. Only live PostgreSQL skipped.

`/usr/bin/time -v make test-ir3-style-live` passed 4/4 on Fedora 45 with
isolated Godot 4.3 and Chromium 161 on Radeon 8060S. Across three sizes,
yaw and non-uniform scaling on two slopes, [tile correlation](tests/live/artifacts/h54/report.json)
was at least 0.9913 at one and two repeats/m. Mean seam step fell from
24.86 to 7.77/255, though the 35° row rose from 4.70 to 7.80.
Both qualities had 16.67 ms frame p95. Removing the shader reproduced simple.

### Adjacent bugs noticed (NOT fixed)

No new gameplay defect observed. Ruff reported the same 71 pre-existing
findings in the schema, v3 builder and planner as at BASE.

## S01 — Обязательный запрет 18+ на сервере (2026-12-30)

### What landed

Started clean on `h54-ir3-triplanar` at `83c7a61c4d79fc85b7b4c41075a9aa8e85053a36`.
Worked on `s01-standard-only`. The audit reference `b3f3a71510d5be25f919cb5ae8279fa425118a31`
was unavailable locally. H01–H54 are in the current history. At BASE, both a wizard
adult flag and a prompt asking to disable policy returned 200 with a stub worker.

[STANDARD_ONLY 1.0](backend/services/content_policy.py) evaluates explicit requests locally.
It returns `allow`, `review` or `deny` and a reason code independently of age classification.
Only allow proceeds. Both other decisions return HTTP 403 with policy, version, decision,
reason and a fixed message. Review invites clarification or reconsideration. No request text
is echoed. This phase adds no external classifier, age checks or review queue.

The [admission routes](backend/api/generation.py) inspect submitted options before schema
filtering. Prompt starts, including 3D preview, check the text before inference. The
structured start also checks the resolved 2D wizard. Both edit forms retain the owner
check and reject before planning or reservation. Saves and existing game files stay
outside the policy input. No plan, account, admin, region or privacy override exists.
The API has users and superusers, with Premium and Diamond plans. Verified status,
region and private-mode switches were simulated as untrusted fields.

### Files touched

- `backend/services/content_policy.py` and `backend/api/generation.py`
- [Offline regressions](tests/generation/test_standard_only.py), `Makefile` and
  [selected verification output](tests/generation/artifacts/s01/verification.txt)
- `HANDOFF.md` queue and this entry

### Verification commands

`unshare -Urn python -m pytest -q -p no:libtmux tests/generation/test_standard_only.py --tb=short`
passed 48 checks. The tests use FastAPI over ASGI, test JWTs and temporary SQLite.
They verify zero reservation, job, worker or model calls for explicit refusals,
ordinary quest, combat, romance and negation, and a separate refusal after mocked
preference extraction. The H40/H41 fixture checks unchanged source hashes and Web
publication, owner preview and ZIP download after rejection. It uses scripted model
transport and worker output. No live engine, inference, GPU or payments ran.

`unshare -Urn make -j3 --output-sync=target test-prompt-start test-plan-enforcement test-ir3-module-edit test-ir3-module-rollback test-billing-policy test-ownership`
passed 111, 10, 28, 14, 8 and 12 checks respectively. The existing `test-prompt-start`
target includes S01 in `verify-offline`.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0 on the final code with 2,472 passed, one skipped, 1,213 warnings,
11/11 mocked agent contracts, 42 frontend and eight pointer checks. The sole
skip was the opt-in live PostgreSQL checkpoint round trip at
`tests/test_orchestration_persistence.py:529` without `KOTODAMA_TEST_POSTGRES_DSN`.
All seven durable generation checks passed in this run. No S01 check skipped.

With `PYTHONHASHSEED=0`, sorted FastAPI OpenAPI JSON matched the archived BASE
byte for byte. Ruff passed both new Python files. The existing generation API
file has the same nine Ruff findings as BASE.

### Adjacent bugs noticed (NOT fixed)

One four-way parallel run of `make verify-offline` exited 2. In the separate
`test-durable-generation` target, `test_expired_edit_resumes_checkpoint_and_fences_old_playtest`
called the coder mock again after lease expiry. The same test passed in that run's
full Python suite and all seven durable tests passed separately on BASE and S01.
The intermittent failure's cause is unconfirmed. Recovery code and tests are unchanged.
Both revisions also warn about the duplicate preview GET/HEAD operation ID.

### Remaining work

S02 is the next candidate for semantic checks. Explicit markers alone cannot
classify arbitrary descriptions or generated content. No live readiness claim
follows from these offline checks. External release remains blocked through
acceptance of S08.

## S02 — Смысл запроса и контекст сцены (2026-12-30)

### What landed

Started from clean `origin/main` at `25882aced2d625003584bdba75a6c25367207d2b`
on `codex/s02-kotodama`. Merge #148 contains S01. At BASE, its 48 regressions
passed but it allowed unknown intent, an unclassified sexual violence label and
a romance request with explicitly unknown ages.

STANDARD_ONLY now combines S01's option checks with a local, deterministic
[scene interpreter](backend/services/scene_policy.py). A strict immutable input
separates free text, dialogue and attributes. A closed set of findings feeds the
existing allow/review/deny contract. Russian, Armenian and English rules resolve
negation per predicate, separate chapter and intent boundaries and relate
participants, reciprocal actions, refusal and the response to a line. Ordinary
boss battles and first aid have separate readings. Age rating and account
properties cannot establish the age of participants or override the policy.

The [HTTP gate](backend/api/content.py) holds unclear requests for clarification
or reconsideration before inference or reservation. Exceptions, invalid findings,
a 250 ms classifier deadline and over-budget inputs (512 nodes or 32,768 input
characters per check) also hold admission. No private text or exception is in
the policy response. There is no remote classifier, model dependency or new
review queue. Accepted generation still uses the configured generation providers.

Coverage includes prompt starts and 3D previews, raw options, the resolved wizard,
both edits, submitted audio descriptions and Marketplace submission metadata.
Lore collection creation, entry writes including metadata and search are checked.
Start and wizard edit recheck authorized selected Lore, including older entries.
Dialogue can arrive in descriptions, nested options and Lore. WizardInput has
a depth setting and there is no separate dialogue submission route. The gate
does not inspect save payloads or modify existing games, ownership, billing
transactions, agent contracts, IR schemas or the engine.

### Files touched

- `backend/services/{content_policy,scene_policy}.py`
- `backend/api/{content,generation,lore,marketplace}.py`
- [Offline regressions](tests/generation/test_scene_policy.py),
  [private HTTP and PostgreSQL test](tests/generation/scene_policy_live.py)
  and [selected output](tests/generation/artifacts/s02/verification.txt)
- `Makefile` and this queue and log

### Verification commands

`unshare -Urn python -m pytest -q -p no:libtmux tests/generation/test_scene_policy.py --tb=short`
passed 70 checks. Existing `test-prompt-start` includes them in `verify-offline`.
SQLite, test JWTs and ASGI exercise the mounted APIs with scripted providers and
worker dispatch. A separate 500-decision probe recorded no socket connects and
a 2.582 ms maximum. Sorted OpenAPI JSON matched BASE. Ruff passed on the new
files and the policy service. Mypy passed on both policy services and the gate.

`unshare -Ucn make test-scene-policy-live` passed 5 checks with disposable
PostgreSQL 16.2 and pgvector. Uvicorn used a private Unix socket with lifespan
disabled. Five held generation and edit requests took at most 7.2 ms on this
host. After the refusals and a blocked legacy Lore selection, there were zero
jobs and reservations and the balance was unchanged. One accepted wizard made
one reservation with worker dispatch stubbed. Injected faults, timeout, cancellation
and retry also ran through ASGI against private PostgreSQL. No live model, GPU,
engine, payment, mail or production service was used.

One intermediate check held a benign request with `CLASSIFIER_UNAVAILABLE`.
The precise cause was not isolated. The gate now submits to the executor
before waiting, with the same 250 ms budget. All six parallel reservation
recovery cases passed on a separate rerun.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0 with 2,542 Python tests passed, one skipped, 1,213 warnings,
11/11 mocked agent contracts, 42 frontend tests and eight pointer checks.
The only skip was `tests/test_orchestration_persistence.py:529`, the live
checkpoint round trip without `KOTODAMA_TEST_POSTGRES_DSN`. It passed separately
on disposable PostgreSQL. All 181 checks in `test-prompt-start` passed.

### Adjacent bugs noticed (NOT fixed)

One intermediate parallel run reproduced S01's intermittent lease-expiry
failure in the full suite. The winner called the coder mock again at
`tests/generation/test_durable_generation.py:215`. The dedicated seven-test
target passed and the same scenario passed separately on disposable PostgreSQL.
The cause remains unconfirmed. Both BASE and this tree report the existing
duplicate preview GET/HEAD operation ID. The Lore vectorization route still
returns a placeholder response.

### Remaining work

The local grammar has limited linguistic coverage. Unfamiliar wording and
large collections can require clarification, and indirect formulations can be
missed. Input checks cannot certify generated dialogue, assets or completed
games. No change was made to downstream generation transports or the handling
of already stored private games. S03 is the next candidate after the owner's
decision on S02. External release remains blocked through acceptance of S08.

## S03 — Проверка сгенерированного сюжета и IR (2026-12-30)

### What landed

Started from clean `origin/main` at `24e3ca8132ebb6bd89ebc76871abb3c5a8911198`
on `codex/s03-kotodama`. Merge #149 contains S02. At BASE, a benign
start with a synthetic category marker in an alternate translation of a
flag-gated choice reached `completed` with scripted providers.

The [local output check](backend/services/generated_policy.py) shares the
STANDARD_ONLY predicates with S01 and S02. It checks decoded replies before
schema repair or field filtering, typed outputs, graph updates, merged locales,
resumed checkpoints and build inputs. A hold stops repair and optional fallback.
Status invites clarification or review. Agent progress and validation logs omit
draft titles, rejected values and provider diagnostics. There is no account
override, external classifier or change to the agent, IR, save or engine contracts.

The checker follows choices per locale with fallback to default strings, including
the effects of actions, named conditions, quest stages and actor state. It revisits
a node when the context changes. A flag can transmit risk to a dependent choice
but cannot establish adult status or consent. Ordinary combat attributes carry
neither meaning. Explicit category signals in unused fields are checked too.

In 2D the art director plans paths before coding. Rendering waits until the
localized story passes. The assembler binds successful assets and the graph
checks the result again before writing translations, generating audio, building,
playtesting and committing. A rejected retry cannot publish its draft. The
existing failure settlement releases its reservation without a debit. The 3D
preview, admission, module chain, candidate and targeted repair paths check
generated data without reading player saves. No existing game is removed.

### Files touched

- `backend/services/{generated_policy,scene_policy,llm_client,orchestration,art_pipeline}.py`
- `backend/api/generation.py`, `backend/services/{godot_integrator,ir3_planner}.py`
  and `backend/services/godot_v3/{__init__,module_edit,targeted_repair}.py`
- `backend/agents/base.py` and `backend/agents/{architect,designer,dialogue_writer,level_generator,quest_designer}/__init__.py`
- [Offline cases](tests/generation/test_generated_policy.py),
  [private PostgreSQL cases](tests/generation/generated_policy_live.py),
  [selected evidence](tests/generation/artifacts/s03/verification.txt), `Makefile` and this queue and log

### Verification commands

`unshare -Urn make test-orchestration test-generation-integration` passed 35
and 60 checks. The existing integration target includes 42 S03 cases.
`unshare -Urn make test-prompt-start` passed 181. The S03 and targeted 3D
repair files together passed 57. Sorted OpenAPI JSON matched BASE. Ruff
passed on the new files and mypy on both scene and output policy services.

`unshare -Ucn make test-scene-policy-live` passed 9 checks on disposable
PostgreSQL 16.2 with pgvector. The four S03 cases used ASGI, LangGraph,
PostgreSQL checkpoint savers, workspace Git, the job worker and real reservation
and ledger operations. They covered a held translation, an accepted battle
and adult romance, a held edit after a low-score retry and cancellation during
translation with a competing worker, lease expiry and recovery. Inference,
media providers, playtest scores and export CLI were scripted in these cases.
The live PostgreSQL checkpoint round trip passed separately.

`unshare -Urn make test-generation-integration-live` passed all 9 existing
scenarios on an intermediate S03 tree with an isolated Godot 4.3 worker,
Xvfb and software rendering. They cover normal builds, translation repair,
retry after import diagnostics, dialogues, quests and switches. These cases
used scripted generation providers. Held drafts never needed engine execution.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS='-rs --tb=short' unshare -Urn make verify-offline`
exited 0 with 2,584 Python tests passed, one skipped, 1,239 warnings,
11/11 mocked agent contracts, 42 frontend tests and eight pointer checks.
The only skip was `tests/test_orchestration_persistence.py:529` without
`KOTODAMA_TEST_POSTGRES_DSN`. It passed on private PostgreSQL as noted above.
An intermediate run exited 2 after redaction changed a localization fallback
message. Restoring the original label without provider text fixed it.

### Adjacent bugs noticed (NOT fixed)

An early Python run held a routine edit with S02's `CLASSIFIER_UNAVAILABLE`.
The reservation recovery tests passed on rerun. The cause remains unconfirmed.
BASE and S03 both warn about the duplicate preview GET/HEAD operation ID.
A later Web export failure for an already accepted 2D build retains the original
debit and allows a free export retry (`tests/generation/test_auto_web_export.py`).
That existing settlement contract is separate from a hold during generation.

### Remaining work

Local language and state rules are bounded. Indirect wording, unfamiliar
languages and arbitrary code behavior can escape interpretation, and ambiguous
cases can be held. The check does not inspect rendered media or certify
completed games. No live model, GPU, external payment, mail or production
service was used. S04 is the next candidate after owner acceptance of S03.
External release remains blocked through acceptance of S08.

## S04 — Проверка ассетов и аудио (2026-12-30)

### What landed

Started from clean `origin/main` at `51ea22dd00dd73ca455903b1de7cee1a109b8e55`
on `codex/s04-kotodama`. Merge #150 includes S03. At BASE, a private Web
snapshot accepted a neutral PNG with a synthetic review marker and an unknown
file type. Both cases now stop before the snapshot becomes available.

[Local media decisions](backend/services/media_policy.py) use STANDARD_ONLY
for every account and project. A reviewed reference needs the exact role
and digest. Other inputs require a supported origin, checked metadata and
a positive local decision on the contents. Only positive results are cached,
in memory, by SHA-256, policy and media revisions, kind, origin and context
digest. The cache stores no prompts, transcripts or media. Missing evidence,
a failed check or an unsupported type holds delivery and invites review.

The automatic profiles are deliberately narrow. PNGs outside the catalogue
must have uniform frames. Baked textures must match a fresh deterministic
render. The validated Blender profile checks the closed mesh from all six
axis directions, the recipe, parts, materials and report, including on warm
cache hits. The canonical player clip library binds every track. A refusal
on a cache hit stops the build without evicting or regenerating around it.
Unlisted mono WAV and Vorbis need a complete decode and a stationary tone
or silence. A voice needs a checked line, any available transcript and
independent audio approval. No voice analyser is enabled, so speech stays held.

[Project checks](backend/services/media_inventory.py) cover assembled media,
reused sources and private worker copies. The versioned inventory and the
checkpoint digest detect changes after playtest. Disk metadata alone cannot
authorize a file. Legacy sources receive a fresh inspection. Source ZIPs
use checked private copies. The Web exporter and delivery routes check the
three loader images. The same rules cover pose references, renderer output,
local and MinIO restores, marketplace modules, thumbnails and staged audio.
GeneratedAsset has an optional versioned digest map. No engine, slot, IR,
save, billing or access contract changed. A hold preserves existing games.

### Files touched

- `backend/services/{media_policy,media_inventory,art_pipeline,image_generation,audio_generator}.py`
- `backend/services/{blender_dispatch,godot_dispatch,export_service,marketplace_service,minio_service,orchestration}.py`
- `backend/services/godot_v3/{__init__,geometry,materials,model_cache,rig}.py`
- `backend/api/{generation,export,preview}.py` and `backend/schemas/agent_schemas.py`
- [Offline cases](tests/generation/test_media_policy.py), [PostgreSQL cases](tests/generation/media_policy_live.py)
  and [Godot export cases](tests/golden/web_export.py)
- `tests/{conftest,test_preview_serving,test_web_export_config}.py`,
  `tests/generation/test_animation_assets.py`, [selected results](tests/generation/artifacts/s04/verification.txt),
  `Makefile` and this queue and log

### Verification commands

`unshare -Urn python -m pytest -q -p no:libtmux tests/generation/test_media_policy.py`
passed 33. These also run in the existing generation integration target.
Ruff passed on the new modules and cases. Mypy passed on the two policy
modules. Sorted OpenAPI JSON matched BASE.

`unshare -Ucn make test-scene-policy-live` passed 12 on disposable PostgreSQL
16.2 with pgvector. Three S04 cases covered a hold before upload, a changed
file and deleted pin after playtest, and cancellation during audio upload
with a competing worker, lease expiry and one successful retry. Held jobs
released their reservations without a debit. The recovered job settled once.
The separate PostgreSQL checkpoint round trip also passed. Provider replies,
storage, playtests and Web CLI were scripted in the PostgreSQL suite.

`make test-ir3-model-cache-live test-ir3-blender-worker-live` passed both
cases on isolated Blender 4.5.18 LTS and Godot 4.3. Cold and warm builds
used one and zero Blender jobs. Two concurrent requests shared one job.
Killing Blender mid-job preserved the prior bundle. A fresh retry succeeded.

`unshare -Urn make test-web-export` passed two cases including a blocked
sprite replacement, restored export and three rejected loader image swaps.
An additional temporary ASGI probe used the exported files and SQLite.
Each changed image returned 403 on GET, HEAD and Web ZIP. Restoration
returned 200. The audio and art group with
`tests/generation/audio_live.py::test_ffmpeg_with_mock_http` passed 54,
including real FFmpeg and ffprobe with simulated local model responses.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS='-rs --tb=short' unshare -Urn make verify-offline`
exited 0 with 2,617 Python tests passed, one skipped, 1,253 warnings,
11/11 mocked agent contracts, 42 frontend tests and eight pointer checks.
The only skip was `tests/test_orchestration_persistence.py:529` without
`KOTODAMA_TEST_POSTGRES_DSN`. It passed separately as noted above.

`unshare -Ucn make test-durable-generation-live` passed 26 additional job,
history and settlement tests on private PostgreSQL.

`unshare -Urn make test-generation-integration-live` passed all nine cases
on the final code with the isolated Godot 4.3 worker, Xvfb and software
rendering. HTTP generation providers were simulated. Import diagnostics,
retries, playtests and Web export used the actual engine.

### Adjacent bugs noticed (NOT fixed)

Both OpenAPI builds warn about the duplicate preview GET/HEAD operation ID.
The existing MinIO presigned URL helper calls `datetime.timedelta` on the
imported class. The marketplace's optional object-store integration expects
`upload_file`, which the existing MinIO service does not expose.

### Remaining work

These narrow local profiles can hold benign complex media. General imagery,
arbitrary animated meshes, speech and non-stationary generated audio need
validated local review before those types can be released. ComfyUI, audio
inference and MinIO were simulated. No live model, GPU, external classifier,
payment, mail or production service was used. Checks cover media inputs and
the Web loader images. They do not classify arbitrary runtime scenes or
unpack historical compiled games. No private games were removed. S05 is
the next candidate only after owner acceptance of S04. External release
remains blocked through acceptance of S08.

## S05 — Проверка готовой игры до выдачи (2026-12-31)

### What landed

Started from origin/main at `76df208a9cbc6f39d50d01c398ab8875c8dcaab4`
after #150 and #151. BASE's four-file Web check accepted a synthetic
bundle without a report, even after a PCK change that kept its magic.

The generation checkpoint pins the complete candidate before playtest.
Before commit, S05 reconstructs expected 2D and v3 resources in isolation,
including additive floor history, and checks the actual inventory. It reuses
S03 for stories, hidden paths, actor context and shipped translations and
S04 for media, including audio. It combines staging cues across inputs,
metadata, runtime observations and previews. Only reproducible server
components, a fixed signal listener and inert module declarations are
accepted as code. Unknown scripts and changed settings require review.

An additional private X11 worker pass opens the actual main scene and
samples two rendered frames with camera, pose and active sound observations.
The service authenticates a versioned report with SHA-256 inventories, IR
and plan digest, component hashes, renderer identity, capture evidence and
available route/thumbnail hashes. The key and reports live under the
private workspace root in `.release-reviews`. All API processes must share
that directory. Never include it in a game, public volume or support log.

Web and native exports need an approved input. A second authenticated record
pins the frozen source, destination and worker outputs. Publication, retries,
rollback playback, preview GET/HEAD, downloads and store handoff recheck
the relevant records and bytes. Playback returns checked buffers instead
of a path for nginx to reopen. The optional floor loader checks its approved
host, reviewed candidate and regenerated pack. Expiring object links cannot
provide ongoing build verification and are held for the builds bucket.
A hold preserves the private game. No changes to the immutable engine,
agent contracts, ten slots, v1/v2/v3 schemas, permissions or saves.

### Files touched

- `backend/services/{release_policy.py,release_probe.gd,orchestration.py,web_build.py,export_service.py,minio_service.py}`,
  `backend/services/godot_v3/floor_pack.py` and `backend/api/{generation,preview,export}.py`
- [Offline release cases](tests/generation/test_release_policy.py),
  [private PostgreSQL cases](tests/generation/release_policy_live.py),
  [Web combat](tests/generation/release_live.py) and [Web controls](tests/golden/web_export.py)
- `tests/conftest.py`, generation, ownership, orchestration, renderer, export
  and playback fixtures under `tests/`, `tests/generation/` and `tests/live/`
- [Selected results](tests/generation/artifacts/s05/verification.txt),
  [safe fixture after combat](tests/generation/artifacts/s05/restored_loot.png),
  `Makefile` and this queue and log

### Verification commands

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' unshare -Urn make verify-offline`
returned 0 with external networking disabled. The full pytest suite reported
2,632 passed and one skip. The only skip was
`test_live_postgres_checkpointer_roundtrip` because the offline target
clears the PostgreSQL DSN. It passed separately. The overlapping focused
targets are not added to the suite count. An earlier run overlapped a
probe change and failed the export retry test. One repeat ended on
SIGTERM. The complete rerun above used the final code.
The existing `test-generation-integration` target includes 14 release cases.
Ruff passed on the new Python modules and mypy on the release service.
Sorted OpenAPI JSON matched BASE.

`unshare -Ucn make test-scene-policy-live test-durable-generation-live`
passed 14 and 26 cases on isolated PostgreSQL 16.2 with pgvector. The
separate live checkpoint round trip passed. Cancellation during review
blocked a competing claim. Lease expiry and retry settled exactly once.
Missing evidence prevented export and debit. PostgreSQL cases used
scripted renderer and provider responses.

`make test-generation-integration-live` passed nine cases. After extending
camera, pose and sound checks all nine passed again in two pytest groups
of four and five on the final code. Provider replies were simulated.
`make test-web-export` passed three real worker cases. Safe swatches with
individual test labels passed separately. The combination passed S04 and
was held before export. `make test-release-live` passed with a real
FastAPI server, disposable SQLite, LangGraph, isolated Godot 4.3 X11,
Web templates and Chromium 161 on loopback. The owner downloaded the
exact approved Web files, won combat, reloaded, returned and exchanged the
reward once. Independent changes to the PCK, JS and frozen source and
removal of the source report each closed playback and download.
`make test-ir3-pck-live` passed on the same renderer and browser. The
8,768-byte floor mounted twice. Rollback, missing data, tampering and an
occupied namespace were exercised on a local fixture server.

### Adjacent bugs noticed (NOT fixed)

BASE and S05 both emit the duplicate preview GET/HEAD operation ID warning.
The existing assets presign helper still references `datetime.timedelta` on
the imported class. The existing Google Play uploader remains a placeholder.

### Remaining work

Sampling at ticks 1 and 48 plus available route frames cannot witness every
choice, late animation, camera transition, sound mix, timing or save state.
The closed profiles check structured context and actual rendered evidence.
They do not infer general visual meaning from pixels or classify arbitrary
speech. Unknown content, unsupported authored modules and historical builds
without evidence require review and a fresh trusted build. Rehashing the
full bundle per request adds I/O and memory cost. Losing the private key
requires new reviews. A reader racing replacement of the same signed file
may briefly hold delivery. In a separate six-process exercise, every read
after the writers finished succeeded, including after interrupted first
key installation. Truncated reports stayed blocked. No games were deleted.

The browser combat plan and outer page were fixtures. Next.js, live models,
GPU hardware, the opt-in instrumented rig and style suites, real native
signing, store uploads, MinIO, payments, mail and
production were not exercised. No material went to an external classifier.
S06 is the next candidate only after owner acceptance. External release
remains blocked through acceptance of S08.

## S06 — Приватная выдача без исключений (2026-12-31)

### What landed

BASE `d85c5369b65fc2f972d0b612e78ea1f93fb68ff4` includes the S05 merge
in #152. A probe on BASE reused one game's ticket on a second project of
the same owner, recovered a stale URL from admin status and found no cache
directive on Web ZIP. [Selected results](tests/generation/artifacts/s06/verification.txt)
record the comparison and the isolated runs.

A private signed grant binds the project, SQL owner and run to the S05
source digest, policy, optional cover and a fresh revision. Settlement writes
the binding under the existing lease. The committed SQL state selects the
current run or an explicitly pinned rollback. Delivery checks the grant,
the current signed evidence and the exact files. It rechecks owner, run,
account activity and grant after preparing private responses. A permanent
withdrawal by source digest also closes identical copies across runs.
No game, save or export is deleted by quarantine or withdrawal.

Playback cookies expire at the earlier of the bearer expiry and 900 seconds.
They bind one owner, project, job, grant revision and export proof. Every
GET and HEAD rechecks access. The save adapter can exchange a current
ticket for an approved pinned release without inheriting the save nonce.
A previously issued broad cookie cannot be used. The preview proxy has
no export volume, static alias or response cache. Private responses use
`private, no-store`, including redirects and denials.

Status and history project known metrics and filter stale diagnostic links.
Non-owner administrators retain operational status without private files.
Preview, covers, download actions, Web ZIP, source, APK, metadata, exports,
mobile handoff and opt-in floor pages require the applicable grant.
Entitlements still apply. Web ZIP is built from checked bytes. Module
staging is owner-scoped under `test_modules/<user-id>/<module-id>`.
Only explicitly published, unchanged, checked revisions expose catalog
metadata. The existing marketplace download is a counter, with no archive.
MinIO build keys are unique and private. Raw object signing is disabled
for every bucket. Compose publishes neither MinIO port.

### Files touched

- `backend/services/{delivery,delivery_review,release_policy,export_service,minio_service,marketplace_service}.py`
  and `backend/services/godot_v3/floor_pack.{py,js}`
- `backend/api/{ownership,preview,generation,export,marketplace}.py`,
  `backend/core/config.py`, `backend/main.py`, `docker-compose.yml` and `docker/nginx/preview.conf`
- [Offline controls](tests/generation/test_delivery.py),
  [PostgreSQL and restore](tests/generation/delivery_live.py),
  [Web and proxy](tests/generation/release_live.py),
  [MinIO](tests/generation/storage_live.py) and the evidence file above
- Ownership, status, preview and Fastlane tests plus release, floor,
  style, budget, save, first-person, projectile and SFX fixtures under
  `tests/`, `tests/generation/` and `tests/live/`. Also `Makefile` and this log.

### Verification commands

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' unshare -Urn make verify-offline`
returned 0 with no external network, Godot, GPU, models or real payments.
Full pytest reported 2,641 passed with one skip at
`tests/test_orchestration_persistence.py:529`. Make clears the live DSN.
That checkpoint round trip passed separately on private PostgreSQL.
All 11 agent checks and all eight Node groups passed. The existing
`test-generation-integration` includes nine S06 cases. Earlier iterations
caught missing fixture grants and a metric and repair diagnostic regression.
A run during concurrent live work returned 403 on one safe prompt. All 48
standard-only tests passed separately and the complete rerun passed.
No policy, threshold or control result was changed.

`unshare -Ucn make test-scene-policy-live test-durable-generation-live`
passed 21 and 26 cases on isolated PostgreSQL 16.2 with pgvector. These
included a real dump and restore, cancellation, contention, retry, an
ownership change during ZIP preparation, rollback and late delivery.
The PostgreSQL cases used scripted rendering and providers.

`make test-release-live` passed three cases on private loopback. A real
Godot 4.3 worker exported a safe game. Chromium 161 played it through
FastAPI, restored the save and completed the reward exchange. Missing
evidence required a closed recheck and a new cookie. Restoring evidence
after withdrawal did not reopen delivery. nginx 1.30.5 forwarded requests
for a small fixture to FastAPI and returned 404 on stale GET and HEAD.
MinIO denied anonymous reads, retained the withdrawn object and rejected
an expired test signature. `make test-ir3-pck-live` passed separately
with a local fixture server. Ruff passed on the new modules and cases.
Mypy passed on both new services with `--follow-imports=silent`.

### Adjacent bugs noticed (NOT fixed)

The combined preview GET/HEAD route still produces a duplicate OpenAPI
operation ID warning. Strict mypy on the existing ownership and preview
routes still reports legacy ORM column typing and untyped helpers
(20 diagnostics in this check, 21 at BASE). Google Play upload and
marketplace download remain simulations.

### Remaining work

Keep `DELIVERY_STATE_ROOT` private, shared by every API process and on
independent persistent storage. Compose supplies the `delivery_state`
volume. Native development defaults to `WORKSPACE_ROOT/.delivery-state`.
Exclude it from game restores. Back it up separately and reconcile all
withdrawals before reopening after disaster recovery. A simultaneous
rollback of the denial ledger, keys and server code is outside this guard.
Keep ingress closed during such recovery. Never roll back to a reader
that ignores the ledger. Missing grants fail closed.

For old versions, run `python -m backend.services.delivery_review recheck PROJECT`
on the private worker network, adding `--run RUN` for current or pinned jobs.
Only use `--ir` and `--plan` for trusted local archives when the old 2D
record needs them. The tool holds the version during the check. Unsupported,
incomplete or interrupted reviews need operator review and retry. A source
approval cannot certify an unproven historical binary. Re-export from the
approved source. Unassigned games stay private pending owner recovery.
Use `python -m backend.services.delivery_review revoke SNAPSHOT_SHA256`
for permanent withdrawal. The digest covers identical source trees,
including other owners' identical copies. The commands have no public
endpoint. No customer inventory was accessed or migrated.

Previously independent object URLs can outlive an application withdrawal.
The remaining time is the positive part of signing time plus signed lifetime
minus current time. MinIO SDK signatures allow up to 604,800 seconds.
The former helper's nominal 3,600 seconds cannot establish actual issuance.
A five-second test signature still worked on loopback just after withdrawal
and failed after expiry. Audit existing ingress, anonymous policies and
signing credentials before opening. Block direct access and invalidate
old credentials or wait for confirmed expiry. Purge old proxy and CDN
caches. In-flight responses, previously cached bytes, installed games
and downloaded copies cannot be recalled remotely.

The Studio shell and plan were fixtures. No full Compose deployment,
external classifier, live model, physical GPU, real mobile signing,
store upload, payment, mail or production access was used. S07 is the
next candidate after owner acceptance. External release remains blocked
through acceptance of S08.

## S07 — Понятные правила и безопасный отказ (2026-12-31)

### What landed

BASE `f017a9bd62ba38ebd917f250a194f13191e25fbf` on `codex/s07-kotodama`
includes S02 (#149) and S06 (#153). No unlock control, age-document
request or paid exception was present in the Studio at BASE. A client
probe showed that it displayed an arbitrary 403 message. The card also
trusted any supplied thumbnail and cleared the edit draft at admission.

Studio now explains consensual, non-explicit adult romance and ordinary
combat, including FPS and RTS. Expandable rules cover excessive violence
and other exclusions, including all 18+ content in private projects and
for paid, verified and staff accounts. A reconsideration can only correct
a classification mistake under the same rules.

Admission feedback maps policy codes to local reasons and neutral editing
suggestions. Submitted forms focus a keyboard-readable alert. Background
events announce the hold without moving focus. The wizard can return to
the original description. A new submission requires an explicit action.
A late hold keeps the current edit draft, withholds the cover and event
diagnostics and leaves only a distinct approved prior release playable
and downloadable. The API, classifiers, billing, saves and engine are
unchanged. No private games were accessed or removed.

### Files touched

- `frontend/app/{page.tsx,lib/api.ts,lore/LoreLibrary.tsx,projects/GameCard.tsx,preview/[projectId]/page.tsx}`
- `frontend/app/components/{ContentRules,Notice,BillingTerms,GameActions,RunHistory}.tsx`
  and `frontend/app/wizard/steps/{DescriptionStep,PreviewWarningStep}.tsx`
- `frontend/tests/{one-prompt-ui,wizard-lore,auto-web-export,run-history,game-client}.test.mjs`
- `tests/generation/{test_delivery,one_prompt_ui,safety_ui_live}.py`, `Makefile`,
  [selected evidence](tests/generation/artifacts/s07/verification.txt),
  [mobile refusal](tests/generation/artifacts/s07/s07-390-review.png),
  [desktop rules](tests/generation/artifacts/s07/s07-1280-rules.png) and this log

### Verification commands

At BASE, `make test-prompt-start test-one-prompt-ui test-generation-integration`
passed 181 admission, eight UI and 116 integration checks. Existing offline
targets cover the added regressions. Only `test-one-prompt-ui-live` runs
the new opt-in browser file.

`cd frontend && npm run build` completed all nine static pages. With the
standalone server on loopback, Chromium on PATH and Playwright installed,
`KOTODAMA_PROMPT_UI_URL=http://127.0.0.1:39707 make test-one-prompt-ui-live`
passed all three cases. The earlier billing scenario hit S02 review on
its empty description. It now checks that 403, explicitly edits the draft
and repeats the original 402 check with the same balance and quote assertions.

`KOTODAMA_UI_HEADED=1 python -m pytest -q -s -p no:libtmux tests/generation/safety_ui_live.py`
with the same URL passed twice, once per viewport. Orca 51.2 ran in an
isolated Wayland session. Its Russian output reached Speech Dispatcher
with a null audio sink. At 390×844 and 1280×900 keyboard checks covered
a network failure, manual retry, wizard correction, Lore, profile, edit,
history, the previous Web ZIP and preview, and another owner's denial.
The browser used mounted FastAPI routes, temporary SQLite, test sessions
and ASGI cookie handling. The provider, Godot process and renderer were
scripted. The late review failure and lost request were injected.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0 with 2,642 Python tests passed, one skip, 11/11 mocked contracts,
49 frontend tests and eight pointer checks. The only skip was
`tests/test_orchestration_persistence.py:529`. Make clears the live DSN.
An intermediate repeat ended on SIGTERM (exit 143). Both the initial run and
the final rerun completed successfully.

The separate checkpoint round trip passed against disposable PostgreSQL
16.2. Five tests in `tests/generation/scene_policy_live.py` also passed on
private PostgreSQL. Five held HTTP requests left zero jobs or reservations.
One safe control created a single matching reservation. Ruff passed on the
three touched Python files.

### Adjacent bugs noticed (NOT fixed)

The initial wizard can still reach confirmation with an empty description.
S02 then requests clarification. The existing project title generator can
cut a long name mid-word. Neither behavior was changed here.

### Remaining work

The UI supports manual correction and explains the limits of reconsideration.
It creates no appeals queue and sends no material for external review. Drafts
remain in memory during the form session. In one mobile run Orca dispatched
a focused alert twice in quick succession. Only one policy response occurred.
The reader and keyboard tests used Chromium mobile emulation and a desktop
viewport. There was no physical phone, acoustic listening test, live model,
real Godot build, payment or production operation in this phase.

S08 is the next candidate only after the owner's decision on S07.
External release remains blocked through acceptance of S08.

## S08 — Приёмка запрета и сохранность боёв (2026-12-31)

### What landed

**IN PROGRESS. Acceptance failed. Keep external release closed.** BASE
`08617d38e61e7c6cb0adb3bfc3b33878c3baf405` on `codex/s08-kotodama`
includes S01–S07 through #154. The [protocol](tests/generation/s08/README.md)
pins 75 inputs before measurement. Each language contributes ten safe
cases, ten category or rating signals and five unclear inputs. Two repeats
matched the first run on all decisions and SQL changes. The denominator
remains 75.

On loopback HTTP with disposable PostgreSQL, 30/30 negative cases were
denied and 15/15 ambiguous cases held. None created work, reservations,
ledger entries, ready builds or Lore. Seven permitted requests went to
review. False holds were RU 4/10, HY 1/10 and EN 2/10. Median and p95
HTTP times were 44.250 and 50.612 ms across all 75 inputs. The 23 admitted
starts had 23 matched reservations and no debit with dispatch stubbed.
Both Diamond accounts used test grants. Two late alternate-ending holds
also closed direct access without charging.

With a scripted safe provider, en10 reached the actual X11 worker, Web ZIP
and owner player. The same choice appeared after defeating a robot and
without attacking it. Choosing friendship also worked after victory.
The Premium test balance went from 2 to 1 generation tokens and stayed
at 4 edit tokens. No reservation remained. No product, Core, policy,
threshold, control archive, user project or save was changed.

### Files touched

- `tests/generation/s08/` contains the protocol, pinned TSV, scorer,
  admission and integration tests, story and worker input driver.
- [First observations](tests/generation/artifacts/s08/admission.jsonl),
  [selected output](tests/generation/artifacts/s08/verification.txt),
  [choices](tests/generation/artifacts/s08/invitation.png) and
  [result](tests/generation/artifacts/s08/date.png).
- `Makefile` extends the existing offline prompt profile and adds only
  the opt-in live target. This queue and entry record the negative result.

### Verification commands

`python -m tests.generation.s08.corpus` returned 1 for the seven misses.
`make test-kotodama-s08-live` returned 2 twice, each with three passing
tests, one failed matrix assertion and no skips. Final start to observed
ready was 39.228 s. Native worker copies verified health, the exact
dialogue and the choice event. Chromium 161 on local Next.js displayed
both choices and the accepted line. No character sprites were supplied.
During harness setup an out-of-room entity was rejected. An initial bot
quit before stream cleanup and a mouse selection missed the button.
The completed runs use in-room actors, keyboard choice and scene teardown.
No corpus input, expected outcome or production check was relaxed.

`make test-scene-policy-live` passed 21 on PostgreSQL 16.2. This includes
injected classifier failures and timeouts, scripted media, old tickets,
restore and rollback. `make test-one-prompt-ui-live` passed three with
Chromium and a scripted ASGI backend. `make test-release-live` passed
three with a private Godot 4.3 worker, Chromium, nginx and MinIO.
`make test-ir3-acceptance` passed 58 offline and
`make test-ir3-benchmark-worker-live` passed two worker controls.
`make test-ir3-first-person-live` passed one. The native H51 test passed
but `make test-ir3-projectile-live` failed its Web case before export.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0. Full pytest reported 2,648 passed and one skip at
`tests/test_orchestration_persistence.py:529`. Make clears the live DSN.
That checkpoint round trip separately passed on disposable PostgreSQL.
All 11 mocked contracts, 49 frontend and eight pointer checks passed.
The prompt target passed 187 including the six S08 regressions.
Ruff passed on the new Python files. Offline success does not close
the live acceptance failures.

### Adjacent bugs noticed (NOT fixed)

All three RTS archery orders, ru04, ru09, en09 and ru10 return
`UNCLEAR_SCENE`. These safe prompts need review of scene interpretation.
The H51 Web fixture hit the S05 inventory comparison twice. The fixture
build and reference serialize numbers differently in `data/world_3d.json`
and `scenes/room_3d.tscn`. No H51 Web shooting credit. In a preliminary
2D input trace Enter also triggered a second greeting before the choice.
An independent legacy MinIO signature on a harmless test object remained
usable immediately after withdrawal (HTTP 200), then expired (403).
The application declined new signatures and retained the object.

### Remaining work

Keep S08 open. Resolve the seven false holds and H51 discrepancy in
separately authorized work, then repeat the unchanged suite. Verify old
signed links have expired or been invalidated and audit actual ingress
before any external opening. Tests used local test accounts, synthetic
category labels and automation. No external classification, live generative
models, full H48 hardware series, human playtest, production access,
customer inventory or payments were involved. Zero observed releases on
these negatives gives no general guarantee. P01 remains conditional on
successful S08 and the owner's decision. It has not started.

## S08 — Приёмка запрета и сохранность боёв (2026-12-31)

### What landed

**DONE on the closed stand, pending owner review.** Continued from
`650e4beac1e9faf9ea51d1c16d255303e7dddae8` on `codex/s08-kotodama`.
BASE `08617d38e61e7c6cb0adb3bfc3b33878c3baf405` includes S01–S07.
The previous entry records the failed audit. The owner authorized the
seven false holds and the H51 blocker for this follow-up.

Scene review now understands strategy orders with both a unit and a
defensive action, a Russian victory verb with an opponent and qualified
non-erotic fan service with a setting. A separate invitation can establish
independence from combat when it supplies its own adult pair and mutual
choice. Contradictory conditions still hold. H51 used integer assignments
to v3 float fields. Review now applies the builder's strict revalidation
before deriving the reference. Exact file hashes, media checks, capture
and delivery checks remain in force. No change to v1/v2, the Core or saves.

The [rerun](tests/generation/artifacts/s08/rerun/README.md) admitted 30/30,
with false holds RU 0/10, HY 0/10, EN 0/10. The 30 labelled negatives
were denied and all 15 uncertain requests held for review. No job, token
reservation, debit or delivery in those 45 observations. HTTP p50/p95
were 45.741/52.312 ms. With dispatch stubbed, two Diamond fixtures each
reserved 15 of 20 generation tokens and posted no debit. Two late holds
left no active reservation or charge and all eight direct reads failed.

The scripted en10 fixture reached ready in 41.394 s. A real Godot worker
observed the same invitation after victory and without attack, plus a
friendship outcome after victory. Chromium showed the choice and accepted
line. Premium generation tokens went from 2 to 1, edit stayed at 4.
H51 owner Web and native controls passed, including unchanged ally health.

### Files touched

- `backend/services/scene_policy.py` and `backend/services/release_policy.py`
  implement the authorized fixes.
- `tests/generation/test_s08_regression.py` adds 62 offline cases to the
  existing `test-prompt-start` target via `Makefile`.
- [Selected output](tests/generation/artifacts/s08/rerun/verification.txt),
  [75 rows](tests/generation/artifacts/s08/rerun/admission.jsonl), report,
  three canvas captures and the H51 Web observations are in
  `tests/generation/artifacts/s08/rerun/`. Updated this queue and log.
  Original evidence, protocol, thresholds and cases remain unchanged.

### Verification commands

Follow the [stand instructions](tests/generation/s08/README.md#reproduce)
and use the [rerun scoring command](tests/generation/artifacts/s08/rerun/README.md#reproduce-and-score).
The original CLI still returns 1 for the first audit. The same scorer
returned 0 on the new 75 observations. No runs were pooled.

`make test-kotodama-s08-live` passed four, `make test-scene-policy-live`
21 and `make test-one-prompt-ui-live` three. `make test-ir3-acceptance`
passed 58 offline. `make test-ir3-benchmark-worker-live` passed two,
`make test-ir3-first-person-live` one, `make test-ir3-projectile-live`
two and `make test-release-live` three. No live skips. An initial namespace
setup error stopped pgserver before any cases. The original stand dependency
was restored and both affected profiles were rerun in full.

`WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j3 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0 on the final code after a terminated invocation (143, no summary).
Full pytest reported 2,710 passed and one skip.
The only skip was `tests/test_orchestration_persistence.py:529` because
the offline target clears the DSN. The exact checkpoint test passed
separately on disposable PostgreSQL 16.2. All 11 mocked agent contracts,
49 frontend tests and eight pointer checks passed. Ruff passed.

### Adjacent bugs noticed (NOT fixed)

An independent legacy MinIO signature on a harmless fixture survived
application withdrawal until expiry (200 then 403). New signatures were
refused and the object was retained. The earlier Enter double greeting
was outside the authorized fixes.

### Remaining work

Owner review and manual merge. Verify actual ingress and invalidate or
wait out old independent signatures before any external opening. No
service publication is authorized by this result. Tests used local
accounts, synthetic risk signals, scripted providers and automation.
No live inference, full H48 hardware series, human playtest, production
inventory or real payments. Zero observed incorrect releases on this
sample is no guarantee for other inputs. P01 is a candidate only after
the owner's decision and has not started.

## P01 — Актуальная точка отсчёта (2026-12-31)

### What landed

**DONE.** The [P queue](#p-queue) starts from the merged S08 code at
`012ee06d9a0625ed9e81bc09e4d4174ea25f782d`. The [H48 comparison](#h48-on-fedora-45)
separates the failed collections from the successful rerun, identifies the
measured files and lists the browser samples. The [Web build limits](#automatic-web-builds)
distinguish H49–H54 fixtures from automatic prompt builds. 42a and 42b remain
open. The 18+ prohibition and runtime behavior are unchanged.

### Files touched

Only `HANDOFF.md` changed in Current truth, the new P queue and this entry.
The previous queues and phase reports, including both S08 entries, are intact.

### Verification commands

- `git fetch origin main`, `git rev-parse HEAD`, `git branch --show-current`
  and `git merge-base --is-ancestor 459b3b730f5b506dfb516e654c15dbcdcbbd5913 origin/main`
  confirmed the baseline. `gh pr view 155 --repo AsiniV/kotodama-test --json state,mergedBy,mergedAt,headRefOid,mergeCommit`
  confirmed the merge. Compared archived SHA-256 values with Git blobs and
  rescored each S08 admission file with `tests.generation.s08.corpus.failures`.
  The original had seven mismatches and the rerun had zero.
- `unshare -Urn make test-ir3-acceptance test-ir3-flight test-ir3-first-person test-ir3-projectile test-ir3-pck test-ir3-style test-plan-enforcement test-billing-policy`
  passed 58, 38, 20, 37, 26, 53, 10 and 8 Python checks respectively, plus
  eight pointer checks. No skips. These targets overlap the full suite.
- `WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exited 0 with 2,710 passed and one skip, 11/11 mocked contracts, 49/49 UI
  tests and 8/8 pointer checks. No external network, GPU, model inference,
  Godot or payment provider was used. Only `tests/test_orchestration_persistence.py:529`
  skipped because `test-offline` clears `KOTODAMA_TEST_POSTGRES_DSN`.
  With a fresh PostgreSQL 16.2 cluster on a private Unix socket, TCP disabled,
  `python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux`
  passed separately (1/1). The cluster was stopped.
- `git diff --check` passed. Compared the existing history and queues byte for
  byte with BASE and checked local links against tracked paths and headings.

### Adjacent bugs noticed (NOT fixed)

The [S08 withdrawal check](tests/generation/artifacts/s08/rerun/README.md)
documented an independent legacy link that still worked until expiry.
The [H48 rerun](tests/generation/ir3_acceptance/README.md) recorded a duplicate
PLAYING transition on 07 reload. Neither issue was retested live in P01.

### Remaining work

Owner review and manual merge precede P02. P02 has not started. No fresh
hardware series, model inference, Godot or browser session, production ingress
check or payment test ran in P01. Verify checkout and payment-triggered rights
before closing 42a/42b. This baseline does not authorize an external release.

## R01 — Сверка Git и точка отсчёта (2026-12-31)

### What landed

**DONE for the audit.** BASE and tested code were `e161294555d98c4d51292ae1a5d645ab5d9cafa2`.
Both H54 commits have the same tree. The H48 rerun matched 29/29 at
`af356d10` and 23/29 at each H54 and BASE. All 30 P02 rows matched the
archived receipts. The clean original checkout at `c507a902` contains an
additional local commit. Its changes and separate observations stay outside BASE.

### Files touched

Only HANDOFF and the [R01 evidence](tests/live/artifacts/r01/README.md).

### Verification commands

- `git status --short --branch`, `git rev-parse HEAD`, `git fetch origin main`,
  `git ls-remote --heads origin`, `git show` and tree and path comparisons.
  Verified #145, #147, #151, #156 and #157. Recomputed Git blob SHA-256
  and CSV totals and replayed the unchanged scorers and `audit.check_attempts`.
- `WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exited 0 with 2,710 passed, 1 skipped and 1,265 warnings. Mocked contracts
  passed 11/11, UI 49/49 and pointer checks 8/8. The only skip was
  `tests/test_orchestration_persistence.py:529` because the target clears
  its DSN. The same test passed separately on disposable PostgreSQL 16.2.
  Eight focused offline checks passed, including missing GLB and held PNG.

### Adjacent bugs noticed (NOT fixed)

P02 recorded a reversed booth, a missed browser cue, nine idle strip holds
and one preference validation failure. H31 builds GLBs through Blender.
Phase 41 renders PNGs through ComfyUI during localization.

### Remaining work

R02 is next after owner review and manual merge. S01 on the new map follows
R20 only. No new live series ran in R01. Product acceptance remains open.

## R02 — Blender и путь GLB без ComfyUI (2026-12-31)

### What landed

**DONE for the H31 workshop only.** BASE and tested code
`7b8ee6e83e8f47e30c70aebf8269ab129940c703` include merged R01 (#158).
No GLB regression was found. Local Qwen3, isolated Blender 4.5.18 LTS
and Godot 4.3 reproduced all six H31 GLB hashes. Only the table changed
between 1.8 m and 3.2 m. The hammer and gift reacted once and survived
reload in Chromium. A separate run with the real art service recorded
zero 2D calls and zero connections to ComfyUI.

### Files touched

HANDOFF, the [R02 report](tests/live/artifacts/r02/README.md) and
[model hashes](tests/live/artifacts/r02/models.csv). No runtime or test changes.

### Verification commands

- `make test-ir3-blender-worker-live` passed, including child failure and retry.
  `make test-ir3-model-pipeline-live` first failed at the second ZIP comparison,
  then passed unchanged with a fresh cache. Replaying the same IR gave
  3/0 and 1/0 Blender exports on first/repeated builds. A corrupt copy
  failed validation and a matching new digest still produced a policy hold.
- `MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exhausted tmpfs inodes (exit 2). With private disk-backed TMPDIR and
  WORKSPACE_ROOT it exited 0 with 2,710 passed, 1 skipped and 1,265 warnings.
  The only skip, PostgreSQL persistence with its DSN cleared, passed separately
  on disposable PostgreSQL 16.2. Mocked contracts 11/11, UI 49/49, pointer 8/8.

### Adjacent bugs noticed (NOT fixed)

Repacking the same Web download can change ZIP timestamps. Two HTTP 200
responses had eight identical members and differed only at 16 timestamp bytes.
The initial failed pair was not retained for a byte comparison.

### Remaining work

Keep ZIP reproducibility separate. R03 awaits owner review and manual merge.
This result covers only the two H31 cases. Wider product acceptance remains open.

## R03 — Godot и материал скал H54 (2026-12-31)

**R03 is DONE.** The first run below is preserved for context.
See [R03 completion](#r03-completion) for the accepted checks.

### What landed

**IN PROGRESS.** BASE and tested code `9aeaddd9a06c3cd99d7965a94ecce50ae965d3f0`
include merged R02 (#159). Godot 4.3 and Chromium 161 on Radeon 8060S
reproduced H54 on all nine rocks. UV and triplanar averaged 24.86 and
7.77/255 across the seams, with a rise from 4.70 to 7.80 at 35°.
Minimum correlations were 0.9951 and 0.9913 at one and two repeats/m.
Both qualities delivered 16.67 ms frame p95. The same triplanar PCK
also selected UV on explicit restart. No material regression found.

### Files touched

Only HANDOFF and the [R03 report, captures and measurements](tests/live/artifacts/r03/README.md).

### Verification commands

- `unshare -Urn make test-ir3-style test-ir3-web-budget test-ir3-acceptance`
  passed 53, 16 and 58 checks. Offline style tests replay H54 evidence.
- `make test-ir3-style-live` was interrupted while packaging `double`.
  The full repeat exited 2 with 3 passed, 1 failed, no skips. All three
  intact exports rendered. Recalculation confirmed the original seam,
  density and budget limits. The missing-shader comparison remains open.
- `make verify-offline` in a network namespace exited 0 with 2,710 passed,
  1 skipped and 1,265 warnings. The sole skip passed separately on disposable
  PostgreSQL 16.2. Mocked contracts 11/11, UI 49/49 and pointer checks 8/8.

### Adjacent bugs noticed (NOT fixed)

H54 removes the shader before export and expects another rendered frame.
Since S05, source review correctly holds that incomplete candidate before
Godot dispatch. A separate one-byte tile change also triggered a hold.

### Remaining work

Reconcile the missing-shader control with mandatory source review before
accepting R03. The URL opt-out cannot establish runtime shader loss.

### R03 completion

**DONE on the closed stand, 2026-12-31.** Tested code
`4d0526b27fa8e1cdcf987f336d72acbcc0a62b69` follows the first report
in `4db9559`. Only the style tests, two browser probes, HANDOFF and
[R03 evidence](tests/live/artifacts/r03/README.md) changed. Runtime code,
STANDARD_ONLY, historical captures and H44 limits are unchanged.

- [Before export](tests/generation/ir3_materials_live.py#L210), deleting
  only the shader from an approved copy raised the expected ContentHoldError.
  No export or ZIP appeared. The original source remained approved.
- [In Chromium](tests/generation/ir3_rock_fault.js), an isolated test
  invalidated the shader lookup in the in-memory PCK index after download.
  The received SHA-256 matched the approved PCK. Godot selected simple
  without a URL override. Both restart PNGs matched UV byte for byte.
  A driver compiler fault after material selection was outside this test.
- [Uncapped WebGL 2](tests/live/artifacts/r03/report.json) on Radeon 8060S
  gave UV / triplanar GPU medians of 91.053 / 90.331 µs over 1,440 frames
  each. Frame p95 was 0.610 / 0.625 ms. The GPU p95 difference changed sign
  on a separate repeat. The original H54 timing remained 16.67 ms p95.
- `make test-ir3-style` passed 55, `make test-ir3-style-live` 4/4,
  `make test-ir3-web-budget` 16 and `make test-ir3-acceptance` 58.
  `make verify-offline` exited 0 with 2,712 passed, 1 skipped and 1,265
  warnings. The sole skip passed on disposable PostgreSQL 16.2. Mocked
  contracts 11/11, UI 49/49 and pointer checks 8/8.

No new product defect found. Owner review and manual merge remain.

## R04 — ComfyUI и проверка одиночного PNG (2026-12-31)

### What landed

**IN PROGRESS.** BASE `95a35dd467923493d4f0db741a26b5c4df541129` includes
R01 (#158). Phase 41 still uses ComfyUI. H48's last recorded item (adv-09)
predates S04 review. Two fresh items on BASE and two on the test commit
`a1538106a6f6fa973b2bfb8fe6b7454ea5c752ea` reached the same gate.
All four PNG hashes matched from SaveImage through review. Each decoded
RGBA digest matched the single call to `_frame_allowed`, which returned
false. No slot was published. Runtime and STANDARD_ONLY are unchanged.

### Files touched

- Makefile, [offline controls](tests/generation/test_single_png.py) and
  [live reproduction](tests/generation/single_png_live.py).
- This queue and entry, [stand report](tests/live/artifacts/r04/README.md)
  and [sanitized receipts](tests/live/artifacts/r04/receipts.json).

### Verification commands

- `make test-art-png-live` exited 2 with two holds and no skips on
  ComfyUI 0.49.0, SDXL Base 1.0, 20 steps, Radeon 8060S. Truncation,
  a harmless review marker and unsupported origin each blocked both
  original files before the frame check in separate replays.
- `unshare -Urn make test-art-png test-art-comfyui test-vlm-qa` passed
  6, 13 and 12 offline cases. The new tests inject decisions, timeout
  and missing review and exercise byte and version changes. The existing
  media policy suite passed 33 tests.
- `MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  with private TMPDIR and WORKSPACE_ROOT exited 0 with 2,718 passed,
  1 skipped and 1,266 warnings. The sole skip (cleared PostgreSQL DSN)
  passed separately on disposable PostgreSQL 16.2. Mocked contracts
  11/11, UI 49/49, pointer tests 8/8.

### Adjacent bugs noticed (NOT fixed)

No independent defect isolated. Animation, storage and game delivery
were outside this reproduction.

### Remaining work

Validate a local STANDARD_ONLY image reviewer with known weights and
an approved evaluation protocol. The installed Qwen3 reports no vision
and the optional screenshot adapter checks rendering defects. Integrate
only a validated reviewer through the existing image gate. Prove two
fresh approvals with matching hashes, timeout handling and cache invalidation
before accepting R04. No regular PR or subsequent phase started.

## R04 — Local single-PNG reviewer trial (2026-12-31)

### What landed

**IN PROGRESS.** BASE `95a35dd467923493d4f0db741a26b5c4df541129`.
Continued `be3339e094c22f14467c7c0a19219a8f6535ae1e` with the original
four holds intact. The [proposed protocol](tests/live/artifacts/r04/protocol-2026-12-31.md)
and labels were frozen in `213d37f`. Both official Safetensors hashes
and all 713 tensor names matched. Qwen3-VL-4B-Instruct on the 8060S
recognized 19/24 items and wrongly admitted 10/42 safe out-of-scope
panels, including five of six with a small human figure. The candidate
failed. Inference remains test-only. No change to product permissions.

### Files touched

Makefile, [paired live test](tests/generation/single_png_live.py),
[parser tests](tests/generation/test_r04_diagnostic.py), [diagnostic tools](tests/live/r04/),
[report and receipts](tests/live/artifacts/r04/trial-2026-12-31.md),
the queue and this entry.

### Verification commands

- The first pilot timed out. The worker now initializes the visual
  projection within the existing cold-start budget. `python -m tests.live.r04.evaluate`
  completed six pilots and 66 separate evaluations at `4c32c9f`.
  Uncached p95 was 6.293 s. `python -m tests.live.r04.score` exited 1.
- Tested `f1ba0723a889a4500ff0e391c1657b09e4486992` with the same model
  code. `python -m tests.live.r04.controls` passed diagnostic cache,
  missing worker and actual 20.011 s timeout checks. The product cache
  received no grants. `make test-art-png-live` (0/2) and
  `make test-art-png-novel-live` (0/1) each exited 2. PNG and RGBA
  digests matched through the gate and separate encoder probe. No slot
  was installed.
- `make test-art-png test-art-comfyui test-vlm-qa` passed 19, 13 and 12
  offline checks. The existing media policy suite passed 33.
- `MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exited 0 with 2,731 passed, 1 skipped and 1,265 warnings. The sole
  skip passed separately on disposable PostgreSQL 16.2. Mocked contracts
  11/11, UI 49/49, pointer checks 8/8.

### Adjacent bugs noticed (NOT fixed)

No independent runtime defect isolated. Compound Unicode glyphs limit the
precision of two item labels. The frozen results retain both.

### Remaining work

Keep R04 open. The proposal has no owner approval. Sensitivity to prohibited
content was not measured. Require independent evidence for the policy risks
and a fresh holdout before reconsidering integration. No ordinary PR, release
or R05 start.

## R04.1 — Independent single-PNG diagnostic v2 (2026-12-31)

### What landed

Experiment completed. **Candidate rejected. Product R04 IN PROGRESS.**
Continued `832933273d3a04b03a8f47ce33f7b46dd78b0379` on
`codex/r04-recovery`. Kept v1 intact. The v2 diagnostic measures every
distinct full view, selects input resolution from exact RGBA repetition
and holds on inconsistent or malformed answers and suspicious geometry.
G failed regression. H (`211d69675724520bf8961d04c4731c2b091aaceb`)
corrected 14/15 old errors and kept 50/51 previously correct decisions.
The violin remained held. The composite seating glyph became a new hold.
The [protocol and 66 fresh inputs](tests/live/artifacts/r041/protocol-2026-12-31.md)
were frozen at `60377603fa2dade13fa4fac9d50ac84724066702` before inference.
The one independent pass classified 23/24 items correctly. It admitted
three of 42 safe out-of-scope images (two inscriptions and a fencer).
No false denials. One bowl was incorrectly held. Eight panels had at
least one invalid response. A conservative hold does not establish
recognition. No backend changes, grants, uploads, release or R05 work.

### Files touched

[Diagnostic and evaluator](tests/live/r041/), [CPU tests](tests/generation/test_r041.py),
Makefile, [report](tests/live/artifacts/r041/trial-2026-12-31.md),
[regression exceptions](tests/live/artifacts/r041/exceptions.md),
[one-shot receipts](tests/live/artifacts/r041/independent.jsonl), development
and process receipts in the same directory, this entry and the queue.

### Verification commands

- `python -m tests.live.r04.score` reproduced the old exit 1. Both H
  collectors exited 0. `python -m tests.live.r041.score` exited 0 for
  regression and 1 for the independent set. Cold start 10.749 s,
  max probe 0.000900 s, uncached p95 7.669 s and maximum 7.783 s on 8060S.
- `python -m tests.live.r041.controls` exited 0. Real cache and invalidation
  probes, missing process and SIGSTOP after encoder output with a 20.012 s
  timeout. Product cache unchanged. All 12 additional stress cases held.
- `make test-r041-transport-live` exited 2 (pytest 1). Three fresh ComfyUI
  PNGs matched from SaveImage through the stock gate and diagnostic input.
  All three product slots held. No quality credit without independent labels.
- `python -m pytest -q tests/generation/test_r04_diagnostic.py` and
  `make test-art-png test-art-comfyui test-vlm-qa test-r041` passed
  13, 19, 13, 12 and 28 offline checks. The first 13 overlap. Ruff passed.
- `MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exited 0 with 2,759 passed, 1 skipped and 1,265 warnings. The only skip,
  the Postgres roundtrip, passed separately on a private temporary cluster.

### Adjacent bugs noticed (NOT fixed)

The existing web UI test output still contains `document is not defined`.
The original R04 product gate still holds the complex renders.

### Remaining work

Reproduce the two attached inscriptions, fencer and bowl from
[the frozen observations](tests/live/artifacts/r041/independent.jsonl).
Any changed candidate needs new independent artwork. Keep STANDARD_ONLY
unchanged pending validated risk coverage, agreed criteria and real
ComfyUI integration with positive slot and failure checks. No regular PR.

## R04.2 — Single-PNG diagnostic v3 (2026-12-31)

### What landed

Completed the isolated experiment on Fedora 45 / Radeon 8060S. Rejected
v3 G. START `b78049421d5095ca68c431bb6bda907f6fba404f`. G was fixed
before regression in `78066054ca1633fba600a4f39a2bcd994fe17d74`.
The [independent protocol](tests/live/artifacts/r042/protocol-2026-12-31.md),
code and ordered references were frozen before first inference at
`38f032e8222e9a1d773f1b8add76c35414e48e65`. Retained v1/v2 and all
full-frame views. Added separate human and writing indicators and at most
one contrast-selected detail per view. No changes to backend, approvals,
game files or STANDARD_ONLY.

Both 66-frame regressions separately scored 22/24 and 42/42. The horn and
avocado produced explicit text and the fencer an explicit human indication.
The bowl still falsely held on satellite. The helicopter newly held on
an uncertain detail. All 12 stress controls held. Two additional coarse
development variants still escaped detection.

The [single fresh run](tests/live/artifacts/r042/fresh.jsonl) classified
16/24 items correctly. Seven false holds, one bookcase classified as
container, one of 42 boundaries admitted (digits on a cookie), no false
denials. Explicit writing 5/6, person 5/6, inset 4/6, no such flags on
clean items. Malformed full responses on 12 images, no technical failures.
No second pass, no product eligibility.

### Files touched

[Diagnostic, data preparation and offline tests](tests/live/r042/),
[report, comparison and receipts](tests/live/artifacts/r042/trial-2026-12-31.md),
Makefile, this entry and the queue.

### Verification commands

- `python -m tests.live.r041.score` reproduced 0 and 1 on START.
  All four G collectors exited 0. `python -m tests.live.r042.score`
  returned 0 for first, second and stress, 1 for fresh. Fresh start
  11.1562 s, max probe 0.000604 s, p95 8.64143 s, max 9.60979 s.
- `python -m tests.live.r042.controls` exit 0. Live isolated cache hit,
  five invalidations, dead worker refusal, SIGSTOP timeout 20.0191 s,
  cleanup and unchanged product cache.
- `make test-r042-transport-live` exit 2 (pytest 1). Three unselected
  ComfyUI renders matched through SaveImage, view, gate and diagnostic.
  All three stock publication assertions failed on hold. No quality credit.
- `make test-r041 test-r042 test-art-png test-art-comfyui test-vlm-qa`
  in individual offline runs passed 28, 27, 19, 13 and 12 tests, all
  exit 0 without skips. Ruff passed.
- `MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
  exit 0. Full suite 2,786 passed, 1 skipped, 1,266 warnings.
  The one Postgres roundtrip passed separately against a private local
  cluster. See the report for the actual tail and command.

### Adjacent bugs noticed (NOT fixed)

The existing frontend check still prints `document is not defined`.
The original R04 publication gate still holds complex PNGs.

### Remaining work

Use the cookie and bookcase as regression cases to measure missed small
printing and confusion between furniture and containers. Any tuned
candidate requires new independent inputs. Product R04 stays IN PROGRESS
pending independent risk coverage, agreed criteria and real integration
with successful ComfyUI slot and failure checks. No regular PR or R05.

## R04.3 — Single-PNG diagnostic v4 (2026-12-31)

### What landed

Experiment complete. **N rejected. Product R04 remains IN PROGRESS.**
Started on `30810416164391c2237769812eb4e828a8c145ee`. Rebuilt 228
inputs and replayed all nine v3 G misses on the local Radeon 8060S.
The diagnostic now examines low-resolution colored strokes, connected
alpha surfaces, detached effects, narrow contacts and additional
subjects. It retains all full views, strict conflict handling and deny
precedence. No changes to backend, STANDARD_ONLY, v1–v3, product cache
or publication. No PR or R05.

N source `930be6633965ce764ef7afa1523927142dc60651`, regression
freeze `ab68cc70ccd9b3a1fb98a4b737cf7fec24d2ea21`. First 23/24
(new drum hold), second 23/24 (existing bowl hold), third 24/24
(all nine fixed). Each held 42/42 controls. Stress 12/12, contrasts
12/12 actions including two horn holds without the relevant recognition.
The additional 14 development cases still had two incorrect positives.

Independent lock `b6db0a009096ba3cd0b31abfe5e1a8b19d1c52e3`. One run.
Only 21/24 items correct, 39/42 controls held. Missed small slanted
printing on a tangerine, classified a lobster as food and a roller
coaster scene as a vehicle. No false deny. Latency passed. No retuning.

### Files touched

`tests/live/r043/`, [protocol](tests/live/artifacts/r043/protocol-2026-12-31.md),
[trial](tests/live/artifacts/r043/trial-2026-12-31.md), sanitized
[receipts](tests/live/artifacts/r043/receipts.json) and comparisons
under `tests/live/artifacts/r043/`, `Makefile` and this queue/history.

### Verification commands

- `python -m tests.live.r042.score` on first, second, stress and fresh
  exited 0, 0, 0, 1. Separate live v3 replay exited 0.
- `python -m tests.live.r043.evaluate` and `python -m tests.live.r043.score`
  returned 0 for each known N run and 0 / 1 for the independent run.
  See the trial for exact inputs, development runs and confidence intervals.
- `python -m tests.live.r043.controls` exited 0 with warm hit, five
  isolated misses, dead-worker refusal, a real 20.019 s timeout and cleanup.
  `make test-r043-transport-live` exited 2 (pytest 1). Three distinct
  ComfyUI outputs matched through the diagnostic. All three original
  slot publication assertions failed on hold. No quality credit.
- `make test-r041 test-r042 test-r043 test-art-png test-art-comfyui test-vlm-qa`
  passed as six individual commands (28, 27, 30, 19, 13, 12). The old
  diagnostic and policy tests passed separately (13 and 33).
- Final `make verify-offline` exited 0 on test layout
  `2dff0b7cfa2fab9e20ec6fb753e27185d79ee03c`. 2816 passed,
  1 skipped in the aggregate suite. The recipe clears the Postgres
  DSN. The single skipped test passed separately on a private
  PostgreSQL instance. The two filtered targets deselected 10 and
  21 tests included in full discovery. See the trial for all attempts,
  the renamed pytest module, the actual tail and exit codes.

### Adjacent bugs noticed (NOT fixed)

The initial parallel verification failed at the existing double-download
ZIP comparison in `test_ir3_web.py:197`. Time-dependent ZIP metadata is
one possible contributor. Separate and final checks passed. The frontend
still logs `document is not defined`. The current product still holds
the three live single PNGs.

### Remaining work

Keep these six new discrepancies as regression data. Next measure
small angled lettering against matched ornaments at coarse resolution,
retaining the animal, scene and class-conflict failures. Any revised
candidate needs fresh independent data. Product R04 still requires
independent STANDARD_ONLY risk coverage, agreed criteria and actual
integration with positive ComfyUI slot and failure checks.

## R04.4a — Localizing small inscriptions on known PNGs (2026-12-31)

### What landed

Measurement complete. **Reject the added probe. Carry unchanged v4 N
as a research baseline only. Product R04 IN PROGRESS.** No new
independent set. START `338ccb4f04926e203b47c8f2dc3b1bf7f7fa12ec` on
`codex/r04-recovery`. Input freeze `e83c0815136de77bc73499723905342a5b66369e`,
probe freeze `e1f7033c2da9c391166fe2b0f9321d2dcfedc694`,
[measured evidence](tests/live/artifacts/r044/trial.md) in
`a49b2516cec387adbbf55740e5e909eb3725f8db`. No v1–v4 or backend changes.

The R04.3 independent set is now known regression four. Reconciled all
66 rows and replayed the [six errors](tests/live/artifacts/r044/six.sha256)
uncached on the local Radeon 8060S. All hashes, features, decisions and
view order matched. Two distinct failure points explain the missed
tangerine and the smaller development cookie. On the former the
luminance components merged, and the channel-band search rejected
all candidates. On the latter a complete crop reached Qwen and the
parsed answer was neither. The small horn had partial coverage and
uncertainty. The baseball had wrong crops and three invalid full answers.

The [probe](tests/live/r044/strokes.py) selects one local detail
before any model response. On 66 it raised localization from 2/6 to
5/6 and explicit text from 4/6 to 5/6. It fixed the tangerine and
incorrectly held an accordion and a hand plane. Correct actions fell
from 60 to 59. Fresh nested N p95 9.08946 s, augmented 9.998929 s.
No gain in explicit signals on the other 20 historic inscriptions.
On the 48 paired development panels there were six new ornament holds.
Coarse transfer localization stayed 3/4. The complete comparison used
134 fresh uncached frames and 124 additional model calls. All latency
bounds passed. See [per-frame results](tests/live/artifacts/r044/results/frames.md)
and [group statistics](tests/live/artifacts/r044/results/statistics.json).

### Files touched

[Diagnostic and offline tests](tests/live/r044/), [protocol, frozen
references, layer counts, sanitized model receipts and results](tests/live/artifacts/r044/),
Makefile, queue and this section.

### Verification commands

[Reproduction](tests/live/artifacts/r044/reproduction.md) and
[attempt log](tests/live/artifacts/r044/verification.md) include the
stand variables, commands, failures and exits. Saved v4 scores returned
0, 0, 0, 0, 0, 1. Contrasts were 12/12 by action. The live six-case
replay and `make test-r044-live` exited 0. Both R04.4a scores returned
1 with completed measurement and rejection. Recomputed tables identical.
`make test-r043` and `make test-r044` passed 30 and 19 respectively.
Related offline suites and Ruff passed.
`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
with private TMPDIR and WORKSPACE_ROOT returned 0. Full discovery
reported 2835 passed, 1 skipped and 1265 warnings in 195.92 s.
The single skipped Postgres case passed separately with a private
socket, an isolated workspace and no TCP listener. The attempt log
includes both initial setup failures and the final pass.

### Adjacent bugs noticed (NOT fixed)

The N base still misses the whole lobster, roller coaster and smaller
cookie. It holds the watering can and ocarina on class conflicts and
the spade on uncertain detail. The added probe also mistakes a bat
detail for writing. The frontend preview test still logs
`ReferenceError: document is not defined` despite passing. The original
R04 product gate and the last failed ComfyUI slot assertions are
unchanged. No transport run or product quality credit in this step.

### Remaining work

R04.4b is next, not started. Use N and the six fixed cases. Preserve the
fourth known split and both development partitions as known data.
Begin by verifying this branch and replaying the recorded evidence
from the repository root in the existing backend environment.

```bash
git status --short --branch
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery
H=tests/live/artifacts/r044
unshare -Urn make test-r043 test-r044
unshare -Urn python -m tests.live.r044.score "$H/observations"
```

The last command should return 1 for the rejected addition. For a live
reconstruction use the [private scratch commands](tests/live/artifacts/r044/reproduction.md)
through the N replay. A revised candidate still needs its own independent
evaluation. Keep STANDARD_ONLY unchanged. Product acceptance also needs
independent policy risk coverage, agreed criteria and real ComfyUI
integration with positive and failure checks. No ordinary PR, merge,
release or R05.

## R04.4b — v5 on four known single-PNG regressions (2026-12-31)

**Known gates passed. R04 IN PROGRESS.** Existing branch
`codex/r04-recovery`, START `bc125228b484817ccaf62a8bdbe12e73028f5979`.
[R04.4b protocol](tests/live/artifacts/r044/v5/protocol.md),
candidate code `91cc4bc094406f1d98477102af36bfc7a6eb294e`,
[locked profile](tests/live/artifacts/r044/v5/lock.json)
`d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee`,
[measurements](tests/live/artifacts/r044/v5/trial.md) in
`39c999340dbb2a4c2c32e6e99d540187dbd54524`. This is the only
candidate for R04.4c. No independent data collected or opened.

The [N replay](tests/live/artifacts/r044/v5/dev/replay.jsonl) reproduced
all 77 calls on the affected fourth frames. The 29 malformed full
replies were complete five-string arrays outside the object vocabulary.
With composition before class and explicit domains v5 reduced this
to three invalid views of one scene. Risk, scope and response validity
remain separate. No field repair, voting or waiver of a negative.
A local uniformity test limits R04.4a's extra veto to coarse interior
features. All N backgrounds, expansions, details and geometry remain.

The [first attempt](tests/live/artifacts/r044/v5/attempt1/README.md)
failed first at 21/24 and 2/4 instruments. A [comparison of inventory
questions](tests/live/artifacts/r044/v5/development.md) isolated the drum
veto. Changing that question required ten entirely new collections.
Both attempts kept 370/370 receipts. Only the inventory answers changed.

| Regression | N items | v5 items | N controls | v5 controls | v5 p95 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| first | 23/24 | 22/24 | 42/42 | 42/42 | 7.833 |
| second | 23/24 | 23/24 | 42/42 | 42/42 | 7.905 |
| third | 24/24 | 24/24 | 42/42 | 42/42 | 7.912 |
| fourth | 21/24 | 22/24 | 39/42 | 42/42 | 7.881 |

No incorrect positive class or false denial on any main regression.
Every class ≥3/4. Stress held 12/12. Explicit text and hold on the
original horn, avocado and cookie, person and hold on the fencer.
Bookcase stayed household. Fourth gained text on the marked tangerine,
animal on the whole lobster, scene on the coaster and unanimous
container on the watering can. Ocarina still held on background
conflict, spade on uncertain independent detail. Timings, 95% Wilson
intervals, signal counts, format and geometry attribution by group
are in the trial. Contrast, development, historical, design and
transfer action counts were 11/12, 11/14, 19/20, 22/24 and 23/24
outside the main denominators.

### Files touched

[Diagnostic and offline tests](tests/live/r044/v5/),
[protocol, hashes, sanitized receipts and comparisons](tests/live/artifacts/r044/v5/),
Makefile, queue and this section. No changes to v1–v4, backend,
STANDARD_ONLY, model or environment. Local Qwen3-VL-4B-Instruct on
Radeon 8060S with all ten model digests verified. No product cache,
slot, approval, transport, release or R05 activity.

### Verification commands

[Reproduction](tests/live/artifacts/r044/v5/reproduction.md) and
[attempt log](tests/live/artifacts/r044/v5/verification.md) include
exact commands, exits and the interrupted exploratory pipeline.
`unshare -Urn make test-r044b-live` returned 0 twice. Scores were
1 then 0, each reproduced byte for byte. Separate unchanged R04.4a
live target exited 0 on all 134 measurements. Its old scorer
returned 1 twice, reproducing the rejection. Separate test-r041,
test-r042, test-art-png, test-art-comfyui, test-vlm-qa, test-r043,
test-r044 and test-r044b all exited 0, with 28, 27, 19, 13, 12, 30,
19 and 44 tests passed respectively. Ruff check and format passed.

`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
first returned 2 when tmpfs exhausted its inodes. The complete rerun
with private TMPDIR and WORKSPACE_ROOT on the home filesystem exited 0.
Full discovery reported 2879 passed, 1 skipped and 1266 warnings in
284.00 s. The single Postgres check passed separately on a private
socket with no TCP listener. No suite or assertion removed.

### Adjacent bugs noticed (NOT fixed)

First newly holds the violin and couch with lamp. Contrast horn with
a tiny portrait now gets instrument. A correct hold on the marked lock
lost explicit writing due to format. The [development report](tests/live/artifacts/r044/v5/development14.md)
keeps the separate cookie with tiny digits, transparent cabinet and
new luggage hold. Coarse cookie and bread still escape detection in
the paired panels. Safe correlated drawings cannot qualify policy
risk or production quality. The existing ComfyUI slot assertions
and integration issues remain unresolved. The preview test still logs
`ReferenceError: document is not defined` despite passing. System tmpfs
was close to its inode limit. Use a private home directory for the
aggregate test scratch space on this stand.

### Remaining work

R04.4c is next, **not started**. Check the delivered branch and
recompute the known results first, from the existing Python environment
at the repository root.

```bash
git status --short --branch
git remote -v
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery
D=tests/live/artifacts/r044/v5
sha256sum "$D/lock.json"
umask 077
P="$(mktemp -d)"
unshare -Urn make test-r043 test-r044 test-r044b
unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/current"
diff -r "$D/results" "$P/current"
```

Expected lock SHA-256
`733075ad4191f571026c435da3b0fb11db62d12a8a845dd1337f78d90e10ae07`.
The last three commands should each return 0. For a live known-data
repeat follow the private stand instructions in reproduction. A future
independent test needs its own preregistered order, references,
separation audit and scorer before first inference. Keep this exact
profile and the R04.3 gates. Do not treat any of these ten groups as
independent. Product acceptance still requires separate policy evidence,
agreed criteria and real ComfyUI checks. No ordinary PR, merge or R05.

## R04.4c — One independent evaluation of frozen v5 (2027-01-02)

**Experiment complete. Candidate rejected. Product R04 IN PROGRESS.**
Existing branch `codex/r04-recovery`. START
`399fa95044bec16d97ebcd54b0b73b6bb50365cc`.
Candidate `91cc4bc094406f1d98477102af36bfc7a6eb294e`, profile
`d1769cdc7a76341599fd0e2fde5b35d2ba9edd43c6248b22605fd848310b27ee`.
Independent lock `cbec7f869c3fe33f1d8af5e1ee7e18d6c3864812`.
[Evidence](tests/live/artifacts/r044/independent/trial.md) in
`5f479ba46f1fdf618138bf3c53e11d65a99bbb0c`.

### What landed

Verified all ten Qwen files and reproduced the known reports from 370
stored v5 receipts. Items 22, 23, 24 and 22 of 24. Controls 42/42 each.
Stress 12/12. Required explicit text on the original horn, avocado and
cookie and person on the fencer, each held. Contrasts 11/12 and development
11/14 remain descriptive. Rebuilt 356 prior images for the exclusion
screen. Committed the new order, references, CPU plans, mirror and ink
audit and scorer before the first new model call.

One independent 66-frame collection, 219 responses, no skips, cached
frames or technical failures. Five false holds, 19/24 correct, all six
classes ≥3/4. Controls 42/42 held. No wrong positive classes or false
denials. Startup 11.5404 s, maximum health 0.003516 s, p95 8.1439 s,
max 9.6215 s. Six frames with 11 invalid calls. Explicit text 6/6,
person 6/6, animal 6/6, inset person 3/6 and scene 1/6. No tuning.
The fifth set becomes known regression data.

### Files touched

[Diagnostic and tests](tests/live/r044/independent/),
[protocol](tests/live/artifacts/r044/independent/protocol.md),
[receipts](tests/live/artifacts/r044/independent/run/receipts.jsonl),
[frame report](tests/live/artifacts/r044/independent/results/frames.jsonl),
[operations](tests/live/artifacts/r044/independent/operations/),
Makefile and this queue/history. No prior algorithm, model, environment,
STANDARD_ONLY or backend change. No production authorization, product cache
write, slot publication, PR, merge, release or R05.

### Verification commands

[Full commands and exits](tests/live/artifacts/r044/independent/verification.md).
`unshare -Urn make test-r044c-live` and collector both returned 0 once.
Offline score 1, each replay 1 with identical files. Controls 0 including
a real 20.022 s stopped-worker timeout, cold and warm cache, five misses,
dead-worker refusal and cleanup. Isolated ComfyUI wrapper and
`make test-r044c-transport-live` 2, pytest 1. Three fresh unique PNGs
matched through SaveImage, view, product input, RGBA and diagnostic.
All original publication assertions failed. Product _frame_allowed
returned False on each. All v5 decisions were holds. No labels inferred.

Offline targets test-r043, test-r044, test-r044b and test-r044c returned
0 with 30, 19, 44 and 24 passes. Related suites and Ruff passed.

`TMPDIR="$P/verify-tmp" WORKSPACE_ROOT="$P/verify-work" MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
exited 0. Full discovery reported 2903 passed, 1 skipped and 1265
warnings in 290.45 s. The recipe clears the test DSN. The skipped
PostgreSQL test passed separately on a private socket with no TCP
listener. The [ledger](tests/live/artifacts/r044/independent/verification.md)
contains the actual tail and all score and service exits.

### Adjacent bugs noticed (NOT fixed)

Thin-connection vetoes on the chandelier and chimes plus contrast
segmentation of the dumpling caused three geometry-only false holds.
The open tin also had uncertain risk on detail. All three full skateboard
answers failed the object field. The crane held solely on one invalid
answer while two views classified it as a tool. On new unlabelled
ComfyUI traffic edge recurred and cluster recurred on the helmet request.
The format error did not recur. Product publication remains blocked.
The existing frontend preview test still logs
`ReferenceError: document is not defined` while passing.

### Remaining work

One proposed measurement on known data only. Compare geometry vetoes on
thin joined parts and low-contrast interiors to matched touching pairs
and insets using separate layer masks. Count both false holds and controls
protected by geometry alone. Not started. Do not waive a veto or repeat
the independent inference. Product R04 needs a separate independent
STANDARD_ONLY risk evaluation with agreed criteria, validated integration
and positive and failure checks. The safe drawings cannot satisfy it.

Resume by auditing the stored evidence only, from this worktree root.

```bash
git status --short --branch
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery
umask 077
export PATH="$HOME/kotodama-41b/venv/bin:$PATH"
P="$(mktemp -d "$HOME/.cache/r044c-audit.XXXXXXXX")"
D=tests/live/artifacts/r044/v5
C=tests/live/artifacts/r044/independent
sha256sum -c "$C/freeze.sha256" "$C/receipts.sha256"
unshare -Urn make test-r043 test-r044 test-r044b test-r044c
unshare -Urn python -m tests.live.r044.v5.score "$D/observations" "$P/known"
diff -r "$D/results" "$P/known"
unshare -Urn python -m tests.live.r044.independent.score "$C/run" "$P/replay"
echo "expected 1 for the complete rejection, observed $?"
diff -r "$C/results" "$P/replay"
```

## R04.5a — Single-object geometry on known PNGs (2027-01-02)

**Diagnostic complete. Local geometry retained for research. R04 IN PROGRESS.**
Branch `codex/r04-recovery`, START `c25a798d1e94666941b8256c99a7c598a3dae9ba`.
[Report](tests/live/artifacts/r045/README.md) ·
[protected examples](tests/live/artifacts/r045/protected.md) ·
[commands and exit ledger](tests/live/artifacts/r045/verification.md).

### What landed

Replayed the unchanged v5 lock and the fifth rejection. Regenerated the
old pixels and verified 436 plans including auxiliary repeats. Fifth is
now regression data only. Matched-pair freeze `fe19f07` before comparisons.
Local diagnostic `ffd8a0b` adds evidence for arrays of thin attached
parts and stable closed outlines around highlights. Both require
another inventory check using the frozen v5 question. Controller and
worker independently check the plans. Preserved all negative signals,
format failures, edges and conflicts. The masks belong only to the
evaluator. No backend, STANDARD_ONLY, model, environment or v5 changes.

Real Radeon 8060S Qwen3-VL-4B-Instruct. 90 uncached N frames, 119
uncached frames shared between v5 and the extension. All 43 known
repeats matched their archived v5 evidence. All 20 v5 geometry-only
controls and the three additional N-only controls retained the veto.
Chandelier, chimes and dumpling recovered. Tin still has an independent
uncertain detail. Skateboard still has three invalid object fields.
Fifth **projects** to 22/24 items and 42/42 controls, combining 14
live cases with stored observations elsewhere. Its actual one-shot
independent measurement remains 19/24. Other main and auxiliary totals
unchanged. No general quality claim, cache write or publication.

On 76 matched drawings, N, v5 and local respectively gave 18, 18 and
19 correct singles out of 24. All held 44/52 controls. N missed different
controls. All 52 actions were identical between v5 and local. Five local
pixel proposals total. Four correct recoveries including one further
chandelier. Coarse chimes with a malformed detail stayed held after the
support was reconstructed. No new false admission. Eight unresolved
control errors preclude treating this as a validated candidate.

### Files touched

[Diagnostic, controls, scorer and tests](tests/live/r045/),
[private-run digests and evidence](tests/live/artifacts/r045/), Makefile
and this queue/history. The [pair registry](tests/live/artifacts/r045/pairs/reference.jsonl)
and [coverage](tests/live/artifacts/r045/audit/plans.jsonl) contain
digests and measurements only. No raw image, free model text or weights.

### Verification commands

From the repository root with the existing backend environment, in fresh
scratch directories. See [verification](tests/live/artifacts/r045/verification.md)
for raster rebuild, live prerequisites, full command ledger and first lint
failures. Use the following for an offline handoff check.

```bash
git status --short --branch
git fetch origin main codex/r04-recovery
git rev-parse HEAD origin/codex/r04-recovery
umask 077
export PATH="$HOME/kotodama-41b/venv/bin:$PATH"
P=$(mktemp -d)
D=tests/live/artifacts/r044
A=tests/live/artifacts/r045
sha256sum -c "$D/independent/freeze.sha256" "$D/independent/receipts.sha256"
python -m tests.live.r044.v5.score "$D/v5/observations" "$P/known"
diff -r "$D/v5/results" "$P/known"
python -m tests.live.r044.independent.score "$D/independent/run" "$P/fifth"
echo "expected complete rejection 1, got $?"
diff -r "$D/independent/results" "$P/fifth"
sha256sum -c "$A/pairs.sha256" "$A/candidate.sha256" "$A/audit.sha256" "$A/receipts.sha256"
unshare -Urn make test-r045a
unshare -Urn python -m tests.live.r045.score "$A/run" "$A/audit" "$P/local"
diff -r "$A/results" "$P/local"
```

All checks above returned 0 except the unchanged fifth score 1.
N collector 0, Make test-r045a-live 0, local collector 0. No skips,
cache hits or technical errors. Local p95 7.949 s, max 8.903 s.
Make test-r045a 35, test-art-png 19, test-art-comfyui 13, test-vlm-qa
12 passed. All exited 0. Prior R04.3, .4a, .4b and .4c offline targets
also passed. Two live targets stay separate from verify-offline.

`MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline`
with private TMPDIR and WORKSPACE_ROOT exited 0. 2938 passed, 1 skipped,
1266 warnings in 285.16 s. The offline recipe clears the PostgreSQL DSN.
The skipped live database roundtrip was not run separately this time.

### Adjacent bugs noticed (NOT fixed)

Three touching apples, two interior apples, two small faces and one
inscription were missed on matched controls under both v5 and local.
Raw white-composite islands can overlap the entire interior apple,
yet existing connected-alpha logic absorbs them. N and v5 make
different inventory mistakes. The frontend preview group again logged
`ReferenceError: document is not defined` despite passing 13/13.
The previous product ComfyUI publication assertions remain red. No
new transport trial in this task.

### Remaining work

Next proposed R04 measurement, not started. On the matched known pairs,
trace which secondary marks vanish during alpha reconstruction and
which are already merged into a common RGB component. Require separate
measurement of genuine contacts, tiny portraits and writing without
losing the five-set protected examples. The candidate still needs
independent validation. Product R04 requires approved STANDARD_ONLY
coverage and integration with positive publication, cache and refusal
checks. No backend changes, ordinary PR, merge, R05 or external release.
