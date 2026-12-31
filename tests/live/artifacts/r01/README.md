# R01 — Сверка Git и точка отсчёта · 2026-12-31

**Аудит завершён. Приёмка продукта провалена.** BASE и испытанный код —
`e161294555d98c4d51292ae1a5d645ab5d9cafa2`. На этой версии в P02 обе серии
3D выдали по 10 ZIP, но выиграны 8 и 9 игр. В 2D ни одна из десяти попыток
не дошла до ZIP. R01 воспроизводит подсчёт. Новых игровых запусков в R01 нет.

## Откуда взята база

В [AsiniV/kotodama-test](https://github.com/AsiniV/kotodama-test) ветка по
умолчанию — `main`. Перед R01 открытых PR не было. После `git fetch origin main`
значения `FETCH_HEAD`, `origin/main` и `git ls-remote --heads origin refs/heads/main`
совпали с BASE. В истории BASE есть все четыре указанных ниже слияния.
Из 128 вершин на origin только P02 не была предком BASE. Проверено по SHA
из `git ls-remote --heads origin` через `git merge-base --is-ancestor`.
Вершины этих пяти удалённых веток совпадали с head соответствующих PR.

| PR → main | Статус | Ветка | Head SHA | Merge SHA |
| --- | --- | --- | --- | --- |
| [#145](https://github.com/AsiniV/kotodama-test/pull/145) | MERGED | `h48-ir3-stabilization` | `af356d107498f1e54523fa078d68e8ea40f973bf` | `04bf4bcd42de57615bb9aaf362e71f6a8d0b419d` |
| [#147](https://github.com/AsiniV/kotodama-test/pull/147) | MERGED | `h54-ir3-triplanar` | `83c7a61c4d79fc85b7b4c41075a9aa8e85053a36` | `b3f3a71510d5be25f919cb5ae8279fa425118a31` |
| [#151](https://github.com/AsiniV/kotodama-test/pull/151) | MERGED | `codex/s04-kotodama` | `0c08abf0af4c1c068f422be57ca12c0fdfe7fca3` | `76df208a9cbc6f39d50d01c398ab8875c8dcaab4` |
| [#156](https://github.com/AsiniV/kotodama-test/pull/156) | MERGED | `codex/p01-kotodama` | `826abd90476be09c464cb1a4a33e0baa6c5c263e` | `e161294555d98c4d51292ae1a5d645ab5d9cafa2` |
| [#157](https://github.com/AsiniV/kotodama-test/pull/157) | CLOSED, merged=false | `codex/p02-kotodama` | `adaa1922bf1cf45912375582c3dc8cfb7ec1823d` | нет |

- В исходном каталоге `git status --short --branch` вывел только
  `## codex/p02-kotodama`. В индексе, рабочем дереве и среди неигнорируемых
  новых файлов изменений нет. `git rev-parse HEAD` дал
  `c507a902f385a3755f3a9dbd3b85c99597dae8be`. Это прямой потомок `adaa1922`,
  на один коммит впереди origin. У локальной P02 нет настроенной upstream.
- Локальная `main` на `19e8d7c71af97092d6b6a953e1c5f1b0c7681323`
  отстаёт на 146 коммитов. Локальная H54 совпадает с head #147.
  До начала работ `codex/r01-recovery` отсутствовала локально и на origin.
  Отдельное чистое рабочее дерево создано от BASE через
  `git worktree add --no-track -b codex/r01-recovery ../kotodama-test-r01-recovery origin/main`.
  Исходный checkout и ветки H54 сохранены. Старые версии проверены через Git.
- Между `adaa1922` и `c507a902` изменены 10 файлов backend и один тест
  (+510/−13). Затронуты сторона стойки, предпочтения, реакции и музыка 3D,
  проверка медиа и дополнительный профиль `palette_score_v1` с исходным
  значением настройки `direct`. Все три файла отчёта P02 идентичны по Git blob.
  Эти изменения не входят в BASE или R01. Дополнительный профиль не доказывает
  восстановление прямого пути.

## H54 и main

```bash
A=83c7a61c4d79fc85b7b4c41075a9aa8e85053a36
B=b3f3a71510d5be25f919cb5ae8279fa425118a31
BASE=e161294555d98c4d51292ae1a5d645ab5d9cafa2
git rev-parse "$A^{tree}" "$B^{tree}"
git diff --stat "$A" "$B"
git show -s --format='%H %T %P %s' "$A" "$B" "$BASE"
git diff --stat "$B" "$BASE"
git diff --name-status "$B" "$BASE"
```

Оба дерева H54 равны `3c5b9fe511d72a26f0d5577cf8ba837b4987e3f3`.
Первый diff пуст. Второй родитель B — A. Дерево BASE —
`e0a601bf592498fd5e646398f2021b843687a739`.
[Изменения от B до BASE](https://github.com/AsiniV/kotodama-test/compare/b3f3a71510d5be25f919cb5ae8279fa425118a31...e161294555d98c4d51292ae1a5d645ab5d9cafa2)
охватывают S01–S08 и P01. После S08 (`012ee06d`) менялся только HANDOFF.

| Путь | Добавлено файлов | Изменено файлов | Строк + / − | Что изменилось |
| --- | ---: | ---: | ---: | --- |
| `backend/` | 10 | 37 | 3183 / 378 | Проверки запроса, сцены, IR, медиа, сборки и выдачи, агенты, API, хранилище, интеграция Godot |
| `frontend/` | 2 | 15 | 298 / 35 | Studio, обработка отказов, предпросмотр и тесты |
| `tests/` | 45 | 32 | 4799 / 35 | Включая 8 двоичных файлов. В `generation/{ir3_acceptance,ir3_benchmark,prompt_benchmark}` и `live/artifacts/{h31,h48}` изменений нет |
| `docker/nginx/preview.conf`, `docker-compose.yml` | 0 | 2 | 7 / 15 | Настройки выдачи и сервисов |
| `Makefile`, `HANDOFF.md` | 0 | 2 | 1095 / 54 | Проверки и история |
| **Итого** | **57** | **88** | **9382 / 517** | **145 файлов** |

## H48 по байтам Git

[Манифест повторного прогона](../h48/rerun/preflight.txt) имеет SHA-256
`c51f72b0a984d6c10002d05d99a1967bd49b02ebe349608a8abd64d94fcd8644`.
В четырёх проверенных версиях от `af356d10` до BASE его байты одинаковы.
Взяты все 29 уникальных строк с SHA-256, включая первые три перед записями
`OK`. Для каждой вычислен SHA-256 исходных байтов `git show <SHA>:<путь>`.

| Срез | Совпало | Отличается | Отсутствует |
| --- | ---: | ---: | ---: |
| Чистый `b3f6561e2c3671060f01aa3b890a07af66337b5b` до локальных правок | 12 | 14 | 3 |
| Стабилизация `af356d10` (#145) | 29 | 0 | 0 |
| H54 `83c7a61c` | 23 | 6 | 0 |
| Слияние H54 `b3f3a715` | 23 | 6 | 0 |
| BASE `e1612945` | 23 | 6 | 0 |

Исторический HEAD — `b3f6561e` с локальными правками. В чистом дереве ещё
нет `builtin_hero_3d.gd`, `local_route.py` и `local_profiles.py`. Все 17
путей backend в манифесте совпадают с перечнем изменений backend в
`b3f6561e..af356d10`. Это связывает прогон с конкретными файлами.
Остальное рабочее дерево, окружение, веса, процессы и повторяемость поведения
так подтвердить нельзя. Записи `OK` не содержат SHA-256 файлов Git.

В таблице приведены первые 12 знаков SHA-256 для всех шести расхождений.
Сравнение выполнено по полным значениям. В остальных 23 строках обе H54
и BASE равны манифесту.

| Путь | H48 = af356d10 | Обе H54 | BASE |
| --- | --- | --- | --- |
| `backend/schemas/agent_schemas.py` | `3a8638716d8a` | `f7d40c31f138` | `3a8c3041ec4d` |
| `backend/services/cafe_plan.py` | `336b7655e9f6` | `c2c63a117334` | = H54 |
| `backend/services/godot_v3/__init__.py` | `f2ce82f453aa` | `9df8f48cc76a` | `a84bc186a6bc` |
| `backend/services/ir3_planner.py` | `93f854dd13a9` | `679ec2ac9846` | `87e9f46f6ad2` |
| `backend/services/ir_validator.py` | `f40a44111cfb` | `ebfa453d77d7` | = H54 |
| `backend/services/local_profiles.py` | `1de7c1bd2595` | `98b91f38ae34` | = H54 |

H53 меняет все шесть путей, включая сравнение игрового плана и проверку
владельца материала. H54 дополнительно меняет схему, сборщик и планировщик.
В этих же трёх файлах после H54 появились хеши медиа, проверки IR, GLB и
ответа планировщика (S03–S04). Одинаковое число совпадений скрывает эти
три различия. В 29 файлов не входят ни `art_pipeline.py`, ни
`orchestration.py`, ни новый `media_policy.py`.

## Два разных пути графики

**H31, модели 3D.** На [H31](https://github.com/AsiniV/kotodama-test/commit/2e809ff75ab1fd8308294b960a34ee7b9a6b5fe0)
уже были `model_set.expand`, `build_model_candidate`, `produce_glb` и экспорт
glTF. На H54 и BASE сохранился этот путь с добавленным после H31 кэшем.

1. [Планировщик](../../../../backend/services/ir3_planner.py#L514) проверяет
   `ModelSetReply3D`. [Пресеты](../../../../backend/services/model_set.py#L41)
   создают три `AssetRecipe` для стола, инструмента и награды с привязкой
   `asset_id` к `owner_id`. Для автоматической сборки нужны допустимые `bindings`.
2. [Интеграция](../../../../backend/services/orchestration.py#L1660) вызывает
   [build_model_candidate](../../../../backend/services/godot_v3/__init__.py#L850).
   [produce_glb](../../../../backend/services/godot_v3/__init__.py#L454)
   сверяет рецепт с `data/asset_recipes/<asset_id>.json`. На промахе
   [кэша](../../../../backend/services/godot_v3/model_cache.py#L126)
   [render_box](../../../../backend/services/blender_dispatch.py#L125)
   отправляет нормализованный рецепт примитива через Unix-сокет.
3. [Воркер](../../../../docker/blender_worker.py#L35) запускает Blender
   в фоне с `--disable-autoexec --offline-mode`.
   [blender_box.py](../../../../docker/blender_box.py#L23) экспортирует
   `model.glb` через `bpy.ops.export_scene.gltf`. Сборщик компонует геометрию,
   проверяет байты и связывает `models/<asset_id>/model.glb` с `PackedScene`.
   Нужна проверка обязательных моделей. Отказ политики при чтении кэша
   распространяется вверх без обходного рендера.

В [трассе 1,8 м](../h31/1.8/trace.json) и [трассе 3,2 м](../h31/3.2/trace.json)
проверены версия Blender 4.5.18 LTS, ширина по Assimp, изменение SHA-256
только у стола и `art_calls=0`. [Live-тест H31](../../../generation/ir3_model_pipeline_live.py#L129)
использует воркер Blender, Assimp, локальную модель, Godot и Chromium.
2D-рендер в нём заменён на `AsyncMock` с проверкой отсутствия вызовов.
Свидетельств рендера спрайтов Blender здесь нет. В H46 из P02 применена
встроенная геометрия. Даже 20 ZIP H46 не проверяют H31.

**Phase 41, графика 2D.** На [41d.18](https://github.com/AsiniV/kotodama-test/blob/55928cbd667226382f5fda9b71a1894b3011947e/backend/services/orchestration.py#L1166)
и [H54](https://github.com/AsiniV/kotodama-test/blob/b3f3a71510d5be25f919cb5ae8279fa425118a31/backend/services/orchestration.py#L1203)
метод `_run_art_director` сразу вызывал `generate_project_assets`.
S03 (`57883289`) разделил планирование и рендер. На BASE
[планирование](../../../../backend/services/orchestration.py#L1239)
предшествует проверке IR. При `result.ok`
[_run_localization](../../../../backend/services/orchestration.py#L1593)
вызывает [_render_art](../../../../backend/services/orchestration.py#L1259)
до звука. При готовых ассетах или пропуске art director рендера нет.

[generate_project_assets](../../../../backend/services/art_pipeline.py#L188)
открывает клиент с `get_settings().comfyui_url`.
[_render_slot → _render_png](../../../../backend/services/art_pipeline.py#L58)
настраивает [workflow](../../../../backend/services/comfyui_workflow.json),
отправляет `POST /prompt`, опрашивает `/history/{prompt_id}` и получает
PNG узла 9 `SaveImage` через `/view`. Для анимации загружается направляющая.
Временный PNG проверяется до замены файла. В S04 (#151) добавилась
[проверка медиа](../../../../backend/services/media_policy.py#L113).
После `check_atlas` она требует одноцветности каждого кадра. При
`ContentHoldError` исключение передаётся дальше без перехода к одиночному PNG.

- В R01 сверены параметры [Settings](../../../../backend/core/config.py#L178).
  В чистом рабочем дереве без `.env` действуют `http://localhost:8188`,
  `sd_xl_base_1.0.safetensors` и 20 шагов. С локальной конфигурацией
  исходного checkout те же настройки BASE дали loopback на 8188, тот же
  checkpoint и 30 шагов. Сервисы не опрашивались.
- [Compose](../../../../docker-compose.yml#L133) по умолчанию задаёт
  `COMFYUI_URL=http://host.docker.internal:8188` и передаёт
  `STABLE_DIFFUSION_CHECKPOINT`, `STABLE_DIFFUSION_STEPS`.
  Значение `STABLE_DIFFUSION_URL` на порту 7860 не используется этим клиентом.
  В отчёте P02 указаны ComfyUI 0.49.0 и SDXL Base 1.0 с 20 шагами.

## P02 из закрытого PR

В дереве BASE нет `tests/live/artifacts/p02/`. Ветка получена через
`git fetch origin codex/p02-kotodama:refs/remotes/origin/codex/p02-kotodama`.
Сверены `git rev-parse origin/codex/p02-kotodama` и родитель коммита.
`adaa1922` добавляет к BASE только HANDOFF и три документа. #157 не переоткрывался.
Ссылки закреплены за полным SHA, SHA-256 вычислены по байтам `git show`.

| Оригинал | Git blob | SHA-256 |
| --- | --- | --- |
| [README.md](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/README.md) | `68bea22db20bc680492990a160c486e30936394b` | `c140cb982db3694698baa07684d055c7a6a5331bb2720343903c40b9bdc405e1` |
| [attempts.csv](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/attempts.csv) | `fb3eea31d6cdb6b5de5384a4234cbfb4774a4933` | `d6aeb605ab2431987d1346ad809650ceca7cd14e77a406e22fe65654c9cdb535` |
| [observations.json](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/observations.json) | `c28298d5434911e4db3a4014d820fa949d1071a3` | `582a391af418b7c860e8eca5b1b65b18f460434c109b74c38bb9a753b1e5a716` |

| Серия | Старты | ZIP | Цель | Медиа | Победы | Chromium | Списания | Резервы / аренды | Медиана / максимум, с |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| H46 A | 10 | 10 | 9 | 9 | 8 | 2/3 | 10 | 0 / 0 | 54.499 / 139.312 |
| H46 B | 10 | 10 | 9 | 9 | 9 | 3/3 | 10 | 0 / 0 | 54.309 / 138.552 |
| Phase 41 | 10 | 0 | 0 | 0 | 0 | 0/3 без ZIP | 0 | 0 / 0 | 25.58845 / 41.8944 |

Проверены 30 уникальных пар серия/случай и порядок обоих замороженных
корпусов. Все ячейки итогов совпали с README. Время включает отказы.
Для 20 ZIP записаны разные SHA-256 и ненулевые размеры. В CSV пустое
поле Chromium означает отсутствие в выборке. `no_zip` означает, что браузер
не запускался. Из JSON взяты число POST, открытые резервы и аренды,
сверены кандидат, исходы браузера, список остановок 2D и пропущенных ZIP.

Дополнительно на стенде нашлись все три локальные квитанции. Их SHA-256
совпали с `audit_sha256` в observations. По сохранённым строкам заново вызваны
[runner.summarize](../../../generation/ir3_benchmark/runner.py#L102),
[score.assess и summarize](../../../generation/prompt_benchmark/score.py#L73)
и [audit.check_attempts](../../../generation/ir3_acceptance/audit.py#L105)
из BASE. SHA-256 штатного аудитора совпал с указанным в P02
(`18dbb3b6063a4aff72bf504fef9f0fcaae25eeefb9a6169ad30e11a4990d7622`).
Совпали три сводки, порядок и HTTP-статусы, продолжительность,
вердикты, привязки загрузок, списания и отсутствие активных резервов и аренд.
Все десять `runner_git` в 2D указывают на BASE. Для шести проверок H46
сверены хеши PCM из записей. Нового чтения байтов игр, аудио или БД не было.

| Квитанция | SHA-256 проверенного audit.json |
| --- | --- |
| A | `f4993cbc0c18ca7b806d81b8b617e91878d24c8369b2d453ada53275b6378d50` |
| B | `819e5af7d3c0ba0ed23b83a47d2b19a4533f61d1ebb9badb12f7cc8006e1634c` |
| Phase 41 | `711073ee668a53742554f84df26d46795a7002a53aa72993a68093c9e5271b70` |

- В обеих сериях `hyb-01` стойка справа. На втором шаге кошелёк пуст.
  В A у `hyb-08` повторная проверка вернула `reaction`. В JSON нет
  подходящего звука монеты, в README максимум 0.5222 при пороге 0.55.
  В B зарегистрировано 0.6310. Установить причину выбора модели по diff нельзя.
- В 2D девять HTTP 200 закончились остановкой STANDARD_ONLY при локализации
  на `player_idle`. Историческая перепроверка всех девяти полос описана
  в README. Отказ проверки изображения не классифицирует сам запрос как 18+.
  У `adv-07` HTTP 502 при проверке предпочтений до задания.
  `adv-01/04/10` остались без ZIP. Отдельные остановки проб ACE-Step
  и Stable Audio не входят в 30 попыток. Эти девять игр не дошли до звука.
- Для каждой серии нужны 10/10 по четырём игровым показателям и 3/3 в браузере.
  В [повторе H48](../../../generation/ir3_acceptance/README.md) они достигнуты.
  В P02 не прошла ни одна серия. [H46](../../../generation/ir3_benchmark/live.py#L63)
  использует тестового владельца, локальный планировщик, воркер, Chromium,
  CPU-эффекты и [изолированную сессию](../../../generation/ir3_web_live.py#L185)
  с памятью вместо постоянных контрольных точек. Отдельный worker control
  использует заданный план. [Phase 41](../../../generation/prompt_benchmark/live.py#L61)
  требует для `live` URL API, тестовый доступ, общий workspace и сокет Godot.
  Профиль `scripted` использует заданную игру и подмены. Код 0 сборщика
  допускает неудачные попытки.

## Более свежие локальные наблюдения

Во время R01 в другом checkout уже шёл `make test-ir3-benchmark-live`.
Его HEAD при осмотре — `c507a902`. В ходе проверки сводка B изменилась
с 9 до 10 сборок, затем появилась квитанция. Для обеих законченных серий
проверены порядок и хеши корпуса, 10 строк `live`, `runner.summarize`,
`audit.check_attempts` и `verify_browser` на данных наблюдателя.
Код этих проверок один и тот же на BASE и `c507a902`.

| Серия вне #157 | ZIP / цель / медиа | Победы | Chromium | SHA-256 квитанции |
| --- | --- | --- | --- | --- |
| A | 10 / 10 / 10 | 7/10 | 0/3 | `fcab3e960ad1da1a43f0cd7fdd00bdfd2bf460ccc80b9daaf29e25f0fb679b8c` |
| B | 10 / 10 / 10 | 7/10 | 0/3 | `4d8c7d0e181ea70c8c95f4a855a39f55118ca6f59fe6907a920648b95829db42` |

В обеих сериях по 10 списаний, на 04, 08 и 10 получен `reaction`.
Временный результат B не учитывался. Хеши кандидатов в H46 относятся
к сгенерированным проектам. В квитанциях нет SHA исходного кода.
Наблюдавшийся HEAD не устанавливает версию каждого запуска или причину сбоев.
При повторной сверке в 08:41 UTC в этом наборе не было новой полной квитанции Phase 41.
Эти результаты учтены отдельно от исторических 30 строк. Проверки 3D,
основного 2D-рендера, аудио и игрового поведения остаются актуальны.
В R01 сторонние процессы и файлы не изменялись.

## Как повторить подсчёт по Git

Из корня репозитория после получения указанных выше коммитов.
Доступ к закрытым квитанциям для этого подсчёта не нужен.

```bash
python - <<'PY'
import csv, json, re, statistics, subprocess
from decimal import Decimal
from hashlib import sha256

def read(rev, path):
    return subprocess.check_output(["git", "show", f"{rev}:{path}"])

base = "e161294555d98c4d51292ae1a5d645ab5d9cafa2"
p02 = "adaa1922bf1cf45912375582c3dc8cfb7ec1823d"
pf = read(base, "tests/live/artifacts/h48/rerun/preflight.txt").decode()
pairs = re.findall(r"^([0-9a-f]{64})  (\S+)$", pf, re.M)
assert len(pairs) == len({p for h, p in pairs}) == 29
for rev in ("af356d10", "83c7a61c", "b3f3a715", base):
    diff = {}
    for expected, path in pairs:
        actual = sha256(read(rev, path)).hexdigest()
        if expected != actual:
            diff[path] = (expected, actual)
    print(rev, len(pairs) - len(diff), diff)

def report(name):
    data = read(p02, "tests/live/artifacts/p02/" + name)
    print(name, sha256(data).hexdigest())
    return data.decode()

doc = report("README.md")
obs = json.loads(report("observations.json"))
rows = list(csv.DictReader(report("attempts.csv").splitlines()))
assert obs["candidate"] == base and len(rows) == 30
for key, label in [("a", "H46 A"), ("b", "H46 B"), ("flat", "Phase 41")]:
    group = [r for r in rows if r["series"] == key]
    meta = obs[key]
    corpus = "prompt_benchmark/adventure.json" if key == "flat" else "ir3_benchmark/cases.json"
    frozen = read(base, "tests/generation/" + corpus)
    assert sha256(frozen).hexdigest() in doc
    assert [r["case"] for r in group] == [c["id"] for c in json.loads(frozen)]
    assert len(group) == meta["posts"] == 10
    assert meta["leases"] == meta["open_reservations"] == 0
    selected = {r["case"]: r["chromium"] for r in group if r["chromium"]}
    expected = {b["case"]: str(int(b["passed"])) for b in meta["browser"]}
    expected.update(dict.fromkeys(meta.get("missing_browser_zips", []), "no_zip"))
    assert selected == expected and len(selected) == 3
    if key == "flat":
        held = [r["case"] for r in group if r["failure"] == "localization"]
        assert held == meta["standard_only_holds"]
    counts = [sum(int(r["zip_bytes"] or 0) > 0 and bool(r["zip_sha256"]) for r in group)]
    counts.extend(sum(int(r[k]) for r in group) for k in ("goal", "media", "win"))
    times = [Decimal(r["seconds"]) for r in group]
    browser = f'{list(selected.values()).count("1")}/3'
    if "no_zip" in selected.values():
        browser += " · no ZIP"
    debit = sum(int(r["debits"]) for r in group)
    result = ["10", *[f"{i}/10" for i in counts], browser, str(debit), "0 / 0",
              f"{statistics.median(times)} / {max(times)}"]
    line = next(s for s in doc.splitlines() if s.startswith("| " + label + " ·"))
    assert [v.strip() for v in line.split("|")[2:-1]] == result
    print(key, result)
PY
```

## Исходная проверка BASE

Fedora 45, ядро 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395 с Radeon 8060S.
Python 3.12.16, pytest 8.3.3, FastAPI 0.115.0, LangGraph 0.2.35,
Node.js 22.23.4. Использованы уже установленные локальные зависимости.
Запуск на чистой ветке до редактирования документов, без сети и проектного
`.env`. Временный workspace отделён от пользовательского.

```bash
WORKSPACE_ROOT=$(mktemp -d) MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

Код возврата **0**. Последние четыре строки вывода приведены дословно.

```text
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2710 passed, 1 skipped, 1265 warnings in 202.10s (0:03:22)
Offline verification complete.
```

Прочих пропусков нет. Прошли проверка типов, 49/49 тестов интерфейса,
8/8 проверок указателя и 11/11 контрактов агентов с имитированным LLM.
Отдельные цели Python пересекаются с полным набором. Разница с 1266
предупреждениями в записи P02 составляет одно предупреждение, число
прошедших и пропущенных тестов совпадает. Причина разницы в предупреждениях
по одной исторической сводке не установлена.

**PostgreSQL.** `test-offline` в [Makefile](../../../../Makefile#L281)
обнуляет DSN. Пропущенный тест выполнен отдельно с реальным временным
PostgreSQL 16.2 через приватный Unix-сокет, без TCP. В первой попытке
подключения роль по умолчанию в пространстве имён отсутствовала (код 1).
После явного задания роли новой временной БД в тестовом DSN та же команда
дала `1 passed in 1.03s`, код 0. Оба кластера остановлены. Агенты в этом
тесте изолированы, проверяется сохранение состояния.

```bash
unshare -Urn python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux
```

**Дополнительная проверка с тестовыми подменами.** Восемь проверок
прошли без пропусков (6 предупреждений, 0.81 с, код 0). При наличии GLB
тест проверяет готовность, предпросмотр и скачивание. При потере GLB
сборка блокируется без списания. Для PNG проверены публикация слота,
сохранность предыдущего файла и отсутствие загрузки при hold.
Также проверены границы кэша, повторный POST и подмена доказательств ZIP/PCM.
Использованы фикстуры воркеров, ответов модели и медиа, HTTP и хранилища.

```bash
WORKSPACE_ROOT=$(mktemp -d) unshare -Urn python -m pytest -v -rs -p no:libtmux \
  tests/generation/test_ir3_model_pipeline.py::test_start_to_automatic_export \
  tests/test_art_comfyui.py::test_workflow_publishes_the_correct_slot_pngs \
  tests/generation/test_media_policy.py::test_render_held_before_storage_and_replacement \
  tests/generation/test_media_policy.py::test_positive_cache_scoped_to_type_origin_metadata_and_version \
  tests/generation/ir3_acceptance/test_acceptance.py::test_duplicate_post_even_after_refusal \
  tests/generation/ir3_acceptance/test_acceptance.py::test_swapped_browser_proof
```

После добавления отчёта `unshare -Urn make test-repo-hygiene test-ir3-acceptance`
завершился с кодом 0. Прошли 4 и 58 проверок без пропусков. Блок пересчёта
выше выполнен из документа с кодом 0. Существующая история HANDOFF от
`## Phase history` до конца P01 совпала с BASE побайтно.

В R01 не запускались новые серии, модели, Blender, Godot, Chromium или
платёжные сервисы. STANDARD_ONLY и проверки байтов, владельца, кэша и версии
политики не менялись. Внешний выпуск остаётся закрыт.
