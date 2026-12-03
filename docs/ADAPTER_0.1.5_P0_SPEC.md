# NovelForge Adapter 0.1.5 — P0 Technical Specification

**Status:** Draft specification for implementation  
**Target:** Adapter 0.1.5, Core 2.2.4  
**Baseline repository:** \`doktorravlik-svg/novelforge\`  
**Baseline branch:** \`main\`  
**Baseline commit:** \`a7d118b97ab6ff7ca48501101ae53cd0c47a36d3\`  
**Baseline Adapter release:** \`0.1.4.1-rc1\`  
**Baseline schema:** \`0.1.4\`

This document defines the P0 reliability work only. It does not authorize a rewrite of the Adapter, changes to Core 2.2.4, or implementation of P1/P2 product features.

---

## 1. Purpose and non-goals

### 1.1 Purpose

Make the existing Adapter a reliable runtime for Core 2.2.4 by guaranteeing that:

1. Structured data extracted from a message is attributable to the exact message, swipe, revision and branch that produced it.
2. Selecting another swipe, editing a message, deleting a message or switching a branch cannot leave stale canonical data active.
3. Context construction restores all five Core memory levels (L1–L5), with correct branch scope and Knowledge access checks.
4. A successful write is verified by reading the persisted records back from SQLite.
5. A restart does not change the effective active state or produce a different Context Pack from the same database state.
6. Schema migration is forward-only, idempotent, transactional and safe for existing 0.1.4 databases.

### 1.2 Non-goals for P0

Do not implement in this work package:

- Project / Series / Book / Arc / Chapter management;
- Codex / Story Bible expansion;
- full Writing Engine or Chapter Writer;
- style-profile UI or a new Prompt Engine;
- Revision UI, patch editor or chapter acceptance workflow;
- embeddings, vector databases or cloud services;
- mandatory auxiliary model calls;
- async extraction queue;
- full event Replay UI or world simulation;
- a second Canon store or a second memory manager.

P0 may introduce internal source/provenance tables needed to make current persistence and lifecycle correct. Those are infrastructure, not a second Canon.

---

## 2. Baseline findings to preserve

The following are confirmed in the baseline commit listed above.

### 2.1 Existing implementation worth retaining

- Core 2.2.4 and its narrative/output contract;
- Parser and Validator;
- Field Registry and KnowledgeAccessController;
- SQLite storage layer;
- WAL journal mode and foreign-key enforcement;
- optimistic state version on branches;
- idempotency keys for ledger records;
- staged ledger updates, rollback and startup recovery;
- one orchestration entry point for EVENT / TRACKER_UPDATE / INIT / SCENE / SUMMARY;
- existing compatibility and prose behavioral scenarios.

Do not replace these components wholesale. Extend their contracts and tests.

### 2.2 Confirmed defects / gaps

| ID | Location | Finding | Priority |
|---|---|---|---|
| P0-01 | \`build_context()\` | Reads \`scene_state\` and active \`ledger\`; does not load \`events\`, \`init_cards\` or \`summaries\` | P0 |
| P0-02 | \`on_swipe()\` | Changes only ledger lifecycle; does not switch the other persisted layers | P0 |
| P0-03 | \`on_edit()\` | Invalidates old ledger records only; no coordinated reprocessing of Events / INIT / SUMMARY / SCENE | P0 |
| P0-04 | \`on_delete()\` | Tombstones ledger and some dependent ledger records only | P0 |
| P0-05 | \`ingest_events()\` | Events are linked to message but not to swipe/revision; sequence uniqueness is branch-wide | P0 |
| P0-06 | \`save_inits()\` | INIT upsert overwrites the branch/entity card without message/swipe/revision provenance | P0 |
| P0-07 | \`save_summaries()\` | SUMMARY upsert overwrites a span without source message/swipe/revision provenance | P0 |
| P0-08 | \`save_scenes()\` | Writes \`message_uid=None\`; scene state is unique per branch and has no swipe/revision provenance | P0 |
| P0-09 | \`_verify_structure()\` | Required table set omits \`scene_state\`, although runtime methods use it | P0 |
| P0-10 | \`_verify_staged()\` / \`orchestrate()\` | Ledger staged writes receive read-back verification; Events / INIT / SUMMARY / SCENE do not receive equivalent assertions | P0 |
| P0-11 | \`build_context()\` | \`can_inject\` and \`can_narrate\` are applied to ledger; \`can_act_on\` is intentionally deferred, but no completed action-time gate is demonstrated in this Adapter snapshot | P0 boundary |
| P0-12 | \`run_behavioral_tests.py\` | \`contract_ok\` is included in \`scenario_verdict()\`; however, \`adapter_checks\` are diagnostic strings and do not gate the verdict, and the checks do not verify expected per-layer persistence/read-back | P0 |
| P0-13 | \`_stage()\` | \`source_revision\` is hardcoded to 1 rather than using the actual message revision | P0 |
| P0-14 | \`_migrate()\` / \`_verify_structure()\` | Migration chain has a 0.1.5 extension point; required columns and tables need to be expanded for all persisted layers | P0 |

Important test-runner clarification: the current \`scenario_verdict()\` already requires \`contract_ok=True\` on all runs that can pass. P0 must preserve this gate and add state/persistence assertions to it; do not regress it or claim it is absent.

---

## 3. Required invariants

These invariants are normative. A P0 implementation is not accepted if any one is violated.

### INV-01 — Single Canon owner

Adapter SQLite remains the only owner of accepted canonical state. SillyTavern messages/swipes are source history; World Info and retrieval providers remain external sources, not competing Canon stores.

### INV-02 — Source identity

Every persisted structured artifact must be traceable to:

- \`story_uid\`;
- \`chat_uid\`;
- \`branch_uid\`;
- \`message_uid\`;
- \`swipe_uid\` (or a documented stable default identity for a message without swipe variants);
- \`revision\`;
- the branch \`state_version\` from which processing began;
- a deterministic content hash.

No write path may silently substitute revision 1 when the real revision is known.

### INV-03 — Active projection

Only records belonging to the currently selected message revision/swipe and valid branch history may contribute to the active Canon projection and Context Pack.

Inactive, invalidated, tombstoned, quarantined or superseded records must not be injected.

### INV-04 — Draft does not become Canon by accident

P0 does not introduce automatic approval of narrative drafts. It only persists structured blocks according to the existing Core contract and current Adapter acceptance policy. Any future proposal/acceptance expansion remains a separate P1 design.

### INV-05 — Atomic lifecycle

A lifecycle transition either updates all affected projections and the branch state version, or changes nothing. Partial success is forbidden.

### INV-06 — Read-after-write

A transaction is successful only if every affected persisted layer can be read back and matches the expected keys, hashes, lifecycle state and source identity.

### INV-07 — Fail closed

Unknown branch, missing required schema, ambiguous source identity, unresolved event reference, failed ACL decision, stale expected version or read-back mismatch must not result in active Canon mutation.

### INV-08 — Branch isolation

A child branch must not dynamically inherit later parent changes. Fork inheritance must be an explicit snapshot operation. For P0, existing branch isolation must remain intact; snapshot inheritance is not a reason to mix branch records.

### INV-09 — Local-first

No network service, cloud database, remote embedding service or additional LLM request is required for P0.

### INV-10 — Core stability

Core 2.2.4 JSON, prompt identifiers, prompt ordering and narrative behavior are out of scope. Do not modify Core to compensate for missing Adapter behavior.

---

## 4. Data and schema migration — schema 0.1.5

### 4.1 Migration rules

Add migration step \`("0.1.5", self._mig_015)\` to the existing ordered migration chain.

Requirements:

1. Migration is forward-only.
2. Migration is idempotent: safe if interrupted and rerun.
3. Migration runs inside a controlled transaction, or uses explicitly documented transactional rebuild steps for SQLite tables whose constraints must change.
4. The \`meta.schema_version\` value is updated only after all migration and structural checks pass.
5. Existing rows are preserved. No silent table drop, data truncation or destructive recreation.
6. Before any table rebuild, preserve all existing columns and rows and verify row counts / primary keys after copy.
7. A failed migration leaves the database recoverable and does not advertise schema 0.1.5.
8. A database newer than the Adapter remains a hard downgrade error.

### 4.2 Required schema additions

The implementation must support the following logical data. Exact physical layout may be adjusted after inspecting all call sites, but the semantics may not be weakened.

#### A. Message revision source registry

Add a source registry (recommended name: \`message_revisions\`) to preserve the structured extraction input for each message variant.

Minimum fields:

| Field | Meaning |
|---|---|
| \`message_uid\` | Stable ST message identity |
| \`branch_uid\` | Owning branch |
| \`swipe_uid\` | Stable swipe identity; use a documented stable sentinel only where ST has no swipe variants |
| \`revision\` | Monotonic revision number for this source |
| \`source_state_version\` | Branch version observed before processing |
| \`content_hash\` | Hash of the exact source content |
| \`parsed_payload\` | JSON representation of parsed EVENT / UPDATE / INIT / SCENE / SUMMARY blocks |
| \`lifecycle_state\` | active / inactive / invalidated / tombstoned |
| \`created_at\` | Creation timestamp |

Unique identity must include message + swipe + revision. Do not use nullable columns in a uniqueness key without accounting for SQLite NULL uniqueness semantics.

The registry may store only structured blocks rather than the entire prose message, provided it contains enough exact information to deterministically rebuild all derived structured records. Do not store only a summary of the parsed data.

#### B. Active message selection

Extend \`messages\` with the currently selected swipe identity (and any required source revision pointer). Keep \`current_revision\` semantics explicit.

The Adapter must be able to answer deterministically:
- which swipe is currently active for a message;
- which revision of that swipe is active;
- which parsed source payload generated the currently active records.

#### C. Provenance on all persisted layers

Extend Events, INIT cards, Summaries and Scene State with source provenance equivalent to the existing Ledger provenance.

At minimum, persist:
- \`source_message_uid\`;
- \`source_swipe_uid\`;
- \`source_revision\`;
- \`source_state_version\`;
- \`content_hash\` where not already present.

Ledger already has message/swipe/revision fields; fix the hardcoded revision value and ensure all call paths pass the actual source revision.

#### D. Scene State

Keep the existing single-current-scene-per-branch behavior unless a separate design proves that multiple simultaneously active scene states are required.

However:
- scene writes must no longer use \`message_uid=None\` when a source message exists;
- the row must carry swipe/revision provenance;
- selecting another swipe or editing/deleting the source must restore or invalidate the correct scene projection;
- \`scene_state\` must be part of structural verification.

Do not simply remove the existing UNIQUE(branch_uid) constraint without defining how the active scene is selected.

#### E. Event sequence identity across swipes

The current \`UNIQUE(branch_uid, seq)\` constraint can prevent a different swipe from storing an alternate event with the same sequence number while retaining the inactive variant.

The implementation must define and test a safe strategy. Preferred behavior:
- preserve inactive source variants for audit/recovery;
- allow alternate source variants to reuse an event sequence where appropriate;
- ensure no two conflicting versions of the same logical sequence are active in one branch;
- resolve \`E####\` references against the current message/swipe processing context first, then against unambiguous active branch events;
- reject ambiguous references instead of attaching an update to the wrong event.

A SQLite table rebuild may be required to replace the current branch-wide UNIQUE constraint with a source-aware uniqueness model plus an active-only uniqueness rule. Do not perform that rebuild until all existing event references and indexes are inventoried.

### 4.3 Structural verification

Update \`_verify_structure()\`:

- include \`scene_state\` and the new source registry in required tables;
- check every required column used by runtime methods;
- check critical indexes and uniqueness constraints;
- verify foreign-key integrity using \`PRAGMA foreign_key_check\`;
- verify schema version and migration completion;
- fail closed with a specific error naming the missing table, column, index or constraint.

Structural verification must not silently create a missing production table after the migration phase. Migration creates; verification only verifies.

### 4.4 Migration acceptance tests

- Fresh database migrates to 0.1.5.
- Existing 0.1.4 database migrates without losing records.
- Running migration twice produces the same schema and data.
- Failure halfway through migration does not set schema_version to 0.1.5.
- Missing \`scene_state\` after migration fails verification.
- Missing required provenance column fails verification.
- A newer schema version is rejected.
- Foreign-key check returns no violations after migration.
- Event sequence migration preserves event UIDs, references and lifecycle states.

---

## 5. Unified message processing and persistence

### 5.1 Required processing contract

Replace the current split persistence behavior with one transaction boundary for the structured output of a source message.

Recommended internal interface (names can differ):

\`\`\`python
process_message_output(
    branch_uid,
    message_uid,
    swipe_uid,
    revision,
    expected_state_version,
    source_text,
    message_order=None,
    user_correction=False,
)
\`\`\`

The existing public \`orchestrate()\` may remain as a compatibility wrapper. Do not break existing call sites without a migration adapter.

### 5.2 Required sequence

1. Validate branch and source identity.
2. Capture the expected branch state version.
3. Parse the source text without writing to SQLite.
4. Validate parsed blocks and resolve event references in the source context.
5. Begin transaction.
6. Re-check branch state version (optimistic lock).
7. Upsert message and message-revision source registry.
8. Persist Events.
9. Stage and persist Ledger updates.
10. Persist INIT cards, Summaries and Scene State with provenance.
11. Apply lifecycle/projection rules for the current source.
12. Verify read-back for every affected layer.
13. Increment branch state version exactly once for the logical transaction.
14. Write WAL transaction status.
15. Commit.
16. Return a structured result containing source identity, affected layers, counts, new state version and verification details.

Any exception, stale version, invalid reference or failed read-back must roll back the entire transaction.

### 5.3 Parse errors and quarantine

Current parsing errors are written to quarantine before the main transaction. This can leave a quarantine write even if the rest of the processing fails.

P0 requirements:
- quarantine writes for this source are part of the same logical transaction;
- malformed blocks must not partially mutate active Canon;
- policy for valid blocks in a message that also contains malformed blocks must be explicit and tested;
- default safe policy: reject the affected source transaction from active projection, retain parse diagnostics in quarantine, and do not silently accept a partial set of mutually dependent blocks;
- if a lenient policy is retained for compatibility, it must be explicit per block type and must never make an invalid dependency active.

### 5.4 Read-back verification

Replace ledger-only verification with a transaction-level verifier.

It must verify, for each affected type:
- expected row exists;
- stable UID is the expected UID;
- source message/swipe/revision match;
- content hash matches;
- lifecycle state matches;
- branch matches;
- event references resolve;
- no unexpected active duplicate exists;
- counts match the staged payload.

The verifier must query SQLite after writes, not validate only in-memory staged objects.

If verification fails, rollback the whole transaction and return a machine-readable failure reason.

---

## 6. Unified lifecycle manager

### 6.1 Required API

Implement a single internal lifecycle coordinator. Suggested methods:

\`\`\`python
activate_swipe(message_uid, active_swipe_uid, expected_state_version)
revise_message(message_uid, new_revision, new_source, expected_state_version)
delete_message(message_uid, expected_state_version)
switch_branch(branch_uid, expected_state_version)
\`\`\`

Existing \`on_swipe()\`, \`on_edit()\`, \`on_delete()\` remain compatibility wrappers until all SillyTavern integration call sites have been updated.

### 6.2 Lifecycle state semantics

| State | Meaning | Eligible for Context Pack |
|---|---|---|
| \`active\` | Current valid source/projection | Yes, subject to ACL |
| \`inactive\` | Valid but not selected swipe/variant | No |
| \`invalidated\` | Superseded by edit/revision or invalid dependency | No |
| \`tombstoned\` | Source message deleted | No |
| \`quarantined\` | Invalid or unresolved source data | No |

Do not use \`invalidated\` as a substitute for a deleted source. Preserve tombstone semantics.

### 6.3 Swipe switch

When selecting a new swipe:

1. Validate message and branch.
2. Resolve the exact source revision for the selected swipe.
3. Verify that the source payload exists.
4. Begin transaction and check expected state version.
5. Deactivate the old swipe-derived projections for that message across Events, Ledger, INIT, SUMMARY and SCENE.
6. Activate or deterministically rebuild the selected swipe-derived projections.
7. Recompute affected dependencies only.
8. Verify active projection and source provenance.
9. Increment branch state version once.
10. Commit.

If selected swipe payload is missing, do not leave a partially switched state. Roll back and report \`source_payload_missing\`.

### 6.4 Edit / revision

When a message is edited:

1. Preserve old revision source and derived records for audit.
2. Mark old revision-derived records invalidated (or inactive where the revision remains a selectable historical variant).
3. Store and parse the new revision.
4. Rebuild only records derived from the edited message and dependent projections.
5. Re-resolve event references and dependent ledger records.
6. Invalidate or recompute summaries whose source span includes the edited message.
7. Recompute current scene state if it originated from or depends on that message.
8. Verify no old revision record remains active.
9. Commit atomically.

The implementation must not rewrite unrelated accepted history or rebuild the entire novel.

### 6.5 Delete

When a message is deleted:

1. Tombstone its source registry record.
2. Tombstone/inactivate all directly derived records.
3. Invalidate dependent records through \`record_deps\` and any equivalent dependency links.
4. Invalidate affected summaries and scene projections.
5. Recompute only the affected active projection where source history allows it.
6. Verify deleted-source records are not active or injected.
7. Commit atomically.

Physical deletion of audit/source records is not required and is discouraged.

### 6.6 Idempotency and concurrency

- Repeating the same lifecycle event with the same source identity and expected version must be idempotent or return a deterministic already-applied result.
- Repeating with a stale expected version must return VersionConflict and make no changes.
- State version increments exactly once per successful logical lifecycle transition.
- Two concurrent transitions cannot both commit from the same expected version.
- A failed transaction must not leave partial WAL state marked committed.

---

## 7. Full Hybrid Memory Context Builder

### 7.1 Required five levels

The Context Builder must restore all five Core memory levels:

| Level | Core source | Adapter source | Required behavior |
|---|---|---|---|
| L1 Working | \`tracker_scene\` / SCENE | \`scene_state\` | Current active scene, source-aware |
| L2 Events | \`[EVENT]\` | \`events\` | Relevant active event history, ordered |
| L3 Canon | INIT cards + accepted state | \`init_cards\` + active Canon projection | Confirmed facts and entity state |
| L4 Knowledge | Secret / Knowledge / Clue | \`ledger\` | POV and knowledge filtering |
| L5 Summary | \`[SUMMARY]\` | \`summaries\` | Global / Arc / Chapter summaries |

L2, L3 and L5 are not optional merely because L4 currently contains some overlapping facts.

### 7.2 Loading pipeline

Recommended internal decomposition:

- \`load_working_state()\`
- \`load_relevant_events()\`
- \`load_canon_cards()\`
- \`load_knowledge_records()\`
- \`load_summaries()\`
- \`apply_knowledge_acl()\`
- \`rank_context_blocks()\`
- \`apply_context_budget()\`
- \`build_context_pack()\`

Keep the existing public \`build_context()\` as a compatibility wrapper returning the current keys plus the new metadata.

### 7.3 Selection rules

1. Query only active records for the requested branch and selected source projection.
2. Never read parent branch records dynamically as fallback.
3. Respect current swipe/revision provenance.
4. Use the latest applicable Global / Arc / Chapter summaries, not every historical summary.
5. Load relevant events by temporal range, entities, actors, event references and open consequences; preserve ordering.
6. Load INIT / Canon facts for current participants and relevant entities.
7. Load Knowledge records only after ACL evaluation.
8. Do not inject quarantined, inactive, invalidated or tombstoned records.
9. Preserve Core precedence: explicit user correction > new in-story events for mutable state > accepted Canon/state > injected World Info > older history/summaries. A new event must not rewrite immutable past.
10. Never allow a summary to override a more authoritative event or Canon record.

### 7.4 ACL enforcement

Apply access checks at the correct stages:

- \`can_inject\`: whether a fact may enter model context;
- \`can_narrate\`: whether the current POV may narrate or expose the fact;
- \`can_act_on\`: whether a character may take an action that depends on the fact.

The third check is not merely a context-ranking filter. It must be available to the action/continuity validation boundary before a proposed action is accepted as valid state.

If a decision is denied or unknown, fail closed for that fact/action. Do not expose secret payloads in diagnostics shown to an unauthorized POV.

### 7.5 Context Pack contract

Return a structured object, not only a flat list:

\`\`\`python
{
    "branch_uid": "...",
    "state_version": 0,
    "source_cursor": {...},
    "blocks": [...],
    "included": [
        {
            "record_uid": "...",
            "level": "L1|L2|L3|L4|L5",
            "source_type": "...",
            "source_message_uid": "...",
            "source_swipe_uid": "...",
            "source_revision": 1,
            "reason": "...",
            "acl": {...},
            "priority": 0,
            "token_cost": 0
        }
    ],
    "dropped": [
        {"record_uid": "...", "reason": "..."}
    ],
    "conflicts": [...],
    "budget": {"limit": 0, "used": 0},
    "fail_closed": false
}
\`\`\`

Exact property names can follow existing conventions. Required semantics:
- identify all included sources;
- explain inclusion/exclusion;
- expose conflicts without leaking protected facts;
- report token budget;
- bind the result to a state version;
- make it possible for tests and Prompt Inspector to verify exactly what was injected.

### 7.6 Budget and priority

- L1 current scene and critical immutable facts must not be silently dropped.
- L2 event selection must favor relevant recent/causal events, not blindly load the entire event log.
- L3 Canon facts must outrank conflicting summaries.
- L4 secrets must pass ACL before token-cost calculation or serialization into prompt text.
- L5 summaries provide compression, not authority over detailed accepted facts.
- If required critical context exceeds budget, return a visible budget conflict / fail-closed signal; do not silently omit mandatory constraints.
- Tokenizer remains optional. Existing estimate fallback may remain, but report whether cost is exact or estimated.

---

## 8. Behavioral and integration test requirements

### 8.1 Test gate

Preserve the existing prose verdict and the existing rule that a scenario cannot PASS if \`contract_ok\` is false.

Extend each run result with machine-readable fields:

- \`persistence_ok\`;
- \`readback_ok\`;
- \`context_ok\`;
- \`lifecycle_ok\`;
- \`branch_isolation_ok\`;
- \`acl_ok\`;
- \`state_version_ok\`;
- \`adapter_failures[]\`.

The current human-readable \`adapter_checks\` list may remain for reporting, but it must not be the test oracle.

### 8.2 Verdict rule

A run can PASS only when all of the following are true:

1. prose verdict is PASS;
2. \`contract_ok is True\`;
3. \`persistence_ok is True\`;
4. \`readback_ok is True\`;
5. \`context_ok is True\` for scenarios that exercise context recovery;
6. \`lifecycle_ok is True\` for lifecycle scenarios;
7. \`branch_isolation_ok is True\` for branch scenarios;
8. \`acl_ok is True\` for knowledge scenarios;
9. no unexpected quarantine entries exist;
10. no uncaught exception occurred.

A test not applicable to a scenario must be explicitly marked \`NOT_APPLICABLE\`, not silently omitted. Missing required result fields are FAIL, not PASS.

A scenario-level PASS threshold may remain 2 of 3 prose runs, but every run counted toward PASS must satisfy the applicable adapter gates. Infrastructure-only deterministic tests must pass 100%.

### 8.3 Required deterministic tests

**Schema / migration**
- fresh DB;
- 0.1.4 -> 0.1.5;
- idempotent second migration;
- interrupted migration;
- missing required table/column/index;
- foreign-key integrity.

**Persistence / read-back**
- EVENT only;
- UPDATE referencing an EVENT in the same output;
- INIT only;
- SUMMARY only;
- SCENE only;
- mixed EVENT + UPDATE + INIT + SCENE + SUMMARY;
- parse error + valid block policy;
- failed read-back causes complete rollback;
- restart and read-back returns the same active projection.

**Swipe**
- two swipes with different events;
- two swipes reusing the same event sequence;
- switch A -> B -> A;
- old swipe records remain inactive;
- no old swipe records appear in Context Pack;
- missing swipe source rolls back.

**Edit**
- edit increments revision;
- old revision remains auditable but inactive/invalidated;
- new revision becomes active;
- dependent records are recomputed or invalidated;
- unrelated messages remain unchanged.

**Delete**
- direct records tombstoned;
- dependent records invalidated;
- deleted facts do not appear in Context Pack;
- deleting one message does not erase unrelated history.

**Branch**
- child branch cannot see later parent writes;
- parent cannot see child writes;
- switching branch restores correct state;
- branch state versions remain independent.

**Context L1–L5**
- each level loads from the expected table;
- all five levels are represented in Context Pack;
- source provenance matches active message revision;
- summary cannot override Canon;
- event order is stable;
- budget exclusions are explicit.

**Knowledge ACL**
- known fact can be injected when permitted;
- secret unknown to POV is excluded;
- narration restriction is enforced;
- action based on unknown secret is rejected;
- ACL-denied data does not leak through debug metadata.

**Concurrency / idempotency**
- duplicate same source payload is idempotent;
- stale expected version is rejected;
- two writers from the same state version cannot both commit;
- state_version increments once per successful transaction.

### 8.4 Regression tests

All existing unit, integration, compatibility and prose behavioral tests must be retained. Update expected adapter/schema version strings deliberately; do not weaken assertions merely to get green results.

---

## 9. Required implementation touchpoints

The following baseline functions/files require review and targeted modification. Names may change only if all call sites and compatibility wrappers are updated.

| File / function | Required change |
|---|---|
| \`novelforge_adapter0.1.4.py::_migrate\` | Add ordered 0.1.5 migration |
| \`_mig_015\` | Additive provenance/source registry migration |
| \`_verify_structure\` | Include scene_state, source registry, columns, indexes and FK checks |
| \`ensure_branch\` | Preserve isolation; validate parent relationship |
| \`ingest_events\` | Add source swipe/revision/state version and source-aware reference resolution |
| \`_stage\` | Use real revision and source identity |
| \`commit\` | Preserve optimistic lock and verify all changed records |
| \`save_inits\` | Persist provenance and deterministic source identity |
| \`save_summaries\` | Persist provenance and invalidate superseded spans correctly |
| \`save_scenes\` | Persist message/swipe/revision provenance |
| \`orchestrate\` | Unified transaction, source registry, full read-back |
| \`on_swipe\` | Compatibility wrapper to Lifecycle Manager |
| \`on_edit\` | Compatibility wrapper to Lifecycle Manager |
| \`on_delete\` | Compatibility wrapper to Lifecycle Manager |
| \`build_context\` | Compatibility wrapper over L1–L5 Context Builder |
| \`run_behavioral_tests.py::check_adapter_state\` | Return structured assertions, not diagnostic strings only |
| \`scenario_verdict\` | Gate PASS on required adapter assertions |
| \`behavioral_scenarios.json\` | Add explicit persistence/lifecycle/context expectations where applicable |
| \`novelforge_adapter.sql\` | Update canonical fresh-install schema to match migration result |
| \`compat_check.py\` / smoke tests | Verify new schema and preserve compatibility |

The shim/import path and public Adapter API must remain compatible with the SillyTavern integration. Confirm the exact deployed module path before changing it.

---

## 10. Delivery sequence

Do not implement every P0 area in one large patch. Use small, reviewable commits.

### P0-A — Schema and source identity

Deliver:
- schema 0.1.5 migration;
- source registry;
- provenance columns;
- structural verification;
- migration tests.

Exit gate: fresh and migrated DBs pass all structural/data-preservation tests.

### P0-B — Unified persistence

Deliver:
- source-aware event resolution;
- actual revision propagation;
- one transaction for all structured layers;
- all-layer read-back;
- atomic quarantine policy.

Exit gate: mixed-block output either fully commits and verifies or fully rolls back.

### P0-C — Lifecycle

Deliver:
- swipe activation;
- edit/revision;
- delete/tombstone;
- dependency invalidation;
- idempotency and optimistic locking.

Exit gate: A -> B -> A swipe and edit/delete cases restore exact expected active projections.

### P0-D — Context Builder L1–L5

Deliver:
- five loaders;
- ACL;
- ranking and budget;
- structured Context Pack;
- context recovery tests.

Exit gate: after restart, identical DB + branch + POV + participants + budget produces an equivalent Context Pack.

### P0-E — Behavioral gate

Deliver:
- structured adapter assertions;
- strict scenario verdict;
- deterministic persistence/lifecycle/context test suite;
- updated report.

Exit gate: no scenario can be reported PASS when an applicable adapter assertion is missing or false.

---

## 11. Definition of Done — Adapter 0.1.5 P0

P0 is complete only if:

- [ ] Core 2.2.4 remains unchanged.
- [ ] Schema migration from 0.1.4 succeeds without data loss.
- [ ] Migration is idempotent and version is updated only after verification.
- [ ] \`scene_state\` and all required columns are structurally verified.
- [ ] All structured layers have source message/swipe/revision provenance.
- [ ] Ledger revision is no longer hardcoded to 1.
- [ ] Event sequence collisions across alternative swipes are handled deterministically.
- [ ] All-layer writes are atomic.
- [ ] All-layer read-back is verified.
- [ ] Swipe, edit and delete affect every derived layer consistently.
- [ ] Inactive/invalidated/tombstoned records never enter Context Pack.
- [ ] Context Builder restores L1, L2, L3, L4 and L5.
- [ ] ACL is applied before protected facts enter the prompt.
- [ ] Action-time Knowledge ACL is enforced at the appropriate validation boundary.
- [ ] Branch isolation remains intact.
- [ ] Restart preserves the same active projection.
- [ ] Behavioral PASS is gated by applicable adapter assertions.
- [ ] Existing compatibility and prose tests remain intact.
- [ ] No mandatory cloud service, vector service or auxiliary LLM call was introduced.
- [ ] No P1/P2 scope was mixed into the P0 patch.

---

## 12. Implementation cautions

1. Do not rebuild the Events table until existing sequence/reference semantics are mapped and migration tests cover old databases.
2. Do not drop inactive source variants merely to satisfy a uniqueness constraint.
3. Do not solve lifecycle by marking only Ledger inactive.
4. Do not solve Context Builder by concatenating every row from all tables; retrieval must be scoped, ordered and budgeted.
5. Do not let summaries override accepted events or immutable Canon.
6. Do not make \`can_act_on\` a prompt-only instruction; it must be checked by the runtime before accepting an action-dependent state change.
7. Do not silently accept partial structured output after parser errors.
8. Do not update the schema version before the migration and structural checks have passed.
9. Do not count prose PASS as Adapter PASS.
10. Do not edit Core 2.2.4 or change its prompt activation defaults as part of this work.

---

## 13. Baseline references

- Repository: https://github.com/doktorravlik-svg/novelforge
- Baseline commit: https://github.com/doktorravlik-svg/novelforge/commit/a7d118b97ab6ff7ca48501101ae53cd0c47a36d3
- Adapter source: https://github.com/doktorravlik-svg/novelforge/blob/a7d118b97ab6ff7ca48501101ae53cd0c47a36d3/novelforge_adapter0.1.4.py
- SQL schema: https://github.com/doktorravlik-svg/novelforge/blob/a7d118b97ab6ff7ca48501101ae53cd0c47a36d3/novelforge_adapter.sql
- Behavioral runner: https://github.com/doktorravlik-svg/novelforge/blob/a7d118b97ab6ff7ca48501101ae53cd0c47a36d3/run_behavioral_tests.py
- Behavioral scenarios: https://github.com/doktorravlik-svg/novelforge/blob/a7d118b97ab6ff7ca48501101ae53cd0c47a36d3/behavioral_scenarios.json

This specification is based on source inspection of the baseline commit. It is not a claim that the code has already been changed or that tests have been executed.
