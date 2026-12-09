---
name: novelforge-adapter
description: Develop, migrate, and audit NovelForge Python Adapter (0.1.16.0-rc1), SQLite WAL schema (0.1.15), FTS5 search, AnalyticsMixin, and Core 2.2.4 output contracts.
compatibility: Python 3.10+ (tested on 3.14), SQLite3 with WAL & FTS5, zero external runtime dependencies beyond standard library + requests.
---

# NovelForge Adapter & SQLite Contract Skill

Apply these rules when modifying `novelforge_adapter/`, `novelforge_runtime/`, `novelforge_adapter.sql`, or migrations.

## 1. Storage & Transaction Invariants
- **SQLite Pragmas:** Always enforce `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`.
- **Optimistic Locking:** Every state mutation MUST require `expected_version`, verify `state_version` inside `BEGIN IMMEDIATE`, and fail closed with `VersionConflict` on mismatch.
- **WAL Recovery:** Preserve 4-step WAL transitions (`prepared → applied → verified → committed`) with content hash verification so startup recovery remains idempotent.

## 2. Immutability, Provenance & Branch Isolation
- **Append-Only History:** Never `UPDATE` or `DELETE` rows in `writing_scene_drafts`, `writing_chapter_drafts`, `writing_freeform_drafts`, `writing_audit`, or `agent_reports`. New edits create child versions linked via `parent_draft_uid`.
- **Explicit Acceptance:** `accept_draft()` must validate branch version, object ownership, and content hash in one transaction, archiving the prior accepted draft without mutating Canon or calling LLMs.
- **Branch Scoping:** Every query and lifecycle action (`on_swipe`, `on_delete`, `on_edit`) MUST filter strictly by `branch_uid`. Fork snapshots (format 3) remap UIDs while isolating parent/child histories.

## 3. Search, Analytics & Three-Axis ACL
- **Three-Axis ACL (`KnowledgeAccessController`):** Enforce `can_inject`, `can_act_on`, and `can_narrate` everywhere. Secrets without `known_by` fail closed.
- **FTS5 Over-Fetch:** When querying `fts_narrative`, always over-fetch (`limit * 4`) BEFORE applying ACL filters so hidden secrets never crowd out visible results.
- **Zero-Dependency Morphology:** Keep `morphology.py` dependency-free (Unicode NFC/casefold, orthographic variants `ё↔е`/`ґ↔г`, multi-script stemmer, Capitalization Guard).

## 4. Verification Before Done
Run and verify exit code `0`:
1. `python test_novelforge_complete.py` (63/63)
2. `python tests/test_adapter_019_writing_drafts.py`
3. `python tests/test_adapter_0110_writing_context.py`
4. `python -m unittest discover -s tests -p "test_*.py"`
5. `python compat_check.py`
