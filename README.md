# NovelForge v2.2.4 + Adapter 0.1.10

Комплект «мозга» для длинных форм интерактивной прозы (Gemma 4 26B-A4B MoE, KoboldCPP + SillyTavern):
ядро-промпт, контракт вывода, машиночитаемая схема, реестр полей, runtime-адаптер с
персистентностью/WAL/восстановлением, branch snapshots и Writing Engine (draft versions / explicit acceptance) (инфраструктура, интеграция,
совместимость, поведение, бюджет, round-trip).

> Статус: инфраструктура/интеграция/совместимость и Adapter 0.1.10 Writing Context Builder — CI PASS;
> бюджет — 5874 токена (реальный токенизатор Gemma) < 6000; последний известный behavioral gate:
> проза 12/12 PASS, Output Contract 0/12 PASS. Это отдельный незакрытый production gate;
> CI storage/context не доказывает соответствие реальной генерации Output Contract.

---

## 1. Состав комплекта

| Файл | Назначение |
|---|---|
| `NovelForge_v2.2.4.json` | Ядро: 83 промпт-модуля, `prompt_order`, `requires` (в `novelforge_meta`). |
| `novelforge_contract.schema.json` | Машиночитаемая JSON-Schema (единый источник истины для валидатора и документации). |
| `novelforge_fields.registry.json` | Реестр полей: `default_scope_policy: quarantine`, динамические пути (`relationship.trust.<entity_id>` и др.). |
| `novelforge_adapter.sql` | Схема SQLite (WAL, FK, provenance, branch snapshots, manuscript hierarchy, branch-scoped notes/beats, immutable scene/chapter draft versions, accepted pointers и append-only audit). |
| `novelforge_adapter0.1.4.py` | Канонический файл реализации Runtime Adapter 0.1.10 (историческое имя файла сохранено). Persistence, WAL, recovery, branch snapshots, provenance, Context Builder и трёхосевой ACL. |
| `novelforge_adapter0_1_10.py` | Рекомендуемый shim для импорта Adapter 0.1.10; schema остаётся 0.1.9. Старые import aliases сохранены для совместимости. |
| `test_novelforge_complete.py` | Единый автотест: Infrastructure (30) + Integration (19) + Compatibility (14) = 63. Exit 0 = 100%. Дополнительно CI запускает миграционные, Writing hierarchy/state, draft/acceptance, snapshot, provenance, Branch Manager и Writing Context Builder тесты. |
| `run_behavioral_tests.py` | Прогон 12 поведенческих сценариев с KoboldCPP (Chat Completions, двухэтапная генерация). |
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

## 5. Архитектура адаптера (0.1.10)

### 5.1. Хранилище (SQLite, WAL)
Таблицы: `meta, branches, branch_snapshots, messages, message_revisions, entities, events, ledger,
record_deps, wal, quarantine, summaries, init_cards, scene_state, writing_projects, writing_series, writing_books, writing_arcs, writing_chapters, writing_scenes, writing_object_state, writing_scene_notes, writing_scene_beats, writing_scene_drafts, writing_chapter_drafts, writing_audit`. `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`.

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

Добавлена общая, независимая от веток структура рукописи: Project → optional Series → Book → optional Arc → Chapter → Scene. Book без Series и Chapter без Arc поддерживаются. Composite foreign keys защищают принадлежность Series к Project и Arc к Book; уникальные индексы защищают порядок внутри родителя. В 0.1.8 добавлены branch-scoped `writing_object_state`, Scene Notes и необязательные Scene Beats. Новые fork snapshots включают эти таблицы; Note/Beat UID перемапливаются, структурные UID сохраняются. Изменения writing state автоматически увеличивают `branch.state_version`; материализация fork устанавливает дочернюю ветку на собственную базовую версию 0. В 0.1.9 добавлены immutable draft versions, explicit acceptance, audit и draft-aware snapshot format 3. Context Builder (P1.7-D) реализован в Adapter 0.1.10 и проверен CI; следующим этапом остаётся P1.7-E — author workflow и generation-to-candidate wiring.



#### 5.9 Writing Draft Manager (0.1.9 / P1.7-C)

- writing_scene_drafts и writing_chapter_drafts хранят неизменяемые версии текста с branch/object-scoped version numbers, SHA-256, источником, provenance и parent-draft link.
- Новая редакция/patch создаёт отдельную версию; содержимое, provenance и parent link нельзя перезаписать или удалить.
- Жизненный цикл: candidate → review → accepted либо candidate/review → rejected; прежняя принятая версия становится archived.
- accept_draft() проверяет branch state version, объект, принадлежность draft, content hash и текущий accepted pointer; в одной транзакции обновляет статус, audit и pointer. Pointer обязан ссылаться на accepted draft того же branch и manuscript object.
- writing_audit — append-only журнал candidate/patch/review/reject/accept; сохраняет actor, reason, hashes и message/swipe/revision provenance.
- Candidate creation, review и rejection не меняют accepted manuscript pointer. Acceptance не создаёт Canon/Events/INIT/SUMMARY и не вызывает LLM.
- Fork snapshot format 3 включает всю историю drafts и audit, remaps draft/audit UIDs, parent-draft links и accepted pointers; исходная provenance остаётся ссылкой на источник. Child получает собственные копии и базовый state_version=0.
- API детерминированный: create_draft, list_drafts, review_draft, reject_draft, accept_draft. Для каждой мутации обязателен expected_version.
### 5.10 Writing Context Builder (0.1.10 / P1.7-D)

`build_writing_context()` формирует ограниченный manuscript-aware Context Pack для Novel / Co-writer:
- текущая Chapter/Scene identity и доступный outline;
- активные Scene Notes;
- Scene Beats только по явному запросу;
- компактный индекс соседних сцен, без полного текста соседних сцен;
- выбранный draft целиком только для явной задачи Revision;
- существующий L1-L5 Canon/Knowledge контекст с единым повторным ранжированием и token budget;
- source map: layer, source ID, причина включения и token cost; dropped entries содержат причину исключения.

RP возвращает обычный L1-L5 context и не получает непрошенный manuscript context. Отсутствие outline/notes/beats не блокирует генерацию. Если обязательный target или выбранный revision draft не помещается в бюджет, операция fail-closed, без молчаливого усечения. Никаких LLM-вызовов и автоматических изменений Canon.

Schema остаётся 0.1.9 (миграция не требуется); Adapter release — 0.1.10.0-rc1. P1.7-E (author-facing UI/API и end-to-end wiring) ещё не реализован.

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
- Последний известный прогон (KoboldCPP stable): **проза 12/12 PASS, Output Contract 0/12 PASS**. Повторный live-прогон после Adapter 0.1.10 ещё не зафиксирован.
  - Проза PASS (12): все сценарии — связная проза, без мета-ответов, без утечек идентификаторов в чистом тексте.
  - Контракт FAIL (12): модель некорректно формирует `[TRACKER_UPDATE]`/`[EVENT]` блоки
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
- Source review found and fixed an early state lookup and RP budget-forwarding defect. Automated CI for the new Adapter 0.1.10 changes is still pending; do not treat these tests as passed until the updated workflow completes.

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
- [x] Behavioral → проза 12/12 PASS; Output Contract 0/12 PASS — production gate остаётся BLOCKED до повторного live-прогона и устранения причин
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

- **Adapter 0.1.10** — P1.7-D: bounded manuscript-aware Context Builder, Novel/Co-writer target context, optional Beats, explicit revision draft selection, RP isolation, source map and token budget (schema 0.1.9).
- **Adapter 0.1.9** — P1.7-C: immutable Scene/Chapter candidate drafts, version history, patch links, explicit review/reject/accept, accepted pointer guards, append-only audit и fork snapshot format 3 с полной изоляцией draft history.
- **Core 2.2.4** — контракт-синхронизация (массивы `known_by/links/actors`, грамматики SUMMARY/INIT).
- **Adapter 0.1.4** — P0/P1 фиксы: массивы, полный rollback, миграции, orchestrate, FK, слой SCENE
  (Schema + парсер + таблица scene_state + build_context), сохранение events/INIT/SCENE/SUMMARY.
- **Compatibility Checker 0.2** — полная проверка Core↔Adapter↔Schema↔SQL.
- Предыдущие: Core 2.2.2/2.2.3, Adapter 0.1.1/0.1.2 (в `old/`).


## Текущий статус Adapter 0.1.10 (2026-12-04)

- P1.7-D Writing Context Builder: PASS в GitHub Actions run 47256441607.
- Merge commit main 2f8e55184cb3caa4f6248700989f08568be2dbd4: повторный CI PASS, run 47256524890.
- P1.7-C draft/acceptance/audit, migrations, branch snapshots, provenance и full regression suite: PASS в этих запусках.
- P1.7-E (author-facing workflow/API и generation-to-candidate wiring): pending; design/acceptance gates — docs/ADAPTER_0.1.7_CHAPTER_SCENE_ENGINE_DESIGN.md.
- Output Contract: не считать закрытым по результатам CI. Нужен свежий KoboldCPP behavioral run с сохранённым behavioral_report.txt и диагностикой каждого contract failure.