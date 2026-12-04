# NovelForge — Consolidated Isolated Development Plan

Status: implementation in progress  
Target branch: \`work/novelforge-output-contract-e1-e8\`  
Frozen base: \`a90b7351b3fe1444639428a973be2f4856c04257\`  
Core: 2.2.4 · Adapter: 0.1.11.0-rc1 · Schema: 0.1.10

## Isolation policy

- All work, rewrites, tests and documentation remain on this branch.
- \`main\` is frozen: no commits, cherry-picks, merges, rebases or direct edits during this project.
- Integration is considered only after Phase 4, a complete audit and the user's explicit approval.
- Small commits are preferred; redesigns are allowed when tests and decision notes explain them.

## Product invariants

1. Novel/story writing is the primary purpose; Co-writer is a full writing workflow; RP is separate; Replay is secondary.
2. Core owns narrative instructions and output semantics. Adapter validates, stores, retrieves and orchestrates; it does not rewrite prose.
3. Local-first: no required cloud services, hosted embeddings or multi-call LLM chain per scene.
4. Raw model output, parsed service records, candidate prose and accepted manuscript remain distinct artifacts.
5. Candidate creation never implicitly changes Canon, Events, INIT, summaries or accepted manuscript pointers.
6. Prose-only turns with no state change are valid when allowed by Core/task/mode. No mandatory service block per turn.
7. RP receives no manuscript hierarchy or draft text unless explicitly requested.
8. Invalid service blocks are never silently repaired or partially persisted.

## Phase 1 — Contract, parser and diagnostics

Combine former E0–E2.

- Establish the frozen baseline and inventory parser, Schema, full Registry, orchestration, lifecycle and behavioral runner.
- Validate the untouched raw model response before sanitizers, regex transforms or persistence.
- Enforce exact tags, block closure/order, grammar, required/allowed fields, types, enums, arrays, time formats, field paths and registry scopes.
- Check duplicates, cross-record constraints, branch-local event references, immutable corrections and secret/knowledge metadata.
- Return \`valid\`, \`valid_no_state_change\` or \`invalid\` with structured diagnostics; preserve the original raw response.
- Use the real \`novelforge_fields.registry.json\`; classify syntax, schema, registry, harness and model failures separately.
- Keep prose-only responses valid; do not force EVENT or TRACKER_UPDATE on unchanged turns.

Exit gate:
- Unit fixtures cover every supported Core block family and malformed variants.
- Validator is side-effect-free; no invalid record is treated as a valid partial response.
- Behavioral reports preserve raw output and per-case diagnostics.

## Phase 2 — Safe persistence and author workflow

Combine former E3–E5.

- Strict orchestration validates first; invalid output produces zero writes. State-bearing output is validation-only by default; Events/Ledger/INIT/SUMMARY/Scene State persistence requires explicit opt-in. Novel/Co-writer candidate generation must not implicitly update Canon.
- Valid state changes commit in one transaction or not at all; test rollback injection, expected state version, provenance and idempotency.
- Capture raw output before SillyTavern regex/sanitization/postprocessing.
- Build the flow: context → raw generation → validation → immutable Candidate → review/revision → explicit acceptance.
- Candidate versions preserve ancestry and provenance; revision creates a child candidate; acceptance is explicit and transactional.
- Candidate, accepted manuscript and Canon proposal remain separate.
- Project/Book/Chapter/Scene hierarchy is optional; freeform writing remains first-class.
- No mandatory outline or beats. RP remains isolated from manuscript structures.

Exit gate:
- Invalid output and failed commits prove zero partial persistence.
- Identical source retries are idempotent; conflicting source revisions fail closed.
- Candidate lifecycle and explicit acceptance pass end-to-end tests.

## Phase 3 — Target-stack and behavioral verification

Combine former E6–E7.

- Verify SillyTavern 1.19.1 interception points and raw-response capture.
- Verify message/swipe/revision identity across generation, edit, swipe, delete and retry.
- Run locally with KoboldCPP; measure context/token overhead and confirm no cloud dependency or unnecessary model calls.
- Test Novel (primary), Co-writer, RP, freeform writing and Replay (secondary) separately.
- Separate Output Contract compliance from narrative quality: continuity, causality, character voice, POV, scene progression, prose quality and long-context retention.

Exit gate:
- Unit, integration, compatibility and regression suites pass.
- Live KoboldCPP tests have reproducible evidence; unit tests alone are not called live verification.
- Every remaining failure is classified and every limitation is explicit.

## Phase 4 — Final audit and integration proposal

Former E8.

- Review every diff against the frozen base.
- Audit migrations, rollback, branch isolation, data integrity, compatibility shims, security, performance and documentation.
- Confirm local-first operation and absence of unnecessary LLM-call chains.
- Publish a final matrix: implemented / automated-tested / live-verified / not verified / limitations.
- Prepare an integration proposal only. No merge or main update without explicit user approval.

## Current progress

- Isolated branch remains based on frozen `main` commit `a90b7351b3fe1444639428a973be2f4856c04257`; no main changes, merge, cherry-pick or rebase.
- Raw Output Contract validation, full Registry integration, strict orchestration and atomic persistence controls are implemented.
- Novel/Co-writer/Universal manuscript generation is validation-only by default. Canon/state persistence requires explicit opt-in; Candidate generation never persists state proposals. RP mode instead uses explicit strict state persistence and never creates manuscript Candidates.
- Backend Candidate workflow supports existing Scene/Chapter targets and standalone Freeform documents without Book/Chapter/Scene. The ST UI can select Freeform, an existing Chapter or an existing Scene; project/book/chapter/scene creation UI remains absent.
- Schema bumped to 0.1.10; Adapter release is 0.1.11.0-rc1. Migration 0.1.10 adds story-owned Freeform documents, branch-local drafts/state/audit, immutable Candidate content and explicit acceptance.
- Freeform Candidate creation preserves raw model response, prose ranges, hashes, versions, proposed state, source message/swipe/revision and parent ancestry. Explicit review, rejection and acceptance are transactional; rejection preserves the prior accepted pointer. Repeated document creation is idempotent.
- Branch snapshots now copy Freeform drafts/state/audit, remap Candidate IDs and parent references, remap accepted pointers, and verify row counts and pointer integrity. The underlying Freeform document identity is story-shared, while its draft history and acceptance state are branch-local.
- Historical adapter shims and regression expectations were updated for schema 0.1.10 / Adapter 0.1.11.0-rc1.
- Verified CI run #378 at commit `47e728ae0fa97314632c96a3fefe5b8d544f4404` passed all 17 workflow checks: strict Output Contract, full Registry, Freeform generation/idempotency, accepted-pointer fork remapping, schema migration, all previous Adapter regressions, compatibility checker and contract smoke check. Live KoboldCPP quality is still unverified.
- Added an ST 1.19.1 source-level integration audit, an authenticated server-plugin route with one persistent local Python worker, and an opt-in browser extension. The browser extension captures cumulative stream snapshots before ST cleanup where available, uses an explicitly lower-fidelity pre-Regex fallback otherwise, creates Candidates for Freeform or selected Scene/Chapter targets, persists stable message/swipe IDs and forwards edit/swipe/swipe-delete/delete lifecycle events. RP uses strict state persistence without manuscript Candidates. Worker smoke tests and Node syntax checks are included in CI.
- Latest CI run #544 at commit `1ce58057df3f77171c0da4295f10de1c1b1b70d1` passed all 17 workflow checks, including frontend/backend syntax, persistent worker RPC, Freeform and Scene target discovery/Candidate workflows, RP strict state persistence without manuscript drafts, swipe-delete tombstoning, full Adapter regression and compatibility.
- Added a reproducible live 12-scenario / 3-run KoboldCPP gate with exact CLI instructions and failure classification in docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md. It has not been run against the user's local model from this environment.
- The 3,471-line Adapter implementation has been split into the `novelforge_adapter/` package (common, schema, branches, drafts, ledger, lifecycle, orchestration, freeform, candidates, context and compatibility tests). The original `novelforge_adapter0.1.4.py` path is now a compatibility facade; historical shims remain supported. CI run #579 passed all 18 workflow steps after a boundary-decorator correction. A dedicated public-API/import audit remains pending.
- Standalone KoboldCPP Runtime foundation is implemented in `novelforge_runtime/`: OpenAI-compatible non-streaming/SSE client, Core prompt assembler, one-call Runtime orchestration, Freeform/Scene/Chapter Candidate flow, separate RP state flow, local CLI and quick start (`docs/STANDALONE_KOBOLDCPP_QUICKSTART.md`). It reuses the modular Adapter and local SQLite store. Mock/unit coverage is in `tests/test_standalone_runtime.py`; CI run #606 passed the Runtime tests and full existing regression suite. Live KoboldCPP/Gemma 4 generation, streaming capture and long-scene quality are still unverified.
- Still pending: runtime test inside a running ST 1.19.1 instance, capture fidelity verification against real KoboldCPP streaming/non-streaming paths, in-place Candidate editing, separate Canon-proposal review, and execution/review of the live KoboldCPP gate.
- The 0/12 behavioral report remains unclassified until reproduced with the full Registry and case-level diagnostics; no production-readiness claim is made.

## Decision log

- 2026-12-04: Development remains isolated on \`work/novelforge-output-contract-e1-e8\`; main is frozen.
- 2026-12-04: Execution plan consolidated from E0–E8 into four phases without dropping acceptance gates.
- 2026-12-04: Core 2.2.4 prompts and machine Schema are both normative; conflicts must be recorded and resolved explicitly.
- 2026-12-04: The previous 0/12 behavioral result remains unclassified until the full Registry and case-level diagnostics are used.
