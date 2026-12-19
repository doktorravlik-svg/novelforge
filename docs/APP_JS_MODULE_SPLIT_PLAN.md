# Standalone Authoring Desk — app.js native ES module split plan

**Date:** 2026-12-04  
**Branch:** `work/novelforge-output-contract-e1-e8`  
**Current UI entry:** `novelforge_runtime/web/app.js`  
**Observed source:** 68,560 characters, 241 lines, 49 named functions; still a single application entry script.  
**Constraint:** no bundler, no CDN, no Node.js runtime requirement for users, no weakening of CSP.

## 1. Why split now

The UI Foundation and API audit are implemented. Before adding more Phase B–G behavior or adopting any component library, split the existing application script into small browser-native ES modules. This is a maintainability refactor only: preserve all current DOM IDs, routes, payloads, interaction semantics, and state transitions.

Do not combine this refactor with a visual redesign, framework migration, or new Adapter/API behavior.

## 2. Current function inventory and target ownership

| Target module | Current functions / responsibilities |
|---|---|
| `api.js` | `api()`; common HTTP/error wrapper. Keep transport-only: no DOM rendering or business workflow. |
| `dom.js` | `$()`, `esc()`, `status()`, `findingCards()`, `canonRecordMarkup()`, shared safe DOM/format helpers. |
| `state.js` | One explicit shared state object: branch/document/target, Candidate selection, details, active generation/Agent Role/pipeline request IDs, mention state, writing view, command palette state, Inspector tab, pane widths and restored session. No DOM access and no persistence side effects. |
| `navigator.js` | `loadBranches()`, `loadHierarchy()`, `addHierarchy()`, hierarchy selection rendering, `loadDocuments()`, `selectDocument()`, mention lookup/index UI. Branch/target orchestration remains in app.js to avoid cross-domain circular imports. |
| `editor.js` | `updateEditorWordCount()`, `renderTarget()`, `loadDrafts()`, `draftAction()`, `renderCandidateDiff()`, Candidate selectors and editor-buffer behavior. Generation/cancel UI wiring may stay in the composition root during the first pass. |
| `inspector.js` | `loadDetails()`, `saveWriting()`, continuity form markup/validation/collection, `loadCanonProposals()`, `canonAction()`, `loadChapterBoard()`, `loadTimeline()` where those functions render Inspector/Checks. |
| `continuity.js` | `loadContinuityIndex()`, structured continuity declaration helpers, Character Location Timeline, Event Link Timeline and Impact/Stale rendering. Keep all claims tied to declared metadata and source references. |
| `agents.js` | Agent report list/open/compare/copy/export; role controls; `runAgentRole()`; `runPipelineStep()`; `runPipeline()`; cancellation and progress display. Preserve explicit execution, branch/target guards and Candidate/Canon non-mutation rules. |
| `workspace.js` | Command palette, Editor/Diff/Chapter Timeline view switching, Inspector tab state, pane resizing, Zen/theme and local view preferences, workspace provider status. |
| `app.js` | Composition root only: imports modules, initializes the UI, binds cross-domain navigation, performs branch/target transition orchestration, restores session, and starts initial health/status loading. |

This is a responsibility map, not a blind copy/paste list. Some functions currently combine API requests, rendering and state mutation; split those responsibilities only where it is low-risk. Keep a function in the composition root if moving it would introduce circular imports.

## 3. Shared state design

Use a single explicit object exported from `state.js`, for example `export const state = { ... }`. Domain modules import this object and mutate only their owned fields through documented methods where practical.

Initial state groups:

- `navigation`: branchUid, documentUid, targetType, targetUid.
- `editor`: drafts, selectedCandidateUid, details, writingView.
- `requests`: activeGenerationUid, activeRoleUid, currentRoleUid, activePipelineUid, pipelineCancelRequested.
- `mentions`: items, activeIndex, targetElement, start, end.
- `workspace`: inspectorTab, navWidth, inspectorWidth, restoredSession.
- `commands`: items, activeIndex.

Do not export many mutable top-level `let` bindings: imported ES module bindings are read-only to consumers. Avoid `window.*` globals and a generic global event bus.

Cross-domain calls should be explicit callbacks passed by app.js or narrow exported functions. Do not let navigator import agents while agents import navigator.

## 4. Server and CSP changes

- Change the existing script tag to `<script type="module" src="/app.js"></script>`.
- Use relative same-origin imports between modules.
- Add every new module path to the Python `_STATIC_FILES` allowlist with the correct JavaScript MIME type.
- Do not expose the whole `web/` directory or add wildcard static serving.
- Keep the current self-only CSP. Do not add CDN origins, `unsafe-inline`, or `unsafe-eval`.
- Verify all module imports resolve from the served paths, not just from filesystem paths.

## 5. Safe migration sequence

### Slice 0 — inventory and baseline
- Record all current DOM IDs and event bindings.
- Record all API routes/payload keys used by the UI.
- Run current UI syntax/API tests and capture baseline.
- Keep current `app.js` intact until the first extracted module is verified.

### Slice 1 — pure helpers and API
- Extract `api.js` and `dom.js`.
- Keep `app.js` as a classic entry temporarily if needed, or move the entire entry to module mode only when imports are ready.
- Add Node syntax/import smoke checks.

### Slice 2 — state and workspace
- Introduce explicit state object.
- Move pane/theme/session/Inspector/command-palette behavior.
- Verify session restore and branch/target selection behavior.

### Slice 3 — domain modules
- Move navigator and editor.
- Move continuity and inspector.
- Move Agent Roles/reports last because they have the most cross-domain request and cancellation state.

### Slice 4 — remove legacy monolith
- Reduce `app.js` to imports + initialization + transition orchestration.
- Delete duplicate old implementations only after import graph and regression checks pass.

Each slice must be independently reviewable and reversible. Do not extract all functions in one large rewrite.

## 6. Required regression checks

1. Existing 117+ DOM IDs remain present; no panel becomes unreachable.
2. All current UI event bindings are registered exactly once.
3. Branch/target switch clears target-scoped UI and requests cancellation of old-context Agent Roles.
4. Late responses cannot render into a new branch/target.
5. Candidate generation, manual child revision, review/reject/accept and diff remain unchanged.
6. Canon Proposal approve and apply remain separate explicit actions.
7. Agent Role run/cancel, progress, pipeline Candidate handoff and report save/export remain unchanged.
8. Structured continuity, timelines, event links and Impact/Stale remain evidence-backed and branch-scoped.
9. Static allowlist rejects unknown assets; every module has the correct MIME type.
10. Browser CSP remains unchanged and there are no inline scripts/styles, eval-like calls, CDN requests or new external dependencies.
11. Python web/API tests, Node syntax checks for every module, full CI, compatibility and contract smoke checks pass.

## 7. Explicit non-goals

- No React, Vue, Svelte, Alpine, Lit, Tailwind, Bootstrap or Web Awesome migration in this refactor.
- No component library is required to split the JavaScript.
- No Adapter schema or API changes.
- No localStorage persistence of manuscript content, Candidate text, Agent reports or Canon.
- No new auto-accept, auto-apply, or hidden Agent Role orchestration.
- No changes to the loopback-only server boundary.

## 8. Next execution step

Start with Slice 0 and Slice 1 only. Extract the HTTP helper and pure DOM helpers, add focused tests, and verify the browser module entry and strict static allowlist. Do not begin the larger domain extraction until that slice passes CI.


## 9. Library audit decision (2026-12-04)

See `docs/UI_LIBRARIES_AND_NOVEL_PROJECTS_AUDIT_2026-12-04.md` for the full comparison.

The module split must remain framework-free. Do not introduce ArrowJS, Kasper.js, Dagger.js, Qite.js, Web Awesome, or another reactive state system as part of this refactor. The existing custom command palette, branch-scoped mention index, CSS Grid pane resize and state transitions remain the baseline.

Potential later additions, each in its own isolated change:
- Marked + DOMPurify: Markdown preview only, always sanitize parsed output; add hostile HTML/XSS tests before exposing the renderer.
- Fuse.js: fuzzy ranking for local command/navigator search only; never use fuzzy matches as Canon identity or continuity evidence.
- Tom Select: only for large multi-value selectors after a native select is shown to be insufficient.
- Hotkeys.js: only if shortcut management grows materially; preserve editor/input scopes and OS/browser shortcuts.
- floatype.js or textarea-caret: only to solve a reproduced caret-positioning issue in the existing @mention menu. Do not add both by default.
- Web Awesome Core: isolated disposable prototype only; no production adoption until real-browser CSP, focus, theme, asset and keyboard gates pass.
- Split Grid: fallback only if the current CSS Grid resize implementation becomes hard to maintain. Do not replace the current splitter with Split.js (float/flex-oriented).

No new UI library is required to split app.js. Keep third-party assets out of the initial extraction slices.


## 10. Execution checkpoint — first native module slice complete

**Verified code HEAD:** `6e307c3a4c763b58b27df1908123ba250ae9ba81`

- Extracted the HTTP helper into `web/modules/api.js` as `export async function api(...)`.
- `app.js` now uses a native `type="module"` entry and imports the API helper plus `diff.js`.
- The Python static allowlist explicitly serves `/modules/api.js`; no directory-wide static exposure was added.
- The existing self-only CSP is unchanged.
- Updated the standalone web asset test and the Node syntax test to validate each module separately.
- Both GitHub Actions checks passed:
  - Push: [47372915099](https://github.com/doktorravlik-svg/novelforge/actions/runs/47372915099)
  - PR: [47372906786](https://github.com/doktorravlik-svg/novelforge/actions/runs/47372906786)

This slice changes only the transport helper boundary and script loading mode. The remaining application logic is still in `app.js`. No third-party UI dependency has been added.

**Next slice:** extract pure DOM helpers (`$`, `esc`, status/finding/Canon markup helpers) into a small `dom.js`, update the static allowlist and module syntax tests, then re-run both CI workflows. Do not extract shared state or workflow functions in the same commit.


## 11. Execution checkpoint — pure DOM helper slice complete

**Verified code HEAD:** `c56d15c631648960c703ceb8de7cd78235bca8dc`

- Extracted `$`, `esc`, `status`, `findingTone`, `findingCards` and `canonRecordMarkup` into `web/modules/dom.js`.
- `app.js` imports these helpers from the new module.
- Added the explicit `/modules/dom.js` static allowlist entry.
- Updated static-asset and UI behavior tests to include the imported module and syntax-check each module independently.
- The self-only CSP and the no-build/no-CDN constraints remain unchanged.
- Both CI checks passed:
  - Push: [47373247009](https://github.com/doktorravlik-svg/novelforge/actions/runs/47373247009)
  - PR: [47373237168](https://github.com/doktorravlik-svg/novelforge/actions/runs/47373237168)

The app entry remains mostly a monolith. This slice deliberately moved only pure DOM/formatting helpers; it did not move shared state, API workflow orchestration, Agent Roles or editor behavior.

**Next slice:** map and extract UI state/session preferences separately from domain behavior. Before moving state, document all fields and cross-domain dependencies; do not mix state migration with navigator/editor extraction.


## 12. State inventory checkpoint — 2026-12-04

Before implementing `state.js`, the current `app.js` state domains and their cross-domain dependencies were recorded in [`UI_STATE_INVENTORY_2026-12-04.md`](UI_STATE_INVENTORY_2026-12-04.md).

Key boundary decisions:
- Shared navigation/request context and UI preferences belong in the explicit state object.
- Feature-owned collections (draft lists, mention index, command closures and pipeline step results) should move with their feature modules rather than becoming a catch-all store.
- DOM references, cursor ranges, event objects and in-flight request IDs are transient and must never be serialized.
- Branch/target guards and explicit server-side cancellation remain authoritative.
- Use object-property mutation on the exported state object; imported scalar bindings are read-only.
- Do not perform a mechanical identifier replacement across `app.js`.

The inventory is complete; runtime state extraction has **not** yet been implemented. Next code slice: move UI preference/session normalization and storage behind `modules/state.js`, with focused unit tests, then migrate navigation/request fields separately.


## 13. UI preference state module implemented — 2026-12-04

**Implementation slice:** `modules/state.js`

- Added a DOM-free state module for Inspector tab, pane widths, writing view and restored session snapshot.
- Moved preference normalization, safe defaults, width bounds and localStorage read/write helpers into pure functions receiving the storage object explicitly.
- `app.js` now imports the shared state object and preference helpers; the UI preference scalar declarations were removed.
- In-flight request IDs, mention DOM references and feature-owned collections are not persisted.
- Added `/modules/state.js` to the explicit static asset allowlist.
- Updated Node syntax coverage and static asset/MIME regression assertions; added normalization/storage assertions for defaults, invalid values, width bounds, malformed JSON and exclusion of transient request IDs.

The change is still a focused workspace-preference slice. Navigation, Candidate, Agent Role and Pipeline lifecycle state remain in the composition root for later isolated migrations. Do not claim CI or browser/KoboldCPP validation until the current implementation HEAD has been checked.


## 14. Navigation/request state extraction — 2026-12-04

Completed the shared navigation/request state slice. The state object now owns branch/document/target/details and active generation, Agent Role and Pipeline request lifecycle fields. Context snapshot helpers are used to reject stale asynchronous results; navigation also explicitly cancels active generation/Agent Role/Pipeline work. Pipeline steps stop when their captured context is no longer current. New branch/document creation reuses the same selection lifecycle.

See [`UI_STATE_INVENTORY_2026-12-04.md`](UI_STATE_INVENTORY_2026-12-04.md) for field ownership and invariants. Next: inspect CI for this exact branch head; then move to Navigator module extraction. Keep Candidate/editor collections and mention/command palette feature state out of this shared state module.


## 15. Verification follow-up — 2026-12-04

The first GitHub Actions run for the navigation/request migration failed at the standalone UI syntax step because the continuity-index stale-response catch guard was missing one closing brace. That brace was added in a follow-up commit; the test was extended to assert stale branch responses and pipeline outputs are discarded. The final corrected source has not yet received a confirmed CI result. Do not mark this slice green until the current head's workflow is checked.


## 16. Navigator feature module — 2026-12-04

Extracted branch/document/tree navigation into `modules/navigator.js` with injected dependencies and no build step. The app composition root retains the cross-domain branch reset; Navigator owns hierarchy/document list operations, selection, and target rendering. Added explicit static serving and syntax/MIME test coverage. Candidate selection is reset on target switches through an injected callback.

Next: verify the Navigator slice through the full CI run, then extract Editor/Candidate and Diff behavior as a separate domain.


## 17. Editor/Candidate feature module — 2026-12-04

Extracted Candidate state and workflows into `modules/editor.js`: Candidate list load/render, selection and lifecycle actions, manual revision save, and Diff rendering/comparison. Candidate collections and selected UID are now private to the Editor module. Navigator receives its reset callback; Canon extraction reads the selected UID through the Editor module API. Added explicit static allowlist and Node syntax/HTTP MIME test coverage.

CI is running for this code slice. After it completes, continue with Agent Roles/Pipelines as their own module, then evaluate Markdown Preview and Fuse.js.


## 18. Editor module CI result — 2026-12-04

GitHub Actions run [#1295](https://github.com/doktorravlik-svg/novelforge/actions/runs/47379336653) completed successfully for the Editor module code/test commit `c5a52e747d7b3c2f5026689438e1543babcb55b4`. The standalone UI syntax/API checks, all writing/contract tests, full regression suite, compatibility checker and contract smoke check passed. Documentation-only commits followed; no runtime source changed after the tested commit in this checkpoint.


## 19. Agent Roles/Pipelines feature module — 2026-12-04

Extracted Agent Role execution, Pipeline orchestration, progress/cancellation, report history, report compare/export/copy and explicit save actions into `modules/agents.js`. Agent request IDs remain in shared `state.js`; app root still coordinates navigation cancellation. Stale branch/target responses are guarded. Location Timeline, Event Links and Impact Analysis UI handlers remain in the app root.

GitHub Actions run [#1314](https://github.com/doktorravlik-svg/novelforge/actions/runs/47379916700) completed successfully, including UI syntax/API, full regression, compatibility and contract smoke checks.

Next: evaluate the Markdown preview path with self-hosted Marked + DOMPurify, strict allowlist/sanitization and CSP tests; do not add CDN or a build step.
