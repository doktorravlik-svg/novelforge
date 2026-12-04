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
| `tests_compat.py` | Legacy `run_infra_tests` and `run_integration_tests` exports | Production runtime logic |
| `__init__.py` | Public Adapter class composed from mixins and exports | New business logic |

## Public API and compatibility

- New code should import `Adapter`, `StorageError`, `VersionConflict`, `SCHEMA_VERSION` and `ADAPTER_RELEASE` from `novelforge_adapter`.
- Existing integrations may continue importing through `novelforge_adapter0_1_10` or older compatibility shims.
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
