# Modular Adapter — Module Map and Maintenance Rules

The original `novelforge_adapter0.1.4.py` implementation was 3,471 lines. Its implementation is now split into the `novelforge_adapter/` package. The old filename remains as a compatibility facade and must not become a second implementation.

## Module ownership

| Module | Owns | Must not own |
|---|---|---|
| `common.py` | Constants, shared exceptions, parsing primitives, Registry, validation primitives, ACL, SQLite connection wrapper | Adapter workflows, migrations |
| `schema.py` | Schema creation, migrations, structural verification | Business-level orchestration |
| `branches.py` | Branch creation, immutable fork snapshots and materialization | Candidate lifecycle |
| `drafts.py` | Scene/Chapter draft versions, review/reject/accept, audit | Freeform documents |
| `ledger.py` | Event ingestion, Ledger writes, transaction journal and recovery | UI or model API calls |
| `lifecycle.py` | Message/swipe/edit/delete projection lifecycle; INIT/SUMMARY/Scene persistence | Manuscript acceptance |
| `orchestration.py` | Strict validation entry point, parser parity, atomic state orchestration | Model generation or prose rewriting |
| `freeform.py` | Freeform document, draft, review/reject/accept and audit | Chapter/Scene hierarchy |
| `candidates.py` | Raw response → validation → immutable prose Candidate | Direct model transport |
| `context.py` | L1-L5 and manuscript-aware Context Builder | Prompt ownership or persistence |
| `canon_proposals.py` | Candidate-proposed state → pending Canon Proposals, explicit approve/reject/apply, audit | Automatic Canon mutation or LLM calls |
| `continuity_review.py` | Author-declared scene prerequisites/establishments for knowledge, events and presence/location transitions | Semantic inference from prose or automatic manuscript edits |
| `editorial_review.py` | Evidence-backed read-only aggregation of integrity and declared-continuity findings | Prose rewriting, model calls, Candidate or Canon mutation |
| `search.py` | Full-text narrative search (FTS5 `fts_narrative`), POV ACL filtering, bm25 ranking + native snippet, story-alias expansion | Index mutation (triggers own that), Canon or manuscript mutation |
| `morphology.py` | Zero-dependency multilingual morphology: Unicode casefold/NFC, Tier-0 `fold_diacritics()` comparison key (NFC + casefold + strip Mn; no transliteration/indexing/display), orthographic variants, script-aware tokenizer, ru/uk/en/de/romance affix stemmer, suppletive groups, CJK/RTL handling, FTS5 query builder | External NLP dependencies, dictionaries, network calls |
| `analytics.py` | Read-only narrative analytics: Markdown export, sentence-level draft diff, pacing/readability metrics, point-in-time entity state, Chekhov's-gun thread audit, adjacent-sentence repetition | State mutation, model calls, schema changes |
| `tests_compat.py` | Legacy `run_infra_tests` and `run_integration_tests` exports | Production runtime logic |
| `__init__.py` | Public Adapter class composed from mixins and exports | New business logic |

## Public API and compatibility

- New code should import `Adapter`, `StorageError`, `VersionConflict`, `SCHEMA_VERSION` and `ADAPTER_RELEASE` from `novelforge_adapter`.
- Existing integrations may continue importing through `novelforge_adapter0_1_10`.
- `novelforge_adapter0.1.4.py` is a facade only. Do not add new implementation code there.
- The modular package is an internal refactor; it does not itself change the SQLite schema version or Adapter release.

## Dependency rules

1. Shared primitive types and helpers belong in `common.py`; avoid importing one mixin module from another.
2. Mixin methods call other Adapter methods through `self`, preserving one composed Adapter instance and one SQLite connection.
3. Schema changes must still use ordered migrations and update schema verification/tests.
4. Strict validation remains before persistence. Do not introduce sanitization or partial writes in a mixin.
5. Candidate creation must not implicitly mutate Canon, Events, INIT, summaries or accepted pointers.
6. Context Builder remains read-only.
7. Runtime and SillyTavern integrations use the public Adapter API; neither writes directly to SQLite tables.
8. Any cross-module move must preserve public method names, positional argument compatibility and legacy shim imports.

## Verification checklist for each module change

- `python -m py_compile novelforge_adapter/*.py novelforge_adapter0.1.4.py`
- Direct import: `from novelforge_adapter import Adapter`
- Legacy import through `novelforge_adapter0_1_10`
- Focused tests for the changed subsystem
- Full Adapter regression, compatibility checker and contract smoke check
- Confirm no schema/version change unless explicitly intended


## Runtime package ownership

The Runtime package is separate from Adapter storage and must remain provider-neutral.

| Module | Owns | Must not own |
|---|---|---|
| runtime.py | One-call generation orchestration, context assembly, Candidate creation through public Adapter API | Provider-specific transport implementation |
| providers.py | Provider config loading, environment-secret lookup, provider factory | API secret persistence |
| koboldcpp_client.py | KoboldCPP transport and generic OpenAI-compatible Chat Completions transport | Agent role policy or Adapter persistence |
| agent_roles.py | Explicit role registry and execution; Writer delegates to Runtime Candidate workflow; review roles return ephemeral reports | Direct DB writes, Canon mutation, Candidate acceptance, hidden role chains |
| diagnostics.py | Bounded operational JSONL diagnostics with redaction/field allowlist | Prompt, manuscript, model output or secret logging |
| profiles.py | Runtime sampling profiles | Provider credentials |
| backup.py | Verified SQLite backup/restore | Model/provider API calls |
| web.py | Loopback HTTP API and local UI integration | Direct SQL access outside Adapter public API |
| canon_extract.py | Deterministic post-Accept extraction (opt-in, fail-soft) and explicit LLM Canon Extractor job; ISO `target_lang`, `max_tokens<2000` guard, fail-soft script `lang_mismatch`; pending proposals only | Implicit extraction on generation, direct Canon mutation |
| mcp_server.py | Thin MCP stdio adapter over loopback REST (12 tools); write-lite = list proposals + create pending proposals via `extract_records` only | Review/apply Canon, direct DB access |
| providers.py (Phase 6) | Provider config with optional `role_routing` (role → provider_id, fallback to active, keys only via `api_key_env`) and per-provider `system_prompt_lang: en|zh` (default `en`, infrastructure only) | Secrets in JSON, implicit extraction on generation |

Agent Roles contract:
- Roles use the configured Runtime client contract, never import a transport class.
- Writer is the only role that creates a Candidate, by delegating to NovelForgeRuntime.generate().
- Planner, Continuity Editor, Line Editor and Reader are report-only and currently return ephemeral results.
- Role execution is explicit; no automatic sequence or hidden multi-call chain.


## Agent Roles API and UI integration

- `web.py` exposes the role registry and explicit run/cancel endpoints through the existing loopback-only server.
- `web/index.html` contains the Authoring Desk Agent Roles panel.
- Role execution is synchronous per HTTP request but the ThreadingHTTPServer permits a separate cancellation request; provider cancellation is keyed by request UID.
- Reports remain ephemeral and are not persisted by the UI/API.


Agent Report persistence is implemented in novelforge_adapter/agent_reports.py with schema migration 0.1.12. Reports are immutable, branch-scoped auxiliary artifacts; forks do not copy them, and SQLite backup includes them. See docs/AGENT_REPORT_PERSISTENCE_DESIGN.md. Do not store reports in manuscript drafts, Canon, Ledger or branch snapshots.


| agent_reports.py | Immutable Agent Report storage, branch/source provenance, stale detection, idempotent save/read/list; no Canon or manuscript mutation |


## Search, morphology and analytics (schema 0.1.14 / 0.1.15)

- `fts_narrative` (FTS5, `prefix='2 3 4'`, `unicode61 remove_diacritics 2`) is populated by `AFTER INSERT/UPDATE/DELETE` triggers on accepted drafts, active scene notes and active ledger rows (`_mig_0114`/`_mig_0115`). It is derived state: never hashed, never forked, never counted in integrity checks.
- `SearchMixin.search_narrative(branch_uid, query, pov_char, participants, kinds, limit, lang)` ranks with `bm25(fts_narrative, 0,0,0,0, 2.0, 1.0)` (title 2x body), returns a native `snippet()`, over-fetches `limit*4` before ACL filtering so secrets cannot crowd out visible rows, and expands character short-names to canonical ids via `story_aliases`.
- `build_writing_context(..., search_query=..., search_lang=...)` adds a W5 `writing_retrieval` block (POV-filtered, deduped against L1-L4/W0-W4). `AgentRoleRunner` auto-fills `search_query` for `continuity_editor`/`planner`.
- Author-pinned ledger facts (`pinned_facts` in story-shared project `metadata`, keys `type:id:field`, resolved by `resolve_pinned_facts()`) are never budget-dropped in `build_context`/`build_writing_context` once ACL/POV filtering has passed; pinning never broadens ACL.
- `AnalyticsMixin` methods are read-only and branch-scoped; `export_branch_markdown` is scoped to the branch's `story_uid`; `get_entity_state_at_event`/`audit_narrative_threads` accept `pov_char`/`participants` and apply the ACL to secret/knowledge/clue rows.
- Freeform drafts are at parity with scene/chapter drafts (`_mig_0113`: no-delete, status machine, accepted-pointer validation).
