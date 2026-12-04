# Standalone KoboldCPP Runtime — Implementation Plan

Status: initial Runtime foundation implemented; live KoboldCPP verification and hardening remain.
Target branch: `work/novelforge-output-contract-e1-e8`
Core: 2.2.4 · Adapter: 0.1.11.0-rc1 · Schema: 0.1.10

## 1. Goal

Run NovelForge directly against a local KoboldCPP server without requiring SillyTavern. SillyTavern remains an optional client/integration. Both clients must use the same Core semantics, modular Adapter API, Registry, SQLite schema, Output Contract validator and Candidate lifecycle.

Primary use is Novel / Co-writer manuscript generation. RP is a separate supported mode. Replay remains secondary.

## 2. Runtime architecture

```text
CLI / future local UI / SillyTavern
               |
        Runtime Facade
               |
     Core Prompt Assembler
               |
      Context Orchestrator
               |
  KoboldCPP OpenAI-Compatible Client
               |
       local KoboldCPP API
               |
      raw model response
               |
    Strict Output Contract
               |
       Adapter API
       /          \
Candidate flow   RP state flow
       \          /
       local SQLite
```

Runtime must not duplicate Adapter business rules and must not import SillyTavern modules.

## 3. Proposed package

- `novelforge_runtime/__init__.py` — public Runtime API.
- `config.py` — local endpoint, model, timeouts, generation profile, DB and Registry paths.
- `koboldcpp_client.py` — OpenAI-compatible Chat Completions client, non-streaming and SSE streaming.
- `core_prompt.py` — reads Core JSON, follows prompt_order, selects exactly one mode and preserves enabled-module semantics.
- `context.py` — asks Adapter for L1-L5 and optional manuscript context; does not write memory itself.
- `runtime.py` — one-call orchestration: context → prompt → model → untouched raw response → validation → Candidate or RP state flow.
- `cli.py` / `__main__.py` — local commands.
- `web.py` + `web/index.html` — loopback-only standalone Authoring UI/API; UI calls Adapter/Runtime methods and never writes SQLite directly.
- `profiles/*.json` — configurable local generation presets; no model-specific parameters are sent unless configured.

## 4. Runtime workflows

### Novel / Co-writer / Universal

1. Load Core, Registry, project/branch and selected target.
2. Build context once through Adapter; keep ACL and context budget enforcement.
3. Send one Chat Completions request to KoboldCPP.
4. Capture the untouched raw response, including streamed chunks when streaming is enabled.
5. Validate the raw response before any sanitizing, regex or transformation.
6. On valid output, create an immutable Candidate with source hash, model/profile metadata, Core/Adapter/validator versions and provenance.
7. Do not implicitly persist proposed Canon/Events/INIT/SUMMARY/Scene State.
8. Review, revise as a child Candidate, reject or explicitly accept.

### RP

1. Build only RP-appropriate L1-L5 context; do not inject manuscript hierarchy by default.
2. Generate once through KoboldCPP.
3. Strictly validate the raw output.
4. Persist RP state only through the explicit strict state workflow.
5. Never create manuscript Candidates unless the user deliberately selects a writing workflow.

### Freeform

Freeform is the default standalone writing target. A user can write without first creating a Project, Book, Chapter or Scene.

## 5. KoboldCPP client requirements

- Default local URL: `http://127.0.0.1:5001/v1`, configurable.
- Use `/chat/completions`; do not assume the model name or all optional generation parameters are accepted.
- Support both `stream=false` and `stream=true` (SSE delta accumulation).
- Preserve raw content exactly as returned; no cleanup before validation and provenance capture.
- Explicit connect/read timeout, useful error classes, cancellation and bounded retries.
- Do not automatically retry a generation after a response may have been produced; prevent duplicate Candidates using source/request identity.
- No mandatory cloud API, hosted embeddings, external database or additional LLM calls.
- One model request per generation task by default.

## 6. Local persistence and interoperability

- Reuse the existing SQLite schema and Adapter API.
- Make DB path configurable. Standalone mode may use its own DB or an explicitly selected DB already used by the ST plugin.
- SQLite WAL, busy timeout, transactions and optimistic state_version checks remain authoritative.
- Never write SQLite tables directly from Runtime or CLI.
- If ST and standalone mode share a DB, both must use Adapter APIs and state-version checks. Avoid simultaneous generation against the same branch; concurrent writes must fail safely rather than overwrite.
- Keep Core and Registry files local and version-checked.

## 7. CLI milestones

Initial command surface:

- `python -m novelforge_runtime health` — check local KoboldCPP, Core, Registry, Adapter and DB.
- `python -m novelforge_runtime init` — create/select a local story and branch.
- `python -m novelforge_runtime generate` — generate a Freeform, Chapter or Scene Candidate.
- `python -m novelforge_runtime drafts` — list Candidates.
- `python -m novelforge_runtime review` / `reject` / `accept` — explicit Candidate lifecycle.
- `python -m novelforge_runtime rp` — dedicated RP turn without manuscript Candidate creation.

A Freeform-first local Authoring UI/API is implemented on top of the existing Adapter and Runtime. The shared Project/Series/Book/Arc/Chapter/Scene hierarchy is now exposed through a public Adapter API and the UI can create hierarchy nodes and target Chapter/Scene Candidates. Chapter/Scene editor, metadata and outline editing, Scene Notes/Beats, read-only Candidate comparison, Context Pack Inspector and deterministic integrity audit are now implemented in the local UI/API. Canon proposal review, semantic continuity review, backup/restore and live KoboldCPP behavioral verification remain follow-up milestones.

## 8. Test and release gates

1. Unit tests for config, Core prompt ordering, request payload, SSE parser, error handling, raw-response fidelity and standalone UI/API routes.
2. Mock OpenAI-compatible server tests for both streaming and non-streaming.
3. Adapter integration tests proving invalid output creates zero writes and valid Candidate creation does not mutate Canon.
4. RP tests proving state persistence is separate from manuscript drafts.
5. Local KoboldCPP smoke test against the configured Gemma 4 model.
6. Long-form tests for 2,500–5,000-token scenes, context recovery, continuity and prose quality.
7. Verify standalone and ST use the same Adapter behavior and schema.
8. No production-ready claim until live KoboldCPP and end-to-end workflow tests pass.

## Current implementation status

- Implemented: local OpenAI-compatible client, non-streaming Chat Completions, SSE streaming accumulation, HTTP/connection errors, Core prompt assembler, Runtime orchestration, Freeform and existing Scene/Chapter Candidate routing, RP state flow, local CLI and quick-start guide.
- Implemented: raw model response is passed to strict Adapter validation without sanitization; Candidate metadata records model, generation profile, endpoint, streaming mode and capture fidelity.
- Implemented in the isolated follow-up: Freeform/Scene/Chapter revision generation can explicitly select a source Candidate; the Adapter injects that draft through the bounded revision context and the new Candidate is linked to its parent. The CLI can list, review, reject and accept all three target types. `edit --content-file` creates a new immutable manual-revision Candidate linked to its parent; it never overwrites the original. Co-writer mode is normalized to the Adapter's `co_writer` context token.
- Automated: mock client, SSE accumulation, Core mode selection, generated and manual Candidate revision routing, RP separation and full Adapter regression are covered by CI.
- Not yet verified: live KoboldCPP connection, actual Gemma 4 request parameter compatibility, live streaming, 2,500–5,000-token scene generation, long-context recovery and prose quality.
- Implemented in the hierarchy follow-up: public Adapter API for Project/Series/Book/Arc/Chapter/Scene listing and creation; local UI tree navigation; Scene/Chapter Candidate generation, revision, review, reject and accept routes.
- Implemented: Chapter/Scene editor metadata, outline, Scene Notes/Beats, read-only Candidate comparison, Context Pack preview and deterministic structural/Candidate integrity audit.
- Not yet implemented: explicit Canon proposal storage/review, semantic continuity analysis, configuration/profile files, backup/restore commands and live KoboldCPP behavioral verification.

## 9. Implementation order

- K1: stabilize modular Adapter public API and compatibility tests.
- K2: implement KoboldCPP client and Core prompt assembler.
- K3: implement Runtime orchestration and Candidate flow.
- K4: add CLI, config, health checks and RP mode.
- K5: run mock-server, regression and live KoboldCPP gates.
- K6: document install/start/backup/recovery and propose a standalone release.

## 10. Non-goals

- Reimplementing the Adapter or memory system.
- Making SillyTavern a dependency.
- Requiring cloud APIs, embeddings or hosted services.
- Adding multiple hidden model calls per scene.
- Auto-accepting manuscript drafts or silently committing Canon proposals.
- Making Replay the primary product.
