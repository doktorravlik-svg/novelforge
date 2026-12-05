# NovelForge — Freeform Manuscript Candidates

Status: backend implementation on isolated branch work/novelforge-output-contract-e1-e8.

## Purpose

Support standalone writing without requiring a Project → Book → Chapter → Scene hierarchy. A Freeform document can represent a short story, standalone chapter, draft fragment, or an evolving manuscript.

Freeform is a manuscript target, not a new narrative mode. It uses the existing Novel/Co-writer/Universal generation and strict Output Contract pipeline. RP remains separate.

## Data model (Schema 0.1.10)

- writing_freeform_documents: stable story-owned document identity and title/metadata. The identity can be shared by branches of the same story.
- writing_freeform_drafts: immutable, versioned Candidate content scoped to a branch and document.
- writing_freeform_state: branch-local status and accepted Candidate pointer.
- writing_freeform_audit: append-only audit trail.

The document identity is story-shared; Candidate history, accepted pointer, and audit are branch-local.

## Generation and Candidate lifecycle

1. Create a Freeform document for a branch.
2. Capture the source before custom Regex (stream snapshot before ST cleanup where available; otherwise record the lower-fidelity stored/pre-Regex fallback) and validate it before parsing/persistence.
3. Extract manuscript prose from validator-provided ranges; do not silently rewrite it.
4. Store service blocks as proposed state metadata, never as automatic Canon updates.
5. Require message UID, swipe UID and positive source revision for generated Candidates.
6. Store captured response/hash, capture fidelity, prose ranges, Core/Schema/validator versions, mode/task, source state version and proposed state.
7. Same source identity + identical content/raw hash is idempotent. Conflicting payload for that source identity fails closed.
8. Revisions can reference a parent Candidate in the same branch/document.
9. Candidate creation does not change accepted pointer. Acceptance is explicit and transactional.

## Branch snapshot behavior

- Fork snapshots include Freeform drafts, state and audit.
- Child branch Candidate UIDs are remapped; parent references and accepted pointers are remapped to child UIDs.
- Shared story-level document identity remains stable.
- Child Candidate creation does not leak into parent history and parent changes after fork do not leak into child.
- Snapshot verification checks row counts and dangling accepted pointers.

## Current API surface

- create_freeform_document(branch_uid, title, document_uid=None, metadata=None)
- create_freeform_draft(...)
- list_freeform_drafts(branch_uid, document_uid)
- review_freeform_draft(...)
- reject_freeform_draft(...)
- accept_freeform_draft(...)
- create_candidate_from_raw(branch_uid, 'freeform', document_uid, raw_text, ...)

## Deliberate boundaries / pending work

- No mandatory Book/Chapter/Scene is synthesized.
- No implicit outline or beats are required.
- No Canon, Events, Ledger, INIT, SUMMARY or Scene State writes occur during Candidate creation.
- Review/reject/accept operations, a first SillyTavern Candidate list UI, and standalone CLI manual revision from a UTF-8 text file are implemented. Each manual edit creates a new immutable child Candidate. In-place editing UI and UI creation of the Project/Book/Chapter/Scene hierarchy remain pending.
- A separate review/approval path for proposed Canon changes remains pending.
- Runtime behavior inside ST 1.19.1 and live KoboldCPP prose quality are not verified by unit/CI tests alone.