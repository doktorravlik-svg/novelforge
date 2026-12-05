# NovelForge UI state inventory and extraction boundary

Date: 2026-12-04  
Branch: `work/novelforge-output-contract-e1-e8`  
Inspected entry: `novelforge_runtime/web/app.js` (blob `5e01498ee07877d5f534cafe9c02ae87e787ec43`)

## Purpose

This document is the required boundary audit before extracting shared UI state. It is intentionally an inventory and migration contract, not a claim that the state module has already been implemented. The current app is a native ES module and must remain build-free, self-hosted and compatible with the self-only CSP.

## State inventory

| Domain | Current identifiers | Ownership / consumers | Cross-domain dependencies |
|---|---|---|---|
| Navigation context | `branch`, `documentUid`, `targetType`, `targetUid`, `details` | Branch/document/scene selection; hierarchy, details, timeline, reports, generation | Candidate/editor selection, continuity index, Agent Role cancellation, pipeline context, session restore |
| Candidate/editor | `drafts`, `selected` | Candidate list, editor buffer load/save, revision source, diff selectors | Agent source Candidate, pipeline Writer output, generation and branch/target reset |
| Generation request | `activeRequestUid` | Generate and cancel controls | Must remain associated with the branch/target snapshot captured when request starts |
| Agent Role request | `activeRoleRequestUid`, `currentAgentRequestUid`, `currentAgentReport` (where assigned) | Agent Role polling, cancellation, ephemeral report save/export | Navigation cancellation; report source Candidate; branch-scoped report history |
| Pipeline | `activePipelineRequestUid`, `pipelineCancelRequested` | Sequential pipeline step runner, cancellation UI | Captured branch/target, Candidate UID hand-off, Agent Role request lifecycle |
| Mentions | `mentionItems`, `mentionActiveIndex`, `mentionTarget`, `mentionStart`, `mentionEnd` | Mention index and popup keyboard/mouse interaction | Index is branch-scoped; target is a live DOM element and must not be persisted |
| Command palette | `commandItems`, `commandIndex` | Searchable command palette and keyboard navigation | Commands close over current navigation and view actions; command list is rebuilt from loaded hierarchy |
| Writing view | `writingView` | Editor / Diff / Chapter Timeline tabs | Depends on `targetType`, `targetUid`, `details`; persisted as a UI preference |
| Inspector and pane layout | `inspectorTab`, `navWidth`, `inspectorWidth` | Inspector tabs, CSS Grid sizing, resize handles | DOM/CSS layout; persisted as UI preferences |
| Restored session | `restoredSession` | Startup restore of branch and target | Must validate branch existence and target type/UID before selecting; never restore in-flight requests |
| UI preference storage | `uiKey`, `saveUIPrefs()`, `loadUIPrefs()` | localStorage key `novelforge.ui.v1` | Reads/writes workspace classes, theme, tab, widths, branch/target and writing view |

## Important non-state values

Do not put these into a generic state module merely because they are mutable:

- API response/local working values such as `job`, `result`, `draft`, `report`, `items`, `steps`, `findings`, `timeline`, `continuity`, `prompt`, `source`, `candidateUid`, `plannerReport`, and loop counters.
- DOM nodes and transient interaction handles such as the mention target element, pointer-drag flags, and event objects.
- Domain data caches such as the current `drafts` list and mention index should remain owned by their feature domains; only their current selection/request context belongs in shared session state.
- API request payloads and provider/model configuration. They are not UI preferences and must not be persisted in localStorage.

## Required invariants

1. Branch and target form one navigation context. Any async result that can update visible UI must be checked against the context captured when the request started.
2. A branch change clears target, Candidate selection, mention suggestions, transient report UI and branch-scoped lists before loading the new branch.
3. A target change clears target-specific Candidate/editor/details state and cancels or detaches prior Agent Role output as currently implemented.
4. Navigation cancellation must keep its existing explicit server cancellation calls; a state extraction must not turn cancellation into a local flag only.
5. Pipeline cancellation state and the active pipeline request UID are one lifecycle, but the server job remains authoritative for terminal status.
6. Generation and Agent Role request IDs are transient. Never serialize them to `localStorage`.
7. Session persistence stores only UI/navigation preferences: collapsed panes, Zen mode, theme, Inspector tab, pane widths, branch UID, target type/UID and writing view.
8. Session restore must remain guarded by the live branch list and existing target-selection flow.
9. Mention target DOM reference, cursor range and active menu index are ephemeral; clear them on branch reload and never persist them.
10. Command items contain closures over current application functions; keep command-palette behavior in its feature module rather than serializing command definitions as state.

## Extraction decision

Use a small `modules/state.js` with a plain exported state object and narrowly scoped preference/session helpers. Do not use a framework, proxy, observable store, browser global, or new dependency.

The first implementation slice should move only:
- the shared navigation/session selection fields;
- the transient request lifecycle identifiers/flags;
- UI preference values and restored-session snapshot.

Feature-owned collections and interaction state (`drafts`, mention DOM target/range, command item closures, pipeline step result objects) should move with their respective Navigator, Mention, Command Palette or Agent modules, not into a catch-all state module.

Because ES module imports are read-only bindings, callers must mutate properties on the exported state object (or use explicit setter functions); do not attempt to import mutable scalar bindings. Avoid a mechanical global identifier rewrite: update the limited state references deliberately and keep the behavior diff reviewable.

## Migration order

1. Add `modules/state.js` and export the typed-by-convention initial state shape.
2. Move session preference read/write and layout preference values as one isolated change.
3. Move navigation/request context fields only after the preference slice passes syntax and behavior tests.
4. Keep API workflows, navigation functions, editor behavior, Agent Role polling and Pipeline Runner in `app.js` until their own module slices.
5. Add tests for defaults, preference normalization, invalid JSON, allowed theme/view/tab values, width bounds, and exclusion of request IDs / DOM references from serialized preferences.
6. Add `/modules/state.js` to the explicit Python static allowlist; do not expose the directory.
7. Run Node syntax checks for every module, Python static asset/MIME/CSP tests, and both GitHub CI workflows. Real browser and KoboldCPP checks remain a separate local gate.

## Current status

- [x] Existing source and tests inspected.
- [x] State domains and cross-domain dependencies inventoried.
- [x] Persistence and cancellation invariants documented.
- [x] Implement `modules/state.js` and migrate preference/session handling (Inspector tab, pane widths, writing view, restored-session snapshot; preference normalization/read/write).
- [ ] Migrate navigation/request state (separate follow-up slice).
- [ ] Extract feature modules in later slices.

The inventory itself was documentation-only. A later focused implementation slice added `modules/state.js` and moved workspace preference/session handling; navigation/request and feature-owned state remain in `app.js` pending separate migration.


## Navigation and request lifecycle migration — 2026-12-04

Implemented in `modules/state.js`:

- Shared state now owns branch UID, document UID, target type/UID, loaded details, generation request UID, Agent Role request UID, ephemeral report request UID, Pipeline request UID and cancellation flag.
- `app.js` no longer declares those as independent mutable scalar variables; feature-owned `drafts` and `selected` remain local for the later Editor slice.
- Added pure `captureNavigationContext` / `isNavigationContextCurrent` helpers. Draft, detail and timeline loaders reject late responses after branch/target changes; hierarchy/documents/mention index/report history use branch snapshots.
- Navigation cancellation now also sends the explicit server cancellation request for active generation, in addition to Agent Role/Pipeline cancellation.
- Generation cleanup is request-UID guarded, so an old response cannot clear a newer request or leave controls disabled after navigation.
- Pipeline steps check the captured branch/target context before and after execution; output from a previous context is discarded.
- New branch/document creation now routes through the same navigation lifecycle as manual selection.

Tests were extended for centralized state defaults, context snapshot matching, non-persistence of transient request IDs, navigation cancellation and pipeline stale-context handling.

Remaining: browser/KoboldCPP runtime checks are still a separate local gate. CI status must be confirmed for the final implementation head before marking this slice verified.


## Verification note — 2026-12-04

The first CI run after the migration found a JavaScript syntax error in the new stale-mention-index catch guard (missing closing brace). The source was corrected immediately and the test assertion was extended. The corrected app has balanced block braces by source scan, but the GitHub Actions result for the corrected final source has not yet been returned. Treat this slice as **implemented, CI recheck pending**, not verified.


## Navigator module extraction — 2026-12-04

Added `novelforge_runtime/web/modules/navigator.js` as a native ES module. It now owns branch list loading, hierarchy rendering/creation, branch-scoped document loading, Chapter/Scene selection, Freeform document selection and target rendering. Dependencies are injected by `createNavigator(...)`; it does not create a global or introduce a framework.

The app composition root retains the cross-feature branch transition (`selectBranch`) because it resets Candidate/editor, Agent and Inspector state. Navigator target changes call an injected Candidate-selection reset so a prior Candidate cannot remain selected across targets. The module is served through an explicit static allowlist and included in Node syntax and HTTP MIME tests.

Navigator extraction is a first feature boundary, not a full app.js completion. Mention handling, Editor/Candidate operations, Agent Roles/Pipelines and Inspector rendering remain separate future slices.


## Editor/Candidate module extraction — 2026-12-04

Added `modules/editor.js` with private `drafts` and `selected` state. Moved Candidate list loading/rendering, Candidate select/review/accept/reject actions, manual Candidate save, and both Diff display modes into `createEditor(deps)`. The app now asks the Editor module for the selected Candidate UID when extracting Canon Proposals and resets the Editor-owned state on branch changes.

This preserves the ownership boundary: navigation state remains in `state.js`; Candidate/editor state belongs to `editor.js`. The Editor module receives API, DOM helpers, state/context guards, word-count update and Diff implementation through dependency injection. It is self-hosted and uses no bundler or third-party UI framework.


## Agent Roles/Pipelines module extraction — 2026-12-04

Added `modules/agents.js` with Agent Role execution, Pipeline orchestration, progress/cancellation UI, report history, saved report comparison, copy/export and explicit report persistence. It owns the Agent feature event bindings and uses the shared request lifecycle state plus navigation context guards. Branch/target changes remain coordinated by the app root, which performs the existing server cancellation calls.

The module also rejects stale Agent report/history responses after a branch switch and prevents old Agent/Pipeline results from being displayed in a new navigation context. Existing continuity Location Timeline, Event Links and Impact Analysis handlers remain in `app.js`; they were explicitly preserved during extraction.

GitHub Actions run [#1314](https://github.com/doktorravlik-svg/novelforge/actions/runs/47379916700) passed, including standalone UI syntax/API, full regression suite, compatibility checker and contract smoke check.
