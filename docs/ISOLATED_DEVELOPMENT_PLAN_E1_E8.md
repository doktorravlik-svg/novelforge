# NovelForge — Consolidated Isolated Development Plan

Status: implementation in progress  
Target branch: \`work/novelforge-output-contract-e1-e8\`  
Frozen base: \`a90b7351b3fe1444639428a973be2f4856c04257\`  
Core: 2.2.4 · Adapter baseline: 0.1.10.0-rc1 · Schema: 0.1.9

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

- Isolated branch created from the frozen base; main remains untouched.
- Initial source audit completed for Core 2.2.4 prompts, machine Schema, full Registry, parser, orchestration and behavioral runner.
- Added `novelforge_output_contract.py`: side-effect-free raw validator for supported blocks, Registry rules, branch event references, raw SHA-256, prose ranges, offsets, version stamps and explicit no-state-change policy.
- Added Adapter `validate_output_contract()` and `orchestrate_strict()`; strict path validates raw text, requires legacy-parser parity, and rejects invalid responses before any persistence.
- Tests prove zero writes for invalid mixed responses containing otherwise-valid EVENT/INIT/SCENE/SUMMARY blocks; injected ledger failure rolls back events, ledger, message revisions, quarantine and branch version.
- Fixed dynamic Registry placeholder matching for `<entity_id>` and `<fact_id>`.
- Behavioral runner now loads the full Registry, uses strict orchestration, stores full raw responses and diagnostics in JSON, classifies failure families and selects the exact Core mode prompt for each scenario. Unknown modes fail closed.
- Latest verified CI run #286 at commit `312420ce4aaed68deacc2219713f642cb6a135f5`: all 17 steps passed. This covers automated tests only; live KoboldCPP behavior and prose quality remain unverified.
- Added backend create_candidate_from_raw(): validated prose-only Candidate creation for existing Scene/Chapter targets, full raw response and proposed state preserved in metadata, source provenance required, same-source retries idempotent, revisions retain parent ancestry, and Canon/Events/INIT/SUMMARY/Scene State/accepted pointer remain unchanged.
- Candidate generation rejects RP mode and invalid raw output. It does not auto-accept. Freeform targets without hierarchy and the SillyTavern review UI remain pending.
- Latest verified CI run #329 at commit 3f234030adae6e1e927390bd2ef46fc2f684f358: all 17 steps passed, including Candidate creation, idempotency, strict source provenance, chapter support, parent ancestry, accepted-pointer isolation, prompt-order tests and full regression.
- Current work is Phase 1 plus early Phase 2. Full ST raw-response interception audit and live 12-scenario KoboldCPP verification remain pending.

## Decision log

- 2026-12-04: Development remains isolated on \`work/novelforge-output-contract-e1-e8\`; main is frozen.
- 2026-12-04: Execution plan consolidated from E0–E8 into four phases without dropping acceptance gates.
- 2026-12-04: Core 2.2.4 prompts and machine Schema are both normative; conflicts must be recorded and resolved explicitly.
- 2026-12-04: The previous 0/12 behavioral result remains unclassified until the full Registry and case-level diagnostics are used.
