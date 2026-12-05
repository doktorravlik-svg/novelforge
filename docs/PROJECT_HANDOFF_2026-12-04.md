# NovelForge — Project Handoff / восстановление контекста

**Дата:** 2026-12-04  
**Репозиторий:** doktorravlik-svg/novelforge  
**Рабочая ветка:** work/novelforge-output-contract-e1-e8  
**Последний проверенный code HEAD:** bd531a1591ed4316c6453dee118a287d82e5cd43 (включает локальный безопасный Markdown Preview Agent Reports; exact-head push/PR CI #1356/#1357 прошли)  
**PR:** #3 открыт, base=main, не объединён  
**Frozen main:** a90b7351b3fe1444639428a973be2f4856c04257

Этот документ — основной handoff при сбое, потере контекста или переходе в новый чат. Он фиксирует решения, реальное состояние реализации, ограничения и следующий порядок работы. Если сведения в старых планах расходятся с этим документом, сначала проверяй дату и HEAD: handoff отражает состояние на указанном commit.

## 1. Краткая выжимка проекта

NovelForge — авторская среда для написания романов и рассказов с управляемой памятью/Canon, контекстом, Candidate-версиями и проверками непрерывности. Основная задача — помогать автору писать и редактировать прозу, а не превращать проект в автономную систему генерации книг.

Приоритеты продукта:
1. Novel writing — основной сценарий.
2. Co-writer — полноценный режим совместного письма.
3. Universal — универсальный режим генерации/помощи.
4. RP — отдельный дополнительный режим, изолированный от manuscript hierarchy.
5. Replay/Recovery — дополнительная возможность, не основная цель.

Самостоятельность обязательна: NovelForge должен работать напрямую с KoboldCPP без SillyTavern. SillyTavern — необязательный интерфейс/bridge. Runtime уже расширен до provider-neutral контракта: KoboldCPP плюс OpenAI-compatible Chat Completions endpoints. KoboldCPP не является единственным движком.

## 2. Непереговорные архитектурные решения

1. Source of truth: NovelForge владеет проектами, рукописью, Canon, ветками и авторскими данными. SillyTavern — внешний интеграционный слой, не владелец данных.
2. User Agency: модель предлагает; автор принимает решения. Никакой скрытой автоприменяемой памяти.
3. Candidate ≠ Accepted Manuscript ≠ Canon Proposal ≠ Canon. Это разные сущности и состояния.
4. Генерация создаёт неизменяемый Candidate/Draft. Редактирование создаёт новую дочернюю версию, не перезаписывает старую.
5. Review/Reject/Accept — явные операции автора. Acceptance обновляет только accepted manuscript pointer и audit; не создаёт Canon/Events/INIT/SUMMARY и не вызывает LLM.
6. Canon Proposal extraction создаёт pending proposals. Approve не равно Apply. Только отдельный явный Apply меняет Canon/Ledger.
7. Любая запись должна иметь проверяемую provenance/source identity; read-back, optimistic locking, idempotency и branch isolation обязательны.
8. Ошибка генерации, невалидный блок, конфликт или отсутствие источника не могут частично менять Canon.
9. Неизвестные данные не превращаются в подтверждённые факты. Default scope для неизвестного поля — quarantine.
10. Branch принадлежность задаёт Adapter. Неизвестная/неразрешённая ветка не должна попадать в main.
11. Lifecycle, assertion status и retrieval status — разные оси. not_loaded не означает удаление.
12. POV/knowledge ACL проверяется Adapter независимо от инструкций модели.
13. Обычная задача генерации — один model call. Дополнительный review/role call только по явному действию автора.
14. Context Builder — read-only. Editorial/Integrity reviews — read-only.
15. Не вводить обязательную облачную инфраструктуру, embeddings, векторную БД или скрытую многоагентную цепочку.
16. Сохранять совместимость старых Adapter import shims и публичных API.
17. Все изменения вести в изолированной work-ветке. Не изменять/не объединять main без явного разрешения пользователя.

## 3. Текущее состояние Git и CI

| Пункт | Проверенное состояние |
|---|---|
| Work branch | work/novelforge-output-contract-e1-e8 |
| Latest verified branch HEAD | 12d3604e8f020aa5cef2a1b3c40b38f54cc34c3f |
| Push CI | run 47360819999 — success |
| PR CI | run 47360837417 — success |
| PR #3 | open, unmerged, base main |
| main | a90b7351b3fe1444639428a973be2f4856c04257 |

| Снимок PR | Счётчики изменяются; актуальные commits/files смотреть на странице PR #3 |

Перед каждым новым блоком разработки обязательно повторно проверить HEAD, PR и CI. SHAs из handoff — контрольная точка, не разрешение писать поверх более нового commit.

## 4. Что уже реализовано

### 4.1 Core и Adapter

- Core 2.2.4 и нормативный Output Contract.
- Текущая версия Adapter: Schema 0.1.12, release 0.1.13.0-rc1; миграция Agent Reports — 0.1.12.
- Machine schema и полный Field Registry.
- Модульный novelforge_adapter; исторический novelforge_adapter0.1.4.py — compatibility facade, не место для новой логики.
- SQLite/WAL, миграции, optimistic locking, provenance, read-back, rollback/recovery, quarantine, idempotency.
- Branch Manager с immutable snapshots и remapping branch-local records.
- Lifecycle для swipe/edit/delete.
- L1–L5 context, ACL/POV filtering.
- Writing hierarchy: Project → optional Series → Book → optional Arc → Chapter → Scene.
- Freeform writing без обязательного создания полной hierarchy.
- Scene Notes/optional Beats, branch-scoped writing state.
- Immutable Freeform/Scene/Chapter Candidate drafts, ancestry, explicit acceptance, append-only audit.
- Writing Context Builder: bounded context, source map, dropped reasons, token estimate, explicit revision source; RP изолирован от manuscript context.

### 4.2 Authoring Desk / Standalone Runtime

- Standalone local CLI и loopback-only Web UI/API; SillyTavern не требуется.
- Hierarchy CRUD и Freeform documents.
- Novel / Co-writer / Universal generation создаёт Candidate; RP использует отдельный strict state flow.
- Candidate list, Review/Reject/Accept, manual edit как новая child Candidate, read-only comparison.
- Agent Roles panel: Planner/Writer/Continuity Editor/Line Editor/Reader, explicit single-role run, Candidate source selector, background execution, streaming progress preview, cancellation, provider/model/source metadata. Review outputs are initially ephemeral and can be explicitly saved; saved reports have branch-scoped history, stale indicators, Copy, local Markdown export and side-by-side comparison. Writer output creates Candidate.
- Chapter/Scene details: POV, location, story time, outline, Notes, Beats, timeline.
- Context Pack Inspector.
- Canon Review UI: extraction from Candidate → pending → approve/reject → explicit apply.
- Structured Scene Continuity editor with Advanced JSON, deterministic declared-continuity review, Character Location Timeline, Event Linking and read-only Impact/Stale Analysis.
- Editorial Review и Integrity Audit с evidence/source refs.
- Runtime Diagnostics: ограниченный JSONL operational metadata; не сохраняет prompt, рукопись, model output или API key.
- Runtime Profiles, request UID, cancellation, connect/read timeouts.
- SQLite online backup/restore с integrity/FK/schema validation; restore требует подтверждения и сохраняет pre-restore DB.
- Windows BAT setup/menu: ежедневное использование не требует постоянной работы в PowerShell.

### 4.3 Provider-neutral model Runtime

Контракт Runtime использует общий client interface: chat(...), health(), cancel(request_uid).

Поддержано:
- KoboldCPP transport (с native sampling controls).
- OpenAI-compatible Chat Completions transport.
- Примеры конфигураций: OpenAI, OpenRouter, LM Studio, llama.cpp server, vLLM, Ollama OpenAI-compatible endpoint и совместимые пользовательские endpoints.
- Конфигурация — data/providers.json, пример — data/providers.example.json.
- API keys не хранятся в JSON/BAT/diagnostics: используется имя environment variable в api_key_env.

Пока НЕ поддержано:
- Native Anthropic Messages API.
- Native Google Gemini API.
Эти API требуют отдельных транспортов; generic OpenAI-compatible клиент не является их реализацией.

### 4.4 Upstream versions checked (2026-12-04)

- **KoboldCpp 1.125.1** is the latest published release checked. The official OpenAI-compatible endpoint remains `/v1/chat/completions` at base URL `http://127.0.0.1:5001/v1`; `--password` uses an `Authorization: Bearer` key for text generation. Current KoboldCpp also exposes an Anthropic-compatible `/v1/messages` endpoint, but NovelForge does not yet implement that native transport and continues to use Chat Completions.
- **SillyTavern 1.19.1** remains the latest published release checked. The audit document has been clarified: the repository's extension/bridge exists, but runtime behavior inside an installed ST instance is still unverified.
- Updated `docs/STANDALONE_KOBOLDCPP_QUICKSTART.md`, `docs/MODEL_PROVIDERS.md`, `docs/SILLYTAVERN_1_19_1_INTEGRATION_AUDIT.md` and `README.md` to remove obsolete CLI-only/no-GUI and Agent Roles statements, document the standalone Authoring Desk, provider authentication and current upstream compatibility.
- Official sources: [KoboldCpp releases](https://github.com/LostRuins/koboldcpp/releases), [KoboldCpp app connection guide](https://koboldcpp.net/src/content/docs/docs/api/connect-apps.mdoc), [KoboldCpp API endpoints](https://koboldcpp.net/src/content/docs/docs/api/endpoints.mdoc), [SillyTavern releases](https://github.com/SillyTavern/SillyTavern/releases).

### 4.4 SillyTavern

- Необязательное browser extension и server plugin с persistent local Python worker.
- Source-level audit для ST 1.19.1.
- Автоматические тесты worker/JS syntax и Candidate lifecycle.
- Реальный запуск внутри установленной ST 1.19.1 с проверкой interception/stream fidelity ещё не подтверждён.

## 5. Continuity и Review — точные границы

Реализованы author-declared metadata на Scene: requires, establishes, requires_presence, establishes_presence, arrivals, departures, requires_events, establishes_events, event_links. Character Location Timeline projects arrival/departure/presence evidence; Event Linking associates event IDs with character/location/story-time; Impact/Stale Analysis re-runs downstream checks and classifies saved reports. Проверка требований знаний, событий и присутствия выполняется по порядку сцен внутри одной книги. Arrival задаёт присутствие/текущую локацию; departure снимает присутствие в указанной локации. Неизвестное местоположение не трактуется как доказанный уход.

Editorial Review агрегирует структурный Integrity Audit и declared-continuity findings, выдаёт стабильные finding IDs, severity, recommendation, evidence и source refs.

Это не семантический анализ прозы. Система не читает свободный текст сцен и не делает из него достоверные выводы о перемещениях, знаниях или событиях. Нет автоматического LLM-исправления текста или Canon. Нет полной сюжетной/причинной модели всех plotlines. Location timeline traverses books in hierarchy order unless filtered; it does not claim global absolute chronology. Impact Analysis recomputes current checks because immutable historical check snapshots do not exist; branch-scope-only stale reports are labelled unknown impact. Отсутствие декларации не является доказательством отсутствия события.

## 6. Документы и кодовые точки входа

| Файл | Для чего читать |
|---|---|
| README.md | Установка, краткая архитектура, команды |
| docs/ADAPTER_MODULE_MAP.md | Владение модулями, зависимости, правила изменений |
| docs/CANDIDATE_GENERATION_WORKFLOW.md | Raw output → validation → Candidate → acceptance |
| docs/MODEL_PROVIDERS.md | Provider config и transport boundary |
| docs/STANDALONE_KOBOLDCPP_QUICKSTART.md | Запуск Standalone Runtime |
| docs/STANDALONE_KOBOLDCPP_RUNTIME_PLAN.md | Изначальный runtime design |
| docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md | Локальный behavioral gate |
| docs/SILLYTAVERN_1_19_1_INTEGRATION_AUDIT.md | ST integration assumptions/limitations |
| docs/ISOLATED_DEVELOPMENT_PLAN_E1_E8.md | Frozen scope E1–E8 и фазы |
| docs/REFERENCE_PROJECTS_REVIEW_2026-12-04.md | Внешние идеи, которые решили применять избирательно |
| docs/AGENT_ROLES.md | Роли, CLI, HTTP API, Authoring Desk и контракт отчётов |
| docs/AGENT_REPORT_PERSISTENCE_DESIGN.md | Реализованная схема хранения, export/retention policy и lifecycle Agent Reports |
| novelforge_adapter/__init__.py | Composition root и public Adapter |
| novelforge_runtime/runtime.py | Provider-neutral generation orchestration |
| novelforge_runtime/providers.py | Provider config/factory |
| novelforge_runtime/web.py | Local HTTP API |
| novelforge_runtime/web/index.html | Authoring Desk UI |

Модульный Adapter: common.py, schema.py, branches.py, drafts.py, ledger.py, lifecycle.py, orchestration.py, freeform.py, candidates.py, context.py, writing.py, canon_proposals.py, continuity_review.py, editorial_review.py.

## 7. Оставшиеся задачи — приоритетный план

### P0 — подтвердить фактическую готовность, не переписывая сделанное

1. Выполнить отдельный public API/import audit для всех mixins и старых shims.
2. Повторить полный CI и compatibility checks после каждого изменения.
3. Локально на Windows пройти setup BAT → создать проект/ветку → Freeform → генерация → Candidate → ручная child revision → Review/Accept → Canon Proposal → approve → apply → backup → restore.
4. Прогнать KoboldCPP/Gemma 4 12 сценариев × 3 запуска на текущем HEAD. Сохранять JSON и разбирать каждый кейс, а не только общий счёт.
5. Проверить streaming и non-streaming raw capture; cancellation и таймауты; длинную сцену и context budget.
6. Отдельно проверить реальный ST 1.19.1 bridge, если он используется. Это не блокирует standalone NovelForge.

### P1 — Agent Roles (backend, CLI, HTTP API, UI, persistence и export реализованы)

Реализованы novelforge_runtime/agent_roles.py, standalone CLI, GET /api/agent-roles, POST /api/agent-roles/run, POST /api/agent-roles/cancel и панель Agent Roles в Authoring Desk. Используется provider-neutral runtime.client.chat contract, без KoboldCPP-specific imports. Writer делегирует генерацию существующему Candidate workflow; Planner/Continuity Editor/Line Editor/Reader возвращают только отчёты. В UI можно выбрать роль, источник Candidate, запустить и отменить вызов. Agent Reports теперь сохраняются явно в отдельной immutable SQLite table schema 0.1.12; подключены GET/list/detail и POST/save API, серверный cache с TTL, UI Save report и Saved Reports history. Сохранение не меняет branch state_version. Fork не копирует reports; backup/restore сохраняет их.

Роли:

- planner — варианты структуры/плана, без изменения outline автоматически;
- writer — единственная роль, создающая manuscript Candidate через текущий Candidate API;
- continuity_editor — report о continuity conflicts с evidence/source refs;
- line_editor — предложения по стилю/ясности, не переписывает сохранённый Candidate;
- reader — читательская реакция/неясности/темп, только отчёт.

Правила:
- Роль запускается явно пользователем; скрытая цепочка ролей не запускается по умолчанию.
- Последовательность ролей — отдельное явное действие автора.
- Writer вызывает существующий generation/Candidate workflow и не пишет Canon.
- Все review roles возвращают report-only результат.
- У отчёта есть role ID, provider/model, timestamp, request UID, source branch/target/Candidate UID, source hash/version и context source refs.
- Роли используют тот же client.chat() контракт; provider меняется конфигурацией, не кодом роли.
- Per-role sampling/profile overrides допустимы, отдельная модель не обязательна.
- Входные ограничения: prompt ≤20,000 chars, Candidate ≤500,000 chars, report ≤300,000 chars.
- Отчёты не являются Canon и не изменяют рукопись. Персистентное хранение отчётов вводить отдельной схемой после проектирования lifecycle/branch snapshots.

### P1 — улучшение authoring и continuity

1. Отдельная история локаций/перемещений персонажа как timeline projection с provenance; не дублировать уже имеющиеся declarations без доказанного пробела.
2. Связывание события с персонажами, story-time, локацией и источником.
3. Показ последнего известного местоположения только при наличии подтверждённого arrival/presence/departure evidence.
4. Удобный UI для структурированных continuity declarations вместо обязательного ручного JSON, сохранив JSON advanced view.
5. Impact/stale indicators при изменении ранней главы: показать затронутые summaries/context/reviews, не переписывать их автоматически.
6. Author Intent / Current Focus — лёгкие author-owned поля, без обязательного LLM planner call.

### P2 — расширения, не блокирующие основное письмо

- Native Anthropic и Gemini transports.
- Plotlines, promises, subplot tracking и deviation log.
- Optional narrative forecasts в отдельной ветке/плане.
- Portable project export/import с dry-run diff, idempotency, duplicate/reference checks и optimistic version check.
- Более глубокий semantic prose review только как opt-in report; никаких автоматических исправлений.

## 8. Приёмочные критерии для Agent Roles

- Unit tests покрывают registry, Writer delegation, report-only review, source hash mismatch, required Candidate, Planner without Candidate, RP rejection, unknown role, size limits, provider errors, pre-call cancellation и stale branch detection. tests/test_agent_reports.py покрывает migration 0.1.11→0.1.12, immutable storage, idempotency, source validation, fork isolation и backup/restore. HTTP tests покрывают list/run/cancel/save/history и browser-payload rejection. Дополнительно нужны cancellation during real provider read/stream и live-provider checks.
- Mock provider подтверждает, что роли используют общий client contract и не импортируют KoboldCPP client.
- Writer создаёт Candidate через существующий workflow и не применяет предложенный Canon.
- Reviewer roles не вызывают Candidate acceptance, не обновляют manuscript pointer, Canon, Events, INIT, SUMMARY или branch state.
- В отчёте есть source Candidate/version/hash, branch, role, provider/model, request UID и provenance.
- При source version conflict нет скрытого retry/regeneration; автору возвращается явная ошибка.
- Default flow остаётся одним вызовом Writer. Дополнительные роли — opt-in.
- CI PASS; live provider check помечается отдельно.
- HTTP API/UI доступны только через существующий loopback-only server; не открывать на LAN.

## 9. Команды проверки и локальные gates

Базовые команды из корня репозитория (точный набор уточнять по workflow):

~~~bash
python -m py_compile novelforge_adapter/*.py novelforge_runtime/*.py
python -m unittest discover -s tests -v
python test_novelforge_complete.py
python compat_check.py
python contract_smoke_check.py
~~~

Отдельный live KoboldCPP gate описан в docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md. Его нельзя заменять mock-тестом или GitHub CI. Перед запуском проверить модель, endpoint, профиль, текущий Core/Registry и свободные пути базы/отчётов.

## 10. Как продолжить после сбоя / в новом чате

1. Прочитать этот файл целиком.
2. Проверить актуальные GitHub branch/PR/HEAD; не предполагать, что сохранённый SHA всё ещё последний.
3. Проверить последние Actions runs и их head SHA.
4. Прочитать docs/ADAPTER_MODULE_MAP.md и профильные документы по модулю, который меняется.
5. Не просить повторно старые файлы, если они уже лежат в репозитории/Library. Не считать отсутствие копии в локальной папке отсутствием источника.
6. Не менять main, не закрывать/не объединять PR #3 без прямого разрешения.
7. Сначала завершить один логический блок, добавить тесты и документацию, затем перейти к следующему.
8. В отчёте фиксировать: что изменено, commit SHA, CI run IDs, какие тесты реально запущены, что осталось только для локальной проверки.

**Последний завершённый блок:** Structured Continuity Declarations UI добавлен в Authoring Desk: визуальные группы для knowledge, presence, arrivals/departures и events; JSON оставлен в Advanced с импортом в визуальную форму. Используется прежний continuity save API, без schema migration и изменения Canon/LLM behavior. Документ: docs/CONTINUITY_DECLARATIONS_UI.md.

**Последний завершённый блок (2026-12-04):** все четыре пункта P1 закрыты на уровне кода и CI: (1) Agent Roles background jobs + streaming progress + in-flight cancellation; (2) Character Location Timeline по arrivals/departures/establishes_presence с source refs; (3) Event Linking через author-declared event_links (character/location/story-time); (4) read-only Impact/Stale Analysis с downstream continuity re-check и report impact categories. Подробности: docs/CONTINUITY_TIMELINES_AND_IMPACT.md. Новых таблиц/миграций не добавляли; event_links хранится в текущем Scene metadata. Дополнительно сериализованы полные SQLite transactions и защищены согласованные read snapshots в background Agent Roles и multi-query projections.

**Следующая точка продолжения:** провести следующий аудит API edge cases, concurrency/SQLite safety, impact report classification и UI interaction. Затем добавить реальный provider streaming/cancellation gate и выполнить Windows BAT → KoboldCPP local behavioral workflow. Эти локальные проверки нельзя объявлять выполненными по CI. Не начинать Adapter rewrite и не менять Canon foundations.


## 11. Дополнение: API audit — Agent Role cancellation race (2026-12-04)

При аудите background Agent Roles обнаружено узкое окно гонки: provider мог уже вернуть результат, но worker ещё не успел отметить job как completed. Если в этот момент приходил cancel, старый код мог сохранить report в cache и завершить job как completed, несмотря на cancel request.

Исправление в `novelforge_runtime/web.py`:
- финализация результата теперь выполняется под тем же `agent_role_jobs_lock`, что и cancel endpoint;
- cancellation и completion становятся взаимоисключающими атомарными исходами;
- если cancel получил lock первым, job завершается как cancelled и report не попадает в cache;
- если completion получил lock первым, job становится terminal completed, и последующий cancel не меняет его состояние;
- report cache заполняется до публикации состояния completed, поэтому status=completed гарантирует доступность report для явного Save.

Регрессионный тест `test_agent_role_cancel_wins_race_after_provider_returns` детерминированно задерживает runner после возврата результата, отправляет cancel и проверяет cancelled state плюс невозможность сохранить отменённый report.

Изменения и регрессионные тесты подтверждены GitHub Actions на HEAD `b7d721ae61d59b3d724e50f581e81545d9d1d872`: Push run 47349972221 — SUCCESS; PR run 47349981303 — SUCCESS. Локальный Windows/KoboldCPP и live-provider checks по-прежнему не выполнялись.

Дополнительное продолжение аудита provider transport:
- Добавлен `tests/test_provider_streaming.py` с локальным HTTP SSE сервером, который проверяет реальный urllib/socket путь: сборку нескольких SSE chunks, progress callback и cancellation во время заблокированного чтения следующего chunk.
- Тест намеренно не обращается к внешнему провайдеру и не заменяет live KoboldCPP/LM Studio/Ollama/OpenRouter check.
- Workflow `.github/workflows/adapter-tests.yml` теперь компилирует и запускает этот тест отдельным шагом.
- Подробности добавлены в `docs/MODEL_PROVIDERS.md`.
- При первом socket-level прогоне обнаружено, что `cancel()` закрывал `HTTPResponse` параллельно с потоком чтения. Исправлено: cancel теперь выставляет event и делает socket shutdown; владеющий запросом поток сам закрывает response в `finally`. Регрессионный тест проверяет, что blocked SSE read завершается как `GenerationCancelled`, а не случайной ошибкой.
- API edge-case: превышение 2 MiB request-body теперь возвращает HTTP 413 (раньше ошибочно классифицировалось как 500); добавлен тест на oversized JSON body.
- README/Quickstart/audit документы синхронизированы с реальной текущей реализацией: Standalone Authoring Desk существует, Agent Roles подключены к CLI/API/UI, а SillyTavern bridge реализован, но runtime ST test остаётся отдельным.
- Новый oversized-body тест проверяет ранний отказ по `Content-Length` без отправки лишних мегабайт; Push и PR CI на branch HEAD `bc306ce03b8f3e5697ccd9c10b81642c58018f32` завершились SUCCESS (runs 47350574284 и 47350586251).

- CI для нового HEAD должен подтвердить новый тест; до его завершения считать его добавленным, но не проверенным.



## 12. Продолжение: API audit и UX/UI 2.0 (2026-12-04)

### UX/UI 2.0 contract

Создан docs/UX_UI_2_0_ARCHITECTURE.md: зафиксирована трёхпанельная структура, карта существующих API по панелям, state/error contract, safety invariants, этапы A–G и acceptance criteria. Phase A выполняется на текущем Python + static HTML/CSS/JS стеке; React/build migration не входит в этот этап. Existing business logic/API are to be reused, not rewritten.

### API audit — исправления в текущей ветке

- Agent Role job admission ограничен 8 одновременными задачами и 100 записями истории; терминальные записи удаляются для освобождения места. Capacity exhaustion возвращает HTTP 429.
- HTTP server shutdown выставляет cancel events для активных Agent Roles, вызывает provider cancellation hook и ожидает завершения worker threads до 2 секунд.
- Завершённые worker references удаляются из реестра потоков.
- Неизвестный сохранённый Agent Report теперь использует NotFoundError и HTTP 404, а не общий HTTP 422.
- Added HTTP regression tests for parallel Agent Roles, shutdown, missing report 404, VersionConflict 409 and unexpected 500.
- Malformed persisted Scene continuity metadata теперь формирует finding declared_continuity_metadata_malformed; если ранняя metadata нечитаема, отсутствие knowledge/event/presence evidence классифицируется как unknown/info, а не как доказанное нарушение.
- Impact/Stale classification уточнена: direct_source, context_reference, downstream_source, branch_scope_unknown, not_stale. Counts expose downstream_source. Reports remain immutable and branch-scoped.
- Добавлены regression tests для malformed metadata и report impact classification; подробности в docs/CONTINUITY_TIMELINES_AND_IMPACT.md.

Проверки: не объявлять новые тесты пройденными до GitHub Actions для актуального HEAD. Live KoboldCPP/Windows provider workflow остаётся отдельным локальным gate.

Текущая точка продолжения: API audit edge cases (parallel jobs, shutdown, malformed request types/metadata, branch isolation, 404/409/429/500 mapping, Impact/Stale + immutable saved Agent Reports) реализованы и покрыты regression tests. Static UI has now been split into `novelforge_runtime/web/index.html`, `style.css`, and `app.js`. Python serves `/app.js` and `/style.css` through a strict allowlist. Inline CSS/JS blocks and style attributes were removed; CSP now uses self-only script/style sources without `unsafe-inline`. Regression tests cover asset delivery, MIME types, CSP and rejection of unlisted files. No frontend build tool or external dependency was introduced.

Phase A UI Foundation implemented in the current branch: three-pane layout, branch dropdown, Inspector tabs, resizable panes, themes, Zen, local preferences, status bar, editor buffer word count and branch-safe state reset. CI на текущем проверенном HEAD `12d3604e8f020aa5cef2a1b3c40b38f54cc34c3f` PASS: Push run `47360819999`, PR run `47360837417`. UI assets split and strict CSP are covered by tests. Next: continue Phase A: визуальная браузерная проверка, более полноценное древовидное представление hierarchy, counts/status badges, drag-and-drop with validation.


### Phase A — UI Foundation implementation (initial slice)

- UI source split completed: `web/index.html` (markup), `web/style.css` (styles), `web/app.js` (behavior). HTML reduced to 135 lines / ~16.8 KB; CSS ~8 KB; JS ~50.3 KB. The JS is now separate and Node syntax-checked, but remains one application entry module; before Phase B adds substantial behavior, split it into native ES modules by domain (`api`, `state`, `navigator`, `editor`, `inspector`, `agents`, `continuity/reports`) without a bundler. Keep explicit server asset allowlisting and avoid global state leakage.
- Python `web.py` serves only `/app.js` and `/style.css` with explicit MIME types. Arbitrary files in `web/` are not exposed.
- CSP hardened to `script-src 'self'; style-src 'self'` with no `unsafe-inline`; inline `<style>`, `<script>` and style attributes removed. Dynamic pane sizing uses CSSOM properties; static style is in CSS.
- Added regression test for static asset delivery, MIME types, CSP and rejection of unlisted files.



- Standalone Authoring Desk перестроен из двух колонок в три рабочие области: Project Navigator слева (с active branch dropdown), Writing Surface по центру, Inspector справа.
- Inspector получил четыре вкладки: Scene & Canon, Agents, Candidates, Checks. Все существующие 117 DOM IDs сохранены; проверка на потерю ID пройдена при подготовке изменения.
- Все прежние функциональные панели и JS handlers сохранены и перемещены по назначению: Candidate list/compare, Agent Roles/Saved Reports, Canon/Scene details, timelines/events/impact/context/editorial/integrity checks.
- Добавлены Zen mode, скрытие Navigator/Inspector, Paper/Obsidian/Sepia themes, resizable pane separators (pointer + keyboard) и локальное сохранение только UI preferences.
- Status bar явно сообщает о local SQLite и не объявляет неизвестный OpenAI-compatible endpoint локальным; для KoboldCpp показывает local inference. Editor word count считается по текущему буферу Candidate и не выдаётся за объём принятой рукописи. При смене branch/target активная Agent Role предыдущего контекста кооперативно отменяется, старый текст, Candidate selectors, details, timeline и checks очищаются, а поздний ответ не может попасть в другой контекст.
- На узких экранах интерфейс перестраивается в адаптивную колонную компоновку. Реальные drag-resize handles, dropdown branch switcher, global search и rich editor остаются следующими улучшениями, не входят в эту первую UI foundation итерацию.
- Добавлены UI syntax/structure assertions в tests/test_authoring_ui_js.py. Не считать Phase A полностью закрытой до зелёного CI на новом HEAD и ручного визуального прогона браузера.



## Current continuation update — 2026-12-04

- UI stabilization changes are restored together in the active branch: Myers Candidate Diff (`web/diff.js`) with Inline/Side-by-side display; branch/target session restore; severity-aware Audit/Editorial cards; vertical evidence-linked Location/Event timelines; readable Canon Proposal cards with separate approve/apply actions.
- `web.py` serves `/diff.js` only through the static allowlist. CSP remains self-only for scripts/styles; no `unsafe-inline`, CDN, bundler or frontend framework.
- Git tree integrity note: all subsequent commits must use the current HEAD tree SHA as `base_tree_sha`, not the original baseline tree, so newly added assets are retained.
- Current CI must be checked on the final repair commit. CI does not replace local Windows/KoboldCPP validation.


## Verified continuation checkpoint — 2026-12-04 (UI stabilization)

**Verified code commit:** `3e1207a4c91fd93387bf6f14c92a677d4025b104`

- Push workflow: PASS — [47364902877](https://github.com/doktorravlik-svg/novelforge/actions/runs/47364902877)
- PR workflow: PASS — [47364913403](https://github.com/doktorravlik-svg/novelforge/actions/runs/47364913403)
- Both runs target the same code commit above.
- PR #3 remains OPEN, base `main`, not merged.
- `main` was not changed; observed main HEAD: `a90b7351b3fe1444639428a973be2f4856c04257`.

### Included in this checkpoint

1. Local Myers line-diff helper `web/diff.js`, loaded under CSP, with Inline and Side-by-side Candidate comparison.
2. Node syntax validation and executable reconstruction tests for paragraph insertion, deletion and repeated lines.
3. Session persistence for branch + target type/UID, with guarded restore when the saved branch exists.
4. Severity-aware Audit / Editorial Review cards; evidence and source refs remain expandable.
5. Vertical evidence-linked Location and Event timelines.
6. Canon Proposal cards with labelled record fields and a Raw JSON disclosure. Review and Apply remain separate author actions.
7. Static allowlist includes `/diff.js`; no CDN, framework, build tool or `unsafe-inline`.

### UI library decision

- Keep the existing native HTML + custom CSS + vanilla JS foundation.
- A dependency-free Myers implementation was selected instead of shipping jsdiff.
- SortableJS remains optional for a later drag-and-drop hierarchy editor, but only after Adapter exposes/validates legal moves.
- autoComplete.js remains optional; @-mention completion should use a branch-scoped authoritative index, not guess IDs from prose.
- Avoid adopting Bootstrap/Pico or a full component framework at this stage. Pico is archived; the current three-pane CSS is already established.

### Remaining work from the user's requested stages

- Build a branch-scoped continuity index API for @-mentions. Current per-character location timeline does not provide a complete global character/fact index by itself.
- Complete the visual continuity form audit against all supported declaration categories and keep Raw JSON as an advanced disclosure.
- Implement a safe front-end Pipeline Runner with explicit step state, cancellation, source Candidate tracking, failure stop and no auto-accept/Canon mutation.
- Persistent role-to-profile selection needs a backend contract: current `profile_override` supports sampling fields only, while model/provider selection remains Runtime-wide. Do not pretend localStorage alone switches models.
- Add a scene Board / chapter timeline mode and command palette after API/data dependencies are settled.
- Keep Windows/KoboldCPP live runtime, long-generation and actual browser interaction checks as local validation gates; GitHub CI does not cover those environments.


### Agent Pipelines continuation — 2026-12-04

- Added sequential UI Pipeline Runner presets: Planner → Writer → Continuity Editor; Line Editor → Reader. Uses existing Agent Role background jobs and status polling, not a new backend execution engine.
- Pipeline steps have visible states and cancellation. Navigation changes request cancellation. Writer produces an immutable Candidate; downstream Continuity Editor receives the exact new Candidate UID. Candidate acceptance, Canon changes and report persistence remain explicit author actions.
- If Writer finishes but a new Candidate cannot be identified safely, the pipeline stops rather than guessing. Planner output is bounded before forwarding to Writer.
- Role-to-model mixing is deliberately not claimed as implemented: backend `profile_override` currently supports sampling overrides only. Model/provider routing per role needs a Runtime-level profile selection contract.


### Chapter Board checkpoint — 2026-12-04

- Added central Editor / Diff / Chapter Timeline tabs. Diff selectors and rendering moved out of the Inspector into the central Writing Surface.
- Chapter Board uses existing `/api/writing/timeline` and deterministic chapter review results; displays story time, POV, location, status, Beats, notes and Candidate counts. Continuity badges distinguish findings, declared checks with no findings and no declarations.
- Board navigation opens the selected scene using the existing hierarchy target flow. No automatic Canon updates or prose-derived facts are performed.


### Command palette checkpoint — 2026-12-04

- Added Ctrl/Cmd+K command palette with search over loaded scene/chapter targets and common authoring actions (Editor, Diff, Chapter Timeline, checks, Canon proposals, themes, Zen, Inspector tabs).
- Ctrl/Cmd+S triggers the existing explicit Save as new Candidate flow. Ctrl/Cmd+Enter triggers generation. Neither shortcut accepts a Candidate or applies Canon.


## Verified UI + authoring workflow checkpoint — 2026-12-04

**Verified branch HEAD:** `4c596e635f20276453e5c2f6ec5d52da9bef0446`

- Push CI PASS: [47366954030](https://github.com/doktorravlik-svg/novelforge/actions/runs/47366954030)
- PR CI PASS: [47366941741](https://github.com/doktorravlik-svg/novelforge/actions/runs/47366941741)
- Both runs checked the same branch HEAD.
- PR #3 OPEN, base `main`, not merged.
- `main` remains at `a90b7351b3fe1444639428a973be2f4856c04257`.

### Newly verified implementation

- Branch-scoped continuity mention index API `GET /api/continuity/index`: explicit scene metadata + POV/location fields only, with source refs and malformed metadata diagnostics.
- @ mention suggestions in generation prompt, agent prompt and scene note input; keyboard selection inserts exact IDs.
- Agent Pipelines: Planner → Writer → Continuity Editor; Line Editor → Reader. Sequential background role jobs, progress stepper, cancellation, safe Candidate UID detection and bounded Planner prompt.
- Chapter Board view alongside Editor and Diff; deterministic declared-continuity status, story time, POV, location, beats, notes and Candidate counts.
- Ctrl/Cmd+K command palette; Ctrl/Cmd+S explicit new Candidate save; Ctrl/Cmd+Enter generation.
- Candidate Diff, session restoration, structured Audit/Editorial cards, Location/Event timelines and Canon proposal cards from the preceding checkpoint remain present in the same tree.

### Explicit limitations / next architecture work

- Persistent role-to-model mixing is NOT implemented. Existing Runtime profiles are sampling profiles; `profile_override` does not switch provider/model. Proper implementation requires per-request provider/model routing with isolated clients and concurrency-safe request context. Never fake this by changing global Runtime model/client or storing credentials in localStorage.
- The @-mention index is deterministic and limited to explicit scene metadata/POV/location. It does not infer facts or names from prose. Expand only when a corresponding authoritative Adapter source exists.
- The Chapter Board's continuity status is a deterministic declared-metadata check, not semantic validation of prose.
- Pipeline outputs remain reports and Candidates. No automatic Candidate acceptance, Canon mutation or Agent Report persistence.
- Actual provider pipeline execution, visual browser interaction, Windows local runtime and KoboldCPP 1.125.1 remain local validation gates.


## Latest verified code checkpoint — 2026-12-04

**Code HEAD:** `dafd8149a93ac48598ee6f336360cf057433501c`

- Push CI PASS: [47367498043](https://github.com/doktorravlik-svg/novelforge/actions/runs/47367498043)
- PR CI PASS: [47367484056](https://github.com/doktorravlik-svg/novelforge/actions/runs/47367484056)
- Both workflows checked the same code HEAD.
- The @-mention menu uses static CSS positioning; no new inline style positioning was introduced. Mention data is cleared before each branch reload to prevent stale cross-branch suggestions.
- PR #3 remains open and unmerged. `main` remains unchanged.

### Next priority

1. Finish a focused API audit: parallel Agent Roles, cancellation/shutdown races, malformed metadata, branch isolation, 404/409/400/422/413/500 semantics, and Impact/Stale classification with saved reports.
2. Verify pipeline behavior with real providers locally (including cancellation during Planner, Writer and review roles); GitHub CI does not run provider-backed generation.
3. Complete a visual/browser pass of Editor / Diff / Chapter Board / command palette and the @ menu under the actual CSP.
4. Design per-role provider/model routing as a Runtime-level request-scoped feature. Do not implement it by mutating shared Runtime client/model because Agent Roles can run in parallel.
5. Local Windows + KoboldCPP 1.125.1 validation remains separate from CI.


## UI library audit and native-module extraction checkpoint — 2026-12-04

### Research completed

- Added `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md`: evaluates Tom Select, light-cmd-palette, Web Awesome Core, Kasper.js, ArrowJS, Tribute.js, Suggestify.js, floatype.js, Split.js, Hotkeys.js, marked + DOMPurify, textarea-caret, Fuse.js, Dagger.js, Qite.js and Lumina.
- Also evaluates AI-Novel-Writing-Assistant, Vela, MaliangAINovalWriter, novel_workflow, Pagekin and StoryMemory-Studio.
- Updated `docs/APP_JS_MODULE_SPLIT_PLAN.md` to prohibit framework adoption during the native ES-module refactor and define optional later dependency gates.
- No UI library has been installed or vendored.

### Current recommendation

- Candidate later additions: marked + DOMPurify for safe Markdown preview; Fuse.js for local fuzzy UI search; Tom Select for genuinely large selectors; Hotkeys.js only if shortcut count grows.
- Optional targeted helpers: floatype.js or textarea-caret only if a caret-positioning defect is reproduced; Web Awesome only as an isolated CSP-tested prototype.
- Keep the current command palette, @mention system, CSS Grid pane resizing and native UI state. Do not replace the application with ArrowJS, Kasper.js, Dagger.js or Qite.js.
- Treat Pagekin, Vela and AI-Novel-Writing-Assistant as workflow/architecture references, not code sources without license review. StoryMemory-Studio is the highest-priority memory architecture comparison.

### Code change completed

**Verified code HEAD:** `6e307c3a4c763b58b27df1908123ba250ae9ba81`

- Extracted the standalone HTTP helper into `novelforge_runtime/web/modules/api.js`.
- Converted the entry to a native ES module and imported local `api.js` and `diff.js`.
- Added only the explicit `/modules/api.js` static allowlist entry.
- Strict self-only CSP remains unchanged.
- Both push and PR CI passed: [47372915099](https://github.com/doktorravlik-svg/novelforge/actions/runs/47372915099) and [47372906786](https://github.com/doktorravlik-svg/novelforge/actions/runs/47372906786).

### Remaining local validation

CI does not replace browser verification under the real Windows/KoboldCPP environment. Verify module loading, MIME types, CSP console output, command palette, Diff, @mentions, branch switching and Agent Role cancellation in a real browser. KoboldCPP provider behavior remains a separate local gate.


## Native UI module split — second verified slice — 2026-12-04

**Verified code HEAD:** `c56d15c631648960c703ceb8de7cd78235bca8dc`

### Completed
- HTTP helper extracted to `novelforge_runtime/web/modules/api.js`.
- Pure DOM helpers extracted to `novelforge_runtime/web/modules/dom.js`: element lookup, HTML escaping, status rendering, finding severity/rendering, and Canon record rendering.
- `app.js` is loaded as a native ES module and imports local `api.js`, `dom.js` and `diff.js`.
- Python static asset allowlist explicitly exposes `/modules/api.js` and `/modules/dom.js`; no directory-wide static serving.
- CSP remains self-only with no `unsafe-inline` or `unsafe-eval`.
- No third-party UI libraries or build tools were introduced.

### CI
- Push CI PASS: [47373247009](https://github.com/doktorravlik-svg/novelforge/actions/runs/47373247009)
- PR CI PASS: [47373237168](https://github.com/doktorravlik-svg/novelforge/actions/runs/47373237168)

### UI research decision
See `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md`. Current candidates remain Marked + DOMPurify, Fuse.js, Tom Select for large selectors, and Hotkeys.js only if shortcut management grows. No UI library has been installed. ArrowJS/Kasper/Dagger/Qite remain architecture studies, not replacements.

### Next work
1. Build an explicit state inventory from the remaining `app.js`: navigation, editor/Candidate selection, active request IDs, mention state, pipeline state, command palette state, Inspector tab, pane sizes, theme and restored session.
2. Extract state/session preferences in a separate slice without moving business workflows.
3. After state boundaries are explicit, extract navigator/editor/inspector/continuity/agent modules one at a time.
4. Run actual Windows browser/CSP checks and KoboldCPP generation separately; CI does not exercise the local provider.


## Current continuation — UI state boundary audit (2026-12-04)

**Latest branch commit:** `65b88bc3900e32e04a50191c5a541caaaab50371` — documentation-only state inventory. The previous code HEAD remains `c56d15c631648960c703ceb8de7cd78235bca8dc`; the inventory commit does not change runtime behavior.

- Added `docs/UI_STATE_INVENTORY_2026-12-04.md`, based on the active `app.js`, existing UI tests, static asset allowlist and session restore implementation.
- Mapped navigation, Candidate/editor, generation, Agent Role, pipeline, mention, command palette, writing view, Inspector/layout and restored-session state.
- Recorded cross-domain dependencies and invariants: branch/target isolation, cancellation, late-response guards, no request/DOM persistence, and validated session restore.
- No `state.js` runtime module has been added yet. This is intentional: the first step was to establish a safe boundary and avoid a broad mechanical rewrite.
- Next: implement preference/session state helpers in a standalone native module, add default/normalization/storage tests, update the explicit static allowlist, then move shared navigation/request fields in a separate change.
- CI must be checked on the implementation commit. Windows/browser/KoboldCPP verification remains a local gate.


## UI state module implementation — 2026-12-04

- Added `novelforge_runtime/web/modules/state.js` with a plain shared state object and DOM-free preference normalization/read/write helpers.
- Migrated Inspector tab, pane widths, writing view and restored-session snapshot out of scalar declarations in `app.js`.
- Added explicit `/modules/state.js` static serving; no wildcard static exposure and no CSP relaxation.
- Added Node syntax coverage for the state module, plus preference normalization/storage tests and an HTTP static-asset/MIME assertion.
- Navigation context, Candidate/editor collections, generation/Agent Role/Pipeline request lifecycle and mention interaction state are intentionally not yet migrated.
- This is a source change, not a verified checkpoint until GitHub Actions runs for the final implementation HEAD are observed. No Windows browser or KoboldCPP test has been performed.

Next: check CI on the implementation HEAD; if green, migrate shared navigation/request context in a separate slice. Keep feature-owned mention, command palette and pipeline collections in their eventual domain modules.


## Navigation/request state migration — 2026-12-04

- Centralized branch/document/target/details and generation/Agent Role/Pipeline request lifecycle fields in `modules/state.js`.
- Added context snapshots and stale-response guards for Candidate, details, timeline, hierarchy, documents, continuity mention index and Agent report history.
- Navigation cancels active generation through the server endpoint as well as existing Agent Role/Pipeline cancellation.
- Generation request cleanup is UID-guarded; old completion cannot clear a different active request.
- Pipeline steps check the captured navigation context before and after each role; stale output is discarded rather than attached to the newly selected branch/target.
- Branch and document creation now use the same selection functions as manual navigation.
- Extended static/Node tests for state defaults, context snapshots, persistence exclusion and cancellation/lifecycle routing.

The code and test changes are committed to the working branch. CI has not yet been confirmed for the final branch head, and Windows/browser/KoboldCPP runtime testing remains outstanding.


## CI follow-up for navigation state slice — 2026-12-04

The first CI attempt reached `tests/test_authoring_ui_js.py` and failed on Node syntax check: missing closing brace in the `loadContinuityIndex` catch guard. This was fixed in a later app commit; a source-level brace scan is balanced, and a regression assertion was added. A new passing CI run for the corrected final branch head has not yet been observed. All other earlier steps in that run before the UI syntax test passed; later workflow steps were skipped. Do not claim the whole suite passed.

Next engineering step after confirming CI: split Navigator functions from the composition root, keeping branch/session state in `state.js` and passing API/render dependencies explicitly. Local Windows/KoboldCPP browser verification remains separate.


## Navigator extraction — 2026-12-04

- Added `novelforge_runtime/web/modules/navigator.js`.
- Moved branch selector loading, hierarchy rendering/creation, document loading, Chapter/Scene selection, Freeform document selection and target rendering into `createNavigator(deps)`.
- Dependencies are injected from the app composition root; no global state, build tooling, third-party UI dependency or CSP relaxation was added.
- `selectBranch` remains in `app.js` as the cross-domain transition coordinator because it clears Candidate/editor, Agent and Inspector state. Navigator target switches call the injected Candidate-selection reset.
- Added `/modules/navigator.js` to the explicit static allowlist and the module to Node syntax and static MIME regression coverage.
- At the time of this handoff update, the CI run for the Navigator extraction has passed Python compilation and standalone UI JavaScript syntax; the standalone UI/API test is still running. Full suite completion must be checked separately.


## Editor/Candidate extraction — 2026-12-04

- Added `novelforge_runtime/web/modules/editor.js`.
- Moved Candidate list fetch/render, select/review/accept/reject actions, manual revision save and Diff rendering/comparison into `createEditor(deps)`.
- `drafts` and selected Candidate UID are now private to the Editor feature module rather than loose app.js variables.
- Navigator receives an injected selection-reset callback; branch switching resets Editor-owned Candidate state.
- Canon Proposal extraction reads selected Candidate UID through `editor.getSelected()`.
- Added explicit static serving and syntax/MIME regression coverage.
- CI run for the Navigator extraction completed successfully, including standalone UI syntax/API and full regression. A new run for the Editor extraction has started; its final result is pending.

Next: confirm Editor CI, then extract Agent Roles/Pipeline orchestration while preserving server-side cancellation and request-context guards.


## Editor module verification — 2026-12-04

GitHub Actions run [#1295](https://github.com/doktorravlik-svg/novelforge/actions/runs/47379336653) completed with **success** for code/test commit `c5a52e747d7b3c2f5026689438e1543babcb55b4`. Confirmed steps include:
- Python compilation and Windows launcher tests
- standalone Authoring UI JavaScript syntax
- standalone Authoring UI/API
- all Agent/Canon/Provider/Continuity/Writing hierarchy, state, drafts, context and provenance tests
- full regression suite
- compatibility checker
- contract smoke check

The subsequent commits in this checkpoint only updated project documentation. Windows browser/KoboldCPP manual interaction tests have not been run and remain the local gate.


## Agent Roles/Pipelines extraction and verification — 2026-12-04

- Added `novelforge_runtime/web/modules/agents.js`.
- Moved Agent Role execution, sequential Pipeline orchestration, progress display, cancellation, report history, saved report comparison, copy/export and explicit save actions into `createAgentFeature(deps)`.
- Shared request IDs and cancellation flags remain in `state.js`; app root coordinates navigation transitions and sends server cancellation requests.
- Agent report/history requests and Agent Role/Pipeline output are guarded against stale navigation context.
- Preserved the Location Timeline, Event Links and Impact Analysis event handlers in `app.js`.
- Added explicit static allowlist and Node syntax/HTTP MIME coverage for `/modules/agents.js`.

**CI verified:** GitHub Actions run [#1314](https://github.com/doktorravlik-svg/novelforge/actions/runs/47379916700) completed successfully. Standalone UI syntax/API, full regression, compatibility checker and contract smoke check all passed.

The next planned slice is a safe Markdown Preview implementation using locally served Marked + DOMPurify, with explicit sanitization tests and unchanged self-only CSP. Fuse.js remains a later optional addition for fuzzy search; do not bundle unrelated UI framework work into the preview change.


## Markdown Preview research checkpoint — 2026-12-04

- Confirmed current branch HEAD: `b6eca10c94f27138f3eba2a7ac7586cfa1a44045`; PR #3 remains open, base `main`, unmerged. The last code-bearing checkpoint remains `12d3604e8f020aa5cef2a1b3c40b38f54cc34c3f`; the latest commits are documentation-only.
- Exact-head GitHub Actions push run **#1318** (`47380095183`) completed successfully for `b6eca10c...`. This confirms the existing source/tests at that commit, not any future Markdown changes.
- Current UI has no Markdown renderer or preview. Agent Report bodies and Candidate text are currently rendered as escaped plain text in `<pre>`; this is safe and is not a present Markdown-XSS vulnerability.
- Research: Marked **18.4.0** (MIT, zero runtime dependencies, generated browser build distributed in npm package; upstream warns it does not sanitize HTML); DOMPurify **3.5.1** (dual Apache-2.0/MPL-2.0; tagged `dist/purify.min.js` is 31,296 bytes). DOMPurify's ESM file is larger (89,068 bytes). Preserve both license notices if vendored.
- Recommended first slice is an explicit Preview/Plain text toggle for Agent Reports only. Keep Candidate text semantics unchanged. Use local pinned UMD assets + a tiny native ES module wrapper, with explicit static allowlist entries; no CDN, build step, npm runtime, or CSP relaxation.
- Security contract: Marked raw HTML renderer escapes HTML; DOMPurify runs after parsing with a strict HTML tag/attribute/protocol allowlist; images/SVG/MathML/style/forms/custom elements are excluded; insert a sanitized DocumentFragment with `replaceChildren`; fail closed to escaped plain text if sanitizer unavailable or content exceeds a size cap.
- A real DOM sanitizer test harness is required before claiming the XSS matrix is CI-verified. Static string assertions alone are insufficient. Verify package tarball contents/checksums and Marked browser artifact size before vendoring.
- Detailed requirements and rollout gates: `docs/MARKDOWN_PREVIEW_SECURITY_PLAN_2026-12-04.md`.
- No Marked/DOMPurify assets or application code have been added yet. Fuse.js remains a separate later task. Manual Windows/browser/KoboldCPP gates remain unperformed.


### Follow-up: vendor artifact acquisition gate

- Exact-head CI for documentation commit `41c36390aa494faa09f728dff257fe3d1017a524`: run #1321 (`47387354309`) completed successfully.
- Verified Marked 18.4.0 package metadata: browser artifact path is `lib/marked.umd.js`; ESM path `lib/marked.esm.js`; MIT; zero runtime dependencies. Marked output is not sanitized by the parser.
- Verified DOMPurify 3.5.1 signed release and its release asset checksums; its tagged source tree contains `dist/purify.min.js`. Release asset hashes are not the hash of the separate minified source-tree file. Keep both Apache-2.0/MPL-2.0 notices.
- GitHub connector cannot fetch npm registry/CDN-hosted package artifacts; exact Marked UMD bytes have not yet been obtained from an official source. No guessed mirror or hand-built bundle will be committed. No runtime/UI code changed in this pass.
- Next gate: acquire official `marked-18.4.0.tgz`, verify integrity and extract the exact UMD browser build; acquire exact DOMPurify minified file and license texts; compute/store checksums; then implement the Report-only Preview toggle with DOM-based XSS tests. See Section 7 of `docs/MARKDOWN_PREVIEW_SECURITY_PLAN_2026-12-04.md`.
- Markdown Preview is **not implemented yet**. Manual Windows/browser/KoboldCPP checks remain outstanding.



## Markdown vendor acquisition follow-up — 2026-12-05

**Branch HEAD at this checkpoint:** `59a662c7b9fbfa5d4599196c02ba4f5da752c1f1`  
**PR #3:** open, unmerged, base `main`; `main` remains frozen at `a90b7351b3fe1444639428a973be2f4856c04257`.

### CI recheck

All previously pending workflow runs are now complete and successful:

- Push run #1323 — [47391620850](https://github.com/doktorravlik-svg/novelforge/actions/runs/47391620850), commit `54f4f83b43e348ff8904742bb70cd8a2e94ba17f`: success.
- Push run #1324 — [47391629708](https://github.com/doktorravlik-svg/novelforge/actions/runs/47391629708), commit `59a662c7b9fbfa5d4599196c02ba4f5da752c1f1`: success.
- PR run #1325 — [47391636173](https://github.com/doktorravlik-svg/novelforge/actions/runs/47391636173), PR head `59a662c7b9fbfa5d4599196c02ba4f5da752c1f1`: success. All 33 job steps completed successfully, including Python compilation, Windows launcher tests, KoboldCPP/provider compatibility, standalone UI syntax/API, full regression, compatibility checker and contract smoke check.

These runs verify the existing branch baseline and documentation-only commits. They do **not** verify a Markdown Preview implementation.

### Additional official artifact route investigation

- Inspected the official Marked `v18.4.0` Git tree recursively: it contains source files under `src/` and the package manifest, but no generated `lib/marked.umd.js` or `lib/marked.esm.js`.
- Inspected the official Marked GitHub release for `v18.4.0`: it has no attached release assets.
- Inspected the latest available Marked upstream Actions run (`47303996481`): its workflow run has no downloadable artifacts. This does not provide a verified alternate route to the npm package tarball.
- Inspected the official DOMPurify `3.5.1` tag: it contains `dist/purify.min.js` (31,296 bytes), `LICENSE` and `LICENSE-MPL`. The separate GitHub release asset has published provenance/checksum metadata; do not conflate its checksum with the source-tree file hash.
- The connected GitHub retrieval path is restricted to GitHub-hosted resources and does not retrieve the npm registry tarball. No verified Marked UMD bytes are available in the current tool path.

### Decision / next action

- Keep the Markdown Preview implementation blocked until the exact official `marked-18.4.0.tgz` is obtained and its npm integrity metadata is verified. The package can be unpacked in a temporary staging directory; this does **not** require adding npm or a build step to NovelForge.
- Do not use a guessed mirror, an unverified package copy, or a manually assembled Marked bundle.
- Once the tarball is available, verify `package/lib/marked.umd.js`, package metadata, MIT license and hashes; then stage the pinned DOMPurify asset with both license texts and recorded hashes.
- Only after that should implementation begin: Report-only Preview toggle, Marked raw-HTML escaping, DOMPurify strict allowlist, DOMFragment insertion, fail-closed plain-text fallback and real DOM XSS tests.
- No runtime, UI, CSP or dependency files were changed in this checkpoint. Markdown Preview remains **not implemented**. Manual Windows/browser/KoboldCPP interaction checks remain outstanding.


## Safe Markdown Preview implementation checkpoint — 2026-12-05

**Verified code/test HEAD:** `bd531a1591ed4316c6453dee118a287d82e5cd43`  
**Push CI:** [#1356 / 47435408802](https://github.com/doktorravlik-svg/novelforge/actions/runs/47435408802) — success.  
**PR CI:** [#1357 / 47435419130](https://github.com/doktorravlik-svg/novelforge/actions/runs/47435419130) — success.  
Both runs completed all workflow steps, including the new DOM sanitizer test, standalone UI syntax/API, full regression, compatibility checker and contract smoke check.

### Verified local vendor assets

The official npm package tarballs were fetched in a one-time GitHub Actions staging job. The job compared the SHA-512 SRI values returned by npm registry metadata against the downloaded tarball bytes before extracting the exact browser files. No npm package was installed into the NovelForge runtime and no build was performed.

| Package | Extracted browser asset | Size | Asset SHA-256 | npm SHA-512 SRI |
|---|---|---:|---|---|
| Marked 18.4.0 | `vendor/marked-18.4.0.umd.js` | 57,464 bytes | `ab94b9fb8f0be18b3f0e3e25982653014149e36edde6a16367e327f10e273bdc` | `sha512-evbvoaiBPFO2lk2kSkIbrwjPMuX/HjKyefPdZbtwccsJWY91xlLF/SzB5hRsAOwStztmKC09i+IGsUcTYMt//A==` |
| DOMPurify 3.5.1 | `vendor/purify-3.5.1.min.js` | 31,296 bytes | `a13be6d8a4a810f42894a3112b219d642e403146100afee22d923a0ae9476d64` | `sha512-9fRTM0QJhaSDzR2y4Ym59AW3J3wvNIsQrFQmDilCsExEA/Daks2t5UXh75tE38PB7v8S2/3+JP1UT89Zo9YvEg==` |

Tarball SHA-256 values and complete package metadata are also stored in `novelforge_runtime/web/vendor/vendor-manifest.json`. Upstream license texts are preserved unmodified:
- `LICENSE-Marked-MIT.txt`
- `LICENSE-DOMPurify-Apache-2.0.txt`
- `LICENSE-DOMPurify-MPL-2.0.txt`
- `THIRD_PARTY_NOTICES.md`

The temporary staging workflow was removed after the verified assets were committed.

### Implemented behavior and boundaries

- Added `novelforge_runtime/web/modules/markdown.js`: bounded 64 KiB input; local Marked parser; raw HTML renderer escapes raw HTML to text; DOMPurify runs after parsing with explicit tag/attribute allowlists; images, SVG, MathML, forms, media, style, custom tags and DOM-clobbering attributes are excluded; surviving links are narrowed to HTTP(S), mailto and relative/hash URLs; result is a sanitized DocumentFragment.
- If Marked, DOMPurify or a supported DOM is unavailable, or the report exceeds the size cap, the renderer throws and the UI remains in escaped plain-text mode. It never falls back to raw Marked HTML.
- Added explicit Preview / Plain text toggle for both ephemeral and saved Agent Reports. Plain text remains the initial/default view. Candidate text, manuscript content, report persistence schema, export and copy behavior are unchanged.
- Loaded pinned vendor scripts before the native `app.js` module. Added explicit static allowlist entries in `web.py`; CSP remains self-only with no `unsafe-inline`, `unsafe-eval`, CDN, remote images or bundler.
- Added `tests/test_markdown_preview_security.cjs`, using an isolated temporary jsdom test dependency in CI only. The test exercises valid Markdown structure, raw HTML inertness, SVG/MathML and malformed nesting, unsafe/mixed-case URL schemes, image removal, safe HTTP(S)/mailto/relative/hash links, attribute stripping, size-limit handling and sanitizer-unavailable fail-closed behavior.
- Updated standalone UI syntax/static asset tests and added runtime hash checks against the vendor manifest.
- The jsdom test dependency is installed under the CI runner's temporary directory; it is not a NovelForge runtime or persistent project dependency.

### Remaining validation

- GitHub Actions verifies source, HTTP asset serving/MIME, CSP assertions, DOM sanitizer behavior, UI syntax/API and the complete automated regression suite.
- **Not yet performed:** manual Windows browser review of the Preview toggle, long reports, narrow/mobile layout, CSP console output and actual KoboldCPP-connected authoring session. CI does not replace these local checks.
- PR #3 remains open, base `main`, unmerged. `main` remains frozen at `a90b7351b3fe1444639428a973be2f4856c04257`.


## Local Test & Diagnostics checkpoint — 2026-12-05

**Verified implementation HEAD:** `27b0040a00db4719ff78b054036622b21e8ec122`  
**Exact-head push CI:** [#1427 / 47463373485](https://github.com/doktorravlik-svg/novelforge/actions/runs/47463373485) — success.  
**Exact-head PR CI:** [#1428 / 47463378477](https://github.com/doktorravlik-svg/novelforge/actions/runs/47463378477) — success.  
The workflow completed all steps, including Runtime/provider, Web API, Windows launcher contract, local runner/redaction tests, Markdown DOM/XSS tests, full regression, compatibility and contract smoke checks.

### Existing logging audit

The project already had `novelforge_runtime/diagnostics.py`, default `data/runtime_diagnostics.jsonl`, 512 KiB rotation with one `.1` backup, best-effort writes, and a recent snapshot through `/api/health`. Provider diagnostics already covered generation start/completion/cancellation/failure, duration, request UID, model, endpoint and HTTP/error metadata.

### Logging enhancements

- Added Runtime stage events: `runtime_generation_started`, `runtime_context_built`, `runtime_candidate_persisted`, `runtime_generation_failed`, `runtime_generation_cancelled`.
- Context metadata contains only estimated tokens, block count and dropped count. It never records context or prompt text.
- Endpoint records now keep scheme + host + port only; no URL path, userinfo or query.
- Web API exception path emits `api_request_failed` with route/status/error type only.
- Browser module `modules/api.js` reports runtime JS errors, unhandled promise rejections, API network errors and non-2xx API responses to loopback-only `/api/diagnostics/ui`. Only event/error type, basename, line/column and HTTP status are sent; no message, stack, full source path or payload.
- Diagnostic allowlist and test-bundle export now include safe stage/browser metadata fields.
- Tests verify no prompt/generated content, API validation message, source paths, credentials or secrets enter logs.

### New semi-automated local validation

- `tools/local_test_runner.py` — quick/full test suites, vendor hash verification, optional running UI health probe, sanitized diagnostic export, JSON report and ZIP bundle.
- `local_test_runner.bat` — double-click menu: quick, full, or full + opt-in live provider generation.
- Main `novelforge_menu.bat` now exposes **10. Local diagnostics and tests**.
- The optional live generation runs one short prompt against the configured provider using a disposable SQLite database, then reads the Candidate back and verifies accepted manuscript state version did not change. The sandbox DB is deleted; raw model text is not included in the report.
- Default quick/full modes do not call the model and do not modify the user's story database.
- Local outputs under `data/local_test_runs/` and Runtime JSONL logs are ignored by Git.

### Documentation

New guide: `docs/LOCAL_TESTING_AND_DIAGNOSTICS_2026-12-05.md`. It contains Windows setup, command line usage, automated coverage, interpretation of PASS/FAIL/SKIPPED, output bundle contents and a detailed manual checklist for three-panel UI, Context Builder, Runtime profiles, Agent Roles/Pipelines, Candidate accept/reject integrity, real KoboldCPP long generation/cancellation/retry, Markdown Preview, CSP/DevTools and shutdown.

### Known limits / remaining local gate

- No separate `NOVELFORGE_DEBUG=1` mode: privacy-limited technical logging is always on; no prompt/context/manuscript verbose mode is planned.
- Browser instrumentation starts only after `modules/api.js` loads. Entry-module syntax/load failures must be checked in DevTools.
- The live runner's optional provider test verifies one successful real generation + Candidate SQLite read-back. It does not automate the timing-sensitive live cancel/retry scenario.
- **Not performed in this environment:** Windows execution of `local_test_runner.bat`, real KoboldCPP inference, real socket cancellation/retry, browser visual review and DevTools Console/Network inspection. These remain required on the user's machine.
- Do not mark local smoke checks complete based on GitHub CI alone.

PR #3 remains open, base `main`, unmerged. `main` remains unchanged.


## Local diagnostics, debug capture and guided test runner — 2026-12-05

**Working branch:** `work/novelforge-output-contract-e1-e8`  
**PR:** #3, base `main`, still open/unmerged.  
**Code/test checkpoint:** `2cab8b835d29e97a0f8200382d93a7eadf12fac8`  
**Push CI:** [#1478 / 47466075957](https://github.com/doktorravlik-svg/novelforge/actions/runs/47466075957) — success, 38/38 steps.  
**PR CI:** [#1479 / 47466080553](https://github.com/doktorravlik-svg/novelforge/actions/runs/47466080553) — success, 38/38 steps.  
These runs include the 31-case guided test matrix, diagnostic rotation/export tests, quiet SSE smoke support, early browser asset error capture and full regression.

### Existing logging audit

There is no separate `DEBUG=1` switch. Runtime diagnostics are already attached by default to the local provider client and are intentionally metadata-only. Use:
- default file: `data/runtime_diagnostics.jsonl`;
- environment override: `NOVELFORGE_DIAGNOSTICS_PATH`;
- CLI override: `--diagnostics <file>`.

The logger is bounded to 512 KiB for the active file and keeps one rotated `.1` file. Writes are best-effort and cannot interrupt authoring. The UI's Runtime diagnostics panel shows recent events. The local test runner exports only allowlisted fields and now combines the rotated and active files (up to 5,000 events).

### Diagnostic events and privacy

Captured event families:
- provider generation start/completion/failure/cancellation, request UID, provider/model, elapsed time, HTTP status and exception type;
- Runtime generation start, context build counts/token estimate, Candidate persistence, context/provider/persistence failure stage and cancellation;
- provider `/models` health pass/fail and local Web server start/stop;
- Web API route/status/exception type on handled API errors;
- browser runtime/unhandled rejection/API network/API HTTP error metadata;
- early script/module/style/vendor asset-load failures from `modules/diagnostics-bootstrap.js`, loaded before the app/vendor scripts.

Never recorded/exported: prompts, assembled context, manuscript prose, generated output, Candidate text, Agent Report bodies, HTTP bodies, API keys, Authorization headers, cookies, error messages or stacks. Provider endpoints are reduced to scheme + host + port. Browser source paths are reduced to basenames. The early bootstrap can capture resource load failures before the app module starts; if the bootstrap itself fails or all scripts are blocked, DevTools remains required.

### Local test runner additions

- `local_test_runner.bat` now offers five modes:
  1. Quick automated checks (no model call).
  2. Full automated regression + diagnostics (no model call).
  3. Full + one real **streaming** provider generation using a disposable SQLite DB.
  4. Full + guided manual validation.
  5. Full + live streaming generation + guided manual validation.
- `tools/local_test_runner.py --interactive-manual` walks through 31 cases M01–M31. Each case has an area, exact actions and expected result; tester records P/F/S plus optional redacted evidence. Results and counts are stored in `report.json`.
- Manual coverage includes startup, diagnostics, three-pane UI, navigation races, Context Builder, profiles, Agent Roles/Pipeline, Candidate/Diff/accept/reject/revision, live KoboldCPP streaming/cancel/retry/disconnect/timeout, Markdown Preview/XSS/CSP, Canon Proposal lifecycle, backup/restore, report history/export and shutdown.
- The live smoke now uses `--stream --quiet-stream`: it exercises real SSE while keeping stdout parseable for JSON result and avoiding model text in logs. It checks provider health, one generated response, Candidate SQLite read-back and unchanged accepted manuscript version. The database sandbox is deleted after the test; only content-free diagnostics remain.
- Runner self-tests cover redaction, allowlisted diagnostic export, rotation inclusion and manual P/F/S recording. It is included in the full suite and py_compile list.
- Local DOM/XSS test remains **SKIPPED** when jsdom is not already installed; CI installs jsdom into a temporary runner directory. Do not mark this local check as passed if skipped.

### How to start a focused diagnostic session

In the same Windows command window used for the launcher and runner:

```bat
set NOVELFORGE_DIAGNOSTICS_PATH=%CD%\data\runtime_diagnostics_test.jsonl
call novelforge_menu.bat
python tools\local_test_runner.py --suite full --interactive-manual
```

For the strongest local gate, use option 5 in `local_test_runner.bat` after KoboldCPP has fully loaded. It consumes inference time/VRAM. It does not run live cancel/retry automatically; those remain manual cases M20–M21.

### Remaining local gate

GitHub CI verifies source/API/diagnostic contracts and automated regressions. **Still not performed in this environment:** actual Windows desktop/browser test, actual KoboldCPP loaded-model inference, real UI cancellation/retry timing, visual responsive review and DevTools Console/Network inspection. The next operator action is to run `local_test_runner.bat` option 5 on Windows and preserve the resulting `report.json` + ZIP for review. Never upload story DB/provider config or raw manuscript/output data.
