# NovelForge — Raw Generation to Candidate Workflow

Status: first implementation on isolated branch work/novelforge-output-contract-e1-e8.

## Purpose

Separate generated manuscript prose from service-state proposals. A generated scene or chapter is a Candidate, not an accepted manuscript and not a Canon update.

## Flow

1. Capture the exact raw model response before SillyTavern regex/sanitization/postprocessing.
2. Validate it with validate_output_contract() using the branch's current event IDs and the complete field Registry.
3. Require the legacy persistence parser to report no errors and to discover the same number of each block family.
4. Extract prose using the validator's exact prose_ranges; do not rewrite the prose.
5. Create an immutable Candidate for an existing Scene or Chapter target.
6. Store the exact raw response, raw SHA-256, prose ranges, Core/Schema/validator versions, mode/task, source state version and parsed state proposals in Candidate metadata.
7. Store source message UID, swipe UID and positive source revision. Same source identity + same raw/prose hash is idempotent; a different payload for the same identity is rejected.
8. A revision creates a child Candidate linked to parent_draft_uid.
9. Acceptance remains a separate explicit action.

## State safety

- orchestrate_strict() is validation-only for state-bearing output by default.
- Canon/Events/Ledger/INIT/SUMMARY/Scene State persistence requires explicit persist_state=True.
- create_candidate_from_raw() never enables state persistence.
- Proposed Events/Tracker Updates/INIT/SUMMARY/Scene State remain in Candidate metadata; they are not applied to Canon.
- Candidate creation writes only the relevant writing-draft record and audit record, and advances the branch state version through the existing draft transaction.
- It does not set the accepted manuscript pointer.
- Invalid output, missing provenance or an invalid mode cannot create a Candidate.
- RP output cannot be stored as a manuscript Candidate through this facade.

## Current supported scope

- Candidate targets: existing Scene and Chapter.
- Modes: Novel, Co-writer and Universal.
- Required provenance: source_message_uid, source_swipe_uid, source_revision >= 1.
- Candidate prose is extracted from raw output; service blocks are excluded from manuscript content but preserved in metadata.

## Not yet implemented

- Freeform Candidate objects without a Book/Chapter/Scene hierarchy. Existing draft tables require a Scene or Chapter; this needs a separate data model and branch-snapshot coverage, not a synthetic chapter.
- A UI/workflow surface in SillyTavern for selecting targets, reviewing Candidates and accepting/rejecting them.
- A separate review/approval workflow for the proposed Canon state changes stored in Candidate metadata.
- Full live KoboldCPP generation tests.

## Verification

Automated tests cover:
- scene and chapter Candidate creation;
- exact raw-response and state-proposal preservation;
- no Events/Ledger/INIT/SUMMARY/Scene State mutation;
- accepted pointer remains untouched;
- invalid output creates no Candidate;
- RP rejection;
- same-source idempotency;
- parent Candidate ancestry across revisions;
- full regression and compatibility checks.

This is an initial backend facade, not a completed author-facing workflow.
