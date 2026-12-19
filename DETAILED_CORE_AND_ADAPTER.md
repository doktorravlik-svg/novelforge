# NovelForge v2.2.4 — подробное описание Core и Adapter 0.1.4

Документ детализирует устройство ядра-промпта (`NovelForge_v2.2.4.json`) и runtime-адаптера
(`novelforge_adapter0.1.4.py`). Все сведения извлечены непосредственно из файлов.

---

# ЧАСТЬ I. Core 2.2.4

## 1. Общие сведения

| Поле | Значение |
|---|---|
| `name` | NovelForge v2.2.4 Core - Contract Sync (Gemma 4 26B MoE, KoboldCPP + SillyTavern) |
| `version` | `2.2.4` |
| `model` | `gemma-4-26b-a4b` |
| `backend` | `koboldcpp` |
| Модулей | 83 (`prompts`), столько же в `prompt_order` |
| Роль всех модулей | `system` |

Верхнеуровневые ключи: `name, version, model, backend, description, settings_reference,
prompts, prompt_order, novelforge_meta`.

`settings_reference` (референс сэмплинга): `temperature 0.95, top_p 0.92, top_k 64, min_p 0.04,
repetition_penalty 1.0, max_context 131072, max_tokens 16384, dry_multiplier 0.8, dry_base 1.75,
dry_allowed_length 2`.

## 2. Категории модулей (83)

### 2.1. Core (1–10) — базовые правила
`core_instruction_hierarchy` (иерархия инструкций), `core_writing_guide`, `core_grounded_prose`
(проза без мета-комментариев), `core_russian_format` (русский язык/жанр), `core_user_agency`
(не писать за персонажа игрока), `core_story_memory` (память/канон), `core_uncertainty`
(неопределённость), `core_context_awareness`, `core_output_contract` (формат вывода),
`core_model_config` (выключен, справочный).

### 2.2. Engine (11–32) — «движки» мира/персонажей/сцены
- Персонажи: `engine_character_core` (психология, лимиты, эмоц. непрерывность),
  `engine_character_perception` (восприятие vs интерпретация), `engine_character_social`
  (голос, память, отношения), `engine_npc_autonomy` (инициатива NPC).
- Мир: `engine_world_core` (правила, география, реактивность), `engine_factions` (выкл.).
- Время: `engine_timeline` (хронология, путешествия), `engine_causality` (причина→следствие),
  `engine_scene_continuity` (физическая непрерывность).
- Знание: `engine_knowledge` (эпистемика, поток информации), `engine_mystery_logic` (выкл.).
- Нарратив: `engine_plot_threads`, `engine_foreshadow_payoff`, `engine_character_arcs`,
  `engine_theme_consistency` (выкл.), `engine_chapter_structure` (выкл.),
  `engine_narrative_relevance` (фильтр релевантности).
- Сцена/взаимодействие: `engine_pacing`, `engine_scene_director`,
  `engine_failure_resolution`, `engine_dialogue_social` (выкл.), `engine_action_combat` (выкл.).

### 2.3. Memory HM (33–38) — управление памятью
`memory_priority`, `memory_event_extraction`, `memory_canon_validation`,
`memory_reconciliation` (дедуп/сверка), `memory_retrieval_guidance`, `memory_compression`
(L5-сжатие, `last_event_id` числовой).

### 2.4. Tracker (39–57) — теги состояния
`tracker_scene` (L1 рабочее состояние), `tracker_update_contract` (нормативный `---`),
`tracker_event_log` (L2 события), `tracker_character`/`tracker_location` (INIT-карточки).
Остальные (44–57) — условные: `tracker_secrets, relationship, items, parallel, timeline,
plot_threads, foreshadowing, promises, quests, factions, wounds, resources, knowledge, clues`
(все выключены по умолчанию, включаются по контексту).

### 2.5. Режимы/автономия/POV/стиль/тон (58–83)
- Режимы (pick_one `execution_mode`): `mode_universal_hybrid` (вкл.),
  `mode_novel_pure, mode_roleplay_strict, mode_cowriter, mode_director` (выкл.).
- Автономия (`autonomy_level`): `autonomy_balanced` (вкл.), `passive/proactive` (выкл.).
- POV (`pov_tense`): `pov_3rd_limited_past` (вкл.), `1st_past, 1st_present, 3rd_omniscient` (выкл.).
- Стиль (`style_module`): `style_minimal` (вкл.), остальные 8 (выкл.).
- Тон (`tonal_range`): `tonal_literary` (вкл.), `gritty/epic/intimate/technoir` (выкл.).
- `post_history` (вкл.) — director's note.

## 3. `prompt_order`
83 записи `{identifier, enabled}` в том же порядке, что и `prompts`. Порядок = порядок
склейки системного промпта. `enabled` синхронны с `prompts`.

## 4. `novelforge_meta`

### 4.1. `pick_one` (взаимоисключающие группы)
`["execution_mode","autonomy_level","pov_tense","style_module","tonal_range"]` — ровно один
модуль из каждой группы должен быть активен.

### 4.2. `groups`
Отображение `identifier → group` для всех 25 модулей режимов/автономии/POV/стиля/тона.

### 4.3. `requires` (DAG зависимостей, 46 рёбер)
Примеры: `engine_character_social → engine_character_core`; `engine_timeline → engine_world_core`;
`engine_causality → engine_timeline`; `memory_compression → memory_priority, memory_event_extraction`;
`tracker_update_contract → core_output_contract`; `tracker_event_log → memory_event_extraction`;
`mode_* / autonomy_* → core_user_agency`. Адаптер/сборщик обязан активировать зависимости
перед зависимым модулем.

### 4.4. `st_mapping` (соответствие SillyTavern)
`working_state → /inject id=scene position=chat depth=0-2`; `events → chat lorebook из [EVENT]`;
`canon → World Info по entity (immutable защищены)`; `knowledge → WI по именам, inclusion groups
knows/does-not-know`; `summaries → Summarize + chapter archive`; `event_id_namespace → per
chat/branch`; `validation → round-trip + Prompt Itemization`.

## 5. Ключевые контракты

### 5.1. `tracker_update_contract`
- Один `[TRACKER_UPDATE]` блок на ответ; записи разделяются строкой ровно `---`.
- Повторный `type:` без `---` — ошибка парсинга.
- Обязательные поля: `type,id,field,scope,ref,was,now,cause,when,certainty,status`.
- `field` — entity-relative (`owner`, `current_location`, `trust.chr_0007`), без id.
- `links`, `known_by` — массивы id. `secret` требует `source`, `reveal_condition`, непустой `known_by`.
- `status` — только assertion; `lifecycle_state`/`retrieval_state` назначает адаптер.

### 5.2. `memory_compression`
- `last_event_id` — всегда числовой `seq` последнего события ветки.
- Формы: `[SUMMARY:CHAPTER|N|span E#-E#|last_event_id|...]`,
  `[SUMMARY:ARC|name|chapters|last_event_id|resolved|unresolved]`,
  `[SUMMARY:GLOBAL|synopsis|current_stakes|active_threads|last_event_id]`.

### 5.3. `tracker_event_log`
`[EVENT|E#|Day N HH:MM|actors|action|outcome|consequence|P1-P3]`, off-screen-вариант с
`|offscreen|channel: ...`; `actors` — список через запятую (адаптер → массив).

### 5.4. INIT-карточки
`[INIT:CHARACTER] key: value ... [/INIT:CHARACTER]` (identity обязателен),
`[INIT:LOCATION] ... [/INIT:LOCATION]`.

## 6. JSON-Schema (`novelforge_contract.schema.json`)
`definitions`: `scope, certainty, assertion_status, event_type, event, tracker_update_record,
summary_chapter, summary_arc, summary_global, init_character, init_location`.
`tracker_update_record.required` = 11 полей; `links`/`known_by` — `type: array`;
`event.actors` — `type: array`; secret-правило требует `source, reveal_condition, known_by`.

---

# ЧАСТЬ II. Adapter 0.1.4

## 7. Константы
`SCHEMA_VERSION="0.1.4"`, `CORE_COMPAT=">=2.2.4,<2.3"`, `ROLLBACK_MAX_RETRIES=3`.
Словари: `SCOPE, CERTAINTY, ASSERTION, LIFECYCLE, RETRIEVAL, RETRIEVAL_REASON, REC_TYPES (16),
REQUIRED_UPDATE (11), NEVER_DROP={promise,thread,secret} ⊆ REC_TYPES, PRIORITY_RANK,
INIT_TYPES, SUMMARY_KINDS`.

## 8. Модульные функции
| Функция | Назначение |
|---|---|
| `sha256(obj)` | Стабильный хэш канонического JSON. |
| `now_ts()` | Unix-время (int). |
| `split_pipe(s)` | Формальный разбор `\|` с экранированием (`\\\|`→`\|`, `\\\\`→`\`), ошибки. |
| `parse_event_body(body)` | Строгий разбор `[EVENT|...]` (7/9 полей, off-screen). |
| `parse_update_block(inner)` | Разбор `[TRACKER_UPDATE]` с `---`; повторный `type:` без `---` → ошибка. |
| `parse_message(text)` | Полный разбор: EVENT, TRACKER_UPDATE, INIT:*, SUMMARY:*; ошибки в `errors`. |
| `parse_known(text)` / `dump_known(items)` | `known_by` как массив (JSON, `[a,b]`, список). |

## 9. Классы

### 9.1. `SQLiteStore`
`exec, query, script, begin (BEGIN IMMEDIATE), commit, rollback, close`.
`isolation_level=None` (ручные транзакции), `row_factory=Row`, WAL, FK, `busy_timeout=5000`,
`RLock` (реентрантность для вложенных вызовов в одной транзакции).

### 9.2. `FieldRegistry`
`resolve(rec_type, field_path) → (scope, normalized_path)| (None,None)`.
Точные поля из `fields`; динамические сегменты (`relationship.trust.<entity_id>` и др.).
Неизвестный путь → `None` (fail-closed карантин).

### 9.3. `Validator`
`validate_update(rec, user_correction=False) → (verdict, detail)`, verdict ∈
`accept|reject|quarantine|conflict`. Порядок: обязательные поля → неизвестные поля (карантин) →
словари → длины → реестр → immutable-guard (до scope-mismatch) → source/reveal_condition/known_by.

### 9.4. `KnowledgeAccessController`
`can_inject(rec, pov_char, participants)`, `can_act_on(rec, character_uid)`,
`can_narrate(rec, pov_char)` — три независимые оси; `known_by` — массив; `pov_mode` limited|omniscient.

### 9.5. `Adapter` (публичный API)
| Метод | Назначение |
|---|---|
| `ensure_branch(branch_uid, story_uid, chat_uid, parent=None)` | Создать ветку. |
| `get_state_version(branch_uid)` | Текущая версия состояния. |
| `ingest_events(branch_uid, events, message_uid)` | `E#→event_uid`, уникальность `seq`, запись в `events`. |
| `resolve_ref(branch_uid, ref)` | `E# → event_uid`. |
| `commit(branch_uid, records, message_uid, swipe_uid, expected_version, user_correction=False)` | Атомарный коммит (см. §10). |
| `on_swipe / on_delete / on_edit` | Lifecycle-операции. |
| `save_inits / save_summaries` | Персист INIT/SUMMARY. |
| `build_context(branch_uid, pov_char, participants, budget=2650, tokenizer=None)` | Сборка контекста с ACL и бюджетом. |
| `close()` | Закрыть соединение. |

Внутренние: `_ensure_schema, _recover_on_startup, _wal, _tx_last_state, _tx_payload,
_apply_staged, _verify_staged, _rollback, _token_cost`.

## 10. Модель данных (SQLite)

`meta, branches, messages, entities, events, ledger, record_deps, wal, quarantine, summaries,
init_cards`.

Ключевые ограничения:
- `ledger`: `UNIQUE(branch_uid, idempotency_key)`; `idempotency_key = branch|type:id|field|ref|swipe`.
- `events`: `UNIQUE(branch_uid, seq)`; `event_uid` PK.
- `summaries`: `UNIQUE(branch_uid, kind, span_start, span_end)`, `last_event_id INTEGER NOT NULL`.
- `init_cards`: `UNIQUE(branch_uid, card_type, entity_id)`.
- FK: `ledger.branch_uid→branches`, `ledger.source_message_uid→messages`,
  `events.source_message_uid→messages`, `record_deps→ledger`.

## 11. Commit — пошагово
1. `branch_uid is None` → карантин всех записей, возврат `quarantined`.
2. `expected_version is None` → `VersionConflict`.
3. Валидация + разрешение `ref→event_uid` (неразрешённая ссылка → карантин `unresolved_ref`).
4. Контентная дедупликация: тот же факт с тем же `content_hash` под другим swipe того же
   сообщения → `noop` (regenerate с идентичным выводом).
5. `BEGIN IMMEDIATE`; повторная проверка версии (устаревшая → `VersionConflict`).
6. Пустой staged → `commit`, возврат `noop`.
7. WAL `prepared` (с `pre_image`/`staged`/`expected_version`).
8. `_apply_staged` — UPSERT `ON CONFLICT(branch_uid,idempotency_key) DO UPDATE`
   (сохраняет `record_uid`, `record_version=ledger.record_version+1`).
9. WAL `applied`; `_verify_staged` (read-back `content_hash`/`record_uid`/количество).
10. WAL `verified`; `UPDATE branches SET state_version+1 WHERE state_version=expected`
    (`rowcount==1`, иначе откат + `VersionConflict`).
11. WAL `committed`; `COMMIT`.

## 12. WAL и восстановление
Состояния: `prepared|applied|verified|committed|rolled_back|needs_manual`. Каждая запись несёт
`pre_image`/`staged`. При старте `_recover_on_startup` для незавершённых txid:
`prepared` → откат; `applied/verified` → если данные на месте и версия не обновлена — дозапись
версии и `committed`, иначе откат. Идемпотентно, без дублей.

## 13. ACL и бюджет
`build_context`: только `lifecycle_state='active'`; `can_inject` и `can_narrate` (POV) → иначе
`pov_filtered`; сортировка `rank` (NEVER_DROP выше, P1>P2, transient ниже), `reverse=True`;
отсечение по `budget` (NEVER_DROP не отбрасывается); `est_tokens`.

> **Аддендум (2026-12-13, `a318e1a`; §13 выше описывает исторический Adapter 0.1.4):** ACL/POV-фильтрация применяется раньше budget-отсечения. Авторские `pinned_facts` (`type:id:field` в project `metadata`) получают never-budget-drop защиту наравне с `NEVER_DROP` только после ACL — pinned secret POV-чужим не попадает в контекст. Tier-0 `fold_diacritics()` — comparison-only ключ без транслитерации и без использования для индексации/отображения.

## 14. Инварианты (проверяются тестами)
- `expected_version` обязателен; конфликт версий не молчит.
- UPSERT сохраняет `record_uid`, инкрементит `record_version`.
- `on_swipe` не трогает `tombstoned/invalidated`; обратимо.
- Recovery не дублирует и не теряет записи.
- Ветки изолированы; секреты фильтруются по POV/known_by.
- `last_event_id` и `seq` — целые; `event_uid` — строки.
- Неизвестные поля/пути → карантин (fail-closed); immutable → conflict.

## 15. Совместимость
`CORE_COMPAT=">=2.2.4,<2.3"`. `compat_check.py` (Checker 0.2) сверяет: версию Core, `---`,
`last_event_id`, массивы (`links/known_by/actors`), реестр, таблицу `events`, SQL-таблицы/
ограничения/миграции, `prompt_order`/`requires`.