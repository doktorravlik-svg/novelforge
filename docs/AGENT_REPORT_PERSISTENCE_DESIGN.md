# Agent Reports — persistence design

Status: implemented in Adapter schema 0.1.12 and Authoring Desk API/UI. This document records the storage contract and acceptance requirements.

## 1. Purpose and boundary

Agent Reports are saved authoring artifacts produced by explicit Planner, Continuity Editor, Line Editor or Reader calls. They are not manuscript text, Candidates, Canon records, Events, INIT or SUMMARY.

Writer output is not an Agent Report: Writer delegates to the existing Runtime Candidate workflow and remains represented by the Candidate and its generation metadata.

Saving a report must be a separate, explicit author action. Merely running a review role does not write to the database.

## 2. Storage model

Implemented: a dedicated `agent_reports` table was added in Adapter schema 0.1.12. Do not reuse writing draft, audit, Canon Proposal or ledger tables.

Proposed columns:

| Column | Purpose |
|---|---|
| report_uid | Immutable primary key |
| branch_uid | Owning source branch; FK to branches |
| role_id | planner / continuity_editor / line_editor / reader |
| provider, model | Provider provenance |
| request_uid | Request identity; unique idempotency key |
| branch_state_version | Branch version at report generation |
| target_type, target_uid | Optional writing target |
| source_draft_uid | Optional source Candidate UID |
| source_version_no, source_content_hash | Exact Candidate provenance |
| prompt_text, prompt_hash | Author instruction and its hash |
| context_source_refs | JSON list of context provenance refs |
| context_stats | JSON context counts/estimates |
| report_text, report_hash | Immutable report body and integrity hash |
| created_at | UTC epoch timestamp |

The table should have an index on (branch_uid, created_at) and (branch_uid, role_id, created_at). Enforce immutable UPDATE/DELETE triggers. Validate JSON and content hashes on read/write.

## 3. Save protocol and trust boundary

1. The role runner returns a report object in memory. The server stores that result in a bounded, short-lived in-process cache keyed by request_uid.
2. The UI displays the report and a separate **Save report** action.
3. The save endpoint accepts request_uid only; it must not accept arbitrary report text or provenance from the browser.
4. The server retrieves the report from its own cache and calls the Adapter public method.
5. Adapter verifies branch existence and that branch_state_version still matches. If a source Candidate is recorded, Adapter re-reads it through the public Candidate list method and verifies UID/version/hash.
6. Adapter writes the report in a transaction and reads it back; hashes and provenance must match.
7. Repeated save with the same request_uid and identical report_hash is idempotent. Same request_uid with different content is a conflict.
8. The cache is cleared only after verified persistence. A process crash before Save is acceptable: the unsaved report was never durable.

Do not store API keys, Authorization headers, endpoint credentials or raw transport diagnostics in a report.

## 4. Branch and snapshot semantics

- Reports belong to the branch on which the role ran.
- Reports are auxiliary historical artifacts, not branch manuscript state.
- Branch forks do not copy parent reports into the child. A report remains attached to its original branch and source Candidate.
- Saving a report does not increment branch state_version, modify Candidate status, change accepted manuscript pointers, or touch Canon.
- Branch snapshots remain unchanged and do not include reports.
- If branch deletion is ever added, FK RESTRICT should prevent silent loss until an explicit retention/export policy exists.

## 5. Staleness

Staleness is derived, not written back into immutable report rows:

- If the source Candidate no longer resolves to the same UID/version/hash, mark the report source-stale.
- If the branch state_version differs from branch_state_version_at_creation, mark the report branch-stale (conservative indicator; unrelated changes may also make it stale).
- Never silently refresh the report or rerun the model.
- UI must show saved report timestamp, source Candidate/hash, branch version, and stale reason.
- Historical report text remains readable even when stale.

## 6. API and UI

Implemented endpoints:

- `GET /api/agent-reports?branch_uid=...` — list saved reports with metadata and derived staleness.
- `GET /api/agent-reports/{report_uid}` — read one full report.
- `POST /api/agent-reports/save` — accepts request_uid only; persists a report from server cache.

Authoring Desk:
- Add Save report after an ephemeral review report is returned.
- Add Saved reports history scoped to selected branch.
- Show role, provider/model, timestamp, source Candidate, report hash and stale status.
- Allow read-only opening and copy/export. No edit-in-place or delete in initial version.

## 7. Backup, restore and migration

- SQLite online backup naturally includes the new table.
- Restore integrity and foreign-key validation must include report rows.
- Migration 0.1.12 must be additive, transactional and idempotent.
- Fresh schema SQL and migration path must produce the same table/index/trigger structure.
- Update schema version checks, compatibility shims, schema migration tests and module map.
- Existing databases must retain all prior rows; no report rows are synthesized for old data.

## 8. Implemented test coverage

1. Fresh database creates table, indexes and immutable triggers.
2. Upgrade from 0.1.11 preserves existing rows and reaches 0.1.12.
3. Idempotent migration and structural verification.
4. Save rejects missing/foreign branch and invalid role.
5. Save rejects stale branch version or mismatched Candidate hash/version.
6. Save read-back verifies report and prompt hashes.
7. Same request UID + same report is idempotent; different report is conflict.
8. UPDATE/DELETE fail due to immutability triggers.
9. Saving does not increment branch state_version or alter Candidate/Canon tables.
10. Fork does not copy reports to child branch.
11. Backup/restore round trip retains reports and passes FK/integrity checks.
12. API refuses browser-supplied report text; only server-cached run results can be saved.

## 9. Export and retention policy (implemented UI behavior)

- Ephemeral and saved review reports can be copied as Markdown or exported as a local `.md` file from the Authoring Desk. Export is client-side and does not add an upload, sync, or server-side file endpoint.
- Export includes role, provider/model, creation time, branch and branch version, source Candidate identity when present, report/request UID, prompt and report body. The persisted report hash is included when available.
- Export does not change the database, branch state_version, Candidate, accepted manuscript, Canon, or report immutability.
- Saved reports have no automatic age-based or count-based deletion. The list endpoint is paginated/capped by its existing limit; this is not a retention limit.
- Reports remain branch-scoped and are included in SQLite backup/restore. A report remains historical and readable when stale.
- Saved reports can be selected in pairs and viewed side by side in the Authoring Desk. Comparison fetches the selected branch-scoped reports, does not call a model, and does not mutate either report or project state.\n- There is no delete UI/API. Do not add automatic pruning or destructive retention until an explicit archive/export confirmation and recovery policy is designed. Users should export important reports before moving/copying project databases.

## 10. Non-goals

- No vector database, embeddings or semantic search.
- No automatic multi-agent orchestration.
- No report-to-Canon conversion.
- No automatic manuscript edits.
- No cloud synchronization.
- No automatic retention deletion; destructive cleanup remains out of scope until a separately approved archival and recovery workflow exists.
