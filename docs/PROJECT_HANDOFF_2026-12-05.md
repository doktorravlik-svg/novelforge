# NovelForge — Handoff: исправления по локальному прогону и скриншотам

**Дата:** 2026-12-05  
**Репозиторий:** doktorravlik-svg/novelforge  
**Рабочая ветка:** work/novelforge-output-contract-e1-e8  
**Последний code HEAD:** 1180c144e141bc65ee17a32a71e121699245af26  
**Последний branch HEAD после документации:** c3f971dc036f5346709bef1b3522729901b5b216  
**PR:** #3 открыт, base=main, не объединён  
**main:** не изменялся

Этот документ продолжает `PROJECT_HANDOFF_2026-12-04.md`. Перед следующей работой обязательно перечитать текущий HEAD и статус Actions: новые коммиты после этой контрольной точки имеют приоритет.

## 1. Что проверено перед исправлениями

Проверены все 8 JPG в `data/local_test_runs/` (image.jpg и image (1)–(7).jpg), а также `data/local_test_runs/визуальные баги.txt`.

Подтверждённые скриншотами проблемы:
- режимы Editor / Diff / Chapter Timeline визуально не скрывали неактивные секции;
- в Paper/Sepia текст на основных тёмных кнопках терял контраст;
- вкладки Inspector и поля Scene details теснились, длинные подписи и статусы обрезались;
- на короткой высоте окна нижняя часть рабочего пространства могла быть вытеснена;
- Writer создавал Candidate, но редактор оставался пустым, а справа выводился полный JSON;
- Generation instruction находилась выше основного Candidate editor;
- вкладки в центре были на русском при остальном англоязычном интерфейсе;
- счётчик показывал некорректное `1 words`.

Скриншоты — визуальная регрессионная база; не считать их проверкой текущей исправленной версии.

## 2. Что исправлено в коде

### P0 — локальный test runner / Windows cleanup
- `tools/local_test_runner.py`: добавлена `build_child_environment()`; каждому child process добавляется корень репозитория в `PYTHONPATH`, существующие значения сохраняются.
- `tests/test_local_test_runner.py`: добавлен тест формирования child environment.
- `tests/test_sillytavern_worker.py`: SQLite test connections теперь явно commit/close; stdin/stdout/stderr subprocess закрываются; worker завершается с timeout/terminate fallback.
- `sillytavern-server-plugin/worker.py` уже закрывал Adapter в `finally`; production worker для устранения Windows file lock не пришлось менять.
- Прежний `KeyError: persist_state`: в текущем `behavioral_scenarios.json` B01 уже содержит `persist_state: true`, B02 — `false`. `tests/test_behavioral_runner_contract.py` прошёл CI; старый сбой не воспроизводится на актуальном HEAD.

### P1 — Writer Candidate workflow
- `novelforge_runtime/web/modules/editor.js`: экспортирован безопасный `openDraft(uid)`, который выбирает Candidate, загружает текст в редактор и обновляет word count.
- `novelforge_runtime/web/modules/agents.js`: после Writer Candidate автоматически загружается и открывается в Editor; результат отображается компактной карточкой с превью; технический JSON находится в свёрнутом блоке; есть явная кнопка повторного открытия.
- `novelforge_runtime/web/app.js`: Agent feature получает callbacks `openDraft` и `showEditor`.
- Writer prompt в `novelforge_runtime/agent_roles.py` теперь прямо требует писать прозу и делать разумные обратимые предположения при недостатке деталей. Не задавать список предпочтений/уточнений вместо черновика; спрашивать только если без недостающего факта невозможно написать канон-согласованный текст.
- `tests/test_agent_roles.py`: проверяет, что Writer получает эту инструкцию и исходный запрос автора.

### P1 — UI / CSS
- `novelforge_runtime/web/style.css`: глобальное правило `[hidden]{display:none!important}` устраняет конфликт атрибута hidden с `.stack{display:grid}`; неактивные Editor/Diff/Timeline теперь действительно скрываются.
- Основные кнопки и активные вкладки имеют контрастный белый текст на тёмном фоне во всех темах.
- Inspector tabs не переносятся, длинные значения переносятся; формы Scene details — одна колонка.
- Inspector default width увеличена до 360px (`modules/state.js`, splitter в HTML).
- Статусы Writer и длинные имена моделей защищены от горизонтального обрезания.
- Для коротких окон добавлено ограничение высоты рабочего пространства; внутренние панели сохраняют прокрутку.
- `index.html`: Candidate editor расположен выше Generation controls; вкладки переименованы в Editor / Diff / Chapter Timeline.
- `app.js`: исправлено склонение word/words.
- `tests/test_authoring_ui_js.py`: добавлены регрессионные проверки скрытия секций, контраста, порядка Editor/Generation, Writer auto-open, компактной карточки и Inspector width.

## 3. CI — подтверждённые результаты

- Push CI run **#1538 / 47500210626** на code HEAD `7b257d76deadee00284325376dfe5ab6518b0fce` — **SUCCESS**. Все шаги, включая Writer roles, local test runner, UI syntax/API, behavioral contract, SillyTavern worker, complete regression, compatibility и contract smoke, завершились успешно.
- PR CI run **#1524 / 47499979204** на более раннем промежуточном HEAD — **SUCCESS**.
- Push CI run **#1540 / 47500276879** на `1180c144e141bc65ee17a32a71e121699245af26` — **SUCCESS**. Все compile, unit/integration, UI/API, behavioral, worker, full regression, compatibility и contract smoke шаги прошли.
- После проверки добавлены handoff и README status; документационный HEAD: `c3f971dc036f5346709bef1b3522729901b5b216`. Push CI #1544 / 47500330533 на этом документационном HEAD запущен; проверить итог при следующем входе.

CI проверяет код на GitHub runner. Он не заменяет Windows локальный прогон, визуальную проверку браузера или live generation на KoboldCpp 1.126.

## 4. Что ещё не проверено локально

После получения этих изменений на Windows нужно выполнить:
1. `python tools/local_test_runner.py --suite full --skip-ui-server-check` (сначала без live generation).
2. Запустить UI и проверить три темы Obsidian / Paper / Sepia.
3. Проверить Editor / Diff / Chapter Timeline: видна ровно одна секция.
4. Проверить Writer: Candidate появляется в редакторе; Accepted Manuscript не меняется; технический JSON закрыт по умолчанию.
5. Проверить разные высоты окна и ресайз всех трёх панелей.
6. Выполнить live generation с KoboldCpp 1.126, cancel/retry и manual M10–M31 на disposable branch/database.
7. Зафиксировать фактическую версию KoboldCpp через `GET /api/extra/version` в diagnostics/report — текущий тестовый отчёт ещё не доказывает, что live run использовал именно 1.126.

Не отмечать локальные/ручные проверки как пройденные до фактического прогона пользователя.

## 5. Следующие задачи

1. Проверить завершение CI #1540.
2. Провести новый локальный Windows regression run; сравнить с предыдущим `local-test-20261205-085833`.
3. Визуально перепроверить все три темы и short viewport; сохранить новые скриншоты только как новый regression snapshot.
4. Продолжить исправления manual M10–M31: Context Preview, Profiles, Diff/Accept/Reject, Markdown preview, Backup/Restore, Agent Reports.
5. Добавить фиксацию KoboldCpp version/capabilities в health/diagnostics/report.
6. Обновить handoff по фактическим результатам Windows/KoboldCpp прогона.

## 6. Ограничения Git

Работать только в `work/novelforge-output-contract-e1-e8` и PR #3. Не изменять `main`, не merge PR без отдельного явного разрешения.
