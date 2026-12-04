# NovelForge — Raw Generation to Candidate Workflow

Status: backend and first SillyTavern authoring workflow implemented on the isolated development branch.

## Purpose

Separate generated manuscript prose from service-state proposals. A Candidate is not an accepted manuscript and is not a Canon update. Freeform is the default target; existing Scene and Chapter targets are optional.

## Flow

1. Capture the generation source before ST custom Regex. Prefer the cumulative stream snapshot before ST cleanup; otherwise record the explicitly lower-fidelity BEFORE_REGEX/stored-message fallback.
2. Validate the captured source with validate_output_contract() using branch-local event IDs, Core 2.2.4, Schema 0.1.10 and the full field Registry.
3. Require the legacy parser to report no errors and discover the same number of each block family.
4. Extract manuscript prose using the validator's exact prose_ranges; do not rewrite the prose.
5. Create an immutable Candidate for the selected Freeform document, existing Scene or existing Chapter.
6. Store exact captured source, raw SHA-256, capture fidelity, prose ranges, Core/Schema/validator versions, mode/task, source state version and parsed state proposals in Candidate metadata.
7. Store source message UID, swipe UID and positive source revision. Identical source retries are idempotent; conflicting payloads for the same source identity fail closed.
8. Revisions may create child Candidates linked by parent_draft_uid.
9. Candidate list supports explicit Review, Reject and Accept. Acceptance remains transactional and separate from Candidate creation.

## State safety

- orchestrate_strict() is validation-only for writing Candidate generation.
- Canon/Events/Ledger/INIT/SUMMARY/Scene State persistence requires explicit persist_state=True.
- create_candidate_from_raw() never enables state persistence.
- Proposed state blocks remain in Candidate metadata; they are not applied to Canon.
- Candidate creation writes only the relevant writing-draft record and audit record and advances branch state version through the existing draft transaction.
- Candidate creation does not set the accepted manuscript pointer.
- Invalid output, missing provenance or an invalid mode cannot create a Candidate.
- RP uses strict orchestration with explicit state persistence and does not create manuscript Candidates.

## Current supported scope

- Targets: standalone Freeform, existing Scene, existing Chapter.
- Modes: Novel, Co-writer and Universal create manuscript Candidates; RP persists only valid state changes.
- SillyTavern extension offers target selection and Candidate list/Review/Reject/Accept controls.
- Required generated provenance: source_message_uid, source_swipe_uid, source_revision >= 1.
- Service blocks are excluded from manuscript content but preserved as proposals in Candidate metadata.

## Not yet implemented / not yet verified

- UI for creating Projects, Books, Chapters and Scenes; the selector lists existing targets only.
- In-place Candidate editing and separate review/approval of proposed Canon changes.
- Runtime validation inside a running SillyTavern 1.19.1 instance, including actual KoboldCPP streaming/non-streaming capture fidelity.
- Live 12-scenario KoboldCPP behavioral and prose-quality run.

## Verification

Automated tests cover:
- Freeform, Scene and Chapter Candidate creation;
- exact captured source and state-proposal preservation;
- no Canon/Events/INIT/SUMMARY/Scene State mutation during writing Candidate creation;
- RP state persistence without manuscript drafts;
- accepted-pointer isolation, explicit acceptance and rejection;
- invalid output creates no Candidate;
- source provenance, same-source idempotency and parent Candidate ancestry;
- Freeform branch snapshot remapping/isolation;
- full regression, compatibility, local worker RPC and Node syntax.

CI does not prove live prose quality or ST runtime integration.