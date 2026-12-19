---
name: novelforge-adapter
description: Develop, migrate, and audit NovelForge Python Adapter (0.1.16.0-rc1), SQLite WAL schema (0.1.15), FTS5 search, AnalyticsMixin, and Core 2.2.4 output contracts.
compatibility: Python 3.10+ (tested on 3.14), SQLite 3.37+ (tested on 3.55.0) with WAL & FTS5, zero external runtime dependencies beyond standard library + requests.

---

# NovelForge Adapter & SQLite Contract Skill

Apply these rules when modifying `novelforge_adapter/`, `novelforge_runtime/`, `novelforge_adapter.sql`, or migrations.

## 1. Storage, Locking & Transaction Invariants
- **SQLite Pragmas & Connection Scope:** Enforce `PRAGMA journal_mode=WAL` on the database, and apply connection-local `PRAGMA foreign_keys=ON` and `PRAGMA busy_timeout=5000` on every new connection. Store the database on a local durable filesystem (avoid network/NFS mounts) and keep write transactions short without blocking network, LLM, or heavy compute I/O inside an open write transaction.
- **Optimistic Locking & Contention Handling:** Every state mutation MUST require `expected_version`, begin with `BEGIN IMMEDIATE` to acquire write intent upfront, verify `state_version` inside the transaction, and fail closed with `VersionConflict` on mismatch. Retry only transient `SQLITE_BUSY` errors with a bounded attempt count and short backoff while preserving idempotency.
- **WAL Recovery, Migrations & Safe Backups:**
  - Preserve 4-step WAL transitions (`prepared → applied → verified → committed`) with content hash verification so startup recovery remains idempotent.
  - Apply schema migrations atomically and idempotently with version tracking (`PRAGMA user_version` / migration ledger), halting on error and running `PRAGMA foreign_key_check` after schema or data migrations.
  - Because WAL state spans `.db` plus `-wal`/`-shm` files, never back up by copying the `.db` file alone—use SQLite Backup API or `VACUUM INTO` and verify backups with `PRAGMA integrity_check`.
- **Portable & Removable Media Safety (USB / exFAT / FAT32):**
  - Bound WAL growth (`PRAGMA journal_size_limit=67108864`) and set `PRAGMA synchronous=NORMAL` on local drives.
  - Manage transactions explicitly (`isolation_level=None` with explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`) so Python 3.12–3.14's `sqlite3` driver never conflicts with manual write-lock acquisition.
  - When running in portable mode on removable/exFAT/FAT32 filesystems where shared-memory `-shm` locking may be unsupported, fall back cleanly to `PRAGMA journal_mode=TRUNCATE` with `PRAGMA synchronous=FULL`, and always run `PRAGMA wal_checkpoint(TRUNCATE)` on graceful shutdown before users copy or move the portable folder.


## 2. Immutability, Provenance & Branch Isolation
- **Append-Only History:** Never `UPDATE` or `DELETE` rows in `writing_scene_drafts`, `writing_chapter_drafts`, `writing_freeform_drafts`, `writing_audit`, or `agent_reports`. New edits create child versions linked via `parent_draft_uid`.
- **Explicit Acceptance:** `accept_draft()` must validate branch version, object ownership, and content hash in one transaction, archiving the prior accepted draft without mutating Canon or calling LLMs.
- **Branch Scoping:** Every query and lifecycle action (`on_swipe`, `on_delete`, `on_edit`) MUST filter strictly by `branch_uid`. Fork snapshots (format 3) remap UIDs while isolating parent/child histories.
- **Append-Only History:** Never `UPDATE` or `DELETE` rows in `writing_scene_drafts`, `writing_chapter_drafts`, `writing_freeform_drafts`, `writing_audit`, or `agent_reports`. New edits create child versions linked via `parent_draft_uid` (verifying `parent_draft_uid != draft_uid` and matching `branch_uid` + parent entity ownership). Write `writing_audit` records inside the exact same atomic transaction as the state mutation so failed `VersionConflict` attempts never leave orphan audit entries.

## 3. Search, Analytics & Three-Axis ACL
- **Three-Axis ACL (`KnowledgeAccessController`):** Enforce `can_inject`, `can_act_on`, and `can_narrate` everywhere—including search, context assembly, analytics views, and branch exports. Secrets without `known_by` fail closed.
- **FTS5 Query Escaping & Over-Fetch:** When querying `fts_narrative`, quote/sanitize untrusted query terms so FTS5 operators or syntax characters do not trigger query errors, and always over-fetch (`limit * 4`) BEFORE applying ACL filters so hidden secrets never crowd out ranked results (handling pages with fewer than `limit` items cleanly when ACL filters out matches).
- **Zero-Dependency Morphology:** Keep `morphology.py` dependency-free (Unicode NFC/casefold, orthographic variants `ё↔е`/`ґ↔г`, multi-script stemmer, Capitalization Guard). Tier-0 `fold_diacritics()` is a comparison-only key (NFC + casefold + strip Mn): never index/display with it and never transliterate across scripts — distinct scripts stay distinct; cross-language equivalence needs an author-approved alias.
- **Pinned Facts & Extractor Guards:** `pinned_facts` (`type:id:field` in project `metadata`) adds never-budget-drop protection only after ACL/POV filtering; it never broadens ACL or removes `NEVER_DROP`. The LLM Canon Extractor validates allowlisted ISO `target_lang`, refuses nonzero `max_tokens < 2000` before the provider call, and keeps validated proposals on script-level `lang_mismatch` (fail-soft).
- **FTS5 Query Escaping, Bounds & Over-Fetch:** When querying `fts_narrative`, enforce a safe input length cap (e.g., `<= 512` chars, returning `[]` immediately on empty or punctuation-only input), quote/sanitize untrusted query terms so FTS5 operators or syntax characters do not trigger query errors, and always over-fetch (`limit * 4`) BEFORE applying ACL filters so hidden secrets never crowd out ranked results (handling pages with fewer than `limit` items cleanly when ACL filters out matches).

## 4. Verification Before Done
Run from the repository root and verify exit code `0` (note: versioned test filenames such as `test_adapter_019_*` and `test_adapter_0110_*` reflect historical adapter milestone numbering rather than a mismatch with `0.1.16.0-rc1`). In Windows PowerShell, set `$env:PYTHONPATH = "."` first (or run `$env:PYTHONPATH="."; python <script.py>`); in Windows `cmd.exe`, use `set PYTHONPATH=. && python <script.py>`; in Git Bash / WSL / POSIX shells, prefix commands with `PYTHONPATH=.`:
1. `python test_novelforge_complete.py` (63/63)
2. `python tests/test_adapter_019_writing_drafts.py`
3. `python tests/test_adapter_0110_writing_context.py`
4. `python -m unittest discover -s tests -p "test_*.py"`
5. `python compat_check.py`[cite: 5]