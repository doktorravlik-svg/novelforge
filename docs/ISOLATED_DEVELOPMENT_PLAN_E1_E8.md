# NovelForge — Isolated Development Plan (E1–E8)

Status: planning baseline  
Target branch: `work/novelforge-output-contract-e1-e8`  
Base: current `main` at branch creation time  
Core: 2.2.4  
Adapter baseline: 0.1.10.0-rc1 / schema 0.1.9

## Repository isolation policy

- All implementation, tests, experiments, rewrites, and documentation for this work happen on this branch.
- Do not commit, cherry-pick, merge, rebase, or otherwise write to `main` during this work.
- Do not open a merge into `main` until E1–E8 are complete, the final audit passes, and the user explicitly authorizes integration.
- `main` is the protected reference baseline for comparison, not a development target.
- If the plan or implementation changes, update this document on this branch and retain a short decision log.
- Prefer small commits on this branch, but allow redesign/rewrite commits when justified. Never conceal a breaking redesign behind compatibility aliases without tests.

## Product invariants

1. Primary purpose: write stories, scenes, chapters, and novels.
2. Roleplay remains a supported but separate mode; Replay is secondary.
3. Core 2.2.4 owns narrative instructions and output semantics. Adapter validates, stores, retrieves, and orchestrates; it must not rewrite prose or become a prose-generation layer.
4. Local-first: no required cloud services, hosted embeddings, or multi-call LLM chain per scene.
5. Preserve raw model output, parsed service records, candidate manuscript text, and accepted manuscript as distinct artifacts.
6. Candidate creation never implicitly changes Canon, Events, INIT, summaries, or accepted manuscript pointers.
7. A prose-only response with no state change is valid when permitted by Core and the current mode/task.
8. No mandatory service block on every turn. Do not force EVENT or TRACKER_UPDATE when nothing changed.
9. RP does not receive manuscript hierarchy or drafts unless explicitly requested.
10. No silent repair of malformed service blocks.

## E0 — Baseline and isolation

- Create this branch from current `main`.
- Record base commit, Adapter/Core/schema versions, current CI status, and known limitations.
- Inventory current parser, validator, registry, orchestration transaction, candidate lifecycle, ST integration hooks, and behavioral runner.
- Do not modify main.

Exit criteria:
- Branch is confirmed independent from main.
- Baseline inventory and test commands are documented.
- Existing failures are recorded before changes.

## E1 — Strict raw Output Contract Validator

Design a dedicated validator that runs against the exact raw model response before Regex, sanitizers, display transforms, or persistence.

Validation layers:
1. Raw block discovery and delimiter/closure integrity.
2. Exact grammar and required/allowed fields for EVENT, TRACKER_UPDATE, INIT, SCENE, and SUMMARY variants supported by Core.
3. Types, enums, arrays, field paths, scope, certainty, status, chronology formats, and reference formats.
4. Cross-record constraints: duplicate/conflicting facts, event references, branch-local references, one-block rules, and required secret/knowledge metadata.
5. Prose/service separation without damaging prose.
6. Mode/task policy, including valid prose-only output.

Result contract:
- `valid`: raw response is compliant and may proceed.
- `valid_no_state_change`: prose is valid and no service mutation is required/permitted.
- `invalid`: structured diagnostics; no persistence.
- Preserve raw response and diagnostic offsets/snippets. Never silently normalize malformed records into valid records.

Use the Core 2.2.4 prompts and `novelforge_contract.schema.json` as normative inputs. Where prose prompts and machine schema disagree, record the conflict and resolve it explicitly; do not guess or weaken constraints.

Exit criteria:
- Unit tests for valid and invalid examples across every supported block family.
- Unknown/malformed service-like tags are detected rather than silently ignored.
- Schema and parser behavior are tested against the same fixtures.
- No mutation occurs during validation.

## E2 — Behavioral runner and diagnostics

- Replace the four-field inline test registry with the repository's real `novelforge_fields.registry.json`.
- Add fixture registries only for tests explicitly exercising missing/unknown field behavior.
- Capture per scenario: exact raw output, expected mode/task, parsed records, validator diagnostics, quarantine entries, persistence result, and final branch state.
- Separate syntax failures, schema/semantic failures, registry failures, test harness defects, and model behavior failures.
- Preserve the 12-case baseline and expand coverage; do not relabel failures as passes.
- Make reports deterministic and machine-readable (JSON) plus readable text summary.

Exit criteria:
- Each failed case has an attributable category and reproducible fixture.
- A checker failure cannot be reported as a model failure without evidence.
- Full test registry is used in behavioral scenarios.

## E3 — Atomic persistence and lifecycle safety

- Add a strict orchestration entry point that requires E1 validation success.
- Invalid response: no Events, Ledger, INIT, SUMMARY, Scene State, message revision, or candidate writes.
- Valid response: all permitted state changes commit in one transaction or none do.
- Keep legacy lenient behavior only if a real compatibility requirement exists; otherwise deprecate it explicitly and test callers.
- Validate branch version, source message/swipe/revision, idempotency, and provenance before commit.
- Verify rollback under injected failures at each persistence stage.
- Ensure quarantine/diagnostics are stored separately without accidentally advancing story state/version unless explicitly designed and tested.

Exit criteria:
- Transactional tests prove zero partial persistence on every invalid or failed commit path.
- Replays of identical source are idempotent; changed content at same source revision fails closed.
- Swipe/edit/delete behavior remains consistent.

## E4 — Generation-to-Candidate integration

- Add a narrow facade: build context, capture raw response, validate, create candidate, list candidates, review/reject/accept.
- Capture raw model response before SillyTavern Regex/sanitization/postprocessing.
- Candidate identity includes branch, target manuscript object, message, swipe, revision, raw hash, and expected state version.
- Idempotency key includes target object and source identity.
- Create candidate only after strict validation; preserve prose separately from service records.
- Candidate creation does not accept the draft or mutate Canon.
- Support freeform writing when no Project/Book/Chapter/Scene is selected.

Exit criteria:
- Integration tests prove raw capture point and stable source identifiers.
- Candidate creation and retry behavior are deterministic.
- No implicit Canon mutation or acceptance.

## E5 — Author workflow

- Support target selection for Project/Book/Chapter/Scene, with optional hierarchy.
- Show candidate prose, validation report, provenance, and version ancestry.
- Explicit review actions: accept, reject, request revision.
- Revision creates a child candidate; prior candidate remains immutable.
- Acceptance uses expected state version and is transactional.
- Keep candidate, accepted manuscript, and canon-extraction proposal distinct.
- No mandatory outline, beats, or hierarchy for freeform prose.

Exit criteria:
- Novel and Co-writer workflows pass end-to-end tests.
- Explicit acceptance is required and stale acceptance fails safely.
- RP remains isolated from manuscript hierarchy by default.

## E6 — SillyTavern 1.19.1 + KoboldCPP integration

- Verify actual extension interception points and raw response lifecycle.
- Verify message/swipe/revision identifiers through generation, edit, swipe, delete, and retry.
- Verify local KoboldCPP operation without cloud dependencies.
- Measure token budget/context overhead and ensure no unnecessary model calls.
- Test Novel, Co-writer, RP, and freeform modes separately.

Exit criteria:
- Reproducible integration run on the target stack.
- Captured evidence for raw output, identifiers, validation, and persistence.
- No claims of live compatibility based only on unit tests.

## E7 — Full regression and behavioral quality

Test layers:
- Unit: parser, schema validation, references, registry, state transitions.
- Integration: transactions, branches, provenance, candidates, lifecycle.
- Compatibility: Core/schema/registry/Adapter/shims.
- Behavioral: live KoboldCPP outputs and Output Contract.
- Narrative quality: continuity, causality, character voice, POV, scene progression, prose quality, long-context retention.

Required mode coverage:
- Novel (primary)
- Co-writer
- RP
- Freeform prose without manuscript hierarchy
- Replay as secondary compatibility coverage

Exit criteria:
- All required CI checks pass.
- Behavioral report has no unexplained failures.
- Narrative quality is assessed separately from service-block compliance.
- Known limitations are explicit and accepted; no hidden failures.

## E8 — Final audit and integration readiness

- Review all diffs against the frozen main baseline.
- Check migrations, rollback, branch isolation, data integrity, compatibility aliases, security, performance, and documentation.
- Verify no cloud requirement or unnecessary LLM-call chain was introduced.
- Produce a final report: implemented, tested, live-verified, not verified, known limitations.
- Prepare a proposed integration plan only.

Exit criteria:
- Full audit passes.
- User reviews the final report.
- No merge or main update without explicit user approval.

## Decision log

- 2026-12-04: Development isolated on `work/novelforge-output-contract-e1-e8`; main is frozen for this work.
- 2026-12-04: E1 validator must use Core 2.2.4 semantics and machine schema together; prose-only valid turns remain supported.
- 2026-12-04: The prior 0/12 behavioral result is considered unclassified until the real Registry is used and per-case diagnostics are available.
