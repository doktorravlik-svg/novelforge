# Adapter 0.1.5 — P1 Branch Manager design

Status: design/audit baseline; implementation is not yet merged or claimed complete.

## 1. Current implementation findings

The current `ensure_branch(branch_uid, story_uid, chat_uid, parent=None)` only inserts a row containing `parent_branch_uid`. It does not capture parent state, record the fork version, or materialize inherited state.

The Context Builder filters every layer by the requested `branch_uid`. Therefore, a child branch created by the current method does not inherit the parent's Events, Canon/Ledger, INIT cards, summaries, or current Scene State. The parent pointer is lineage metadata only, not an inheritance mechanism.

The current lifecycle handlers (`on_swipe`, `on_edit`, `on_delete`) locate the owning branch from `messages`, but their projection updates are keyed primarily by `source_message_uid`. If a future fork materializes copied rows while preserving source provenance, a parent edit/swipe/delete could invalidate child copies unless every projection update is also constrained by the owning `branch_uid`.

Schema observations:
- `branches.parent_branch_uid` exists, but there is no immutable fork snapshot table.
- `entities` has no `lifecycle_state` column; snapshot capture must not apply the active-row predicate to this table.
- `events` uses `UNIQUE(branch_uid, seq)`. This supports one event timeline per branch, but does not support parallel Event projections for alternate swipes within the same branch.
- `message_revisions` is source/lifecycle metadata; it is not itself a narrative context layer and should not be copied as child-owned messages.

## 2. Required semantics

1. Fork captures the parent branch at one exact `state_version` under a write transaction.
2. The child sees the parent state as it existed at that fork point.
3. Later parent writes, edits, swipes, deletes, or recovery operations do not alter the child snapshot.
4. Child writes never mutate parent rows.
5. Nested forks capture the current child projection, including its inherited baseline plus child-local changes.
6. No live parent lookup is allowed during normal Context Builder reads. The child must be independently reconstructible if the parent is unavailable.
7. Replay remains deterministic and secondary to writing; no LLM call is required to create, fork, or restore a branch.
8. Existing legacy child branches with a parent pointer but no known fork point must not be silently snapshotted from the parent's *current* state. Their historical fork point is unknowable; fail closed and require explicit repair/re-fork.

## 3. Proposed storage model

Add `branch_snapshots` (one immutable row per child branch):
- `snapshot_uid`
- `child_branch_uid` (unique)
- `parent_branch_uid`
- `parent_state_version`
- `payload` (canonical JSON snapshot of active narrative projections and dependency edges)
- `content_hash`
- `created_at`

The payload includes the parent branch/version, parent snapshot lineage (when the parent is itself a child), and rows from:
- Events (active)
- Ledger/Canon (active)
- INIT cards (active)
- summaries (active)
- Scene State (active)
- entities (all rows owned by the branch; table has no lifecycle column)
- record dependencies whose endpoints are included

The immutable payload is the recovery/provenance record. To keep the existing Context Builder and writers branch-local, materialize independent copies of the snapshot projections into the child branch in the same transaction:
- remap Event, Ledger, INIT, Summary, Scene and Entity primary IDs;
- remap Ledger `ref_event_uid`, `entity_uid`, and `record_deps` endpoints;
- rewrite Ledger idempotency keys to the child branch namespace;
- preserve source message/swipe/revision/state-version fields as provenance references, but never share mutable projection rows;
- do not copy `messages` or `message_revisions` as child-owned records.

This avoids introducing a second runtime read path or merging parent and child data on every prompt build. The child has its own projections; the immutable snapshot preserves the original fork baseline.

## 4. Transactional fork algorithm

Within `BEGIN IMMEDIATE`:
1. Validate parent exists and belongs to the same story.
2. Read parent `state_version`.
3. Capture canonical active projections and dependency edges.
4. Insert child branch with `parent_branch_uid` and initial child `state_version=0`.
5. Insert immutable `branch_snapshots` row and hash.
6. Materialize child-owned projection copies with remapped IDs/references.
7. Read back snapshot hash and verify copied row counts/references.
8. Commit; on any error, roll back child row, snapshot and copied projections together.

Repeated `ensure_branch` is idempotent only when the existing branch identity and parent match and the immutable snapshot exists. A parent mismatch or a legacy child without a snapshot is an error, not a silent repair.

## 5. Lifecycle isolation fix required with materialization

Constrain all source-projection lifecycle updates by both the source message and its owning branch:
- `on_swipe`: Events, Ledger, INIT, summaries, Scene State and message revision rows.
- `on_edit`: Events, Ledger, INIT, summaries, Scene State and message revision rows.
- `on_delete`: Events, Ledger, INIT, summaries, Scene State and message revision rows.

This is necessary because inherited child rows retain original source provenance. The parent message's lifecycle events must only update rows in the parent branch. The child's copied rows must remain active and independent.

## 6. Acceptance tests

- Root branch creation and idempotent repeated creation.
- Fork rejects unknown parent, cross-story parent, and parent mismatch.
- Child initially receives the parent's active L1-L5 state and required Canon dependencies.
- Snapshot stores exact parent `state_version` and a verifiable content hash.
- Parent writes after fork do not appear in child Context Pack.
- Parent edit/swipe/delete after fork does not deactivate child copies.
- Child Canon/Event/Scene changes do not mutate parent state.
- Nested fork inherits the child state at the nested fork point.
- Snapshot materialization remaps Event references, Ledger Event references, Entity references and dependency edges correctly.
- Failure injected during materialization rolls back the entire fork (no orphan child/snapshot/projections).
- Existing legacy child without snapshot fails closed; no implicit snapshot from current parent state.
- Existing P0 migration, provenance, lifecycle, Context Builder and full regression tests remain green.

## 7. Explicitly out of scope

- Parallel alternate-swipe Event projections within one branch; the current branch-global `UNIQUE(branch_uid, seq)` needs a separate event-key migration.
- A second Canon store or live parent-chain lookups.
- LLM-based replay, extraction or snapshot generation.
- Automatic reconciliation of parent and child after fork.
- `can_act_on` runtime gating; retain as a separate ACL follow-up and do not confuse it with snapshot isolation.

## 8. Versioning and rollout

Use an additive schema migration to `0.1.6` for snapshot storage. Fresh installs create the table in the SQL schema; existing 0.1.5 databases receive it through the ordered migration chain. The migration must not invent historical fork points for pre-existing child branches.

Implementation stays on the current P0 working branch until the P1 tests and CI pass. PR #2 remains Draft and is not merged as part of this work.
