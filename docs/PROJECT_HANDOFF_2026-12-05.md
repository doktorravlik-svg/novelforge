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


---

## 2026-12-05 continuation — navigation, Runtime Profiles and provider verification

**Code HEAD before this handoff update:** `af24896a13b857a27fe28781acdc66e8971ddcfb`

### Completed in this continuation

1. **Navigation race protection**
   - Shared `navigationEpoch` invalidates asynchronous work when the branch/target changes, including A → B → A sequences.
   - Branch and target selection use a latest-intent-wins check after awaiting cancellation, so a slow cancellation from an earlier click cannot overwrite the user's newer selection.
   - Continuity index and Chapter Board responses are discarded if their navigation snapshot is stale.
   - Regression assertions cover epoch invalidation and out-of-order navigation.

2. **KoboldCpp version and capability detection**
   - `KoboldCPPClient.version_info()` reads `GET /api/extra/version`, caches the sanitized result briefly, and reports only allowlisted version/capability fields.
   - The health API exposes `provider.version_info`; the UI connection line shows the detected KoboldCpp version.
   - `provider_version_detected` diagnostics contain only provider, version and enabled capability names.
   - The local test runner health check now adds `provider_version` and `provider_capabilities` to its report and sanitized diagnostics export.
   - Failure to read the optional version endpoint is non-fatal; provider health remains separate from version discovery.

3. **Actual model-response probe**
   - Added `POST /api/provider/test` and the Authoring Desk **Test model response** control.
   - It sends a minimal one-token inference request and verifies non-empty model output. It does not create a Candidate, change the Accepted Manuscript, or mutate Canon.
   - Probe lifecycle metadata is logged without prompt or response text.
   - M03/M04 manual instructions now distinguish API/model listing from a real inference response and explain which diagnostic events to inspect.

4. **Runtime Profile selection**
   - Added a Runtime Profile selector loaded from `GET /api/profiles`; selected profile persists in workspace preferences.
   - The selected profile is passed per request to direct Writer generation, Writer Agent Role, review Agent Roles and Pipeline.
   - Runtime generation merges the request override into a local profile copy; it does not mutate the shared Runtime profile, so concurrent requests cannot leak sampling settings into each other.
   - Custom validated profile fields are accepted consistently by Runtime and Agent Roles.
   - Tests cover per-request profile isolation, Writer pass-through, API validation, UI preference persistence and loaded profile listing.

5. **Lightweight UI module audit**
   - Added `docs/UI_MODULE_AUDIT_2026-12-05.md`.
   - No new runtime UI library was added. Marked + DOMPurify remain the local Markdown stack; Fuse.js is the best deferred candidate if fuzzy search becomes measurably useful. Tom Select is deferred until selectors become large enough. Hotkeys.js, floatype.js, Tribute.js, Split.js and jsdiff duplicate existing features or add unnecessary event/style complexity.

### CI verification

- Push CI **#1625 / 47502198022** — **SUCCESS** on code HEAD `af24896a13b857a27fe28781acdc66e8971ddcfb`.
- PR CI **#1626 / 47502201877** — **SUCCESS** on the same HEAD.
- The run includes Python compilation, provider/KoboldCpp compatibility, Agent Roles, profile tests, SSE/cancellation, backup/restore, Markdown DOM/XSS, local test runner/diagnostics export, UI JavaScript/API, complete regression, compatibility and contract smoke checks.

### Manual status after code changes

- M03 now has an actual inference probe; still needs a Windows/KoboldCpp 1.126 run.
- M12 Runtime Profile selection is implemented in code; switching profiles and checking actual sampling behavior remains a local manual test.
- M24 Preview/Plain text controls are present for both ephemeral and saved Agent Reports; repeat the original manual test on the current UI before marking it passed.
- M26 hostile Markdown content is covered by CI DOM/XSS tests; still inspect the browser UI locally.
- M10/M11/M13–M18/M21/M25/M29–M31 remain local/manual verification items. The previous manual report is historical evidence, not a result for this new HEAD.

### Next local Windows/KoboldCpp pass

1. Pull the branch and start KoboldCpp 1.126 plus NovelForge.
2. Confirm the UI shows the detected version; click **Test model response** and confirm a non-empty response without a Candidate or manuscript mutation.
3. Switch among stable/balanced/creative/precise profiles; run Writer, a review role and a Pipeline on a disposable branch; confirm each request uses the selected sampling values.
4. Rapidly switch branch/target during a running role or generation (M10); verify the last selection remains active and no old result attaches to another target.
5. Recheck Context Preview, Candidate creation/Diff/Accept/Reject/revision ancestry, cancel/retry, Markdown Preview/layout, Canon Proposal lifecycle, Backup/Restore and Agent Report history/export.
6. Run `python tools/local_test_runner.py --suite full`; then run live generation only against a disposable database. Confirm the report includes the actual KoboldCpp version and capability snapshot.
7. Capture new screenshots for Obsidian, Paper and Sepia at normal and short viewport heights. Do not reuse the old screenshots as evidence for the new UI.

### AutumnNote Plus integration (2026-12-05)

**Редактор:** AutumnNote Plus v4.3.1 (MIT, 0 deps, vanilla JS WYSIWYG).
- Файлы: `vendor/autumnnote.umd.js` (336 KB), `vendor/autumnnote.css` (81 KB), `vendor/uk.umd.js` (13 KB, украинский locale).
- `<textarea id="editor">` заменён на `<div id="editor" class="autumnnote-editor">`.
- `initEditor()` создаёт экземпляр с `bubbleToolbar:true`, `codeHighlight:false` (без CDN Prism).
- `getEditorContent()` / `setEditorContent()` — обёртки над `getMarkdown()` / `setMarkdown()`, чтобы WYSIWYG не менял Markdown-контракт Adapter.

**Sheet style customizer** — панель настройки внешнего вида листа (кнопка `Aa Sheet style` в заголовке Candidate editor).
- 5 параметров: фон листа (theme/sepia/paper/slate/oled), шрифт (serif/sans/mono), кегль (13–24px), интервал (1.5/1.75/2.0), ширина текста (680px/860px/100%).
- Сохраняется в `localStorage["nf_editor_style"]`.
- Цвета применяются через `editorInstance.updateOptions({ themeVars: { bg, text, "bg-toolbar", "statusbar-bg", "line-height" } })` — официальный API AutumnNote, без `!important`.
- Типографика применяется через CSS-переменные `--ed-font/size/line/max-w` (через `root.setProperty()`).

**CSP:** `style-src 'self' 'unsafe-inline'` — разрешает `root.setProperty()` для CSS-переменных. `script-src 'self'` остаётся строгим.

**Исправленные баги:**
- `cli.py:232,296` — `\\r` → `\r` (carriage return в streaming callback).
- `koboldcpp_client.py` — `cancel()` прерывает реальный urllib socket read через `settimeout(0.5)` + `shutdown(SHUT_RD)`; владеющий запросом поток закрывает HTTPResponse в `finally`. Для socketless test/custom response оставлен fallback `close()`.
- `behavioral_scenarios.json` — добавлены `task` и `persist_state` в B01/B02.
- `test_sillytavern_worker.py` — retry cleanup для Windows SQLite file lock.
- `app.js:13` — `.join("\\n")` → `.join("\n")` (real newline в diagnostics).
- `agents.js:295` — `.split(/\\r?\\n/)` → `.split(/\r?\n/)` (CR/LF в preview).
- Глобальное правило кнопок: `button:not(.secondary):not(.danger):not(.an-btn):not([role="tab"]){color:#fff}` — исключает кнопки редактора и вкладки.
- SVG-иконки AutumnNote: `color`, `fill`, `stroke` — все три переопределены для любой темы.

### Git boundary

PR #3 remains open against `main`. Work only on `work/novelforge-output-contract-e1-e8`; do not modify `main` or merge the PR without explicit permission.


---

## 2026-12-05 — аудит нового local_test_runs, скриншотов и синхронизации ветки

**HEAD перед этой записью:** `d85809e206631330e5d002c2f8b280673cb0faac`

### Новые изменения, пришедшие в рабочую ветку

После предыдущего успешного CI пользователь синхронизировал четыре коммита:
- `71248ee9` — AutumnNote Plus 4.3.1 WYSIWYG, Sheet Style Customizer, украинская локаль, обновления CSP/SSE и документации.
- `658ab160` — обновление vendor-manifest и поведенческих сценариев.
- `71fd6b52` — загрузка новых local_test_runs артефактов.
- `493d453f` — промежуточная синхронизация локальных изменений.

AutumnNote остаётся локальным vanilla JS-пакетом без CDN и без тяжёлого сборщика. Важная проверка интеграции: сохранение/загрузка Candidate должно использовать Markdown API редактора, а не HTML API. Исправлено на `getMarkdown()` / `setMarkdown()`; добавлен UI contract test. Иначе существующий Markdown Candidate мог бы незаметно превратиться в HTML при редактировании/сохранении.

### Разбор нового `data/local_test_runs/report.json`

- Создан: `2026-12-05T17:02:26Z`; Windows 11, Python 3.14.5, provider id `koboldcpp`.
- 34 passed, 1 failed, 2 skipped; итог `failed`.
- Все обычные Python/Adapter/Runtime/Agent Roles/Backup/Restore/Profiles/Behavioral/Compatibility/Contract/UI syntax checks прошли.
- Единственный fail: `Live provider streaming generation + Candidate SQLite read-back`, стадия `provider_health`, причина — KoboldCpp `/models` endpoint был недоступен/не прошёл health. Это не дошло до стадии live generation или Candidate read-back.
- Skipped: DOM/XSS локально (jsdom установлен только в CI), health локального UI (сервер не был доступен).
- Все 31 ручных кейса остались `not_run`.

### Разбор `runtime_diagnostics_sanitized.jsonl`

- В файле 27 событий, последнее — `2026-12-05T07:42:32Z`; report создан в 17:02:26Z. Эти два артефакта не относятся к одному временному окну: diagnostics отстаёт примерно на 9 часов 20 минут и не подтверждает причину текущего provider health fail.
- Содержимое не включает prompts/response text. Endpoint приведён к host+port loopback; model id и request UID присутствуют.
- В старых событиях есть `/api/branches` HTTP 400 / `ValueError` и соответствующая UI ошибка в 07:26:34Z. Без исходного исключения точная причина не установлена; не приписывать её текущему HEAD.
- В той же старой сессии generation прошла: SSE completed примерно за 8.3 s, Candidate persisted. Это подтверждает только тот отдельный старый запуск, а не тест в 17:02Z.
- Нет `provider_version_detected` и `provider_probe_completed`; версия KoboldCpp 1.126 этим набором файлов не подтверждена.

### Проверка восьми скриншотов

Скриншоты показывают Obsidian/Paper/Sepia и состояния Editor, Candidate Diff, Chapter Timeline и Agents. Несколько изображений показывают прежний порядок Generation над Candidate editor и прежний вывод результата агента. Текущий HTML/JS на HEAD уже содержит Editor перед Generation, автоматическое открытие созданного Candidate и компактную карточку с закрытым по умолчанию Technical details. Поэтому изображения, вероятно, сняты из уже запущенного старого процесса/закешированной страницы. Не считать их подтверждением текущего UI: после обновления файлов нужно перезапустить NovelForge и сделать hard reload браузера (Ctrl+F5), затем снять новые скриншоты.

### Editor locale

- Добавлен выбор языка toolbar AutumnNote: English / Українська.
- `uk.umd.js` загружается до `app.js`; при выборе украинского языка регистрируется `AutumnNote.registerLocale("uk", window.AutumnNoteLocale_uk)` и в editor options передаётся `lang: "uk"`.
- Язык сохраняется вместе с Sheet Style Customizer в `localStorage["nf_editor_style"]`; по умолчанию English, чтобы не создавать смешанный язык интерфейса без выбора автора.
- Contract test проверяет порядок загрузки locale bundle, регистрацию и применение языка.

### Исправления после аудита

1. **SSE cancellation race:** `cancel()` больше не вызывает `response.close()` из потока отмены. Он выставляет cancel event и прерывает socket read через timeout/shutdown. Response закрывает владеющий запросом поток в `finally`. Это исправляет CI ошибку `AttributeError: 'NoneType' object has no attribute 'close'` без ослабления теста.
2. **Vendor integrity across OS:** AutumnNote JS/CSS в Windows checkout имели CRLF, а CI Linux видел LF; старые manifest hashes были platform-dependent. Добавлен `.gitattributes` с `eol=lf` для двух assets и обновлены SHA-256/size для canonical LF bytes. Добавлен тест этих правил.
3. **Markdown round-trip:** WYSIWYG Editor использует `getMarkdown()` / `setMarkdown()`, не HTML API.
4. **Stale diagnostics detection:** `export_diagnostics()` теперь добавляет latest event timestamp, `fresh_for_run` и age seconds к report metadata. Добавлен regression test на диагностику, старше начала текущего прогона.

### CI на HEAD `d85809e2`

- Push CI #1649 / run `47547003165` — SUCCESS.
- PR CI #1650 / run `47547004702` — SUCCESS.
- Предшествующие падения #1633/#1634 были из-за гонки SSE response close; #1635/#1636 — из-за manifest hash/size при разных line endings; #1647/#1648 — из-за неверного newline в новом тестовом JSONL fixture. Все три причины исправлены, тесты оставлены строгими.

### Следующий локальный прогон

1. Обновить ветку `work/novelforge-output-contract-e1-e8`, перезапустить NovelForge и сделать Ctrl+F5.
2. Запустить KoboldCpp 1.126; проверить отображение версии и кнопку Test model response.
3. Выполнить `python tools/local_test_runner.py --suite full --live-generation`. Проверить, что `diagnostics_export.fresh_for_run == true`, версия и capability snapshot присутствуют, live Candidate сохраняется в disposable DB.
4. Повторить Writer на коротком запросе вроде «локация леса»: режим Novel уже задан, модель должна выбрать разумные детали и написать прозу, а не задавать setup-вопросы. Core prompt уже содержит явное правило не блокировать сцену из-за отсутствующих имён/места.
5. Повторить M07–M31, особенно M10 navigation race, M12 Runtime Profiles, Candidate auto-open, Diff/Accept/Reject, cancel/retry, Markdown Preview, Canon Proposal, Backup/Restore и Agent Reports.
6. Снять новые скриншоты Obsidian/Paper/Sepia после hard reload и приложить к новому run folder, а не заменять исторические файлы.

### Git boundary

PR #3 остаётся open против `main`. Все изменения — только в `work/novelforge-output-contract-e1-e8`; `main` не менялся, PR не объединять без явного разрешения.


---

## 2026-12-05 continuation — fresh Windows run 19:42 and regression fixes

**Analyzed run:** `data/local_test_runs/local-test-20261205-194250/`  
**Report time:** 2026-12-05T17:42:50Z  
**Environment:** Windows 11, Python 3.14.5, KoboldCpp 1.126.

### Results

- Automated: **31 passed / 5 failed / 1 skipped**.
- Manual: **24 passed / 7 failed**.
- KoboldCpp health passed; version **1.126** and capabilities `llm=true, jinja=true` were detected.
- The model-response probe passed (non-empty response, 95 ms).
- A real Writer run completed in 11.7 s and emitted `runtime_candidate_persisted`. This is evidence of a successful separate Writer request, but the dedicated disposable-DB live smoke still failed before SQLite read-back.

### Automated failures and diagnosis

1. **Vendor integrity / Local test runner self-tests / Standalone UI API**
   - Local report found AutumnNote JS size **336684** vs manifest canonical **336115** (569-byte difference consistent with CRLF expansion).
   - The local self-test also reported `.gitattributes` missing from `E:\\novel\\novelforge`, while the PR branch contains the required LF rules.
   - This is evidence that the tested Windows working copy did not contain the expected checkout attributes/assets; do not weaken SHA-256 verification or accept both variants. The next report now records Git source revision and working-tree cleanliness so a stale/mixed checkout can be identified.
2. **SSE cancellation**
   - Windows socket-level test showed `cancel()` did not wake the blocked SSE reader within 2 seconds.
   - Changed socket interruption from `SHUT_RD` to `SHUT_RDWR`; the request-owning thread still owns and closes the HTTPResponse in `finally`.
   - Must be confirmed by the next Windows run and CI.
3. **Live generation smoke**
   - The failure was `ModuleNotFoundError` after the CLI health/init steps, at the in-process Adapter read-back import.
   - Root cause: when launched as `tools/local_test_runner.py`, `sys.path[0]` may be `tools/` rather than the repository root on Windows.
   - The smoke now inserts the resolved repository root into `sys.path` immediately before importing `novelforge_adapter.Adapter`. It still reads back through a fresh Adapter instance and disposable SQLite database.
4. **One skipped check**
   - Markdown DOM/XSS test skipped locally because `jsdom` is CI-only. Do not install dependencies or weaken CSP just to make the local runner pass.

### Manual failures / follow-up

- **M16:** Candidate Diff modes and selection isolation.
- **M17:** Accept/reject lifecycle and exactly-once manuscript version changes.
- **M18:** Manual immutable revision ancestry after restart.
- **M24–M25:** Saved/unsaved Agent Report Markdown preview toggle and narrow/long-content layout.
- **M30:** Backup manifest/hash and restore round-trip into a separate DB.
- **M31:** Agent Report history, comparison, copy/export and persistence after restart.
- **M15 note:** The case is marked passed, but the note reports that keyboard shortcuts reload the entire window and reset state. Treat M15 as **not accepted** until this contradiction is resolved; investigate Ctrl/Cmd+S, Ctrl/Cmd+K and Ctrl/Cmd+Enter, prevent browser defaults only for handled shortcuts, and ensure shortcut actions do not submit/reload the page.
- Manual results are user-entered evidence, not CI verification. Keep these cases open until the exact failing behavior is reproduced and fixed.

### Changes made after the run

- `novelforge_runtime/koboldcpp_client.py`: Windows cancellation now shuts down both socket directions without closing the response from the cancelling thread.
- `tools/local_test_runner.py`: live smoke explicitly adds the repository root before Adapter import; report environment includes `source_revision` and `working_tree_clean`.
- `tests/test_local_test_runner.py`: added coverage for source snapshot metadata.
- Commits:
  - `0f8bf726` — Windows SSE socket interruption.
  - `e768ba5a` — live smoke import path and source metadata.
  - `ffa0b394` — source metadata test.

### Verification status and next actions

- The previous PR CI #1661 on the earlier HEAD completed **SUCCESS**.
- No PR workflow run was yet visible for the new HEAD `ffa0b394593f5af3bbd422dcd480530073023231` at the time of this entry. Do not mark these new changes CI-verified yet.
- Next: wait/check CI for the new HEAD; if it passes, ask for a fresh Windows run from the updated branch. The new report must contain `environment.source_revision` and `environment.working_tree_clean`.
- Re-run `python tools/local_test_runner.py --suite full --live-generation` with the current branch checkout and verify: vendor integrity, SSE cancellation, live generation, exactly one Candidate read-back, and unchanged accepted-manuscript state.
- Then reproduce and fix M15–M18, M24–M25, M30–M31; capture new screenshots after a full restart and Ctrl+F5.

### Git boundary

PR #3 remains open against `main`. Continue only on `work/novelforge-output-contract-e1-e8`; do not modify `main` or merge the PR without explicit permission.


---

## 2026-12-05 continuation — keyboard safety and stale Agent Report response guards

### Changes

- Added \`novelforge_runtime/web/modules/shortcuts.js\` and routed the global keydown listener through \`handleWorkspaceShortcut\`.
- Ctrl/Cmd+S prevents the browser's native Save Page action and invokes the existing explicit Candidate-save action.
- Ctrl/Cmd+K opens the command palette and prevents the browser default.
- Ctrl/Cmd+Enter is now deliberately scoped to the Writer instruction field (\`#prompt\`). It no longer starts Writer generation while the author is typing in Agent prompts, notes, metadata or other controls.
- Repeated key events and IME composition events are ignored to avoid duplicate/unintended actions.
- Escape closes the command palette only while it is open.
- Added \`tests/test_workspace_shortcuts.py\` for behavioral shortcut routing; added the shortcut module to the standalone UI syntax/static contract test.
- \`novelforge_runtime/web/modules/agents.js\`: Agent Report list/open/compare responses now check both branch identity and \`navigationEpoch\`. A late response cannot overwrite a newer navigation state, including a quick switch away and back to the same branch.

### Verification

- Previous complete PR CI #1696 passed on \`6cc82f904a18a04a3a9a4b9cf2a6b983554866a7\`.
- New CI runs are in progress for \`b4da35be3465bffd1cec0dab0c3ff44603194e29\`:
  - Push #1707: https://github.com/doktorravlik-svg/novelforge/actions/runs/47553391772
  - PR #1708: https://github.com/doktorravlik-svg/novelforge/actions/runs/47553397696
- Do not mark the new shortcut or report-race changes verified until these runs finish.
- Windows/KoboldCpp 1.126 local confirmation is still required. No new local run has been performed by the assistant.

### Next regression-test additions

Prioritize behavior-driven tests rather than brittle source-string counts:
1. Candidate save / open / accept / reject lifecycle and exactly-once manuscript version increment.
2. Revision ancestry persistence across process restart and branch isolation.
3. Agent Report preview/plain toggle for unsaved and saved reports; long Markdown layout and hostile links/HTML.
4. Agent Report load/open/compare race across branch changes and navigation epoch changes.
5. Backup/restore integrity, manifest mismatch, and restore isolation into a separate database.
6. Writer/Agent/Pipeline cancellation and retry, including stale response suppression.
7. Browser UI smoke with real DOM interactions for keyboard shortcuts, Candidate selection, Diff controls, and report actions. Keep jsdom/DOM tests in CI; local Windows runner may skip them when dependencies are not installed.

### Git boundary

Continue only on \`work/novelforge-output-contract-e1-e8\`. PR #3 remains open against \`main\`; do not modify \`main\` or merge without explicit permission.


---

## 2026-12-05 continuation — CI confirmation and Windows 1.126 report triage

### CI on `d2720ce3e5a389be00347c3917fa3611067904f3`

- Push CI #1717: SUCCESS — https://github.com/doktorravlik-svg/novelforge/actions/runs/47553580598
- PR CI #1718: SUCCESS — https://github.com/doktorravlik-svg/novelforge/actions/runs/47553586988
- PR #3 remains open against `main`; no merge.

### Newly reviewed local run

Reviewed `data/local_test_runs/local-test-20261205-194250/report.json`:
- Windows 11, Python 3.14.5, KoboldCpp 1.126 detected.
- Provider health, model-response probe, UI health, streaming Writer generation and manual cancellation/retry were reported successful.
- Automated summary: 31 passed, 5 failed, 1 skipped. Manual summary: 24 passed, 7 failed.
- Diagnostics export is fresh for the run (52 valid events, zero malformed lines).

### Failure classification

1. **Vendor integrity / UI asset size / local runner self-test** are the same checkout-integrity issue: the tested path `E:\\novel\\novelforge` did not contain the branch's `.gitattributes` rules and served AutumnNote JS with CRLF-expanded size (336684 instead of canonical 336115). The current branch does contain the LF rules and canonical manifest. Do not relax hashes or accept both line-ending variants. The local report also lacks the newer source revision / working-tree metadata, which is further evidence that this run used an older or mixed working copy.
2. **SSE cancellation unit test** still failed on Windows: `shutdown(SHUT_RDWR)` alone did not release a blocked urllib buffered read. The cancellation path has now been changed to shutdown and close the underlying socket (without concurrently closing the HTTPResponse object); the request-owning thread retains responsibility for closing the response in `finally`. This needs fresh CI and Windows confirmation.
3. **Live Candidate SQLite read-back** reported only `ModuleNotFoundError`. The local report was generated without the newer source snapshot metadata, so first repeat from a clean update of the branch. If it recurs, improve the report with the missing module name and inspect the updated traceback locally; do not infer the missing module from this abbreviated report.
4. **Markdown DOM/XSS** was skipped locally because jsdom is CI-only; this is expected and is not a failure.

### Manual failures still open

- M16 Candidate Diff modes/selection.
- M17 Candidate accept/reject lifecycle.
- M18 immutable revision ancestry after restart.
- M24–M25 Agent Report Preview toggle and long/narrow layout.
- M30 backup/restore round-trip into a separate DB.
- M31 Agent Report history/compare/copy/export persistence.
- M15 has contradictory evidence: marked passed, but note says key presses reload the window and reset state. Treat keyboard behavior as unaccepted until reproduced after updating to the shortcut-handler commit and doing a hard reload.

### New change after CI #1718

- Commit `7f606468036d6c54c2a84219f00d7bda7a9e51df`: Windows SSE cancellation now closes the underlying socket after attempting shutdown, while leaving HTTPResponse closure to the request thread.
- CI for this new commit must finish before this change is called verified.

### Next actions

1. Verify Push and PR CI for `7f606468...`; fix any failures.
2. Ask for a fresh Windows run only after the branch update is confirmed. Verify `environment.source_revision` equals the checked-out HEAD and `working_tree_clean` is true; verify canonical vendor size/hash.
3. Re-run the live generation smoke and check Candidate SQLite read-back in the disposable DB.
4. Reproduce M16–M18, M24–M25, M30–M31 with current UI; implement behavioral tests for any confirmed defect before changing behavior.
5. Keep PR #3 open and `main` untouched; no merge without explicit permission.


### Verification update — commit `a3eca8a208bf88f7a0489b6e226edf561194e3ab`

- Push CI #1721: SUCCESS — https://github.com/doktorravlik-svg/novelforge/actions/runs/47556803992
- PR CI #1722: SUCCESS — https://github.com/doktorravlik-svg/novelforge/actions/runs/47556809379
- The Windows socket teardown change is therefore CI-verified on the hosted runner. This does **not** replace the required Windows 11 / KoboldCpp 1.126 socket cancellation run.


---

### UI / i18n update — commits through `602bc5e` (2026-12-08)

**i18n system (completed)**
- Full EN/RU localization across `app.js`, `navigator.js`, `editor.js`, `agents.js`, `dom.js`, `entities.js`, `index.html`
- `modules/i18n.js`: auto-discovery from `/api/locales`, ICU plural parser (brace-balanced), `Intl.DisplayNames` labels, localStorage restore, async `setLang()`, `applyStatic()`
- Backend: `_discover_locales()` scans `locales/*.json`, `GET /api/locales` returns `{code, label}` from `_meta.label`
- Ukrainian locale (`uk.json`) added; Russian editor locale (`ru.umd.js`) loaded and registered. All three locales are now at exact key parity — 573 keys each (see locale sync follow-up below; +3 keys incl. `editor.sheetStyle.langDeferred` added 2026-12-09 → 576, + `common.openScene` → 577, − duplicate `app.enterCharacterUid` − dead `agents.roles.run.selectSource` → 576)
- Universal browser language auto-detection in `init()` (any locale present in `/locales/`)
- `setLang()` validates success and reverts select on failure

**UI fixes**
- `setInspectorTab`: added `"generate"` tab
- Scoped global `document.querySelectorAll` to containers in `editor.js` (`$("drafts")`) and `navigator.js` (`$("hierarchy")`, `$("documents")`)
- `sceneExtras` hidden class removed in `loadDetails()`
- `branchSelector` session restore fixed (no longer depends on DOM select element)
- `pipelinePreset` options fixed (removed `data-i18n-attr="title"`, added visible text)
- `style.css` inspector-tabs grid: `repeat(4)` → `repeat(5)`
- `Ru.umd.js` → `ru.umd.js` rename, added to static whitelist + test coverage

**Diff / Timeline improvements**
- `setWritingView("diff")` triggers compare automatically
- `compareA`/`compareB` onchange handlers added
- Placeholder text when <2 candidates; auto-compare when ≥2
- `renderCandidateDiff` guards for missing `window.NovelForgeDiff`
- `loadChapterBoard`: non-fatal editorial-review failure; error message for missing `chapter_uid`
- Timeline view restored on session restore via `loadChapterBoard()` in `loadUIPrefs()`

**Editor locale**
- `ru.umd.js` (lowercase) loaded in `index.html`, registered in `initEditor()` for Russian
- `cfgEditorLang` select includes ru/uk/en options
- `initEditorStyleCustomizer` ternary fixed to support ru

**Verification**
- 324 tests pass (`python -m unittest discover -s tests -p "test_*.py"`)
- JS syntax validated (`tests/test_authoring_ui_js.py`)
- All static assets whitelisted and covered by `test_standalone_web.py`
- Branch: `work/novelforge-output-contract-e1-e8`, PR #3 open against `main`

**Locale sync follow-up (2026-12-08)**
- Key counts before the fix were en/ru = 569, uk = 564. `uk.json` was missing 5 keys present in en/ru: `canon.reviewReason`, `editor.unsaved`, `editor.needTwoVersions`, `editor.diffUnavailable`, `editor.unsavedChangesWarning` — all added (Ukrainian translations, `{count}` placeholder preserved).
- Untranslated leftovers fixed in `ru.json`: `app.agentRoleStatus.cleared`, `agents.roles.run.selectSource`, `commands.open`, `forms.cancellationRequested`; typo `inspector.scene.details.beats.placeholder` («этомбите» → «этом бите»).
- Russian leftovers / machine-translation errors fixed in `uk.json`: «Загрузка…» → «Завантаження…» (6 keys), «kandidatів» → «кандидатів», «контекstu» → «контексту», «запусту» → «запуску», «Здобутися пропозицію»/«Вигадати» → «Схвалити пропозицію»/«Відхилити», «Конвейер*» → «Конвеєр*» throughout, «Скасування запитувано» → «Запит на скасування надіслано».
- New keys added to all three locales and wired into code (previously hard-coded in `modules/agents.js`): `agents.openReport`, `agents.readOnlyComparison`, `agents.notAccepted`, `agents.noStateChanged`.
- `common.error` already existed in all locales without a colon («Error»/«Ошибка»/«Помилка»), so the label values are unchanged; `modules/canon.js` now appends `": "` itself (stripping any trailing colon/whitespace first), fixing the glued «ОшибкаInvalid server response» output.
- Key counts after the fix: en = ru = uk = 573 (exact key-set parity, verified by flattening all three JSONs).
- Verification: `python tests/test_ui_i18n.py` — 5/5 OK; `node --check` on `modules/agents.js` and `modules/canon.js` — OK.


---

## 2026-12-09 — latest repository sync and responsive UI/date fixes

### Repository state reviewed

- PR #3 remains open, base `main`, not merged.
- Reviewed current PR head before edits: `7f6ee9ad99f8095ba1d553c70ae9d59f2304c165`.
- CI at that head: Push #2003 SUCCESS and PR #2004 SUCCESS.
- Current source files are `novelforge_runtime/web/index.html` and `novelforge_runtime/web/style.css`; the user-facing names `index_2.html` / `style_2.css` are not the active paths in this repository.

### Confirmed causes

1. Writing toolbar overflow: the central writing pane and workspace controls had no sufficiently defensive width constraints at narrow pane sizes.
2. Revision parent label: `.revision-row{flex-wrap:nowrap}` plus `white-space:nowrap` on `.parent-as-helper` prevented the helper from wrapping.
3. AutumnNote toolbar: the app override explicitly set `flex-wrap:nowrap; max-height:44px; overflow-x:auto`, defeating upstream wrapping and squeezing its selects. The vendor CSS itself allows wrapping; do not patch vendor files for this app-level override.
4. Scene save buttons: `.scene-save-row .field-grow` only had `min-width:0`; the three buttons were not laid out as a wrapping flex group.
5. Freeform date: Adapter `now_ts()` returns Unix seconds (`int(time.time())`), but browser `Date(number)` expects milliseconds. Thus a valid 2025 timestamp is interpreted as a date in January 1970 (e.g. seconds as milliseconds). Legacy zero is an unset sentinel and should display no date.

### Fixes committed to the working branch

- `6c99358`: responsive CSS for central toolbar controls, AutumnNote wrapping and surface styling, revision parent label, and Scene & Canon save-action wrapping.
- `c647805`: `formatDate` now accepts Unix-second numbers, millisecond numbers, and 10–13 digit epoch strings; zero/invalid numeric sentinels render empty.
- `bf9cb3a`: added date regression cases (seconds, milliseconds, numeric string, zero).
- `3d926fa`: added static UI regression assertions for toolbar, revision row and scene save row.
- `72325b7`: corrected numeric timestamp-string detection to a single-digit regex.
- `356015d`: completed all epoch-formatting assertions.

### Verification status

- The CI runs for the pre-fix head `7f6ee9a` are green; they do not verify the fixes above.
- New CI for the fix commits must complete before declaring them verified.
- Browser visual verification at narrow widths still requires a fresh local browser run and screenshots. CI/static checks cannot prove that the layout looks correct on the user's display.
- The report `01/21/1970` is consistent with the seconds-vs-milliseconds defect; after the fix, new document cards should show the real date or no date for zero/unset values.

### Follow-up

1. Check Push + PR CI at latest branch HEAD and fix regressions.
2. Run the UI in narrow central-pane widths and confirm there is no workspace horizontal scrollbar, no clipped language selector, and readable AutumnNote selects.
3. Confirm the revision parent label wraps and all three Scene & Canon save buttons wrap without overlap.
4. Create a Freeform document and confirm the date matches the current date; verify legacy zero renders blank.
5. Keep PR #3 open and do not merge or alter `main` without explicit permission.


### CI triage for the 2026-12-09 UI fixes

- The first PR run on `3d926fa` exposed one regression-test failure: the numeric-string epoch regex was over-escaped, so `"1765281600"` remained a literal string. The seconds-as-number path and all CSS assertions passed.
- Corrected the regex in `72325b7` and completed seconds/milliseconds/string/zero assertions in `356015d`.
- Latest docs-only HEAD: `b87d87fc3685dd32c971ca6e4b71a76a2a1fede0`.
- Push run #2014: https://github.com/doktorravlik-svg/novelforge/actions/runs/48394927772
- PR run #2015: https://github.com/doktorravlik-svg/novelforge/actions/runs/48394940405
- Both latest runs were still in progress at the time of this handoff update; check them before marking the full fix set CI-green.


## 2026-12-09 Playwright UI visual regression follow-up

- Added a dedicated Chromium/Playwright E2E workflow for the real loopback UI server, capturing screenshots and geometry at 1440x900, 1024x768, 768x900 and 390x844.
- The first successful run at commit 33195d4 proved page-level overflow and runtime/date checks, but manual artifact inspection exposed a false negative: the AutumnNote toolbar still had nowrap + 44px max-height and horizontal scrolling. Do not treat that earlier pass as closure of the AutumnNote issue.
- Corrected the CSS selector specificity using the existing `#editor + .an-container .an-toolbar` anchor; the toolbar now wraps, expands vertically and allows its control groups to wrap. The artifact at the intermediate CSS commit showed toolbar heights of 111px (1440), 111px (1024), 145px (768) and 245px (390), with no page horizontal overflow and no browser/network errors.
- Strengthened `tests/test_authoring_ui_visual_e2e.py` to assert toolbar wrapping, no 44px clamp, no horizontal scroller, selector width >=64px, scene action/status containment and non-overlap, long Freeform target-status wrapping, plus the exact expected date for Unix seconds.
- The scene save row now uses a single-column grid: Save details/outline/target remain grouped and the feedback/target status occupies its own full-width row below them. This specifically prevents long Freeform target feedback from sharing/overlapping the action row.
- The visual workflow is PR-only (plus manual `workflow_dispatch`), filtered to UI/test paths, and uses concurrency cancellation so new commits supersede stale browser runs.
- Strict Playwright verification PASSED on code commit `4acfda6612dfa86099c0f0dc8748016c438be56b`: UI visual workflow run #23 (`48403603204`) completed successfully. Artifact `novelforge-ui-visual-e2e` (ID `16335115882`) contains four screenshots and `visual-report.json`, retained until 2026-12-23.
- Final viewport measurements: page horizontal overflow = 0px at 1440x900, 1024x768, 768x900 and 390x844. AutumnNote toolbar heights = 111px, 111px, 145px and 245px respectively; `flex-wrap:wrap`, `overflow-x:visible`, `max-height:none`; all measured selectors are at least 64px wide.
- Scene save actions and a synthetic long Freeform target-status message were measured at all four widths. The status stays in its own row below Save details / Save outline / Save target; no pair of action/status rectangles overlaps and all remain inside the row.
- Date regression returned `12/9/2025` for Unix seconds, milliseconds and numeric-string input; zero and null return empty strings. Browser page errors, console errors, failed requests and HTTP error responses were all empty.
- The strict static UI assertions were updated in `tests/test_authoring_ui_js.py` after the earlier run exposed stale expectations for the old CSS selector/status layout. Full Adapter CI run #2051 (`48403603250`) then PASSED on the same code head, including Authoring UI syntax, i18n, UI/API, Writing Context Builder 0.1.10, full regression, compatibility checker and contract smoke check.
- Scope caveat: the visual fixture has no selected branch or seeded Freeform documents. It stress-tests the actual scene status slot with long Freeform target feedback, but does not yet verify a persisted Freeform document loaded from SQLite in the browser. Windows + local KoboldCPP remains a separate manual verification gate.
- PR #3 remains open against `main`; do not merge or modify `main` without explicit user approval.

## 2026-12-10 — UI compaction Blocks 1–4, toolbar stabilization and documentation refresh

- UI compaction Blocks 1–4 (`14f2ebf`), toolbar cascade cleanup (`aea0466`), layout follow-up 5 (`39a8f84`) and matryoshka frames + compact side-pane controls (`7dab61f`) are pushed on `work/novelforge-output-contract-e1-e8`; the living journal is `Plan.md` (entries 19:43, 00:40, 01:04, 01:22 on 2026-12-10).
- Compact header with provider badge (`#providerBadge`/`#providerBadgeLabel`, dot classes `online`/`offline`/`unchecked`), hidden `#connection.sr-only`, diagnostics under `<details class="header-diagnostics">`; pane toggles `#toggleNavigator`/`#toggleInspector` with edge-restore chips `#restoreNavigator`/`#restoreInspector` synced by `syncPaneToggleButtons()`; Freeform `.doc-card`s with copy-UID (`data-copy-doc`).
- Candidate previews: `.preview-clamped` (4-line cap) in the list; frameless `#panelCandidates>.panel`, draft padding `8px 10px`, prose preview `14px/1.6 var(--ed-font,ui-serif,Georgia,serif)` with transparent background and `max-height:min(420px,55vh)`; side-pane controls `0.8125rem`/`0.375rem 0.625rem`/`min-height:30px`, sparing `[role="tab"]`, `.icon-btn` and restore chips.
- AutumnNote toolbar: `toolbarOverflow: "wrap"`, 9-item `bubbleToolbarItems`, vendor `theme` from Sheet style (`slate`/`oled` or `data-theme="obsidian"` → `dark`) next to `themeVars`; legacy nowrap/44px scroller layers removed. Provenance tags are `[AI]`/`[Author]`/`[AI+Author]`/`[Import]`/`[?]` (see `REPORT_AUDIT_FIXES.md` §19).
- Documentation refresh (this commit): `README.md` (UI status, ES-modules note, test commands), `docs/UX_UI_2_0_ARCHITECTURE.md` (§2 widths, §3 Candidates tags, new §12), `docs/LOCAL_TESTING_AND_DIAGNOSTICS_2026-12-05.md` (2026-12-10 manual addenda), `REPORT_AUDIT_FIXES.md` §20 (append-only), `Plan.md` journal/header. Historical snapshots (`docs/PROJECT_HANDOFF_2026-12-04.md`, `DETAILED_CORE_AND_ADAPTER.md`) are left untouched.
- Verified locally: `tests/test_authoring_ui_js.py` PASS; pytest trio (`test_ui_i18n.py`, `test_standalone_web.py`, `test_analytics.py`) 72 passed; `test_novelforge_complete.py` PASS (exit 0). Markdown nh3 layer 8 OK (2026-12-10 01:04 entry).
- PR #3 remains open against `main`; do not merge or modify `main` without explicit user approval.
