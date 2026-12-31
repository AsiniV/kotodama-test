# R03 — Godot и материал скал H54 · 2026-12-31

**IN PROGRESS.** Исходный UV и трёхплоскостная проекция работают на
текущем main. [Свежие измерения](report.json) подтверждают результат H54
по швам, масштабу и частоте кадров. Полный `make test-ir3-style-live`
завершился с ошибкой на четвёртом варианте. Проверка STANDARD_ONLY
остановила сборку с намеренно удалённым шейдером до экспорта. Изменений
кода, тестов, порогов и эталонов нет.

## Что видно в браузере

[Сцена H54](../../../fixtures/style_v3.py#L138) содержит девять статичных
скал размером 1,4, 2 и 2,4 м. В среднем ряду повороты 0°, 25° и −17°.
В двух остальных рядах наклоны 35° и −50° с пропорциями 1 × 0,65 × 0,9.
Камера RTS сверху после двух шагов приближения. Chromium показал
WebGL 2, ANGLE на AMD Radeon 8060S (radeonsi strix_halo ACO), 1280 × 720,
DPR 1. В таблице приведён перепад RGB из 255 на границах UV.

| Кадр и активный материал | 35° | 50° | Среднее по 6 границам | Мин. корреляция | ZIP, байт | p95, мс |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [UV](simple.png) · simple | 4,70 | 45,01 | 24,86 | −0,3020 | 8 338 122 | 16,67 |
| [1 повтор/м](triplanar.png) · triplanar | 7,80 | 7,73 | 7,77 | 0,9951 | 8 338 469 | 16,67 |
| [2 повтора/м](double.png) · triplanar | 17,15 | 15,70 | 16,43 | 0,9913 | 8 338 483 | не измерялся |

- **Швы.** На каждой границе сравнивались 20 пар соседних пикселей.
  На 50° максимальный шаг triplanar 12,97 меньше минимального UV 39,90.
  На 35° исходные UV-края уже совпадали и средний шаг вырос. Значения
  включают естественный перепад яркости текстуры и освещение.
- **Масштаб.** Повторный запуск [rock_metrics](../../ir3_style_metrics.py#L89)
  на новых кадрах и текстуре дал те же 27 корреляций и 18 шагов, что в
  H54. Для обеих плотностей коэффициент на каждом из девяти участков
  24 × 24 должен быть выше 0,98. UV привязан к граням. Сверка кадра
  double с прогнозом для 1 повтора/м дала 0,0385–0,1629 и ожидаемый отказ `world projection`.
- **Производительность.** Для [UV](simple.json.gz) и [triplanar](triplanar.json.gz)
  пересчитаны по 480 интервалов между 481 отметкой с 88 вызовами отрисовки
  на каждую. Первые 120 исключены. Во всех трёх следующих окнах по 120
  интервалов для каждого качества медиана 16,665 мс и p95 16,67 мс.
  Выполнены исходные лимиты 33,3 мс и 10 MiB. При 60 Гц разница затрат GPU
  внутри кадра неразличима. Время до управления и задержки переходов H54
  не измеряет.
- **Сверка с H54.** Полный triplanar PNG совпал побайтно. В UV отличались
  2 382 пикселя в прямоугольнике x=1029–1130, y=272–393, в double — 2 378
  при x=1026–1127, y=274–394. Разница ограничена областью игрока и тени
  справа. Для сравнения использованы полные кадры без масок.
- **Ручное переключение.** В основном запуске свежий контекст с
  `?rock_quality=simple` на том же triplanar ZIP выбрал `Style3D: rock simple`.
  Дополнительно для всех трёх ZIP сверены 8/8 файлов с
  [verified_files](../../../../backend/services/release_policy.py#L361).
  Из тех же байтов triplanar повторил запуск с параметром, переключение в RTS
  и два шага приближения. [Кадр](optout.png) побайтно совпал с UV из H54.
  [Хеш PCK и метрики](optout.json) подтверждают тот же PCK и значения UV.
  Этот запуск проверяет явный выбор пользователя. Случай missing остаётся
  отдельной проверкой.

## Почему четвёртая проверка не дошла до Web

В [H54](../h54/verification.txt) сборка без шейдера открывалась и давала
кадр, совпадающий с UV. В [текущем тесте](../../../generation/ir3_materials_live.py#L209)
отрицательная проба всё так же удаляет `scripts/modules/rock.gdshader`
в одноразовом кандидате, где профиль девяти объектов требует triplanar.
[Изменение S05](https://github.com/AsiniV/kotodama-test/commit/c31b235afcc9aa40dbe8aac703c646b6ef9b32e8)
добавило вызов [review перед экспортом](../../../generation/ir3_materials_live.py#L62).
Отсутствие ожидаемого файла вызывает [ContentHoldError](../../../../backend/services/release_policy.py#L181)
при сравнении с повторной сборкой из IR. Для отказа достаточно этого одного различия.

Причину отказа на BASE проверил двумя способами.

- В отдельном временном каталоге повторил `await rock_package(root, "missing", rock_room())`.
  Наблюдатель Python 3.12 `sys.monitoring` для PY_START и RAISE зафиксировал
  по одному вызову `rock_package`, `export`, `review` и `_static`. Первое
  исключение возникло в `release_policy.py:182`. Вызовов `_capture`,
  `godot_dispatch.dispatch` и `GodotExportService.export_project` было ноль.
  HTML и ZIP отсутствовали. Транспорт и решения проверки не подменялись.
- Новые кандидаты `rock_room("simple")`, `rock_room()` и `rock_room(density=2)`
  прошли статическую часть проверки (26, 27, 27 файлов). В копии второго
  удалил шейдер. Получил тот же hold на строке 182. В другой копии изменил
  младший бит последнего байта `data/rock.png`. [Сверка байтов текстуры](../../../../backend/services/media_inventory.py#L40)
  привела к hold в `media_inventory.py:174`. Контрольные хеши исходной
  сборки сохранились. Действовала STANDARD_ONLY/1.0/media-1.

Для отдельного повтора H54 подойдёт то же окружение с новым каталогом результатов.

```bash
IR3_ROCK_ARTIFACTS="$PRIVATE/isolated" IR3_SFX_PROVIDER=cpu python -m pytest tests/generation/ir3_materials_live.py::test_rocks -q -s -rs -p no:libtmux
```

[Сохранение отчёта](../../../generation/ir3_materials_live.py#L188) идёт
после каждого открытия. Отказ при сборке четвёртого варианта прерывает
цикл до общих проверок. Поэтому по трём новым записям отдельно проверены
профиль, рендерер, текстура, наличие шейдера, размеры ZIP и все окна H44.
Исходная функция [check_rocks](../../ir3_style_metrics.py#L136) на свежих данных
проходит обе плотности и обе проверки швов, затем останавливается с
`KeyError: 'missing'` на последнем сравнении. Подстановка вместо этого
кадра архива H54 или ручного переключения на UV исказила бы результат.
Сценарий недоступности шейдера во время выполнения остаётся непроверенным.

## От профиля до WebGL

Сверил 13 файлов через `git show <SHA>:<путь>` на
`83c7a61c4d79fc85b7b4c41075a9aa8e85053a36` и BASE, затем проверил
хеши рабочего дерева. В [сравнении](source.csv) совпали десять пар,
включая сцену, оба файла скал, H53, пиксельные проверки, профиль H44,
скрипт наблюдателя и расчёт интервалов. Различия затронули три файла.

- [Сборщик](../../../../backend/services/godot_v3/__init__.py#L890)
  добавил проверку IR и проверку GLB вне кэша. У скал нет GLB.
  Условие добавления `rock.gdshader` осталось прежним.
- [materials.py](../../../../backend/services/godot_v3/materials.py)
  формирует PNG в памяти. При проверке байтов используется та же функция. Размер,
  генератор поля, цвета и формула остались прежними. [Текстура](rock.png)
  128 × 128 побайтно совпала с H54 для всех трёх сборок.
- [ir3_materials_live.py](../../../generation/ir3_materials_live.py#L62)
  изменился на две строки с импортом и вызовом `review`.

В [схеме](../../../../backend/schemas/agent_schemas.py#L882) для скал по
умолчанию выбран simple. Во всём проекте по умолчанию остаётся ink.
При сборке одной и той же сцены для UV и triplanar изменились только
`data/materials_3d.json` и наличие `scripts/modules/rock.gdshader`.
[Загрузчик](../../../../backend/services/godot_v3/rock_3d.gd#L52)
проверяет WebGL 2, доступность текстуры, шейдера и точность high float
от 23 бит. Для triplanar он создаёт ShaderMaterial с тремя выборками
в [мировых координатах](../../../../backend/services/godot_v3/rock.gdshader).
В simple используется StandardMaterial3D с UV на каждой грани.

Индекс каждого PCK прочитан по [формату H52](../../../generation/test_ir3_pck.py#L28)
с фактическим числом записей и проверкой контрольных сумм. В simple
46 записей, в triplanar и double по 47. Только в последних двух найден
`rock.gdshader`, его SHA-256 совпадает с исходником H54.
Во всех трёх одинаковы импортированная текстура .ctex
(`d9281863f95b598fb277e35c65d5d79de8a1a52d5f4dc54a99fdf00be3bfeacb`)
и скомпилированный загрузчик .gdc
(`de36af9e47234bc2ac659dfc80bab2a5ed4a0bbd1a4ba28641b9a3abaa360bb8`).

## Как воспроизвести на стенде

BASE и испытанный код `9aeaddd9a06c3cd99d7965a94ecce50ae965d3f0` включают
[R02 через #159](https://github.com/AsiniV/kotodama-test/pull/159). Дерево BASE
совпало с `8a676f986f165cdbb23d4b5f02e455d2f358c81d`. После аудита `e1612945`
в main добавились только отчёты R01 и R02 и записи HANDOFF. Ветки P02 и
R01–R02 остались в своих рабочих каталогах. В начале открытых PR не было.
Последний найденный в Git полный прогон скал — [H54](../h54/README.md)
в [#147](https://github.com/AsiniV/kotodama-test/pull/147).
[Отчёт P02](https://github.com/AsiniV/kotodama-test/blob/adaa1922bf1cf45912375582c3dc8cfb7ec1823d/tests/live/artifacts/p02/README.md)
относится к H48. Более свежего отчёта о скалах в main нет.

**Стенд.** Fedora 45, ядро 7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395,
32 логических CPU, governor performance. Перед запуском доступны 44 672 из
63 916 MiB RAM, 187 MiB swap и 1,3 TiB на диске. По amdgpu для 0000:c9:00.0
заняты 162 922 496 из 68 719 476 736 байт VRAM при подготовке. Временные
каталоги на диске, umask 077. Python 3.12.16, pytest 8.3.3, Pydantic 2.9.2,
NumPy 1.26.4, Pillow 10.4.0, Playwright 1.66.1, Chromium 161.0.8219.4.
Godot 4.3.stable.official.77dcf97d8 с однопоточным Web-шаблоном.
Для полного таргета также использовались Blender 4.5.18 LTS, Node 22.23.4
и Next.js 15.0.1.

| Файл | SHA-256 |
| --- | --- |
| Godot | `6e100966e49c69a2d4c163673f606eec1bafe54b4c6170eec5a6a2ee50756ddd` |
| web_nothreads_release.zip | `5c54b5db14199571790576408940843b76e3e46884bf6c79d06b369334f512c1` |
| Chromium build 1260 | `845dfc68a3c00704d449ff4073a2ac633603fc02348d841f6130b56bc4e442ee` |

Использован [worker H44](../../../generation/ir3_web_budget.md#private-fedora-worker-used-for-this-profile)
из BASE с отдельным Unix-сокетом, Bubblewrap, Xvfb, программным GL и лимитами
2 CPU, 2 GiB RAM, без swap. Клиенту и Next.js выделили пространство имён
с одним loopback и отдельным Xwayland в headless Gamescope на 1002:1586.
В WebGL 2 проверяется реальный рендерер canvas. Для H33 нужен Next.js на
localhost:3053 в отдельной копии frontend с тем же lock-файлом и свободный
порт 8000 для временного FastAPI. H33 и H53 используют [Blender worker](../../../../scripts/blender_worker_fedora.sh)
с локальным Blender в BLENDER_DIR и установленным Assimp.
Для [H54](../../../generation/ir3_materials_live.py#L255) достаточно Godot,
шаблонов, Playwright и Chromium на PATH. H54 собирает типизированный IR,
вызывает проверку проекта и Web-экспорт, сверяет файлы ZIP и отдаёт их
на loopback из памяти. Запросов к моделям или ComfyUI для этого нет.
В тестах изолированы пути рабочих каталогов и шаблона, для H33 также
используются тестовые учётные записи, БД и состояние оркестратора.

```bash
# Приватный каталог PRIVATE, GODOT_WORKER_SOCKET и BLENDER_DIR заданы на стенде.
umask 077
export GODOT_CORE_PATH="$PWD/godot_core" DRI_PRIME=pci-0000_c9_00_0 IR3_WEB_GPU=8060S
export TMPDIR="$PRIVATE/tmp" WORKSPACE_ROOT="$PRIVATE/ws"
export KOTODAMA_WEB_ARTIFACTS="$PRIVATE/h33" IR3_MATERIAL_ARTIFACTS="$PRIVATE/h53"
export IR3_ROCK_ARTIFACTS="$PRIVATE/h54" KOTODAMA_PROMPT_UI_URL=http://localhost:3053
mkdir -p "$TMPDIR" "$WORKSPACE_ROOT"
/usr/bin/time -v make test-ir3-style-live
```

## Запуски и ограничения

Первый запуск полного таргета начался в 15:32:59 UTC+5. Внешний процесс
завершился с кодом 143 при упаковке double, до получения кода возврата
make. Успели сохраниться обе основные серии с p95 16,67 мс во всех окнах.
SHA-256 первого UV-кадра
`dfe6e4f22637802ba31e2a03897ecacfbc62de5c370cad13c0a6004d34b779fa`,
первого triplanar
`e0a6678dd42e31f4b590cd981d18525e056b256c4d76c546ada94962d4331c00`.
Диагностическое чтение незавершённого архива double дало `BadZipFile`.
Этот запуск исключён из итогового отчёта. Причина SIGTERM не установлена.

Повтор запущен через временную пользовательскую службу в 15:39:10 UTC+5
на том же SHA с отдельными каталогами и новым worker. Параметры, порядок
сцен, таймауты и пороги сохранены. Параллельно работал verify-offline.
H33 прошёл оба сценария, включая отказ при удалении ink после проверки
проекта. H53 прошёл шесть вариантов. В H54 успели отрисоваться simple,
triplanar и double. Пропусков не было. Ниже приведены строки с ошибкой и итогом запуска.

```text
tests/generation/ir3_materials_live.py:214: in rock_package
tests/generation/ir3_materials_live.py:65: in export
E           backend.services.generated_policy.ContentHoldError: STANDARD_ONLY. Генерация остановлена. Уточните сцену или запросите пересмотр.
backend/services/release_policy.py:276: ContentHoldError
1 failed, 3 passed, 35 warnings in 344.47s (0:05:44)
make: *** [Makefile:455: test-ir3-style-live] Ошибка 1
Command exited with non-zero status 2
```

## Offline и пропуски

```bash
mkdir -p "$PRIVATE/otmp" "$PRIVATE/offline"
export TMPDIR="$PRIVATE/otmp" WORKSPACE_ROOT="$PRIVATE/offline"
PYTEST_ADDOPTS=-rs unshare -Urn make test-ir3-style test-ir3-web-budget test-ir3-acceptance
MAKEFLAGS='-j4 --output-sync=target' PYTEST_ADDOPTS=-rs unshare -Urn make verify-offline
```

Первая команда завершилась с кодом 0. Пройдено 53, 16 и 58 тестов
соответственно, пропусков нет. Для [offline H54](../../../test_ir3_triplanar.py)
использованы ответы тестового планировщика и сохранённые в H54 кадры и
тайминги. Среди отрицательных проверок есть неподходящий тип тела, GLB,
триггер, неизвестное качество и пользовательский путь к шейдеру.
Эти тесты не запускают Godot, Chromium или модель.

`make verify-offline` завершился с кодом **0**. Приведены последние четыре строки вывода.

```text
=========================== short test summary info ============================
SKIPPED [1] tests/test_orchestration_persistence.py:529: set KOTODAMA_TEST_POSTGRES_DSN to run against a live Postgres
2710 passed, 1 skipped, 1265 warnings in 296.30s (0:04:56)
Offline verification complete.
```

[Makefile](../../../../Makefile#L281) очищает DSN. Других пропусков нет.
При выборочных повторах `test-player-binding` и `test-web-ui` отфильтрованы
10 и 21 тест соответственно. Полный набор запускался без этих фильтров.
Прошли 11/11 контрактов с имитацией LLM, проверка типов frontend, 49/49
тестов интерфейса и 8/8 проверок указателя. Сохранились предупреждения
FastAPI о повторном operation ID и сообщение React `document is not defined`.

Единственный пропущенный тест выполнен отдельно в одноразовом PostgreSQL
16.2 через приватный Unix-сокет с отключённым TCP и DSN в окружении.
Проверялись два экземпляра оркестратора с тестовыми агентами.
Кластер остановлен. Код 0, `1 passed in 1.02s`.

```bash
unshare -Urn python -m pytest tests/test_orchestration_persistence.py::test_live_postgres_checkpointer_roundtrip -q -rs -p no:libtmux
```
