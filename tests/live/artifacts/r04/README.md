# R04 — один PNG из ComfyUI · 2026-12-31

**IN PROGRESS.** Штатный клиент получил четыре разных файла за два прогона.
В каждом прогоне опубликовано **0 из 2**. Проверка останавливается на
[`_frame_allowed`](../../../../backend/services/media_policy.py#L113).
Валидированного локального анализатора содержания для сложного кадра на стенде
не нашлось. Удержание не означает, что изображение относится к 18+.

## Что сравнивали

- BASE `95a35dd467923493d4f0db741a26b5c4df541129` включает [R01](../r01/README.md)
  через [#158](https://github.com/AsiniV/kotodama-test/pull/158), merge
  `7b8ee6e83e8f47e30c70aebf8269ab129940c703`. На момент проверки открытых PR
  не было. После `e161294555d98c4d51292ae1a5d645ab5d9cafa2` в main приняты
  R01–R03. Команда `git diff e161294..95a35dd -- backend` вывела пустой diff.
  Миграции и более позднего принятого результата по одиночному PNG нет.
- В [успешном повторе H48](../h48/rerun/flat/summary.json) 30 декабря
  пять строк содержат seed слота item. Последняя — [adv-09](../h48/rerun/flat/media.log#L115),
  SHA-256 файла `assets/item.png` равен
  `ed49cc8bd7b095333cb59f5170bf429013f2481bb57bddacc8dd8a60e15c7fe3`.
  Результат зафиксирован в `af356d107498f1e54523fa078d68e8ea40f973bf`.
  [Тот клиент](https://github.com/AsiniV/kotodama-test/blob/af356d107498f1e54523fa078d68e8ea40f973bf/backend/services/art_pipeline.py#L119)
  проверял и декодировал PNG, затем заменял файл. Workflow с тех пор совпадает
  побайтно. В S04 [#151](https://github.com/AsiniV/kotodama-test/pull/151)
  (`0c08abf0af4c1c068f422be57ca12c0fdfe7fca3`) перед заменой появилась
  обязательная проверка. H48 не доказывает её прохождение.
- В [P02](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/README.md)
  девять отказов относились к полосам idle, одиночный пробный рендер проверял
  доступность генератора. #157 закрыт без слияния. Локальный `c507a902`
  дополнительно предлагает уменьшение до 1 × 1 и перерисовку. Этот профиль
  не входит в main и не использовался.

## Живая проверка

[Вызов при локализации](../../../../backend/services/orchestration.py#L1593)
идёт через `generate_project_assets`. Для изоляции одного файла вызывался
[его штатный метод `_render_slot`](../../../../backend/services/art_pipeline.py#L100)
с одним `AssetPrompt` для item без анимаций. После проверки запроса и до
хранилища он вызывает `_render_png` и `media_policy.image`. Использованы
два новых синтетических описания предметов. Фраза про бумажный парусник
отсутствует в тестах BASE. В повторе те же описания и новые случайные seed.

| Измерение | Заданный предмет | SHA-256 PNG, начало | SHA-256 RGBA, начало | Различных RGBA | Вызовов / результат |
| --- | --- | --- | --- | ---: | --- |
| BASE | Чайник | `6ea7d1c4c700` | `a8b357aa92a4` | 67 910 | 1 / false → hold |
| BASE | Парусник | `3cbaf78f5810` | `8970856456f3` | 157 399 | 1 / false → hold |
| Повтор | Чайник | `2d81866e9d23` | `303744ea24b9` | 44 194 | 1 / false → hold |
| Повтор | Парусник | `e54bb708f619` | `26d92213240f` | 51 983 | 1 / false → hold |

[Полные хеши и решения](receipts.json) получены через HTTPX response hook,
чтение выходного файла узла 9 и наблюдение за Python-вызовами через
`sys.setprofile`. Функции продукта не заменялись. `request_sha256` относится
к телу POST. `/prompt`, финальный `/history` и `/view` вернули HTTP 200.
Для каждого файла совпали SHA-256 SaveImage, тела ответа и байтов на входе
`image`. В BASE также отдельно измерены временный файл и вход `_png`.
Все четыре PNG прошли Pillow verify/load, 512 × 512 RGB, текстовый ключ
`prompt` проверен, контекст принят. Хеш декодированных RGBA совпал с хешем
кадра при вызове `_frame_allowed`. Отдельного семантического вызова нет.

В [текущем коде](../../../../backend/services/media_policy.py#L113)
`getcolors(maxcolors=1)` возвращает `None` для каждого из этих кадров.
Итог — `False`, затем `ContentHoldError` до `pending.replace(dest)`.
Слот пуст. Цвета приведены для диагностики. На BASE пуст и кэш разрешений.
Ни один вывод о безопасности изображения из этого не следует.

**Повторная подача настоящих байтов в `image` на BASE.** На каждый файл
выполнены четыре проверки без подмен. Исходник снова дошёл до проверки
кадра и получил hold. Удаление последнего байта остановило разбор на
`_png`. Инертная метка `[TEST_REVIEW]` в контексте с прежним хешем PNG
и неподдерживаемое происхождение по отдельности остановили вызов раньше
`_png`. Все восемь проверок завершились без разрешения. Поле `calls`
перечисляет только `_png` и `_frame_allowed`.

## Что доступно для анализа

- [Общая проверка](../../../../backend/services/media_policy.py#L77)
  связывает разрешение с байтами, версией, видом, происхождением и контекстом.
  Она проверяет структуру файла и текст, для кадра вне каталога допускает
  только одноцветную заливку. Каталог фиксирует известные ресурсы.
  [Другой клиент генерации](../../../../backend/services/image_generation.py#L100)
  обращается к A1111 и тому же `image`. Его и внешних провайдеров не вызывали.
- У ComfyUI один checkpoint, запросы `/models/classifiers`,
  `/models/clip_vision` и `/models/detection` вернули пустые списки.
  В `/object_info` у CLIPVisionLoader ноль вариантов. CLIP в графе
  кодирует текст. В заголовке SDXL есть тензоры `text_model`, нет
  `vision_model`, `safety_checker` или `classifier`. В установленных
  моделях стенда и кэше Hugging Face подходящего проверяющего не выявлено.
- [Адаптер VLM](../../../../backend/agents/playtester.py#L146) передаёт
  кадры для поиска дефектов рендера. [Его ответ](../../../../backend/schemas/agent_schemas.py#L555)
  содержит pass/fail и пояснение. URL и модель не настроены, для обоих
  исходных файлов метод вернул `None` до отправки. Проверены только признаки
  наличия настроек. У локального llama.cpp b13533 (`1e74fb875`) с
  Qwen3-30B-A3B-Instruct-2507 Q4_K_M на 8060S, один слот 49 152,
  `GET /props` вернул `modalities.vision=false`. SHA-256 GGUF совпал с
  [H48](../h48/preflight.txt#L67). Изображения этому серверу не передавались.
- `make test-art-comfyui` использует [MockTransport и одноцветные PNG](../../../test_art_comfyui.py#L30).
  `make test-vlm-qa` имитирует VLM. [media_policy_live.py](../../../generation/media_policy_live.py)
  проверяет сценарии с PostgreSQL. Эти цели не подтверждают анализ пикселей.

## Воспроизведение

Fedora 45, ядро 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395, Radeon 8060S
gfx1151, Python 3.12.16, HTTPX 0.27.2, Pillow 10.4.0, Pydantic 2.9.2,
FastAPI 0.115.0, LangGraph 0.2.35. До первого запроса ComfyUI сообщил
43 840 647 168 доступных байт RAM и 68 388 126 720 из 68 719 476 736 байт VRAM.
На диске свободно 1,3 TiB. Индекс HIP для 8060S был 1, после выбора —
cuda:0. ComfyUI 0.49.0, PyTorch 2.14.1+rocm7.2, HIP 7.2.53211.
Модель и текстовый энкодер FP16, VAE FP32. SDXL Base 1.0, SHA-256
`31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b`.
[Workflow](../../../../backend/services/comfyui_workflow.json) SHA-256
`95077f67fb3bedd670787d26b9f36d2701e088c4d245887b4207d72237a29c18`.
Использован профиль P02 из чистого checkout, Euler, normal, 20 шагов,
CFG 7, denoise 1, таймаут клиента 300 с. В раннем 41b использовалось 30 шагов.

Следующие команды выполняются из корня репозитория в отдельном
`unshare -Urn bash` с активным окружением backend. `STAND` указывает на
уже установленный стенд с каталогами ComfyUI и comfy. Сверить хеш весов
и индекс 8060S перед запуском. Нужен закрытый стенд только с loopback,
без пользовательских узлов. Живая проверка требует двух свежих изображений.

```bash
set -eu
ip link set lo up
umask 077
P=$(mktemp -d)
mkdir -p "$P"/{input,output,user}
sha256sum "$STAND/ComfyUI/models/checkpoints/sd_xl_base_1.0.safetensors"
"$STAND/comfy/bin/python" -c 'import torch; print([torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])'
ROCR_VISIBLE_DEVICES=1 HF_HUB_OFFLINE=1 "$STAND/comfy/bin/python" "$STAND/ComfyUI/main.py" \
  --listen 127.0.0.1 --port 8188 --offline --disable-auto-launch --disable-all-custom-nodes \
  --fp16-unet --fp16-text-enc --fp32-vae --input-directory "$P/input" \
  --output-directory "$P/output" --temp-directory "$P/temp" --user-directory "$P/user" >"$P/comfy.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
# Wait until the isolated server reports its GPU.
until curl --noproxy '*' -fs http://127.0.0.1:8188/system_stats >/dev/null
do
  kill -0 "$pid"
  sleep 1
done
make test-art-png-live
```

[Повтор](../../../generation/single_png_live.py) на
`a1538106a6f6fa973b2bfb8fe6b7454ea5c752ea` завершился с кодом Make **2**,
pytest **1**, `2 failed in 10.18s`, без пропусков. Оба отказа на сравнении
`hold` и `published`, после сверки хешей. BASE измерялся до добавления
таргета, сборщик наблюдений завершился штатно при двух hold.
Этот тест воспроизводит путь до публикации. Сам по себе он не аттестует
качество модели. Сервисы остановлены.

## Изолированные тесты

В [новом тесте](../../../generation/test_single_png.py) рендер и решения
по синтетическому двухцветному кадру имитируются. Настоящие `_render_slot`,
разбор PNG, проверка метки, ключи кэша и замена файла работают на диске
во временном каталоге. В каждом случае сначала установлено разрешение
от тестового проверяющего. Проверены лишний байт после IEND, встроенная
метка, отсутствие функции при тёплом кэше, исключение TimeoutError для
новых байтов, отказ после изменения пикселей и неопределённый ответ после
смены версии. Во всех шести случаях прежний файл сохранился и нового
разрешения нет. Реальная задержка анализатора и повторное использование
его положительного решения не проверены.

```bash
PYTEST_ADDOPTS=-rs unshare -Urn make test-art-png test-art-comfyui test-vlm-qa
unshare -Urn python -m pytest tests/generation/test_media_policy.py -q -rs -p no:libtmux
ruff check tests/generation/{test_single_png,single_png_live}.py
```

Коды возврата 0. Соответственно 6, 13, 12 и 33 теста (15 предупреждений
в последней группе), без пропусков. Ruff прошёл.

## Отдельная задача для завершения R04

Нужны локальные веса с проверенным происхождением и контрольной суммой,
версия анализатора пикселей и утверждённые результаты проверки по
STANDARD_ONLY на независимом наборе. Заранее определить применимость
к игровым спрайтам, критерии ложных разрешений и отказов, трактовку
неопределённости и срок ответа. Два нейтральных предмета проверяют
работоспособность, но не устанавливают качество классификатора.

После валидации подключить решение внутри существующей проверки одиночного
кадра. Сохранить проверки байтов, полного декодирования, размеров, метаданных
и происхождения. Привязать решение и кэш к версии политики и анализатора,
контексту и хешу проверяемых байтов. Сбой, отсутствие проверки, таймаут
или неопределённость должны останавливать выдачу. Повторить контроль
двух свежих предметов с новым запросом, сопоставить вызовы и хеши входа
проверяющего с выдачей. Проверить отказы и невозможность повторного
использования разрешения при изменении файла или версии. До этого R04 открыт.

## Полная проверка

Запуск из чистой ревизии повтора с отдельными пустыми каталогами на NVMe.
Окружение backend уже активно. Python 3.12.16, pytest 8.3.3, Node 22.23.4,
FFmpeg 9.0.3. Локальные зависимости frontend скопированы при одинаковом
`package-lock.json`. Сеть изолирована.

```bash
export TMPDIR="$P/otmp" WORKSPACE_ROOT="$P/offline"
mkdir -p "$TMPDIR" "$WORKSPACE_ROOT"
MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

Код возврата `make verify-offline` — **0**. Последние четыре строки сохранены дословно.

```text
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2718 passed, 1 skipped, 1266 warnings in 284.67s (0:04:44)
Offline verification complete.
```

Контракты с имитацией LLM прошли 11/11, проверка типов frontend прошла,
UI 49/49, указатель 8/8. В отдельных запусках с `-k` отфильтрованы 10 тестов
в `test-player-binding` и 21 в `test-web-ui`. Полная выборка выполнялась
без этих фильтров. В выводе остались предупреждение FastAPI о повторном
operation ID и сообщение React `document is not defined`.

Единственный пропуск вызван очисткой DSN в `test-offline`. Этот же тест
отдельно прошёл на одноразовом PostgreSQL 16.2 с приватным Unix-сокетом,
отключённым TCP и DSN в окружении. Код 0, `1 passed in 1.07s`.
Тест использует имитации агентов. После проверки кластер остановлен.

```bash
unshare -Urn python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux
```
