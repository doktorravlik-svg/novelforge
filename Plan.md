# NovelForge — живой план разработки

> **Обновлено:** 2026-12-09 09:24 +02:00  
> **Ветка:** `work/novelforge-output-contract-e1-e8`  
> **HEAD:** `23cc5a7` — Add files via upload (remote SKILL.md; локальный HEAD синхронизирован с `origin/work/novelforge-output-contract-e1-e8`)  
> **Состояние дерева:** продуктовый код чистый после коммита `128b3fa` и fast-forward на 6 удалённых коммитов; остаётся только локальный шум/диагностика: изменённый `data/runtime_diagnostics.jsonl`, неотслеживаемые `.kilo/`, `scripts/`, `обдумать.txt`, `проверить.txt`.  
> **Следующий шаг:** Фаза 1 — leaf-level аудит локалей против `en.json`: паритет ключей, плейсхолдеры `{count}/{name}`, ICU-плюрали, пустые значения; отдельно классифицировать `de/fr`/CJK как перевод или честный stub.  
> **Источники сверки (2026-12-09):** `.kilo/plans/1796719398640-novelforge-ui-2-1-implementation-plan.md`, `обдумать.txt`, `проверить.txt`. Итог сверки — §2.1 и чекбоксы фаз 2, 3, 5, 6, 7, 8.  
> **Исторический отчёт:** `REPORT_AUDIT_FIXES.md` — не переписывать, только дополнять новыми разделами при завершении аудитов.

---

## 0. Как вести этот файл

Этот файл — единственный живой план. После компакции контекста агент сначала читает его, затем `AGENTS.md`, затем проверяет git status.

Правила обновления:

1. Перед началом работы обновить шапку: дату/время, ветку, HEAD, состояние дерева.
2. После завершения пункта поставить `[x]`, а не переписывать всю фазу.
3. В журнал сверху добавить строку: дата и время, что сделано, файлы, проверка.
4. Поле «Следующий шаг» должно содержать ровно один ближайший выполнимый шаг.
5. Если работа прервана, оставить в «Следующем шаге» точку продолжения и незакрытые проверки.
6. Статусы `done / partial / missing` менять только по коду, тестам или ручной браузерной проверке — не по памяти.
7. Перед коммитом проверять `git diff -- Plan.md AGENTS.md`, чтобы не смешать живой план с шумом рабочего дерева.

---

## 1. Журнал обновлений

| Дата и время | Изменение | Проверено по |
|---|---|---|
| 2026-12-09 09:24 +02:00 | **Фаза 0 закрыта на актуальном HEAD.** Локальная ветка синхронизирована с origin: после коммита `128b3fa` выполнен `git fetch` и fast-forward на 6 удалённых коммитов до `23cc5a7` (только `.agents/skills/*/SKILL.md`); остаток дерева классифицирован как локальный шум и не коммитится. Baseline Фазы 0 повторно зелёный на `23cc5a7`: `test_ui_i18n.py` — 9 OK; `test_authoring_ui_js.py` — exit 0; `test_standalone_web.py` — 50 OK; `test_analytics.py` — 10 OK. Падение `test_standalone_web.py` без `PYTHONPATH` было ошибкой запуска (`ModuleNotFoundError: novelforge_runtime`), а не провалом тестов. | git log/status/diff на `23cc5a7`, синхронный прогон базовых тестов с `PYTHONPATH=<root>` |
| 2026-12-09 09:09 +02:00 | Добавлено правило интернет-сверки (§4): перед принятием/обновлением любой внешней библиотеки или зависимости проверять upstream онлайн (последняя версия, лицензия, changelog/security, SRI/хеши), а не полагаться на цифры в старых txt-документах; результат проверки фиксировать в `vendor-manifest.json`/`THIRD_PARTY_NOTICES.md` и журнале. Исправлена дата шапки (09:09, а не 09:35). | `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md` §7/§8 |
| 2026-12-09 09:35 +02:00 | Уточнена стратегия заимствования: вместо категоричного «native-first» зафиксирован градиент «образец/стандарт → точечный vendor → запрет» (§4). Готовая библиотека как файл в `vendor/` — нормальный путь для сложных GUI-механик (DnD, пословный diff) при локальной квалификации по гейтам аудита `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md` §7; прецеденты уже есть (marked, DOMPurify, AutumnNote в `vendor-manifest.json`). Референсные писательские проекты — только архитектурные/UX-образцы, без копирования кода под другими лицензиями. | `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md` §2/§5/§7, `docs/LIGHTWEIGHT_UI_OPTIONS_2026-12-04.md`, `novelforge_runtime/web/vendor/vendor-manifest.json`, `THIRD_PARTY_NOTICES.md`, `pyproject.toml:7-12` |
| 2026-12-09 09:02 +02:00 | Сверены три внешних документа (`1796719398640-novelforge-ui-2-1-implementation-plan.md`, `обдумать.txt`, `проверить.txt`) с кодом: добавлены §2.1 «что не делать повторно», чекбоксы в фазы 2/3/5/6/7, новая фаза 8 (Navigator DnD / Corkboard / Plot Grid / квитанции / Find&Replace / графы) и строки в §4/§5/§7. Уже реализованное (палитра, `diff.js`, Sheet style, Zen, guard, `export_branch_markdown`, MCP, bat) повторно не планируется. Отклонены: EbookLib (AGPL), Pico/Open Props, ninja-keys/fuse для палитры, jsdiff/diff2html как обязательные, замена Grid-сплиттера на Split.js. | `novelforge_runtime/web.py` (whitelist, список `/api/`), `web/diff.js`, `web/modules/editor.js:286-339`, `web/modules/palette.js`, `web/modules/mentions.js`, `web/app.js:10,316,399`, `web/style.css:31-33`, `novelforge_adapter/analytics.py:35,174`, `pyproject.toml`, `docs/APP_JS_MODULE_SPLIT_PLAN.md:128`, `README.md:287,357`, `run_behavioral_tests.py`, `novelforge_menu.bat` |
| 2026-12-09 08:47 +02:00 | Консолидирован единый живой план из старых `Plan.md` этапов 1–5, UI 2.1 плана, `REPORT_AUDIT_FIXES.md` и текущего кода. Зафиксированы done/partial/missing. | `web/locales/*.json`, `regions.json`, `web/modules/i18n.js`, `web/modules/editor.js`, `web/index.html`, `novelforge_adapter/drafts.py`, `novelforge_runtime/web.py`, `providers.py`, `runtime.py`, `agent_roles.py`, `analytics.py`, git log/status/diff |
| 2026-12-09 08:32 +02:00 | В рабочем дереве появились `de.json`/`fr.json`, перестройка `vendor/i18n/`, удаление старых `vendor/de.umd.js`, `vendor/ru.umd.js`, `vendor/uk.umd.js`. Требуется baseline-проверка whitelist и тестов. | git status, `novelforge_runtime/web/vendor/vendor-manifest.json` |
| 2026-12-09 08:40 +02:00 | Предыдущая версия `Plan.md` содержала этапы 1–5, но частично устарела относительно HEAD и грязного дерева. | чтение старого `Plan.md` перед консолидацией |


---

## 2. Проверенный снимок на 2026-12-09

Статусы ниже основаны на чтении актуального кода и рабочего дерева, а не на старых планах.

| Область | Статус | Доказательство в коде |
|---|---|---|
| Локали и регионы | ✅ done, нужен финальный proofread | В `novelforge_runtime/web/locales/` есть `de.json`, `en.json`, `fr.json`, `ja.json`, `ko.json`, `ru.json`, `uk.json`, `zh.json`, `regions.json`. Leaf-паритет проверен скриптом: все 8 локалей по 593 ключа, missing/extra vs `en` нет. |
| Профили регионов | ✅ done | `regions.json`: 12 профилей — `en-US`, `en-AU`, `en-GB`, `en-CA`, `ja`, `ko`, `zh`, `ru`, `de`, `fr`, `uk`, `uk-UA`. Украинский профиль уже исправлен: `region=UA`, `numberFormat=uk-UA`, `DD.MM.YYYY`. |
| `formatNumber()` / `formatDate()` | ✅ done | `novelforge_runtime/web/modules/i18n.js:42-97`: региональный `Intl.NumberFormat`, шаблоны дат, date-only без TZ-сдвига, naive SQL timestamp как local time. |
| Счётчик редактора по региону | ✅ done | `updateEditorWordCount()` в `web/modules/editor.js` использует профили `wordDisplay`/`characterDisplay` и локализованные плюрали через `t(..., {count})`. |
| Provenance-бейджи `[ИИ]/[Автор]/[ИИ+Автор]/[Импорт]/[?]` | ✅ done в UI | `web/modules/editor.js:30-68`: `provenanceForDraft()` ходит по `parent_draft_uid`, классифицирует цепочку; `style.css:161-166` содержит `prov-ai/human/mixed/import/unknown`. Осталась только визуальная проверка в браузере. |
| Скрытие сырого хэша в селектах | ✅ likely done, нужна перепроверка | Поиски по `slice(0, 18)` в текущем `web/modules/*.js` не нашли старых рендеров `draft_uid.slice(0,18)`; в старом плане пункт остался как исторический остаток. В фазе 1 нужен контрольный grep-аудит всех рендеров uid. |
| Селект языка `en-US/en-AU/en-GB/en-CA` | ⚠️ partial | `i18n.js` умеет региональные коды и fallback `en* → en-US`, но статичные `<option>` в `index.html` нужно финально сверить с автодискавери `/api/locales` и рендером `#langSelect`. |
| `de/fr` качество перевода | ⚠️ partial | Файлы есть и дают паритет ключей, но это во многом stub/en-копии. Нужен leaf-level аудит смыслов и решение: честный перевод или явно помеченный stub с fallback. |
| UK proofread | ⚠️ partial | Ключи в паритете, профиль UA исправлен, но требуется финальный проход по терминам: `inspector.scene.canonReview.*`, роли, `common.openScene`, отсутствие суржика/англицизмов. |
| CSS `tabular-nums` | ❌ missing | В `novelforge_runtime/web/style.css` совпадений `tabular-nums` нет; есть только в SKILL/планах. |
| Quiet status bar | ❌ missing | Подтверждённого `opacity: 0.65` при наборе в CSS не найдено. |
| Вкладка Inspector Lore | ❌ missing | В `index.html` панели: `agents`, `candidates`, `checks`, `generate`; панели/вкладки `lore` нет. |
| ⌘K / Ctrl+K подпись и вертикаль | ⚠️ partial | `shortcuts.js` принимает Ctrl/Meta и гардит IME; видимую платформенную подпись и вертикальное письмо нужно финально проверить/докрутить. |
| POV: backend | ✅ done | `web.py` принимает `pov_char` для generate/search; адаптер и контекст умеют POV-фильтрацию. |
| POV: UI → generate | ❌ missing | Поле `metaPov` есть (`index.html:74`, `details.js:21,131`), но в `app.js`/`modules/*.js` отправки `pov_char` в generate не найдено — цепочка UI → runtime не замкнута. |
| Canon Extract после Accept | ❌ missing как автоматика | `create_canon_proposals_from_candidate()` существует (`canon_proposals.py:27`) и вызывается из CLI/web вручную, но `drafts.py:154 accept_draft()` после коммита не создаёт Canon Proposal автоматически. Авто-применение канона запрещено правилами проекта. |
| `role_routing` провайдеров | ❌ missing | В `providers.py`/`runtime.py`/`agent_roles.py` совпадений `role_routing` нет; всегда один активный провайдер. |
| Auto-Repair Retry | ❌ missing | Подтверждённого auto-repair для битых JSON/структурированных ответов ролей в runtime/agent_roles не найдено. |
| Экспорт книги | ⚠️ partial | Есть `export_branch_markdown()` в `novelforge_adapter/analytics.py:35`; EPUB/HTML compile и пресеты «Для бета-ридеров / Рукопись / Читалка EPUB» отсутствуют. |
| Cherry-pick между ветками | ❌ missing | В рабочем коде реализации переноса сцены/ledger между ветками нет; упоминания только в планах и в правиле «не cherry-pick main». |
| Подсветка повторов в редакторе | ❌ missing | `find_repeated_phrases()` есть в `analytics.py:174`, но UI-подключения в редакторе нет. |
| Mobile Reader 375px | ⚠️ partial | Пресет/строки есть в локалях и планах; нужно доказать применение через AutumnNote `themeVars`, а не только наличие строки. |
| Новые модули/vendor | ⚠️ проверить в baseline | В дереве есть `vendor/i18n/*.umd.js` и удалены старые `vendor/de/ru/uk.umd.js`; нужно проверить whitelist сервера и тесты HTTP 200. |

### 2.1 Сверка с внешними документами (2026-12-09) — уже реализовано, не повторять

По `.kilo/plans/1796719398640-novelforge-ui-2-1-implementation-plan.md`, `обдумать.txt`, `проверить.txt` против кода:

| Пункт документов | Факт в коде | Вывод для плана |
|---|---|---|
| Command palette Ctrl+K (`проверить.txt:23,36`) | ✅ `modules/palette.js` импортирован в `web/app.js:10`, кнопка `openSearchPalette`, ⌘K на Mac `app.js:316` | Не покупать ninja-keys/fuse. Только проверить режим команд `>` vs FTS5 (фаза 3) |
| Inline diff (`обдумать.txt:202,266`, `проверить.txt:22`) | ✅ Собственный `web/diff.js` (Myers) в whitelist `web.py:19`, тест `test_standalone_web.py:433`; серверный `diff_drafts()` | Не тащить jsdiff/diff2html. Остался только рендер Unified/Split в UI (фаза 7) |
| @mention (`проверить.txt:106`) | ✅ `modules/mentions.js` (`createMentionFeature`, `app.js:175`), `#entityPopover` в `index.html:174` | Не переписывать. CSS-стиль тегов — только если AutumnNote отдаёт сущность DOM-классом (фаза 2) |
| Sheet style + Mobile Reader 375px | ✅ `EDITOR_PRESETS` и `--ed-*` в `modules/editor.js:286-339`, `localStorage nf_editor_style` | Mobile Reader — опция ширины `#cfgEditorWidth`, а не готовый пресет; проверить применение (фаза 7) |
| Zen mode | ✅ Тоггл `app.js:399-402`, персист `workspace.js:42,67`, скрытие панелей `style.css:31-33` | Paragraph Focus делать CSS поверх существующего `.zen-mode` (фаза 2) |
| Guard от потери текста, provenance, unsaved-маркер | ✅ `beforeunload`, бейджи, маркер в дереве (`UX_UI_2_0_ARCHITECTURE.md:151`) | Не дублировать в новых фичах; новые мутации обязаны их сохранять |
| Экспорт книги (бэкенд) | ⚠️ `export_branch_markdown()` `analytics.py:35` есть; `/api/export` и `/api/import` в `web.py` отсутствуют | В фазу 6: тонкий HTTP-эндпоинт + пресеты + серверный EPUB |
| MCP | ✅ `novelforge_runtime/mcp_server.py`, `tests/test_mcp_server.py` проходит | Не реализовывать заново; только при необходимости расширять tools |
| Bat-лаунчер | ✅ `novelforge_menu.bat` (меню 1–10, hook `novelforge.local.bat`) | Остался только `build_portable_runtime.bat` из плана 2.1 §2.2 (фаза 6/бэклог) |
| Behavioral-гейт | ✅ `run_behavioral_tests.py` (12 сценариев); живой KoboldCPP не проверен (`README.md:288`) | Гейт остаётся ручным/локальным, не «зелёным по умолчанию» |

**Отклонено решениями репозитория (не возвращать без отдельного ADR):** EbookLib (AGPLv3+, план 2.1 §6.1); Pico/Open Props/Shoelace/Primer целиком; ninja-keys и fuse.js для палитры при живом FTS5; замена CSS-Grid сплиттера на Split.js (`docs/APP_JS_MODULE_SPLIT_PLAN.md:128`); `python-docx`/lxml в ядро portable runtime (только опционально, фаза 6); клиентский EPUB через jszip из буфера редактора вместо принятых черновиков с сервера.

---

## 3. Фазы работ

### Фаза 0. Freeze baseline — до любых новых правок

- [x] Зафиксировать список грязных файлов: намеренные локали/vendor/UI-правки отделить от шума (`data/runtime_diagnostics.jsonl`, `.agents/`, `.kilo/`, `обдумать.txt`, `scripts/`).
- [x] Проверить `git diff --stat` и решить, что входит в ближайший коммит, а что остаётся локальным. Коммит `128b3fa` — продуктовый набор; остаток (`diagnostics`, `.kilo/`, `scripts/`, txt) оставлен локальным шумом.
- [x] Прогнать `tests/test_ui_i18n.py`. На `23cc5a7`: Ran 9 tests — OK.
- [x] Прогнать `tests/test_standalone_web.py`. На `23cc5a7`: Ran 50 tests — OK (запуск с `PYTHONPATH=<root>`).
- [x] Прогнать `tests/test_authoring_ui_js.py`. На `23cc5a7`: exit 0.
- [x] Прогнать `tests/test_analytics.py` и при необходимости `test_novelforge_complete.py`. На `23cc5a7`: Ran 10 tests — OK; полный `test_novelforge_complete.py` не требовался для baseline.
- [x] Проверить, что каждый новый файл в `web/`/`vendor/` внесён в static whitelist `novelforge_runtime/web.py` и покрыт тестом на HTTP 200. Подтверждено зелёным `test_standalone_web.py` на актуальном HEAD.
- [x] Записать результаты прогонов в журнал этого файла.

**Гейт выхода:** тесты зелёные или все падения классифицированы; состав ближайшего коммита понятен.

### Фаза 1. Локали, регионы и i18n-хвосты

- [ ] Leaf-level аудит всех 8 локалей против `en.json`: отсутствующие/лишние ключи уже проверены как паритет 593/593, теперь проверить плейсхолдеры `{count}`, `{name}`, ICU-плюрали и пустые значения.
- [ ] UK proofread: термины ролей, `inspector.scene.canonReview.*`, `common.openScene`, отсутствие устаревших «Ревізія канону»/«явний коміт» и русского суржика.
- [ ] RU proofread по контрольному списку дефектов из старого плана («сценную цель», «пропозоване», «прийняття чогось», «в этомбите» и т.п.), но только по фактическому grep, без правок вслепую.
- [ ] Решить судьбу `de.json`/`fr.json` и CJK-стабов: либо честный перевод всех листьев, либо явно stub с fallback на `en` и без полупереведённого UI.
- [ ] Проверить рендер `#langSelect`: варианты `en-US`, `en-AU`, `en-GB`, `en-CA` доступны, полный код сохраняется в `localStorage nf_lang`, неизвестный код не применяется.
- [ ] Аудит всех вызовов `setLang()`: после смены языка обновляются статика, динамические списки, счётчик редактора, даты/числа, `aria`-подписи.
- [ ] Расширить тесты: region fallback для `en-*`, date-only в разных TZ, naive timestamp, числа с разделителями, плюрали RU/UK/EN, паритет плейсхолдеров.

### Фаза 2. CSS и доступность Chrome

- [ ] Применить `font-variant-numeric: tabular-nums` к счётчику слов, версиям кандидатов, таймлайнам и ID событий.
- [ ] Проверить вкладки Inspector: `role=tablist/tab/tabpanel`, клавиатурная навигация, фокус, отсутствие обрезанных немецких подписей.
- [ ] Перевести типографику/отступы Chrome на `rem` где уместно; hairline-границы 1px и JS-ширины панелей оставить в px при необходимости.
- [ ] Минимальная высота кликабельных целей ≥28px; видимый `:focus-visible` во всех темах; без `outline:none` без замены.
- [ ] Quiet status bar: при активном наборе статус-бар уходит в `opacity: 0.65`, при hover/focus возвращается в `1`. Реализовать через класс/состояние, не инлайн-стили.
- [ ] Проверить контраст токенов всех 3 тем (Paper, Obsidian, Sepia), особенно Sepia muted text; при необходимости затемнить `--muted`.
- [ ] Визуальный проход: все 3 темы, высота ≤720px, отсутствие чистого `#FFFFFF` в Paper и чистого `#000000` в Obsidian.
- [ ] Container Queries для Inspector: `container-type: inline-size` на контейнере правой панели, компактный режим вкладок (иконка + короткая подпись) при узкой панели вместо `@media` по ширине окна (идея из `проверить.txt:136-137`); проверить все 3 темы и ≤720px по высоте.
- [ ] Paragraph Focus в Zen (CSS-only поверх существующего `.zen-mode`, `style.css:31-33`): `:has()`/`:focus-within` затемняет неактивные абзацы AutumnNote; без мутации DOM редактора, без JS-цикла по абзацам.
- [ ] Стиль entity-упоминаний: если AutumnNote отдаёт упоминание сущности DOM-классом — тонкий пунктир через CSS-переменную и скрытие в Zen/print (`@media print`, `.zen-mode …`); если класса нет — пункт закрыть как «не применимо без мутации DOM редактора». **Запрещено:** свой `innerHTML`-рендер тегов поверх редактора.


### Фаза 3. Вкладка Lore, ⌘K и вертикаль

- [ ] Добавить вкладку Lore в Inspector: `data-inspector-tab="lore"` и `data-inspector-panel="lore"`, переиспользуя `entities.js`/continuity index без дублирования backend.
- [ ] Клик по сущности в редакторе открывает Lore/quick card; `Escape` закрывает; фокус возвращается в редактор.
- [ ] Если появится новый модуль `lore.js`, зарегистрировать его в static whitelist и добавить тест HTTP 200.
- [ ] ⌘K/вертикаль: проверить `shortcuts.js`/`workspace.js` — палитра, стрелки, Enter/Escape, возврат фокуса, подпись Ctrl+K vs ⌘K по платформе, `aria-valuenow` вертикального разделителя.
- [ ] Вертикальное письмо: тоггл в Sheet style через CSS-переменную/публичный API AutumnNote, без мутации внутренних DOM редактора; проверить на ja/zh и риск поломки каретки/тулбаров.
- [ ] Палитра команд: подтвердить режим `>` (workspace-команды) отдельно от FTS5 `/api/search` (SKILL.md §6); ninja-keys как UI-компонент не подключать — палитра уже есть (`modules/palette.js`, `app.js:10`), чужие паттерны focus-trap/регистрации команд брать как образец. Нечёткий локальный фильтр (Fuse.js, Apache-2.0, уже «adopt candidate» в аудите) — только если поиск по дереву/командам на больших книгах окажется медленным; серверный FTS5 остаётся источником истины для контента.
- [ ] Slash-команды AutumnNote: инвентаризация API редактора; редкие вставки (разделитель сцены, заметка автора, маркер Beat) — в меню `/`, если API это поддерживает без патча vendor-кода; иначе оставить тулбар и зафиксировать вывод здесь.
- [ ] Тултипы — только нативный Popover API + CSS Anchor Positioning; Tippy/Popper не подключать (CSP `script-src 'self'`, zero-deps).

### Фаза 4. POV из UI в генерацию

- [ ] В `app.js` при генерации прокидывать выбранный POV: из `metaPov` текущей сцены или явного поля в Generate.
- [ ] Показывать эффективный POV перед запуском; пустое значение означает omniscient/без ограничения.
- [ ] Проверить, что `pov_char` доходит до `web.py` и `Runtime.generate()`/`build_writing_context()`.
- [ ] Тест маршрута: с POV «Ватсон» контекст не содержит секретов, известных только Холмсу; без POV поведение прежнее.

### Фаза 5. Canon Extract после Accept

- [ ] После успешного `accept_draft()` запускать extract-сервис, создающий только Canon Proposal, а не применяющий канон. **Строго opt-in:** по умолчанию выключено; `README.md:357` фиксирует, что Accept/generation не должны неявно создавать proposals — авто-extract включается только явным флагом/настройкой автора.
- [ ] Идемпотентность по `draft_uid + content_hash`, чтобы повторный Accept/retry не создавал дубли.
- [ ] Сохранить контракт: `expected_version`, `reason`, audit; применение канона только существующим путём `approve → apply`.
- [ ] UI: после Accept показывать созданные предложения в Canon Review со ссылками на исходный кандидат.

### Фаза 6. Провайдеры, экспорт и ветки

- [ ] `providers.json`: опциональный `role_routing` «роль → provider_id» с валидацией существующих провайдеров и fallback на активного; ключи только через `api_key_env`.
- [ ] Auto-Repair Retry: ограниченное число повторов для невалидного JSON/структурированного ответа роли, с диагностикой и сохранением отмены генерации.
- [ ] Compile/Export: поверх `export_branch_markdown()` (`analytics.py:35`) добавить тонкий HTTP-эндпоинт (`/api/export`, сейчас отсутствует в `web.py`), HTML/EPUB и пресеты «Для бета-ридеров», «Рукопись», «Читалка EPUB» / `Clean Manuscript` vs `Full Story Bible`. EPUB собирать **на сервере** (`zipfile`, XHTML из `mistune` — уже в ядре `pyproject.toml`): экспорт только принятых черновиков ветки, скоуп по `story_uid`; клиентский jszip-EPUB из буфера редактора не делать. DOCX — только опциональная группа (тянет lxml), в ядро portable runtime не включать.
- [ ] Импорт: HTTP-эндпоинт импорта рукописи как Freeform-черновики/candidates с provenance `[Импорт]` — только после экспорта и с явным подтверждением автора; не смешивать с Book/Chapter/Scene иерархией без отдельного решения.
- [ ] Токенизатор для подсчёта бюджета: открытый вопрос (план 2.1 §10.1). `budget_measure.py` — оффлайн-скрипт на transformers с символьным фолбэком, в рантайм не встроен. Решение (tiktoken vs sentencepiece vs остаться на символьной оценке) принять до внедрения точного подсчёта; новые тяжёлые зависимости в ядро не добавлять.
- [ ] Portable-сборка: `build_portable_runtime.bat` (`runtime_py/` из Python 3.14 Embeddable) + запись в `.gitignore`, если ещё не сделано; существующий `novelforge_menu.bat` не переписывать.
- [ ] Cherry-pick: перенос выбранной сцены/кандидата/ledger из одной ветки в другую одной транзакцией, с `expected_version` обеих веток, audit `reason` и конфликтом без потери данных. Делать последним в фазе.

### Фаза 7. Editor extras UI 2.1

- [ ] Проверить пресеты Sheet style через AutumnNote `themeVars`: Book, Typewriter, Mobile Reader 375px, Clean Draft. Уточнение по коду: 375px — опция ширины `#cfgEditorWidth` (`--ed-max-w` в `editor.js:326`), а не готовый именованный пресет; доказать фактическое применение в браузере, а не наличие строки в локали.
- [ ] Sheet style: добавить CSS-переменные красной строки и отступов абзацев (`--nf-paragraph-indent`: 0em для веб-новелл / 1.5em для книги; `--nf-paragraph-spacing`) через публичный API/`themeVars` и существующий механизм `apply()` в `editor.js:317-328`; значения хранить в том же `localStorage nf_editor_style` без поломки сохранённых конфигов.
- [ ] Именованные пресеты листа поверх существующих полей (без новых файлов): «Рукопись» (моноширинный + двойной интервал), «Книжная страница» (serif + красная строка 1.5em + spacing 0), «Веб-новелла» (крупный кегль + широкие отступы). Пресет = комбинация текущих `bg/font/size/line/width`, а не новый движок стилей.
- [ ] Подключить переключаемую подсветку повторов из `find_repeated_phrases()` (`analytics.py:174`) без неэкранированных `innerHTML` по manuscript/LLM-тексту; подсветка — только overlay-классы публичного API редактора, не мутация внутренней DOM-структуры AutumnNote.
- [ ] Inline rewrite patch-кандидат (выделение → действие → новый child Candidate через существующий `/api/drafts`), Split/Merge Scene (через `/api/hierarchy`, `expected_version`, audit `reason`) — только после закрытия фаз 0–6.
- [ ] Cross-Branch Compare / Inline Diff: рендер Unified/Split поверх **существующего** `web/diff.js` (Myers, whitelist `web.py:19`) или серверного `diff_drafts()` — построчный diff уже есть. Пословный/пофразовый diff внутри изменённых строк — кандидат на готовый vendor (jsdiff, BSD, ~15 KB) только если строковый diff окажется недостаточен для редактуры; diff2html не подключать (тяжёлый рендер + XSS-поверхность через `innerHTML`). Тинты темы + бордюрные подсказки (не только цвет); accept/reject абзаца создаёт новый child Candidate, исходные версии не редактируются.
- [ ] Split-Screen Editor (две сцены рядом или сцена + карточка сущности): CSS Grid поверх существующего сплиттера панелей. Split.js и замену Grid-сплиттера на float/flex **не делать** (`docs/APP_JS_MODULE_SPLIT_PLAN.md:128`) — это ограничение именно для ресайза трёх панелей, а не запрет на готовые библиотеки вообще.

### Фаза 8. Навигация и визуальное планирование UI 2.1

Делать только после фаз 0–6. Порядок внутри фазы: 8.1 → 8.2 → 8.3 → 8.4 → 8.5.

#### 8.1 Nested Tree + Drag-and-Drop в Navigator

- [ ] Реализовать перетаскивание глав/сцен в Navigator. Кандидаты (по градиенту §4): нативный HTML5 DnD, готовый sortable-tree (MIT, ~4 KB) или SortableJS на вложенных списках (`docs/LIGHTWEIGHT_UI_OPTIONS_2026-12-04.md`: SortableJS — «Good for one bounded feature», только после validated move API). Выбор — по локальной квалификации (CSP, клавиатура, откат), а не по принципу «своё любой ценой»: DnD — классический случай, где готовый механизм надёжнее самописного.
- [ ] Обязательные условия независимо от реализации: drag только **предлагает** перемещение (не коммитит), `confirm` перед мутацией, проверка допустимого родителя, `expected_version` + `reason`, откат превью при `VersionConflict` без потери текста редактора, ARIA `tree/treeitem` с клавиатурной альтернативой drag-and-drop (move-up/down/move-to).

#### 8.2 Corkboard (доска карточек)

- [ ] Сетка сцен главы/арки: синопсис, POV-персонаж, индикатор крючка (`SCENE.hooks`), бейдж Stale.
- [ ] DnD карточек: предпочтителен готовый SortableJS в `web/vendor/` (изолированная сетка, не дерево) — с регистрацией в static whitelist `web.py`, записью в `vendor-manifest.json` (version-pin, SHA-256, лицензия) и тестом HTTP 200; нативный DnD — только если локальная квалификация покажет, что SortableJS конфликтует с CSP/клавиатурой. Drag карточки не должен сам коммитить порядок — только предлагать, коммит через API с `expected_version`.

#### 8.3 Plot Grid (матрица сюжета)

- [ ] Таблица: главы по горизонтали, сюжетные арки/персонажи по вертикали — на базе Event Linking и `audit_narrative_threads()`; без графических библиотек.

#### 8.4 Квитанции противоречий и Pinned Reference

- [ ] Клик по предупреждению Continuity Editor / Integrity Audit подсвечивает соответствующий абзац в редакторе только публичным API AutumnNote (без мутации внутренней структуры); срез состояния — через `get_entity_state_at_event()` (`analytics.py:117`).
- [ ] Закрепление карточки сущности поверх угла экрана при скрытом Inspector (Pinned Reference) — поверх существующих `#entityPopover`/Lore (фаза 3).

#### 8.5 Global Find & Replace и графы

- [ ] Массовая замена имён/топонимов по всей книге с предпросмотром сцен: поверх `SearchMixin` (`/api/search`, FTS5 + `morphology.py`), применение посценно через существующие save-пути с `expected_version`; Freeform и RP-контекст не затрагивать без явного выбора автора.
- [ ] Компактный граф связей и знаний (Ledger + `known_by`) и визуальная схема ветвлений (Branch Graph): интерактив (зум/драг узлов, клик → Inspector) — кандидат на готовую библиотеку уровня Cytoscape (~110 KB) только отдельным решением с локальной квалификацией по §7 аудита; при малых графах достаточно статичного SVG. Не писать свой графический движок «с нуля» ради экономии — решать по размеру данных и реальной интерактивности.

---

## 4. Решения и ограничения

- Архитектура проекта: vanilla HTML/CSS/ES-модули, ноль build и ноль CDN; см. `AGENTS.md`.
- **Стратегия заимствования (градиент, не «всё своё» и не «всё готовое»):**
  1. **Образец/стандарт — брать почти всегда.** Алгоритмы и паттерны (ARIA tree, focus-trap, optimistic UI с откатом), CSS-значения (типографика пресетов, токены тем), UX-сценарии референсных проектов (`docs/REFERENCE_PROJECTS_REVIEW_2026-12-04.md`, Pagekin/StoryMemory как архитектурные образцы) — изучаем и адаптируем под наши инварианты, код не копируем дословно под чужой лицензией.
  2. **Готовый файл в `vendor/` — нормально, когда своя реализация сложнее и рискованнее** (DnD, пословный diff, нечёткий поиск по большому дереву). Прецеденты уже приняты: AutumnNote, marked, DOMPurify (`vendor-manifest.json` + `THIRD_PARTY_NOTICES.md`). Условия: single-file/dist без сборки, MIT/BSD/Apache-2.0, 0 транзитивных deps, без `eval`/`new Function`/инлайн-стилей из JS, version-pin + SHA-256 в manifest, whitelist в `web.py`, тест HTTP 200, локальная квалификация по гейтам `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md` §7.
  3. **Не брать:** фреймворки и UI-киты целиком (React/Tailwind/Pico/Shoelace), GPL/AGPL-код как кодовую базу (только как образец поведения), библиотеки, требующие ослабления CSP или Node/bundler у конечного пользователя.
- **Интернет-сверка актуальности (обязательно перед принятием/обновлением внешней зависимости):** цифры версий/размеров/лицензий в старых документах (`обдумать.txt`, `проверить.txt`, план 2.1) могут устареть. Перед добавлением в `vendor/` или `pyproject.toml` проверить онлайн у upstream (npm/PyPI/GitHub releases): последняя стабильная версия, точная лицензия (+ NOTICE), changelog и security advisories за последний год, доступность SRI/хешей для tarball; зафиксировать результат (версия, лицензия, SHA-256, дата проверки, URL) в `vendor-manifest.json` / `THIRD_PARTY_NOTICES.md` и записью в журнале §1. Ту же сверку делать при плановом обновлении уже принятых зависимостей (AutumnNote/marked/DOMPurify) — сначала проверить, что нового вышло, затем обновлять pin.
- Канон никогда не применяется автоматически: сначала Canon Proposal, затем явные `approve → apply`.
- Все мутации состояния требуют `expected_version`, а где нужен аудит — `reason`; конфликты версий не должны терять несохранённый текст редактора.
- Freeform, Book/Chapter/Scene и RP режимы не смешивать: Scene/Chapter контролы не должны ломать Freeform.
- Новые статические файлы в `web/`/`vendor/` только через whitelist сервера и тест HTTP 200.
- Запрещены инлайн-обработчики `on*=` и неэкранированные `innerHTML` для manuscript/LLM/FTS5 данных.
- Для редактора использовать только публичный API AutumnNote Plus и `themeVars`; внутреннюю DOM-структуру редактора извне не мутировать.

---

## 5. Финальные гейты приёмки

- [ ] Затронутые тесты зелёные; при широком UI-срезе также `python test_novelforge_complete.py`.
- [ ] Нет инлайн `onclick/onchange/oninput` и нет неэкранированных `innerHTML` для пользовательских/LLM данных.
- [ ] Каждый новый статический файл зарегистрирован в whitelist и покрыт тестом HTTP 200.
- [ ] Внешние зависимости сверены онлайн с upstream на момент принятия/обновления (версия, лицензия, changelog/security, хеши); дата проверки и URL зафиксированы в manifest/notices и журнале.
- [ ] Ручной проход: 3 темы, высота ≤720px, клавиатура, ⌘K, Lore, POV-генерация, Accept → Canon Proposal, экспорт книги.
- [ ] Phase 8 (если затронута): Navigator DnD с confirm/`expected_version`, Corkboard, Plot Grid, клик по квитанции → абзац + срез состояния, Find&Replace с предпросмотром — все три темы, ≤720px, клавиатурная альтернатива DnD.
- [ ] `Plan.md` обновлён: дата/время, журнал, чекбоксы фаз, следующий шаг.

---

## 6. Следующий шаг

**Фаза 1:** leaf-level аудит локалей против `en.json` — паритет ключей, плейсхолдеры `{count}/{name}`, ICU-плюрали и пустые значения по всем 8 локалям; затем отдельно решить судьбу `de.json`/`fr.json` и CJK-стабов (честный перевод или явно помеченный stub с fallback на `en`).

## 7. Блокеры и риски

- Фаза 0 закрыта на `23cc5a7`: продуктовый коммит `128b3fa` отправлен, локальная ветка синхронизирована с origin fast-forward'ом; остаток грязного дерева — только локальный шум (`data/runtime_diagnostics.jsonl`, `.kilo/`, `scripts/`, txt), в будущие коммиты не тащить.
- `vendor/i18n/` и удаление старых `vendor/*.umd.js` подтверждены whitelist-тестами в составе baseline Фазы 0.
- `de/fr` и CJK-стабы могут выглядеть готовыми из-за паритета ключей, но быть смысловыми копиями английского — это первый предмет Фазы 1.
- Вертикальное письмо может конфликтовать с внутренней вёрсткой AutumnNote; нужен браузерный смоук.
- Cherry-pick и Canon Extract после Accept затрагивают версии веток и аудит — делать только после baseline и с тестами конфликтов.
- Canon Extract после Accept легко превратить в неявную мутацию канона — поэтому только opt-in и только proposals; контрольный тест: Accept без флага не создаёт ни одного proposal (`README.md:357`).
- Navigator DnD без confirm-хука ломает `expected_version`/иерархию — сначала нативный путь с валидацией родителя, vendor-библиотека только как fallback (фаза 8.1).
- EPUB/DOCX через сторонние пакеты в ядре portable runtime увеличивают вес и лицензионные риски (EbookLib — AGPL): EPUB только серверным `zipfile`+`mistune`, DOCX только опционально (фаза 6).
- Paragraph Focus и подсветка повторов не должны мутировать внутреннюю DOM-структуру AutumnNote — только CSS-классы и публичный API редактора (фазы 2 и 7).
- Обратный риск градиента заимствования: самописная DnD/графовая механика «с нуля» обычно хуже готового vendor по доступности (клавиатура, touch, откат) и поддержке браузеров — для сложных GUI-механик предпочитать квалифицированный готовый файл (фазы 7–8), а не экономию на зависимостях.

