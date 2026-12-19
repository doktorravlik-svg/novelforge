# NovelForge — Consolidated Isolated Development Plan

Status: implementation in progress  
Target branch: \`work/novelforge-output-contract-e1-e8\`  
Frozen base: \`a90b7351b3fe1444639428a973be2f4856c04257\`  
Core: 2.2.4 · Adapter: 0.1.13.0-rc1 · Schema: 0.1.12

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


---

## Addendum — verified state at code HEAD 6c895f2329f54abd8b7d06988ca2599048dc4e7 (2026-12-04; later commits may be documentation-only)

This addendum supersedes earlier Current progress statements where they conflict with the newer implementation. Historical phase descriptions and decision log remain useful for the original E1–E8 scope.

### Implemented after the earlier progress snapshot

- Standalone Authoring Desk hierarchy CRUD and Chapter/Scene editing metadata.
- Candidate comparison and manual editing create immutable child Candidate versions; they do not overwrite prior versions.
- Canon Proposal workflow in Adapter, CLI, HTTP API and Authoring Desk: extraction from Candidate, pending review, explicit approve/reject, explicit apply. Approval is not application.
- Declared Continuity Metadata supports knowledge, event prerequisites/establishments, presence requirements, arrivals and departures. Deterministic review walks ordered scenes in the same book; it does not infer facts from prose.
- Editorial Review aggregates integrity and declared-continuity findings with stable finding IDs, recommendations, evidence and source references. It is read-only; no LLM call and no manuscript/Candidate/Canon mutation.
- Standalone Runtime has verified SQLite backup/restore, named profiles, cancellation/request IDs, bounded privacy-preserving diagnostics, provider-neutral transport selection, KoboldCPP and OpenAI-compatible endpoints.
- Windows BAT setup/menu includes provider selection/configuration; PowerShell is not a required daily interaction.
- CI on this exact HEAD: push run 47315980434 and PR run 47315987716 both completed successfully. Main remains at frozen base a90b7351b3fe1444639428a973be2f4856c04257; PR #3 remains open and unmerged.

### Corrected remaining work

1. P0 — Keep this plan, README, module map, Candidate workflow and the dedicated Project Handoff synchronized. Do not treat historical pending lists as current.
2. P0 — Execute local Windows/KoboldCPP behavioral gate and optional SillyTavern runtime checks separately. Record exact provider/model/version, command, scenario-level report and failures. CI PASS is not live-model PASS.
3. P1 — Agent Roles: implement a provider-agnostic, opt-in role registry and execution service. Initial roles: Planner, Writer, Continuity Editor, Line Editor, Reader. Writer alone may create a manuscript Candidate through the existing Candidate workflow. Other roles return evidence-linked reports only. No automatic Canon writes, Candidate acceptance, hidden multi-call chain or default sequence.
4. P1 — Persisted/versioned Agent Reports only after a clear schema and branch/source provenance design. Reports stay separate from manuscript drafts and Canon.
5. P1 — Extend structured author declarations and timeline evidence only where tests demonstrate gaps. Do not introduce prose-based location/knowledge inference as a deterministic fact.
6. P2 — Add Anthropic Messages and Google Gemini only as distinct transports with dedicated tests; never route native APIs through the OpenAI-compatible client.
7. P2 — Add author intent/current focus, subplot/promise tracking, impact/staleness indicators and portable project export only as bounded, author-controlled workflows.

### Current verification matrix

| Area | State | Evidence / remaining gate |
|---|---|---|
| Adapter/Core/schema/registry/SQLite migrations | Implemented | Current CI success; retain migration and compatibility regression |
| Branch snapshots and lifecycle | Implemented | Automated regression; destructive recovery scenarios remain local audit targets |
| Freeform/Scene/Chapter Candidates | Implemented | Automated tests and UI/API coverage |
| Candidate immutability/acceptance | Implemented | Automated tests; author UX local manual pass pending |
| Writing Context Builder | Implemented | Unit/CI coverage; inspect real prompt with local model |
| Standalone Runtime without ST | Implemented | Mock/CI coverage; Windows + local model live gate pending |
| KoboldCPP transport | Implemented | No live run against user's local model in this session |
| OpenAI-compatible transports | Implemented | Mock transport tests; real endpoints not checked |
| Native Anthropic/Gemini | Not implemented | Separate adapters required |
| Canon Proposals | Implemented | Adapter tests + UI/API; live author workflow manual pass pending |
| Declared Continuity Review | Implemented | Unit tests for knowledge/event/presence/arrival/departure; no semantic prose inference |
| Editorial Review / Integrity Audit | Implemented | Read-only deterministic tests; no LLM prose review |
| Backup/Restore | Implemented | Automated tests; real user DB restore drill still required |
| Runtime Profiles/Diagnostics/Cancel | Implemented | Automated tests; real provider cancellation varies by endpoint |
| SillyTavern bridge | Implemented, optional | Source/worker CI; running ST 1.19.1 validation pending |
| Agent Roles | Backend + CLI + API + UI + immutable SQLite report storage implemented | Export/copy and retention policy remain |
| Live 12-scenario behavior gate | Not run on current HEAD | docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md |

### Resume protocol after interruption

1. Read docs/PROJECT_HANDOFF_2026-12-04.md first.
2. Confirm branch work/novelforge-output-contract-e1-e8, HEAD and PR #3 status from GitHub; never assume the saved SHA is still current.
3. Read the latest commit and CI run; if the branch advanced, update this matrix before coding.
4. Read docs/ADAPTER_MODULE_MAP.md before changing Adapter modules and docs/MODEL_PROVIDERS.md before changing Runtime transports.
5. Make changes only on the work branch. Do not merge, rebase, cherry-pick or modify main.
6. Run focused tests and CI. Record exact run IDs and commit SHA.
7. Keep local-only gates explicitly pending until evidence is supplied by an actual local run.
