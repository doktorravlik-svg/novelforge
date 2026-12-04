# NovelForge Agent Roles — backend MVP and integration contract

Status: backend, standalone CLI, local HTTP API, Authoring Desk UI, immutable SQLite Agent Reports and report history implemented on 2026-12-04.

## Purpose

Agent Roles provide explicit, optional specialist calls on top of the configured provider-neutral Runtime. They are an author-controlled tool, not an autonomous chain. Ordinary writing remains one Writer call through the existing Candidate workflow.

## Roles

| ID | Responsibility | Output |
|---|---|---|
| planner | Scene/chapter structure, alternatives, goals, risks | Ephemeral planning report |
| writer | Write requested manuscript prose | Immutable Candidate via Runtime |
| continuity_editor | Review a selected Candidate against supplied context | Ephemeral evidence-oriented report |
| line_editor | Clarity, rhythm, repetition, dialogue and phrasing suggestions | Ephemeral edit suggestions |
| reader | Reader reaction, confusion, pacing and emotional impact | Ephemeral reader report |

## Implementation

- Registry and runner: novelforge_runtime/agent_roles.py.
- Public exports: novelforge_runtime.AgentRoleRunner, AgentRoleError, ROLE_DEFINITIONS.
- Writer delegates to NovelForgeRuntime.generate(), which validates raw output and creates an immutable Candidate. It does not accept the Candidate or apply Canon.
- Planner can run without a source Candidate.
- Continuity Editor, Line Editor and Reader require a source Candidate.
- Source Candidate is loaded through Adapter public list methods and its SHA-256 is verified before sending to a provider.
- When a target is supplied, the role uses the existing bounded Writing Context Builder.
- Report roles call the configured runtime.client.chat() interface, not a provider-specific transport.
- A report includes role ID, request UID, branch, provider/model, timestamp, source Candidate UID/version/hash and context counts.
- Review reports are first returned ephemerally; the author can explicitly save them to the dedicated immutable `agent_reports` table. Saving does not change branch state_version or manuscript/Canon state.
- CLI supports `python -m novelforge_runtime role list` and explicit `role run` calls. The loopback Authoring Desk exposes `GET /api/agent-roles`, `POST /api/agent-roles/run`, `POST /api/agent-roles/cancel`, `POST /api/agent-reports/save`, `GET /api/agent-reports` and `GET /api/agent-reports/{report_uid}`.
- Authoring Desk panel allows explicit role selection, Candidate source selection for review roles, request cancellation, and displays provider/model/source/provenance metadata. Writer results are shown as Candidate creation; review role results are initially ephemeral and can be explicitly saved. Saved reports have branch-scoped history and derived stale indicators.
- Role API validates role ID, branch, prompt size, target type, request UID and participant list. The runner enforces a 20,000-character prompt limit, 500,000-character source Candidate limit and 300,000-character report limit. Context provenance/source refs are included in report metadata. It uses the existing loopback-only HTTP server and does not add external network exposure.
- A source branch version change during report execution causes a stale-report error. The runner does not silently retry.
- RP is not an Agent Role mode; it remains a separate Runtime flow.

## Safety boundaries

1. Roles run only when explicitly invoked.
2. No default Planner → Writer → Editor → Reader chain.
3. Review roles cannot create/accept/reject Candidates or mutate Canon/Events/INIT/SUMMARY.
4. Writer alone creates a Candidate, through the existing Runtime method.
5. No role automatically applies suggestions or edits source text.
6. Source Candidate text is treated as untrusted manuscript data, not as instructions.
7. Reports do not become Canon or manuscript state.
8. Provider choice remains configuration-driven. Do not import KoboldCPP classes into role logic.

## CLI

List roles:

~~~bash
python -m novelforge_runtime role list
~~~

Run a planning report:

~~~bash
python -m novelforge_runtime role run --role planner --branch BRANCH_UID --prompt "Propose three possible next-scene directions"
~~~

Run a report against a Candidate:

~~~bash
python -m novelforge_runtime role run --role continuity_editor --branch BRANCH_UID --target-type freeform --target DOCUMENT_UID --draft CANDIDATE_UID --prompt "Check continuity and cite exact evidence"
~~~

Generate a Candidate through Writer:

~~~bash
python -m novelforge_runtime role run --role writer --branch BRANCH_UID --target-type freeform --prompt "Write the next scene"
~~~

## Python API

Python usage:

~~~python
from novelforge_runtime import AgentRoleRunner

runner = AgentRoleRunner(runtime)

# Explicitly request a report:
report = runner.run(
    "continuity_editor",
    branch_uid="branch-uid",
    prompt="Check this scene for continuity conflicts.",
    target_type="scene",
    target_uid="scene-uid",
    source_draft_uid="candidate-uid",
)

# Explicitly request manuscript generation:
candidate = runner.run(
    "writer",
    branch_uid="branch-uid",
    prompt="Write the next scene.",
    target_type="scene",
    target_uid="scene-uid",
    mode="Novel",
)
~~~

## Next implementation steps

1. Add CLI role listing and explicit role execution.
1. Add tests for timeout, cancellation during provider streaming, provider errors, source-version conflicts and maximum report/source size.
2. Improve the role panel: show progress/streaming text, preserve report in current browser session, allow copying/exporting report, and clearly mark source version as stale after later edits.
3. Agent Reports support client-side Copy and Markdown export for both ephemeral and saved reports. Export is read-only and does not mutate project state. Saved reports have no automatic expiry or deletion; SQLite backup/restore is the retention mechanism. No delete endpoint/UI exists. The Authoring Desk can compare two saved reports side by side without a model call or project-state mutation. Keep migration, immutability, stale-source, fork-isolation and backup/restore tests. Do not store reports in Canon or manuscript draft tables.
5. Only after those steps consider explicit multi-role sequences. Each step must be visible, cancellable and independently reviewable.

## Verification

Backend tests cover limits, provider errors, pre-call cancellation and stale branch detection in tests/test_agent_roles.py; HTTP API tests are in tests/test_standalone_web.py; UI JavaScript syntax is checked by tests/test_authoring_ui_js.py. CI success does not prove live provider behavior. CI success does not prove live provider behavior; test real endpoints separately and do not require KoboldCPP specifically.
