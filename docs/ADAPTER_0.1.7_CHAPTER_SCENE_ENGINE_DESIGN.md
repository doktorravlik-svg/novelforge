# Adapter 0.1.8 — Chapter / Scene Engine design

Status: P1.7-A/B/C/D implemented in Adapter 0.1.7/0.1.8/0.1.9/0.1.10. P1.7-D is CI-verified on PR head (run 47256441607) and again on the merge commit in main (run 47256524890). P1.7-E author-facing workflow/API and generation-to-candidate wiring remain pending. The separate live KoboldCPP Output Contract behavioral gate remains unresolved (previous report: 0/12 PASS).

## 1. Current-state audit

The repository currently has:
- Core 2.2.4 with 83 prompt modules.
- Active scene writing guidance in engine_scene_director (novel scene length and movement structure).
- Active tracker_scene for L1 runtime scene state.
- Active memory_compression for chapter/arc/global summaries.
- engine_chapter_structure is disabled.
- mode_novel_pure is disabled; mode_universal_hybrid is the active mode.
- Adapter persistence for scene_state (current L1 working state), summaries (L5), Events, INIT and Ledger.
- No persistent Project / Series / Book / Arc / Chapter / manuscript Scene hierarchy.
- No chapter or scene draft-version store, candidate/acceptance workflow, scene notes or optional beat records.

Important distinction:
- scene_state is the current in-story runtime state (where characters are, what is happening, current goal and unfinished actions). It is not the author's manuscript Scene object.
- SUMMARY:CHAPTER / ARC / GLOBAL is compressed narrative memory. It is not the manuscript Chapter entity and must not be reused as the chapter editor's storage.
- A manuscript Scene can contain many generated turns and can have several candidate drafts. It is not the same thing as one L1 [SCENE] tracker update.

## 2. Product requirements

1. Novel writing remains the primary workflow; RP remains supported and is not forced through chapter planning.
2. The author can write a scene or chapter without creating an outline, beats, notes or a full book plan.
3. Scene Beats are optional guidance, never a mandatory precondition for generation.
4. Preserve every generated draft. A candidate is not accepted manuscript text until explicitly accepted.
5. Revision is patch-first: keep original, candidate, diff, reason and acceptance decision.
6. Stable IDs and explicit ordering are required for every structural object.
7. No full-book prompt injection. Context Builder selects only the active chapter/scene and relevant nearby context.
8. The feature is local-first and SQLite-backed. No cloud database, hosted embedding service or mandatory auxiliary LLM calls.
9. Writing metadata operations must be deterministic and must not invoke the generation model.
10. The existing Core memory model remains authoritative for narrative canon. The Writing Engine must not create a second Canon.

## 3. Recommended hierarchy

Project
  Series (optional)
    Book
      Global Outline
      Arc / Volume (optional)
        Arc Summary
        Chapters
          Chapter Outline (optional)
          Chapter Drafts / Versions
          Scenes
            Scene Notes (optional)
            Scene Beats (optional)
            Scene Drafts / Versions
  Story Bible / Codex (existing Canon-backed index, not duplicated here)

A standalone Book without a Series is valid. A Book without Arcs is valid. A Chapter without a Scene breakdown is valid. A Scene without Beats is valid.

## 4. Data ownership boundaries

### 4.1 Structural manuscript objects

Project, Series, Book, Arc, Chapter and Scene define the author's manuscript structure:
- stable UID;
- parent UID;
- display title;
- order index / chapter number / scene number;
- status (planned, drafting, review, accepted, archived);
- optional POV and story-time anchors;
- created_at / updated_at;
- metadata JSON for forward-compatible non-canonical editor fields.

Structural objects should not store canonical character/world facts. Those remain in Canon/Ledger/Codex.

### 4.2 Branch-specific writing state

A branch can diverge in:
- chapter/scene outline;
- scene notes and optional beats;
- candidate drafts;
- accepted draft pointer/status;
- revision and review state.

Do not put mutable branch-specific draft state directly on a globally shared Book/Chapter/Scene row. Use branch-scoped records keyed by (branch_uid, structural_object_uid). This allows multiple narrative branches to share the same manuscript skeleton while preserving independent draft histories.

### 4.3 Drafts and acceptance

For both Scene and Chapter:
- candidate draft: generated or imported text, never canon by itself;
- accepted draft: explicit user-approved manuscript version;
- rejected draft: retained for audit, not active;
- archived draft: superseded but retained.

Acceptance is transactional:
1. verify candidate belongs to the requested branch and object;
2. verify its content hash;
3. mark previous accepted version superseded/archived;
4. mark candidate accepted;
5. update branch-local accepted pointer/state;
6. record provenance and an audit entry;
7. read back before commit.

Do not automatically convert a draft's narrative content into Canon. Canon extraction remains a separate proposal-first step through the existing Adapter pipeline.

## 5. Schema scope (0.1.7 structural + 0.1.8 branch-scoped)

The schema is additive and split into structural and branch-scoped tables.

Structural tables (shared manuscript identity):
- writing_projects: project_uid, story_uid, title, description, metadata, created_at, updated_at.
- writing_series: series_uid, project_uid, title, order_index, metadata, timestamps.
- writing_books: book_uid, project_uid, optional series_uid, title, order_index, status, metadata, timestamps.
- writing_arcs: arc_uid, book_uid, title, order_index, status, optional outline/summary metadata, timestamps.
- writing_chapters: chapter_uid, book_uid, optional arc_uid, chapter_number, order_index, title, status, optional POV/time anchors, timestamps.
- writing_scenes: scene_uid, chapter_uid, scene_number, order_index, title, status, optional POV/location/time anchors, timestamps.

Branch-scoped tables:
- writing_object_state: branch_uid, object_type (chapter|scene), object_uid, status, outline_text, accepted_draft_uid, metadata, updated_at.
- writing_scene_notes: note_uid, branch_uid, scene_uid, note_type, content, order_index, created_at, updated_at.
- writing_scene_beats: beat_uid, branch_uid, scene_uid, beat_order, beat_type, content, optional/required flag, status.
- writing_scene_drafts: draft_uid, branch_uid, scene_uid, version_no, content, content_hash, status, source_message_uid, source_revision, created_at, accepted_at.
- writing_chapter_drafts: draft_uid, branch_uid, chapter_uid, version_no, content, content_hash, status, source_message_uid, source_revision, created_at, accepted_at.
- writing_audit: audit_uid, branch_uid, object_type, object_uid, action, before_hash, after_hash, reason, created_at.

Use foreign keys for structural parents and branch ownership. Use validation triggers or explicit runtime validation for the polymorphic object_type/object_uid pair. Do not create a generic polymorphic table for draft text; separate chapter and scene draft tables retain stronger foreign-key integrity.

The 0.1.8 implementation uses lifecycle-aware partial unique indexes for note/beat ordering, branch-story ownership triggers for polymorphic chapter/scene state, and branch-local scene ownership guards. Candidate draft tables remain for P1.7-C.

## 6. Branch snapshot integration (0.1.8 state/notes/beats; 0.1.9 drafts/audit)

Adapter 0.1.6 snapshots only canonical narrative projections. Adapter 0.1.8 extends snapshots to branch-scoped writing tables:
- include branch-local writing_object_state, writing_scene_notes and writing_scene_beats; scene/chapter drafts and audit were added in P1.7-C (Adapter 0.1.9).
- preserve stable structural object UIDs (Project/Book/Chapter/Scene identity is shared, not remapped);
- remap branch-owned draft/note/beat/audit UIDs when materializing independent child-owned rows;
- remap parent_draft_uid chains and accepted_draft_uid pointers;
- copy historical audit rows as child baseline entries (is_baseline=1), retaining source provenance.
- preserve source message/revision provenance;
- verify object ownership and accepted-pointer integrity before commit.

Do not silently add branch-scoped data to legacy 0.1.6 snapshots. The ordered 0.1.8 migration and tests ensure new forks capture and materialize the writing state that exists in this release.


## 6.1. P1.7-C implementation contract (Adapter 0.1.9)

- Draft text is stored in separate tables for scenes and chapters; version numbers are scoped to branch + manuscript object.
- A draft row's text, hash, source/provenance, parent link and creation metadata are immutable. A revision creates a new row and may link to its parent draft.
- Status transitions are explicit: candidate → review → accepted, or candidate/review → rejected. A previously accepted draft becomes archived when replaced.
- Candidate creation, review and rejection never alter the accepted manuscript pointer. Acceptance is an explicit author action.
- The accepted pointer remains on branch-scoped writing_object_state and is guarded by triggers: it must resolve to an accepted draft of the same branch, object type and object UID.
- Acceptance validates expected branch version and SHA-256 content hash, updates draft status, writes audit and changes the pointer in one transaction. The writing_object_state trigger advances state_version once; the API verifies the exact +1 result and read-back.
- writing_audit is append-only and stores action, before/after hashes, actor, reason and source message/swipe/revision provenance.
- Acceptance does not mutate Canon, Events, INIT, summaries or Core memory. Canon extraction remains a separate proposal-first operation.
- Snapshot format 3 includes all draft statuses and audit rows, remaps draft and audit UIDs, parent links and accepted pointers, and preserves original provenance references. Forked children own independent rows and reset state_version to zero.
- Deterministic API: create_draft, list_drafts, review_draft, reject_draft, accept_draft. Mutating operations require expected_version; no auxiliary LLM calls are involved.

## 7. Context Builder integration

Priority order for a writing request:
1. L1 active runtime Scene State.
2. Current manuscript Scene identity and branch-local status.
3. Current Scene Notes and optional Beats, only when relevant/requested.
4. Current Chapter Outline and a compact preceding/following scene index.
5. Relevant Canon/Ledger/Knowledge and plot threads.
6. Chapter / Arc / Global summaries.
7. Style and task profile.

Rules:
- The current scene draft is not injected in full when it is already the target of revision; use explicit selection/ranges.
- Do not inject every scene in the chapter or every chapter in the book.
- Preserve source map, exclusion reasons and token costs.
- A missing outline or beat list must not block writing.
- RP requests should not receive an unsolicited chapter-management context pack.

## 8. API / workflow proposal

Deterministic local operations:
- create / rename / reorder Project, Series, Book, Arc, Chapter and Scene;
- assign or move a Chapter between Arcs with validation;
- add/edit/delete branch-local notes and optional beats;
- create candidate Scene/Chapter draft;
- list versions and compare content hashes/diffs;
- accept / reject / archive a draft;
- retrieve a compact Chapter/Scene index for Context Builder.

Generation workflow:
Select Book/Chapter/Scene (optional)
  -> build bounded Context Pack
  -> generate raw prose
  -> validate Output Contract
  -> save candidate draft
  -> continuity/review checks
  -> user accepts or requests patch
  -> accepted manuscript version
  -> optional Canon/Event proposal

No mandatory multi-agent chain and no mandatory LLM call for chapter/scene CRUD, ordering, versioning or acceptance.

## 9. Acceptance tests

- Create standalone Project/Book without Series or Arc.
- Create Series with multiple Books and validate ownership.
- Create Arc, Chapter and Scene with stable UIDs and deterministic ordering.
- Reorder scenes/chapters without UID changes or duplicate order positions.
- Reject invalid cross-book Arc/Chapter/Scene relationships.
- Allow writing with no outline, no notes and no Beats.
- Store multiple candidate drafts without overwriting prior versions.
- Accept one draft per branch/object; reject acceptance of a draft from another branch.
- Patch revision preserves original text and records diff/reason.
- Branch A and Branch B maintain independent notes, beats, candidates and accepted pointers.
- Fork copies branch-scoped writing state consistently with Adapter 0.1.6 snapshot semantics.
- Nested fork inherits the parent branch's writing state at the exact fork point.
- Parent edits after fork do not mutate child draft history.
- Context Builder injects only relevant chapter/scene context and respects token budget.
- No chapter/scene content is silently written to Canon.
- Existing P0-B/C/D, 0.1.6 Branch Manager, migration, compatibility and contract tests remain green.

## 10. Core compatibility decision

Do not change Core 2.2.4 as part of the first Writing Engine schema implementation.

In particular:
- keep engine_chapter_structure disabled until behavioral tests demonstrate that its chapter guidance improves outputs without imposing formulaic chapter endings;
- do not enable mode_novel_pure globally as a side effect of adding manuscript tables;
- retain engine_scene_director as the active scene-scale guidance;
- retain tracker_scene as runtime L1 state;
- keep memory_compression chapter summaries as L5 memory, not manuscript text storage.

A later prompt-profile task may selectively activate chapter structure for Novel mode, but it must be tested separately from storage and CRUD.

## 11. Implementation sequence

P1.7-A — migration and structural hierarchy.
P1.7-B — branch-scoped chapter/scene state, notes, optional beats and Branch Snapshot extension (Adapter 0.1.8).
P1.7-C — Scene/Chapter candidate drafts, immutable versions, explicit acceptance, audit and fork snapshot integration (Adapter 0.1.9; implemented).
P1.7-D — bounded manuscript-aware Context Builder and source map (Adapter 0.1.10; implemented and CI-verified on PR head and merge commit).
P1.7-E — Author-facing UI/API workflow, generation-to-candidate wiring and end-to-end regression (pending).

Do not implement the entire editor UI, full AI Director, mandatory Beats, auto-outline generation or automatic Canon mutation in this phase.


## 12. P1.7-D — bounded Writing Context Builder (Adapter 0.1.10)

Implemented as a deterministic local context assembly operation. Schema remains 0.1.9; this release adds no database migration.

API:
- `build_writing_context(branch_uid, pov_char, participants, object_type, object_uid, budget, tokenizer, mode, task, selected_draft_uid, include_notes, include_beats, scene_window)`.
- Novel and Co-writer modes can request manuscript-aware context for a specific Scene or Chapter.
- RP mode returns the existing narrative L1-L5 context without querying or injecting manuscript hierarchy, notes, beats, or drafts.
- Current target identity is required and protected in the pack.
- Chapter and Scene outline text is included only when present; absent outline/notes/beats never blocks writing.
- Scene Notes for the selected Scene are included by default; Scene Beats are opt-in and skipped beats are excluded.
- Neighboring scenes are a compact previous/current/next index, bounded by `scene_window` (maximum 3 each side); full neighboring scene text is never injected.
- Chapter target receives a compact scene index (maximum 12 entries).
- A full draft is included only when the caller explicitly selects a draft for a revision task; branch/object mismatch or hash mismatch fails closed.
- Existing L1-L5 context is combined with manuscript context and re-ranked under one token budget. L1, NEVER_DROP records, target identity and explicitly selected revision source are required. If required content exceeds the budget, the builder fails closed instead of silently truncating a revision source.
- Every retained source has a source-map entry with layer, inclusion reason and token cost; excluded sources carry a reason.

No model call, cloud dependency, embedding provider, automatic outline, mandatory Beats, or Canon mutation is introduced.

Acceptance tests cover Novel context, optional Beats, explicit revision selection, no implicit draft injection, RP isolation, missing-outline behavior, branch isolation, invalid targets, and fail-closed budget handling.

P1.7-E remains pending: author-facing workflow/API wiring, generation-to-candidate persistence, and end-to-end regression with SillyTavern/KoboldCPP.


### P1.7-D review correction (2026-12-04)

Source review found and corrected two defects before CI verification:
1. The branch-local `writing_object_state` row was referenced in the target descriptor before it was loaded. The lookup now occurs before the target block is assembled.
2. RP mode previously calculated an expanded internal budget; it now passes the caller's exact budget to the existing L1-L5 builder and does not perform manuscript lookup.

Additional tests now cover RP budget forwarding and invalid `scene_window` values. These corrections and their regression tests passed in GitHub Actions run 47256441607. The merge commit was independently verified by run 47256524890.


## 13. P1.7-E — Author workflow and generation-to-candidate integration (pending)

P1.7-E is the first user-facing writing workflow. It must connect the existing deterministic storage/context APIs to SillyTavern generation without turning Adapter into a second prose generator.

### 13.1 Ownership and call flow

1. SillyTavern extension/UI selects the active Project/Book/Chapter/Scene (selection may be absent for freeform writing).
2. Adapter validates branch/object ownership and builds the bounded context with build_writing_context().
3. The existing Core 2.2.4 prompt stack and configured KoboldCPP model generate prose. Adapter does not rewrite or generate manuscript prose.
4. Capture the exact raw model response before Regex, sanitizer, postprocessor, or display transforms.
5. Validate raw service blocks and narrative-output constraints against a dedicated Output Contract validator. Validation must distinguish malformed blocks, missing required fields, unknown fields, invalid references, duplicate/conflicting updates, and valid prose with no state mutation.
6. If validation fails, preserve the raw response and return a structured validation result; do not partially persist Canon/Events/INIT/SUMMARY or accept a manuscript draft.
7. If valid, create an immutable candidate draft with message/swipe/revision provenance. Candidate creation is not acceptance and must not mutate Canon.
8. UI presents candidate text and validation status. User may accept, reject, or request a revision; revision creates a new child candidate linked to the selected parent.
9. Canon extraction remains a separate proposal-first action after acceptance or explicit author request; it is never an implicit side effect of saving a draft.

### 13.2 Required interfaces

- A narrow Adapter facade for context build, raw-response validation, candidate creation, draft listing, review/reject/accept, and optional Canon proposal.
- Explicit immutable request/result objects carrying branch UID, manuscript object identity, message UID, swipe UID, source revision, expected state version, raw response hash and validation report.
- Idempotency key based on branch + message + swipe + revision + target object + raw content hash. A repeated identical callback must return the existing candidate; changed raw content at the same source revision must fail closed.
- A clear distinction between valid prose-only output with no state mutation and invalid output. Ordinary prose-only turns may legitimately have no Events or TRACKER_UPDATE, if the Core contract permits that task/mode.
- No automatic retries that silently create duplicate candidates; no mandatory multi-call LLM chain.

### 13.3 Required safety and lifecycle rules

- Validate the raw response before any sanitizer or Regex transformation. Service blocks must never be silently repaired or rewritten by postprocessors.
- Do not persist partial state when any required service block is malformed.
- Keep model output, sanitized display text, and accepted manuscript text as distinct artifacts.
- Swipe/edit/delete must reconcile candidate provenance with the existing message lifecycle; invalidated source revisions cannot remain the active candidate for the message.
- A branch switch or stale state version must reject the write rather than redirecting it to another branch.
- RP mode must remain on the existing L1-L5 path unless the author explicitly selects a manuscript operation; no unsolicited chapter context or candidate creation.
- Novel/Co-writer mode may save a candidate against an explicitly selected manuscript target; freeform generation must remain possible without creating a Book/Chapter/Scene.
- Candidate creation must not set the accepted pointer. Only explicit author acceptance can do so.

### 13.4 Acceptance gates

- Unit tests for valid prose-only output, valid service blocks, malformed blocks, missing required fields, unknown fields, invalid Event references, duplicate updates, and mixed prose + service blocks.
- Tests prove validation occurs on raw output before sanitization and that invalid output creates no partial persistence.
- Idempotency tests for duplicate callbacks, changed response at same revision, swipe switching, edit, delete and stale revision.
- End-to-end tests for Novel Scene generation -> candidate -> revision candidate -> explicit acceptance; Chapter candidate; freeform Novel; RP isolation; branch isolation; and crash/rollback boundaries.
- Integration test with SillyTavern 1.19.1 + KoboldCPP, verifying the actual raw response capture point and message/swipe identifiers.
- Live behavioral Output Contract gate must be rerun and reach its documented threshold. Infrastructure CI success alone is not evidence of prose or model-contract compliance.

### 13.5 Explicit non-goals

No full editor application, automatic outline generator, mandatory Beats, mandatory embeddings, cloud service, multi-agent director, automatic Canon mutation, or automatic acceptance. The primary workflow remains writing prose; RP remains supported as a separate mode and Replay remains secondary.