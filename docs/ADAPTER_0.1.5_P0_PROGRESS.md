# Adapter 0.1.5 P0 — implementation progress

Baseline: \`a7d118b97ab6ff7ca48501101ae53cd0c47a36d3\`  
Working branch: \`work/adapter-0.1.5-p0-spec\`  
Current scope: **P0-A — schema and source identity only**

## Implemented in the working branch

- Adapter schema version advanced to \`0.1.5\`; release marker is \`0.1.5.0-rc1\`.
- Added ordered \`_mig_015\` migration.
- Migration is additive and guarded by a savepoint.
- The complete migration chain now runs inside one SQLite transaction; structural verification happens before the migration transaction commits.
- The schema version marker is written only after migration and verification complete.
- Existing databases are no longer pre-mutated by executing the latest SQL schema before migration. The SQL schema script is applied only to a fresh database.
- Added \`message_revisions\` source registry keyed by message + swipe + revision.
- Added provenance columns for Events, Ledger, INIT cards, Summaries and Scene State.
- Added \`messages.current_swipe_uid\`.
- Added source lookup indexes and required-table/column/index/FK verification.
- Added a preserved 0.1.4 SQL fixture and deterministic migration tests for fresh install, 0.1.4 upgrade/data preservation, idempotent migration and fail-closed structural verification.
- Updated the compatibility checker and existing test suite to load the 0.1.5 shim and expect schema 0.1.5.

## Data preservation policy

Historical provenance is not fabricated.

- Existing Ledger \`source_revision\` values are retained.
- New nullable provenance fields on old Events / INIT / Summary / Scene rows remain NULL when their source swipe, revision or source state version cannot be established.
- The migration does not invent swipe IDs or synthesize parsed source payloads for old messages.
- Exact source snapshots are stored in \`message_revisions\` only when new source-aware ingestion is implemented in P0-B.

## Deliberately not implemented in P0-A

- Event sequence uniqueness/rebuild across alternative swipes.
- Runtime writes to \`message_revisions\`.
- Propagation of actual message revision into Ledger; current staging still has the old revision behavior and is P0-B.
- Provenance-aware writes to Events / INIT / SUMMARY / SCENE.
- Unified transaction across all structured output layers.
- Swipe / Edit / Delete projection changes.
- Context Builder L1–L5.

These are not claimed as complete. They are the next work packages P0-B through P0-D.

## Verification status

The source files and test additions were written to the branch and re-fetched for inspection.

**Runtime tests have not been executed in this environment.** No GitHub Actions workflow run was returned for the branch head. Do not treat the new test files as passing until they are run locally or in CI.

Recommended commands from repository root:

\`\`\`bash
python tests/test_adapter_015_migration.py
python test_novelforge_complete.py
python compat_check.py
python contract_smoke_check.py
\`\`\`

P0-A should not be merged until these commands pass against a disposable copy of a real 0.1.4 database as well as the included fixture.

## P0-B — source-aware structured persistence

Implemented in the working branch after P0-A:

- `orchestrate(..., source_revision=None)` now resolves or accepts the message revision, stores the raw-message hash and parsed structured payload in `message_revisions`, and rejects reuse of the same message/swipe/revision identity with different source content.
- Message ownership is checked against the target branch; stale revisions are rejected.
- Events receive message, swipe, revision and pre-commit branch-state provenance.
- Ledger staging now receives the actual source revision and state version; revisions above 1 receive distinct idempotency keys so edits do not overwrite the prior revision's Ledger row.
- INIT cards, summaries and Scene State persist source identity. Scene State now stores the actual message UID instead of NULL.
- The orchestration path performs read-back checks for the revision registry, Events, Ledger, INIT, summaries and scene before incrementing the branch state version.
- Direct `commit()` supports an explicit `source_revision` and stores `source_state_version`.
- Rollback pre-images now include `source_state_version`; source conflicts roll back the open orchestration transaction.
- Added `tests/test_adapter_015_provenance.py` covering all-layer provenance, revision-2 Ledger preservation and source identity collision rollback.

### P0-B known boundaries

- `events` still has branch-global `UNIQUE(branch_uid, seq)`. A conflicting event sequence from another swipe is rejected; parallel event projections per swipe require a separately designed event-key migration and are not claimed complete.
- INIT, SUMMARY and SCENE are still current branch projections (upserted by their existing natural keys). The exact parsed response is retained in `message_revisions`, but lifecycle-aware projection switching is P0-C.
- Swipe/edit/delete lifecycle updates for Events, INIT, summaries, scenes and revision-registry rows are not yet complete.
- Runtime tests have not been executed in this environment. New tests are committed but are not reported as passing.

## P0-C — lifecycle consistency across source projections

Implemented in the working branch:

- `on_swipe` switches the message's active swipe and reconciles lifecycle state for Events, Ledger, INIT, SUMMARY, Scene State and `message_revisions` in one transaction.
- Repeated swipe notifications are idempotent: already-correct projections do not cause unnecessary state-version bumps.
- `on_edit` advances `messages.current_revision`, clears the current swipe/content hash, and invalidates older projections across all layers.
- Edit handling no longer rewrites the old row's `source_revision`; provenance remains the revision that actually created the row.
- Legacy rows with unknown (NULL) source revision are invalidated on edit rather than accidentally remaining active.
- `on_delete` tombstones all message-sourced projections and source revision records, invalidates dependent Ledger records, and clears the message's active pointer.
- Lifecycle changes increment the owning branch's `state_version` when they actually change projection state.
- Added lifecycle tests covering swipe switch-back, edit provenance preservation, new revision acceptance and delete tombstoning.

## CI verification

GitHub Actions run `47152075553` completed successfully on Python 3.14.4:

- Python compilation — PASS
- Adapter 0.1.4 → 0.1.5 migration tests — PASS
- P0-B provenance tests — PASS
- Full regression suite — PASS
- Compatibility checker — PASS
- Contract smoke check — PASS

The migration test fixture helper was corrected to represent the actual table shape for each historical schema version (0.1.1 through 0.1.4). This was a test-fixture defect, not a production migration change.

### Remaining P0 limitation

Events still use branch-global `UNIQUE(branch_uid, seq)`; different swipe alternatives that emit the same event sequence are rejected. This needs a dedicated event-key migration before multi-swipe Event projections can be fully replayed. It remains explicitly out of scope for this P0-C patch.

## P0-D — L1-L5 Context Builder

Implemented and verified:

- **L1 Working State:** active Scene State is injected first and cannot be removed by the token budget.
- **L2 Event Log:** recent active Events are retrieved (bounded to 40 candidates), then filtered to events involving the POV/current participants. Off-screen/world events do not become character knowledge merely because they exist in storage.
- **L3 Canon:** relevant INIT cards are selected by POV, participants and current scene location; active Ledger canon records are included.
- **L4 Knowledge:** secret/knowledge/clue records pass both `can_inject` and `can_narrate` checks before inclusion.
- **L5 Summaries:** latest chapter summaries (up to three), latest arc summary and latest global summary are available at lower priority.
- Non-POV character INIT cards have their `knowledge` field and explicitly private/hidden/secret fields redacted in limited POV.
- Since SUMMARY grammar has no per-fact `known_by` metadata, L5 summaries are conservatively suppressed in limited POV whenever hidden L4 knowledge exists. This avoids bypassing ACL through compressed text.
- Context blocks carry their layer and branch identity. The returned source map lists only blocks retained after token budgeting.
- Token budgeting preserves L1 and existing NEVER_DROP records, then drops lower-priority content with an explicit reason.
- Added tests for L1-L5 retrieval, hidden knowledge filtering, INIT redaction, off-screen event filtering, summary suppression, omniscient context and L1 budget protection.

### P0-D known boundaries

- The Event Log query is bounded to the latest 40 active Events before POV filtering. A later retrieval/index pass may improve recall of older relevant events without injecting the full history.
- L5 is intentionally omitted in limited POV when any hidden L4 record exists; a future schema/contract extension could support POV-scoped summaries rather than conservative suppression.
- `can_act_on` is still not a separate runtime gate for character action selection; the current Context Builder enforces injection and narration visibility. Keep this as a follow-up ACL integration item.

## Latest CI verification

GitHub Actions run `47153545371` completed successfully on Python 3.14.4 after P0-D:

- Compilation — PASS
- Schema migration — PASS
- Provenance + lifecycle + Context Builder tests — PASS
- Full regression suite — PASS
- Compatibility checker — PASS
- Contract smoke check — PASS
