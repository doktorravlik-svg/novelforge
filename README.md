# NovelForge Core 2.2.4 + Adapter 0.1.16.0-rc1 (Schema 0.1.15)

NovelForge предназначен прежде всего для написания рассказов и романов. Core задаёт нарративные правила;
Adapter хранит канон и состояние, строит контекст и управляет Candidate/Accepted Manuscript.
KoboldCPP поддерживается напрямую, без обязательного SillyTavern; SillyTavern остаётся дополнительным интерфейсом.

> Актуальный статус на 2026-12-13: ветка `work/novelforge-output-contract-e1-e8`, HEAD `a318e1a` синхронизирован с origin (Tier-0 fold, pinned facts, extractor `target_lang`, Lore audit-alias proposal, editor segmentation fallback, MCP write-lite). Живой журнал и следующий шаг — `Plan.md`; исторические handoff/audits ниже не переписаны.

> Исторический статус на 2026-12-09: рабочая ветка work/novelforge-output-contract-e1-e8, PR #3 открыт, main не изменён. Исправлены local test runner PYTHONPATH и Windows SQLite/subprocess cleanup; Writer Candidate auto-open и компактный результат; Writer drafting prompt; переключение writing views, контраст тем, Inspector layout и короткие viewport; по результатам аудита скрытых UI-багов (2026-12-09, см. REPORT_AUDIT_FIXES.md §17) — baseline/offline редактора, навигационные guard-и в details, ручной язык тулбара (`cfg.langManual`), превью черновиков в истории. Локали интерфейса en/ru/uk синхронизированы по ключам (576 ключей в каждой, паритет полных множеств): в uk добавлены недостававшие ключи редактора/канона, исправлены русские хвосты и машинные переводы; строки отчётов агентов вынесены в i18n (`agents.openReport`/`readOnlyComparison`/`notAccepted`/`noStateChanged`), префикс ошибки в Canon собирается через `common.error` + `": "` в `modules/canon.js`. Подробный handoff с перечнем изменений, CI и локальных шагов: docs/PROJECT_HANDOFF_2026-12-05.md. Windows/KoboldCpp live-проверки после этих исправлений ещё нужно выполнить локально.

---

## 1. Состав комплекта

| Файл | Назначение |
|---|---|
| `NovelForge_v2.2.4.json` | Ядро: 83 промпт-модуля, `prompt_order`, `requires` (в `novelforge_meta`). |
| `novelforge_contract.schema.json` | Машиночитаемая JSON-Schema (единый источник истины для валидатора и документации). |
| `novelforge_fields.registry.json` | Реестр полей: `default_scope_policy: quarantine`, динамические пути (`relationship.trust.<entity_id>` и др.). |
| `novelforge_adapter.sql` | Схема SQLite (WAL, FK, provenance, branch snapshots, manuscript hierarchy, branch-scoped notes/beats, immutable scene/chapter draft versions, accepted pointers и append-only audit). |
| `novelforge_adapter/` | Каноническая модульная реализация Adapter: schema, branches, drafts, ledger, lifecycle, orchestration, Freeform, Candidates, Context, Writing hierarchy и common infrastructure. |
| `novelforge_adapter0.1.4.py` | Совместимый фасад исторического имени; основная реализация находится в `novelforge_adapter/`. |
| `novelforge_adapter0_1_10.py` | Рекомендуемый совместимый shim для импорта текущего Adapter 0.1.16.0-rc1; Schema 0.1.15. Старые import aliases сохранены. |
| `novelforge_runtime/` | Provider-neutral Standalone Runtime: KoboldCPP и OpenAI-compatible Chat Completions, Core Prompt Builder, streaming/cancellation, Candidate/RP orchestration, CLI, Diagnostics и loopback-only Authoring UI/API. Включает `mcp_server.py` — тонкий MCP stdio-адаптер (JSON-RPC 2.0, 12 инструментов) поверх loopback REST API: `python -m novelforge_runtime.mcp_server --api-base http://127.0.0.1:8765`. Write-lite ограничен pending Canon Proposals: `list_canon_proposals` (read-only) и `propose_canon_records` (только `extract_records` с `expected_version`+`reason`); review/apply через MCP недоступны — `approve → apply` остаётся в UI. UI: полнотекстовый поиск по рукописи/канону в палитре Ctrl+K (`/api/search`) и быстрая карточка сущности по клику в редакторе. |
| `sillytavern-extension/` | Необязательное browser extension: выбор target, Candidate list, Review/Reject/Accept и lifecycle hooks. |
| `sillytavern-server-plugin/` | Необязательный локальный RPC bridge с постоянным Python worker. |
| `test_novelforge_complete.py` | Единый автотест: Infrastructure (30) + Integration (19) + Compatibility (14) = 63. Exit 0 = 100%. Дополнительно CI запускает миграционные, Writing hierarchy/state, draft/acceptance, snapshot, provenance, Branch Manager и Writing Context Builder тесты. |
| `run_behavioral_tests.py` | Однопроходный прогон 12 поведенческих сценариев с KoboldCPP (Chat Completions, полный активный Core prompt). |
| `behavioral_scenarios.json` | 12 сценариев (B01–B12) для поведенческого прогона. |
| `behavioral_report.txt` | Отчёт последнего поведенческого прогона. |
| `compat_check.py` | Compatibility Checker 0.2 (Core ↔ Adapter ↔ Schema ↔ Registry ↔ SQL). |
| `contract_smoke_check.py` | Прежний smoke-check (исторический, для 2.2.3). |
| `st_roundtrip.py` | Сравнение структуры экспорта/импорта пресета SillyTavern. |
| `budget_measure.py` | Измерение активного бюджета токенов (реальный Gemma-токенизатор). |
| `exported.json` | Экспорт **пресета** NovelForge из SillyTavern (для round-trip). |
| `old/` | Предыдущие версии адаптера (0.1.1, 0.1.2). |

---

## 2. Установка

```bash
# Python 3.14
pip install transformers sentencepiece protobuf requests
```

Для реального токенизатора Gemma репозиторий `google/gemma-4-26B-A4B-it` (Apache 2.0, без гейтинга).
При недоступности сети `budget_measure.py` переходит на символьную оценку (флаг ESTIMATE).

---

## 3. Быстрый старт

```bash
# 1) Автотесты (инфраструктура + интеграция + совместимость) — 100%
python test_novelforge_complete.py
python tests/test_adapter_019_writing_drafts.py
python tests/test_adapter_0110_writing_context.py

# 2) Совместимость Core/Adapter/Schema/SQL
python compat_check.py

# 3) Бюджет токенов (реальный Gemma)
python budget_measure.py

# 4) Поведенческие тесты (нужен запущенный KoboldCPP)
python run_behavioral_tests.py --profile log --api-server http://127.0.0.1:5001/v1

# 5) Round-trip пресета ST (нужен exported.json)
python st_roundtrip.py
```

---

### Standalone Authoring UI (MVP)

Запуск локального интерфейса автора (по умолчанию `http://127.0.0.1:8765`):

```bash
python -m novelforge_runtime serve
```

UI работает без SillyTavern и использует выбранный Runtime provider. Статический интерфейс разделён на `novelforge_runtime/web/index.html`, `style.css`, `app.js` и нативные ES-модули `modules/*.js`; Python loopback server раздаёт только явно разрешённые static assets. Редактор текста — **AutumnNote Plus v4.3.1** (MIT, 0 deps, vanilla JS, WYSIWYG): bubble toolbar, @mention, slash-команды, find & replace, Markdown export, 9 языков + украинский locale, XSS-safe sanitization. Файлы `vendor/autumnnote.umd.js` (336 KB) и `vendor/autumnnote.css` (81 KB) подключены локально, без CDN. CSP использует `script-src 'self'` (строгий) и `style-src 'self' 'unsafe-inline'` (разрешает CSS-переменные для Sheet style). UI 2.1 Authoring Desk включает: три панели Navigator / Writing Surface / Inspector, активная branch dropdown, пять Inspector tabs (Scene & Canon с collapsible advanced blocks + count badges, Agents, Candidates с provenance-тегами `[AI]`/`[Author]`/`[AI+Author]`/`[Import]`/`[?]` (семантика — `REPORT_AUDIT_FIXES.md` §19), Checks, Generate), resizable panes, компактная шапка с provider badge, тумблеры панелей с edge-restore-чипами, карточки Freeform-документов с копированием UID, clamped-превью кандидатов (4 строки) и frameless-карточки без «матрёшечных» рамок, компактные контролы боковых панелей (13px/30px; вкладки и icon-кнопки не тронуты), Zen, Paper/Obsidian/Sepia themes, local UI preferences, естественный wrap тулбара AutumnNote с вендорной темой от Sheet style, Candidate editor word count, unsaved draft guard (beforeunload) + unsaved marker в дереве. **Sheet style** — пользовательская панель настройки внешнего вида листа редактора (6 параметров: фон листа, шрифт, кегль, межстрочный интервал, ширина текста + Mobile Reader Preview 375px), сохраняется в localStorage, применяется через `themeVars` API AutumnNote. Authoring Desk включает ветки и Freeform, Project/Series/Book/Arc/Chapter/Scene hierarchy, Novel/Co-writer/Universal generation, Candidate review/reject/accept, ручную редакцию в виде новой immutable child Candidate, сравнение версий, Chapter/Scene metadata, outline, Scene Notes/Beats, Chapter Timeline, Character Location Timeline, Event Linking, read-only Impact/Stale Analysis, Agent Roles с streaming progress и cancellation, Context Pack Inspector, Canon Review (proposal → approve/reject → explicit apply), declared Continuity Review, Editorial Review, Integrity Audit, Runtime Diagnostics и управление профилями. Сервер использует Adapter и SQLite, привязывается только к loopback; SillyTavern не требуется.

Подробности о timeline/event linking/impact: [CONTINUITY_TIMELINES_AND_IMPACT.md](docs/CONTINUITY_TIMELINES_AND_IMPACT.md). UX/UI 2.0 contract и карта существующих API: [UX_UI_2_0_ARCHITECTURE.md](docs/UX_UI_2_0_ARCHITECTURE.md). Дополнительный анализ похожих систем и решений для дальнейшего развития: [REFERENCE_PROJECTS_REVIEW_2026-12-04.md](docs/REFERENCE_PROJECTS_REVIEW_2026-12-04.md).

## 4. Контракт вывода (Core 2.2.4)

- **Один `[TRACKER_UPDATE]` блок на ответ.** Записи разделяются нормативной строкой `---`.
  Повторный `type:` без `---` — ошибка парсинга.
- **Поля:** `type,id,field,scope,ref,was,now,cause,when,certainty,status` (обязательны),
  плюс `entity,links,source,reveal_condition,known_by`.
- **Массивы:** `links`, `known_by` — массивы id; `actors` в `[EVENT]` — список через запятую
  (адаптер парсит в массив).
- **Секреты:** требуют `source`, `reveal_condition` и непустой `known_by`.
- **`last_event_id`** — всегда числовой `seq` последнего события ветки (не `event_uid`).
- **Статусы:** `status` — только assertion-статус; `lifecycle_state`/`retrieval_state`
  назначает адаптер, не модель.

Схема: `novelforge_contract.schema.json` (definitions: `event`, `tracker_update_record`,
`summary_chapter`, `summary_arc`, `summary_global`, `init_character`, `init_location`).

---

## 5. Архитектура адаптера (Schema 0.1.15 / Adapter 0.1.16.0-rc1)

### 5.1. Хранилище (SQLite, WAL)
Таблицы: `meta, branches, branch_snapshots, messages, message_revisions, entities, events, ledger,
record_deps, wal, quarantine, summaries, init_cards, scene_state, writing_projects, writing_series, writing_books, writing_arcs, writing_chapters, writing_scenes, writing_object_state, writing_scene_notes, writing_scene_beats, writing_scene_drafts, writing_chapter_drafts, writing_audit, writing_freeform_documents, writing_freeform_drafts, writing_freeform_state, writing_freeform_audit`. `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`.

### 5.2. Commit (атомарный, оптимистичный)
1. `expected_version` **обязателен**; несовпадение → `VersionConflict`.
2. Валидация + контентная дедупликация (regenerate с тем же содержимым → `noop`).
3. `BEGIN IMMEDIATE`; повторная проверка версии; `UPDATE ... WHERE state_version=?` с `rowcount==1`.
4. WAL: `prepared → applied → verified → committed` (с `pre_image`/`staged`).
5. Read-back: сверка `content_hash`, `record_uid`, количества до `committed`.
6. UPSERT `ON CONFLICT(branch_uid, idempotency_key)` — сохраняет `record_uid`, `record_version+1`.

### 5.3. Восстановление при запуске
Незавершённые WAL-транзакции: `prepared` → откат; `applied/verified` → сверка данных и
дозапись версии или откат. Идемпотентно, без дублей.

### 5.4. Трёхосевой ACL (`KnowledgeAccessController`)
`can_inject` (контекст), `can_act_on` (действия персонажа), `can_narrate` (POV-повествование).
`known_by` — массив. Секрет без `known_by` отклоняется валидатором.

### 5.5. Жизненный цикл
`on_swipe` (обратимо, не трогает `tombstoned/invalidated`), `on_delete` (tombstone + каскад по
`record_deps`), `on_edit` (invalidates по ревизии). Все lifecycle updates проекций ограничены owning branch_uid.

### 5.6. EventManager / INIT / SCENE / SUMMARY
`ingest_events`: `E# → event_uid`, уникальность `seq`, запись в `events`.
`save_inits`/`save_summaries`/`save_scenes`: персист `INIT:CHARACTER/LOCATION`, `SCENE` (L1
рабочее состояние: регион, локация, время, погода, присутствующие, цель, незавершённые действия,
намерения, крючки), `SUMMARY:CHAPTER/ARC/GLOBAL`.

---

### 5.7 Branch Manager (0.1.6)

Fork выполняется атомарно: фиксирует parent state_version, сохраняет immutable JSON snapshot + SHA-256, материализует независимые child projections и remaps Event/Ledger/Entity/dependency IDs. Parent lifecycle не меняет child copies; nested forks наследуют текущую проекцию child. Legacy branches без snapshot fail closed.

#### 5.8 Writing hierarchy (0.1.7-A)

Добавлена общая, независимая от веток структура рукописи: Project → optional Series → Book → optional Arc → Chapter → Scene. Book без Series и Chapter без Arc поддерживаются. Composite foreign keys защищают принадлежность Series к Project и Arc к Book; уникальные индексы защищают порядок внутри родителя. В 0.1.8 добавлены branch-scoped `writing_object_state`, Scene Notes и необязательные Scene Beats. Новые fork snapshots включают эти таблицы; Note/Beat UID перемапливаются, структурные UID сохраняются. Изменения writing state автоматически увеличивают `branch.state_version`; материализация fork устанавливает дочернюю ветку на собственную базовую версию 0. В 0.1.9 добавлены immutable draft versions, explicit acceptance, audit и draft-aware snapshot format 3. Context Builder (P1.7-D) реализован в Adapter 0.1.10. Authoring Desk теперь предоставляет hierarchy CRUD, Scene/Chapter authoring, Candidate comparison/manual child revisions, Context Pack Inspector, Canon Proposal Review UI, declared Continuity editor/review, Editorial Review и Integrity Audit. См. актуальную матрицу в docs/PROJECT_HANDOFF_2026-12-04.md.



#### 5.9 Writing Draft Manager (0.1.9 / P1.7-C)

- writing_scene_drafts и writing_chapter_drafts хранят неизменяемые версии текста с branch/object-scoped version numbers, SHA-256, источником, provenance и parent-draft link.
- Новая редакция/patch создаёт отдельную версию; содержимое, provenance и parent link нельзя перезаписать или удалить.
- Жизненный цикл: candidate → review → accepted либо candidate/review → rejected; прежняя принятая версия становится archived.
- accept_draft() проверяет branch state version, объект, принадлежность draft, content hash и текущий accepted pointer; в одной транзакции обновляет статус, audit и pointer. Pointer обязан ссылаться на accepted draft того же branch и manuscript object.
- writing_audit — append-only журнал candidate/patch/review/reject/accept; сохраняет actor, reason, hashes и message/swipe/revision provenance.
- Candidate creation, review и rejection не меняют accepted manuscript pointer. Acceptance не создаёт Canon/Events/INIT/SUMMARY и не вызывает LLM.
- Fork snapshot format 3 включает всю историю drafts и audit, remaps draft/audit UIDs, parent-draft links и accepted pointers; исходная provenance остаётся ссылкой на источник. Child получает собственные копии и базовый state_version=0.
- API детерминированный: create_draft, list_drafts, review_draft, reject_draft, accept_draft. Для каждой мутации обязателен expected_version.
### 5.10 Writing Context Builder (0.1.10 / P1.7-D, Adapter 0.1.16.0-rc1)

`build_writing_context()` формирует ограниченный manuscript-aware Context Pack для Novel / Co-writer:
- текущая Chapter/Scene identity и доступный outline;
- активные Scene Notes;
- Scene Beats только по явному запросу;
- компактный индекс соседних сцен, без полного текста соседних сцен;
- выбранный draft целиком только для явной задачи Revision;
- существующий L1-L5 Canon/Knowledge контекст с единым повторным ранжированием и token budget;
- авторски закреплённые факты `pinned_facts` (ключи ledger `type:id:field` в project `metadata`, запись через `/api/project/metadata` с `expected_version`): после ACL/POV-фильтрации совпавший факт не отбрасывается по бюджету наравне с `NEVER_DROP`; pinning не расширяет ACL и не снимает защиту `NEVER_DROP`;
- source map: layer, source ID, причина включения и token cost; dropped entries содержат причину исключения.

RP возвращает обычный L1-L5 context и не получает непрошенный manuscript context. Отсутствие outline/notes/beats не блокирует генерацию. Если обязательный target или выбранный revision draft не помещается в бюджет, операция fail-closed, без молчаливого усечения. Никаких LLM-вызовов и автоматических изменений Canon.

Schema 0.1.15; Adapter release — 0.1.16.0-rc1. Для Freeform/Scene/Chapter можно явно выбрать исходный Candidate в задаче Revision; исходная версия включается в bounded context, новая Candidate связывается с родителем и остаётся отдельной неизменяемой версией.

### 5.11 Multilingual full-text search, morphology and analytics (Schema 0.1.14 / 0.1.15, Adapter 0.1.16.0-rc1)

- **FTS5 `fts_narrative`** (virtual table, `prefix='2 3 4'`, `unicode61 remove_diacritics 2`) синхронизируется `AFTER INSERT/UPDATE/DELETE` триггерами на принятых черновиках, активных Scene Notes и активном ledger (`_mig_0114`/`_mig_0115`). Это производное состояние: не хэшируется, не форкается, не участвует в integrity-проверках.
- **`SearchMixin.search_narrative(branch_uid, query, pov_char, participants, kinds, limit, lang)`** — ранжирование `bm25(fts_narrative, 0,0,0,0, 2.0, 1.0)` (title 2× body), нативный `snippet()`, over-fetch `limit*4` до ACL-фильтрации (секреты не вытесняют видимые строки), story-alias расширение (`story_aliases`: короткое имя → канонический id, напр. «artem» → «chr_artem»).
- **Морфология (`morphology.py`, zero-dependency)**: Unicode casefold + NFC, орфографические варианты (ё↔е, ґ↔г, ß↔ss, ä↔ae…), script-aware токенизатор (дефис/апостроф), аффиксный стеммер ru/uk/en/de/романские/pl/cs, супплетивные группы (діти/дитина, go/went…), CJK-биграммы/префикс, RTL-клитики, Capitalization Guard (только кириллица), стоп-слова + NEAR. Tier-0 `fold_diacritics()` (NFC + casefold + strip Mn) — только ключ сравнения для fuzzy duplicate detection: не индексация, не отображение и не кросс-script транслитерация; разные скрипты остаются разными ключами.
- **`build_writing_context(..., search_query=..., search_lang=...)`** добавляет блок W5 `writing_retrieval` (POV-фильтр, дедуп с L1-L4/W0-W4). `AgentRoleRunner` автоматически формирует `search_query` для `continuity_editor`/`planner` (авто-RAG).
- **`AnalyticsMixin`** (read-only, branch-scoped): `export_branch_markdown` (Book→Chapter→Scene, scope по `story_uid`), `diff_drafts` (посентенсный `difflib`), `analyze_writing_metrics` (слова/предложения/диалоги/частота персонажей, word-boundary), `get_entity_state_at_event` (point-in-time, ACL), `audit_narrative_threads` (незакрытые promise/thread/seed), `find_repeated_phrases` (тавтологии).
- **Freeform-черновики** выровнены со scene/chapter (`_mig_0113`: no-delete, статус-машина, валидация accepted-указателя).

## 6. Тесты

### 6.1. Автотесты (`test_novelforge_complete.py`) — 63/63 (актуальный CI)
- **I. Infrastructure (30):** версия, optimistic lock, карантин, парсер `---`, immutable-guard,
  fail-closed поля, POV-ACL, изоляция веток, UPSERT, идемпотентность, secret+known_by,
  события/ref, INIT+SUMMARY, restart, трёхосевой ACL, off-screen, escaped pipe.
- **II. Integration (19):** swipe/tombstone, повторный swipe, delete-cascade, конкурентность
  (один commit + один conflict, без дублей), отсутствие утечки веток, полный цикл, crash@applied,
  on_edit, regenerate-idempotent.
- **III. Compatibility (14):** словари, `REQUIRED_UPDATE`, `REC_TYPES` (16), `SUMMARY_KINDS`,
  `NEVER_DROP ⊆ REC_TYPES`, версия/CORE_COMPAT, синхронность prompts/order, `---`,
  `last_event_id`, отсутствие прямых кавычек.

### 6.2. Поведенческие (`run_behavioral_tests.py`) — 12/12 Production gate
- Профиль по умолчанию `stable` (temp 0.75, min_p 0.06, presence 0, DRY 0.8/1.75/2).
- Один проход с полным Core-промптом (без искусственных `<thoughts>/<plans>`).
- Системный промпт = весь активный Core (ранее раннер использовал голую модель — исправлено P0).
- Prompt Itemization выводит список enabled-модулей с порядком и размером перед прогоном.
- Зачёт: ≥2/3 прогонов `PASS` по прозе И `contract_ok=TRUE` на всех прогонах; `BLOCKED`/`NEEDS_REVIEW`/`FAIL` не засчитываются.
- B12 (runtime_compat) перенесён в инфраструктурный набор (`st_roundtrip.py`).
- B13 (no_system_leak) добавлен с автоматической regex-проверкой утечки идентификаторов.
- Контракт-gate: после каждого прогона ответ модели отправляется в `adapter.orchestrate()`;
  сценарий считается PASS только если и проза прошла, и служебные блоки валидны (нет ошибок парсинга, нет карантина).
- Исторический KoboldCPP stable прогон показывал прозу 12/12 PASS и Output Contract 0/12 PASS. Он выполнен до текущих изменений и не воспроизведён с актуальным полным Registry и case-level diagnostics.
- Новый live gate описан в `docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md`; его запуск требует доступного локального KoboldCPP и модели. CI проверяет валидатор/Adapter, но не соответствие реальной модели контракту.
    (нет `type:`, `scope {mutable}` вместо `scope: mutable`, отсутствует `when` с запятой,
    неверный формат `ref` и т.д.) → адаптер отправляет в карантин, память не сохраняется.
  - Это не дефект раннера — это честное состояние памяти: без валидных блоков Hybrid Memory не работает.

### 6.3. Writing hierarchy and branch-scoped state (Adapter 0.1.8)
- Fresh schema и миграции 0.1.6 → 0.1.7 → 0.1.8.
- Standalone Book / Chapter без Arc / Series, составные FK на принадлежность родителей.
- Проверка уникальности порядка, story_uid и неизменности структурных UID.
- Результат CI: PASS.

### 6.4. Writing drafts and acceptance (Adapter 0.1.9)
- Candidate versions are immutable and patch-linked; chapter and scene drafts have independent version sequences.
- Explicit review/reject/accept; one accepted pointer per branch/object; acceptance advances branch version exactly once.
- Audit is append-only; stale version and cross-branch pointer attempts fail closed.
- Fork snapshots remap draft IDs, parent links, audit IDs and accepted pointers; parent/child and nested-fork histories remain isolated.

### 6.5. Writing Context Builder (Adapter 0.1.10)
- `tests/test_adapter_0110_writing_context.py` checks Novel context selection, optional Beats, explicit Revision draft injection, no implicit draft injection, RP isolation, missing-outline behavior, branch-local status, source map, RP budget forwarding, scene-window validation, and fail-closed budget handling.
- `tests/test_adapter_019_writing_drafts.py` also verifies append-only audit, atomic rollback on acceptance failure, invalid status transitions and stale competing acceptance.
- Standalone Authoring UI/API, Adapter list methods и Runtime проходят CI run 47281342965: PASS; этот CI не заменяет live KoboldCPP behavioral gate.

### 6.6. Round-trip (`st_roundtrip.py`)
Сравнивает `identifiers/order/content` (жёсткий гейт). `enabled`-флаги — NOTE: ST сбрасывает
`enabled:false`→`true` (известное ограничение).

### 6.7. Бюджет (`budget_measure.py`)
Реальный токенизатор Gemma → **5908 < 6000**. Компенсация: отключены
`engine_theme_consistency`, `engine_chapter_structure` (в `prompts` и `prompt_order`).

---

## 7. Чек-лист production-ready

- [x] `test_novelforge_complete.py` → 63/63 PASS
- [x] `budget_measure.py` → 5874 < 6000 (REAL Gemma)
- [x] `st_roundtrip.py` → ROUND-TRIP OK (структура)
- [ ] Live KoboldCPP behavioral gate на текущем Adapter 0.1.16.0-rc1: проза и Output Contract должны быть проверены отдельно; старый 0/12 результат не считается текущим
- [ ] В SillyTavern после импорта отключить `engine_theme_consistency` и `engine_chapter_structure`
      (ST возвращает `enabled:true`), иначе бюджет в ST ~6009.
- [ ] Отключить конфликтующие расширения ST: Stepped Thinking, Guided Generations, Prose Polisher,
      Dialogue Colors.
- [ ] Профиль sampling: Stable (temp 0.75, min_p 0.06) или Balanced (temp 0.95, top_p 0.92, DRY).
- [ ] Prompt Inspector: system-роль занята модулями NovelForge, без чужих `<thoughts>/<plans>`.

---

## 8. Диагностика

| Симптом | Причина | Действие |
|---|---|---|
| `ROUND-TRIP FAIL: не содержит 'prompts'` | Экспортированы настройки сэмплера, не пресет | Экспортировать пресет (Prompt Manager) |
| `budget 401 / gated` | Gemma gated/неверный id | Использовать `google/gemma-4-26B-A4B-it` (без гейтинга) |
| `budget > 6000` | ST вернул `enabled:true` двум модулям | Отключить их в пресете ST |
| Поведение: пустой ответ | KoboldCPP недоступен/таймаут | Проверить `--api-server`, порт 5001 |
| Поведение: утечка `<thoughts>` | Мета-блоки в ответе | Санитайзинг уже включён; отключить расширения ST |
| `02 optimistic lock` FAIL | Нет `BEGIN IMMEDIATE` | Проверить `Adapter.commit` |
| `11 UPSERT` FAIL | INSERT вместо ON CONFLICT | Проверить `_apply_staged` |

---

## 9. Версии

- **Adapter 0.1.16.0-rc1** — Schema 0.1.15: multilingual FTS5 search (`search_narrative`, `morphology.py`), `AnalyticsMixin` (Markdown export, sentence diff, metrics, point-in-time state, thread audit, repetition), story aliases, auto-RAG for continuity_editor/planner, freeform draft integrity triggers (`_mig_0113`–`_mig_0115`). Пакет 2026-12-13 (`a318e1a`, без изменения Schema/Adapter release): Tier-0 fold, pinned facts, extractor `target_lang`, Lore audit-alias proposal, editor `Intl.Segmenter` fallback, MCP write-lite.
- **Adapter 0.1.13.0-rc1** — Schema 0.1.12: modular Adapter, Freeform documents/Candidates, explicit revision ancestry, strict raw Output Contract validation, Standalone KoboldCPP Runtime and optional SillyTavern bridge.
- **Adapter 0.1.10** — P1.7-D: bounded manuscript-aware Context Builder, Novel/Co-writer target context, optional Beats, explicit revision draft selection, RP isolation, source map and token budget.
- **Adapter 0.1.9** — P1.7-C: immutable Scene/Chapter candidate drafts, version history, patch links, explicit review/reject/accept, accepted pointer guards, append-only audit и fork snapshot format 3 с полной изоляцией draft history.
- **Core 2.2.4** — контракт-синхронизация (массивы `known_by/links/actors`, грамматики SUMMARY/INIT).
- **Adapter 0.1.4** — P0/P1 фиксы: массивы, полный rollback, миграции, orchestrate, FK, слой SCENE
  (Schema + парсер + таблица scene_state + build_context), сохранение events/INIT/SCENE/SUMMARY.
- **Compatibility Checker 0.2** — полная проверка Core↔Adapter↔Schema↔SQL.
- Предыдущие: Core 2.2.2/2.2.3, Adapter 0.1.1/0.1.2 (в `old/`).


## Текущий статус Adapter 0.1.16.0-rc1 (2026-12-06)

- Core 2.2.4 сохранён; Schema 0.1.15; Adapter release 0.1.16.0-rc1.
- Модульный Adapter, compatibility shims, migrations, provenance, L1-L5 context, hierarchy, immutable drafts/acceptance/audit и branch snapshots: CI PASS.
- Freeform documents/Candidates, явная Revision для Freeform/Scene/Chapter, freeform integrity triggers (`_mig_0113`): CI PASS.
- Multilingual FTS5 search (`_mig_0114`/`_mig_0115`), zero-dep morphology, story aliases, auto-RAG, `AnalyticsMixin`: CI PASS (307 tests).
- Standalone KoboldCPP Runtime/CLI и SillyTavern extension/server worker: CI PASS.
- Последний проверенный workflow: run 47280210309, commit `8aea6b684638da5b512b6ad180a7020d659f6d9b` — PASS (21 шаг).
- P1.7-E Authoring Desk MVP реализован: Project/Series/Book/Arc/Chapter/Scene hierarchy CRUD, Freeform documents, Candidate generation/review/reject/accept/manual child revisions, Candidate comparison, Canon Proposal Review, Scene metadata/notes/beats, Chapter/Character timelines, Event Linking, Impact/Stale, Context Inspector, Agent Roles, Saved Reports, Editorial Review и Integrity Audit. UI 2.1 Authoring Desk теперь перестраивает эти функции в три панели с 5-ю вкладками Inspector (Scene & Canon с collapsible advanced blocks + count badges, Agents, Candidates с provenance badges, Checks, Generate), unsaved draft guard, Sheet style с Mobile Reader Preview (375px), украинский locale в селекторе языка; richer nested tree, drag-and-drop, inline diff/annotations, command palette и визуальный workflow builder остаются следующими итерациями.
- Live KoboldCPP/Gemma generation и актуальный Output Contract behavioral gate остаются непроверенными.
- Работа ведётся изолированно в `work/novelforge-output-contract-e1-e8`; PR #3 открыт. `main` в этой серии изменений не менялся.

### Standalone database backup / restore

The local Runtime supports verified SQLite backups without SillyTavern:

```powershell
python -m novelforge_runtime --db .\\data\\novelforge.db backup --output .\\backups\\novelforge.db
```

Restore is intentionally destructive and requires an explicit confirmation. Close every NovelForge process first; the current database is preserved as `.pre-restore`:

```powershell
python -m novelforge_runtime --db .\\data\\novelforge.db restore --input .\\backups\\novelforge.db --confirm-restore
```

Both operations use SQLite's online backup API and validate `integrity_check`, foreign keys and the NovelForge schema marker before replacing a file. Restore refuses to proceed when SQLite WAL/SHM sidecars remain, rather than risking an inconsistent live database.


### KoboldCPP Runtime profiles

The Standalone Runtime includes read-only built-ins: `stable`, `balanced`, `creative` and `precise`.
Select one for generation or the local UI:

```powershell
python -m novelforge_runtime --db .\\data\\novelforge.db generate --branch main --prompt "Write the next scene" --profile-name stable
python -m novelforge_runtime --db .\\data\\novelforge.db serve --profile-name balanced
python -m novelforge_runtime --db .\\data\\novelforge.db profile list
```

Custom profiles are imported from a JSON object and stored atomically in `data/runtime_profiles.json`:

```powershell
python -m novelforge_runtime profile import --name my-novel --file .\\my-profile.json
python -m novelforge_runtime profile show --name my-novel
```

Built-in profiles cannot be overwritten or deleted. Custom values are validated against supported KoboldCPP sampling fields and safe ranges before use.


### Windows double-click launcher

For Windows users, run `setup_novelforge.bat` once, edit the generated `novelforge.local.bat` if your KoboldCPP endpoint or file paths differ, then double-click `novelforge_menu.bat`.

The menu provides:
- Start the local Authoring UI (loopback only, `127.0.0.1:8765`)
- Check KoboldCPP and required local files
- Initialize a story branch and first Freeform document
- Create a verified database backup
- Restore a verified backup after explicit confirmation
- List Runtime profiles
- Open the repository folder

The launcher uses the existing Python CLI; it does not require PowerShell. It expects Python 3.10+ available as `python`, and KoboldCPP to be started separately. The generated `novelforge.local.bat` is local configuration and should not be committed if it contains machine-specific paths.

### Canon Proposal workflow (Adapter Schema 0.1.12)

Candidate state blocks can be extracted into immutable, pending Canon Proposals. Each proposal retains its source Candidate and payload hash. Review is explicit; rejection is terminal; approval does not mutate Canon. Only the separate `apply` action commits an approved record through the existing branch-aware Ledger validator and event-reference checks. Proposal lifecycle actions are append-only audited.

CLI examples:

```bat
python -m novelforge_runtime canon extract --branch main --target-type freeform --target DOCUMENT_UID --draft CANDIDATE_UID
python -m novelforge_runtime canon list --branch main
python -m novelforge_runtime canon approve --branch main --proposal PROPOSAL_UID --reason "Checked against manuscript"
python -m novelforge_runtime canon apply --branch main --proposal PROPOSAL_UID --reason "Explicit author approval"
```

The local API exposes `GET/POST /api/canon-proposals` for the same workflow. Generation never invokes proposal extraction or Canon application implicitly; deterministic post-Accept extraction remains opt-in in project metadata, while the LLM extractor is an explicit job via `POST /api/canon-extract` (`GET /api/canon-extract/status`). The LLM extractor accepts optional `target_lang` from the ISO 639-1 allowlist in `canon_extract.py`; it refuses a nonzero profile `max_tokens < 2000` before calling the provider, and a script-level `lang_mismatch` is fail-soft (validated proposals are kept for review). Lore audit actions are proposals only: the audit toolbar can propose an alias for the first duplicate pair via `extract_records` (`character.name`/`location.name`, `expected_version` + `reason`). MCP write-lite (`list_canon_proposals`, `propose_canon_records`) can list/create pending proposals only; review and apply remain UI actions.


## Актуальное состояние разработки (2026-12-13)

Пакет lore-runtime (`a318e1a`) завершён и запушен: Tier-0 сравнение без транслитерации, pinned facts после ACL, extractor `target_lang` с fail-soft `lang_mismatch`, достижимый Lore audit-alias proposal (только первая duplicate-пара), editor segmentation с `Intl.Segmenter` feature-detect и fallback, MCP write-lite только для pending Canon Proposals. Локали: 920 ключей в каждом из 8 UI-словарей, паритет с `en` — 0 расхождений. Актуальный журнал и следующий шаг — `Plan.md`.

## Актуальное состояние разработки (2026-12-10)

UI compaction Blocks 1–4 и follow-up стабилизации (toolbar cascade cleanup, layout follow-up 5, matryoshka frames + компактные контролы боковых панелей) закрыты на ветке `work/novelforge-output-contract-e1-e8` коммитом `7dab61f`; журнал — `Plan.md`. Ключевое UI-поведение: компактная шапка с provider badge и скрытым `#connection.sr-only`, тумблеры панелей с edge-restore-чипами, карточки Freeform-документов с копированием UID, clamped-превью кандидатов (4 строки) и frameless-карточки без «матрёшечных» рамок, компактные контролы боковых панелей (13px/30px; вкладки и icon-кнопки не тронуты), естественный wrap тулбара AutumnNote с вендорной темой от Sheet style (`slate`/`oled` или `data-theme="obsidian"` → `dark`). Прочее актуальное состояние — без изменений ниже.

## Актуальное состояние разработки (2026-12-04)

Provider-neutral Runtime не ограничен KoboldCPP: стандартный интерфейс использует KoboldCPP transport либо OpenAI-compatible Chat Completions transport. OpenAI, OpenRouter, LM Studio, llama.cpp server, vLLM и Ollama OpenAI-compatible endpoint задаются через data/providers.json; секреты поступают только из переменных окружения. Native Anthropic Messages и Google Gemini API transports в NovelForge пока не реализованы. Хотя текущие KoboldCpp версии предоставляют собственный `/v1/messages`, NovelForge пока использует его `/v1/chat/completions` endpoint; см. docs/MODEL_PROVIDERS.md.

Canon Proposals, declared Continuity Review и Editorial Review уже реализованы. Editorial Review агрегирует детерминированные проверки и авторские декларации; это не семантический LLM-анализ прозы. Подробное текущее состояние, приоритеты, границы проверки и инструкция восстановления работы: docs/PROJECT_HANDOFF_2026-12-04.md.

Последний кодовый HEAD с полным CI PASS: `b7d721ae61d59b3d724e50f581e81545d9d1d872` (Push run 47349972221, PR run 47349981303). После этого обновлена документация; GitHub Actions для актуального документационного HEAD см. в Actions/PR #3. CI/socket-fixture tests не заменяют запуск на локальном Windows, живом KoboldCPP/Gemma, других реальных provider endpoints или внутри SillyTavern 1.19.1.


### Agent Roles

Agent Roles доступны через standalone CLI и Authoring Desk: Planner, Writer, Continuity Editor, Line Editor и Reader. Writer создаёт Candidate через существующий generation workflow; остальные роли возвращают только отчёты. Запуск каждой роли явный, скрытой цепочки нет. HTTP API использует background jobs с streaming progress и cancellation. Review reports сначала ephemeral; автор может явно сохранить их в immutable `agent_reports`, затем просматривать историю, копировать, экспортировать Markdown и сравнивать. Сохранённые отчёты branch-scoped и входят в backup/restore. См. `docs/AGENT_ROLES.md` и `docs/AGENT_REPORT_PERSISTENCE_DESIGN.md`.

### Agent Reports (Adapter Schema 0.1.12)

Review-role reports (Planner, Continuity Editor, Line Editor, Reader) can be explicitly saved to the separate immutable `agent_reports` table. Saving does not change manuscript, Candidate status, Canon, or branch state_version. Reports remain attached to their source branch and are not copied into forks; SQLite backup/restore includes them. See `docs/AGENT_REPORT_PERSISTENCE_DESIGN.md`.
