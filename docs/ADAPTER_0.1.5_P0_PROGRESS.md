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
