# NovelForge UX/UI 2.0 — Architecture and API Contract

Status: approved implementation contract; first phase is a presentation-layer refactor of the existing Standalone Authoring Desk. This document does not authorize a framework migration or changes to Canon/Candidate lifecycle.

## 1. Goals and non-goals

### Goals
- Replace the current two-column navigation + long stacked panel page with a three-pane writing workspace.
- Make manuscript navigation, prose editing and contextual review visible without duplicating existing backend capabilities.
- Keep KoboldCPP direct connection and Standalone operation; SillyTavern remains optional.
- Preserve the current Python HTTP server, vanilla HTML/CSS/JavaScript and Adapter/Runtime APIs during the foundation phase.
- Keep the UI as three explicit static assets (`index.html`, `style.css`, `app.js`) served by the loopback server through a strict asset allowlist; no bundler or frontend build step.
- Keep all technical actions explicit and all generated prose/reviews non-destructive.

### Non-goals for Phase A
- No React/Tailwind/shadcn migration.
- No new persistence schema for UI preferences.
- No rich-text editor replacement until a concrete editing requirement proves textarea insufficient.
- No automatic Canon writes, Candidate acceptance, hidden agent chains or automatic report saves.
- No changes to Adapter schema or Core 2.2.4.

## 2. Workspace layout

Desktop: CSS Grid with three resizable columns. Initial target widths: left `clamp(250px,19vw,340px)`, center `minmax(420px, 1fr)`, right `clamp(310px,24vw,440px)`. Clamp widths to usable minimums; collapse the Inspector and Navigation to drawers on narrow screens. Do not force horizontal scrolling on mobile.

### Left — Project Navigator
- Active branch selector and branch actions.
- Project → Series → Book → Arc → Chapter → Scene tree, with legal-parent validation for create/reorder/move.
- Freeform documents as a separate group, not fake manuscript hierarchy nodes.
- Scene/chapter status and word counts only where values are available and clearly labelled as manuscript vs Candidate counts.
- Global search is a later increment; initial phase retains refresh and selection behavior.

Existing API:
- GET /api/branches; POST /api/branches
- GET /api/hierarchy?branch_uid=...; POST /api/hierarchy
- GET /api/documents?branch_uid=...; POST /api/documents

### Center — Writing Surface
- Breadcrumb: Project / Book / Chapter / Scene or Freeform document.
- Current Candidate/editor content (AutumnNote Plus v4.3.1 WYSIWYG), revision reason, immutable parent/version context.
- Word count for the currently displayed text; distinguish selected Candidate from accepted manuscript.
- Zen mode hides side panes but does not change data or generation state.
- Diff mode is a view over two immutable versions. Paragraph-level accept/reject, when implemented, creates a new child Candidate; never edits either source version.
- **Generation controls moved to Inspector → Generate tab** — center panel remains a clean paper-like sheet.
- **Sheet style customizer** (Aa button): 5 parameters — sheet background (theme/sepia/paper/slate/oled), font family (serif/sans/mono), font size (13–24px), line height (1.5/1.75/2.0), text width (680px/860px/100%/Mobile reader 375px). Saved in `localStorage["nf_editor_style"]`, applied via AutumnNote `themeVars` API and CSS variables.

Existing API:
- GET /api/drafts?branch_uid=...&target_type=...&target_uid=...
- POST /api/generate; POST /api/generate/cancel
- POST /api/drafts/manual
- POST /api/drafts/{draft_uid}/review|reject|accept
- Existing Candidate comparison is retained; UI only changes where/how it is presented.

### Right — Inspector
Use tabs with stable selection and independent scroll:
1. Scene & Canon — target metadata, outline, notes, beats, structured continuity declarations, Canon Proposals. Advanced sections (Knowledge, Character Presence, Events, Advanced JSON) are collapsible `<details>` with count badges.
2. Agents — Agent Roles, progress/cancel, ephemeral result, explicit Save Report, saved report history and report comparison.
3. Candidates — Candidate list with provenance tags `[AI]`/`[Author]`/`[AI+Author]`/`[Import]`/`[?]` resolved from the `parent_draft_uid` chain (`provenanceForDraft` in `modules/editor.js`; semantics in `REPORT_AUDIT_FIXES.md` §19), statuses, compare, accepted pointer; distinguish Candidate acceptance from Canon validity. Unsaved draft guard (`beforeunload`) preserves author text.
4. Checks — Integrity Audit, Editorial Review, declared continuity, Character Location Timeline, Event Links, Impact/Stale, Context Pack Inspector.
5. Generate — Generation instruction (prompt), writing mode (Novel/Co-writer/Universal), revision source Candidate, runtime profile selector, generate/cancel controls. Reads active branch/target from UI state and calls `/api/drafts` generation endpoint.

Existing API:
- GET /api/writing/details; POST /api/writing/save
- GET /api/canon-proposals; POST /api/canon-proposals
- GET /api/agent-roles; POST /api/agent-roles/run|cancel
- GET /api/agent-roles/status
- POST /api/agent-reports/save
- GET /api/agent-reports and GET /api/agent-reports/{report_uid}
- GET /api/audit and GET /api/editorial-review
- GET /api/continuity/locations and GET /api/continuity/events
- GET /api/impact; GET /api/context

## 3. Interaction and state contract

- One active branch and one active writing target are the source of truth for all pane data.
- Changing branch or writing target invalidates in-flight view requests, clears target-scoped selections and cooperatively cancels an Agent Role tied to the previous context. A role result must never be rendered or saved as if it belonged to the newly selected branch/target.
- Changing target refreshes Candidate list, metadata, timeline and checks. Keep tab selection where possible.
- Navigation tree identity is UID-based internally; UI labels show human titles, not raw UIDs. UIDs remain available in an Advanced/diagnostics disclosure and copy action.
- Persist only view preferences (pane widths, collapsed panes, active Inspector tab, Zen state, theme) in browser-local UI settings. Manuscript, Candidates, Canon and Agent Reports remain in SQLite through Adapter APIs.
- Never treat an ephemeral Agent Role report as saved. A report appears in Saved Reports only after explicit Save succeeds.
- Stale reports remain readable. Display stale reason and provenance; do not rewrite or delete them.
- Errors: 400 invalid input, 404 missing resource, 409 optimistic version conflict, 413 oversized body, 422 domain validation/storage constraint, 429 Agent Role capacity, 500 unexpected server error. UI preserves the server error code/type and provides retry/refresh guidance where safe.
- Use optimistic expected_version for existing mutation APIs. On 409, retain the author's unsaved text and offer reload/compare; never silently retry a destructive write.

## 4. Data and safety invariants

1. NovelForge is the source of truth for manuscript, branch, Canon and author data.
2. Candidate generation creates a Candidate; explicit author action is required for review/acceptance.
3. Accepting a Candidate does not automatically update Canon, Events, INIT, SUMMARY or run an LLM.
4. Canon Proposal review and Apply remain separate explicit actions.
5. Agent review roles are report-only. Writer delegates to the existing Candidate workflow.
6. Agent Reports are immutable, branch-scoped auxiliary artifacts. Forking does not copy them; saving does not increment branch state_version.
7. Impact/Stale is read-only and evidence-based. Branch-level staleness alone is not proof of a direct dependency.
8. Continuity and timeline findings use author-declared metadata, never prose inference. Malformed metadata is surfaced as uncertain/incomplete, not silently converted into a factual absence.
9. Local database, local inference and cloud inference are different statuses. Do not display “100% local” when the selected provider is remote.
10. The Standalone HTTP server remains loopback-only.

## 5. Design system

Use CSS custom properties and small reusable classes in `web/style.css`; application behavior belongs in `web/app.js`, semantic structure in `web/index.html`:
- Themes: Paper Light, Obsidian Dark, Sepia.
- Semantic tokens: background, surface, raised surface, border, primary text, muted text, accent, success, warning, danger.
- Consistent spacing scale, focus ring, hover/selected/disabled states, compact controls and readable prose typography.
- Keyboard focus must remain visible. All tabs/buttons have accessible names and correct tab semantics.
- Static assets are served only from an explicit `/app.js` and `/style.css` allowlist; unknown paths are not exposed as files. CSP uses `default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:` with no `unsafe-inline`. Keep no dependency or build step in Phase A; Windows BAT setup remains unchanged.

## 6. Delivery phases

### A — UI Foundation (P0)
Three panes, responsive collapse, branch selector, hierarchy/freeform navigation, Inspector tabs, status bar, theme tokens, Zen mode, persisted view preferences. Existing API behavior unchanged.

Acceptance: existing UI workflows still work; branch/target changes never mix data; every existing panel is reachable; keyboard and narrow-window navigation work.

### B — Writing Experience
Center-first editor, prompt bar, word count, Original/Candidate/Diff, safe compare, selection actions, command palette. Paragraph merge only by creating a child Candidate.

### C — Editorial Intelligence
Structured report findings, anchored annotations with content hash validation, inline comments, improved Canon Proposal review, Character Sheets and Scene Planning Board.

### D — Agent Workflows
Explicit workflow presets and sequential/parallel orchestration, per-role provider/profile routing, budget/usage reporting, cancellation, resumable job history. No hidden chaining or automatic approval.

### E — World and Timeline
Visual timeline, event board, World Bible and relationship views derived from declared data and provenance. No unsupported chronology/travel inference.

### F — Project Experience
Onboarding, demo project, Markdown/DOCX import, writing sessions/goals/stats, surfaced backup/restore, portable export/import with dry-run and integrity checks.

### G — Polish and validation
Accessibility, performance, responsive behavior, Windows launcher workflow, KoboldCPP local behavioral gate and optional real SillyTavern bridge validation.

## 7. Phase A implementation checklist

- [x] Map every current DOM panel and JS handler to one of the three panes/tabs.
- [x] Add active branch dropdown to Project Navigator.
- [x] Add semantic layout wrappers and CSS Grid without moving API/business logic.
- [x] Add Inspector tab state and accessible tab keyboard behavior.
- [x] Add collapsible left/right panes, keyboard/pointer resize handles and Zen mode.
- [x] Add responsive layout; branch state remains managed by existing branch selection logic.
- [x] Add status bar with local SQLite and provider-locality caveat.
- [x] Add Paper/Obsidian/Sepia themes.
- [x] Split the standalone UI into `index.html`, `style.css`, and `app.js`; Python serves only the two allowlisted assets.
- [x] Remove embedded CSS/JavaScript and inline style attributes; enforce self-only script/style CSP without `unsafe-inline`.
- [x] Add static asset MIME/CSP/allowlist regression coverage.
- [x] Run Python compile, UI JavaScript syntax, standalone API, Agent Role and continuity/impact tests (GitHub Actions PASS on 12d3604e8f020aa5cef2a1b3c40b38f54cc34c3f).
- [x] Verify existing UI handlers and DOM IDs through Authoring UI regression tests.
- [x] Verify static assets, MIME types, strict CSP and unknown asset rejection.
- [x] Add Ukrainian to language selector; move pipeline names to i18n dictionaries.
- [x] Add Mobile Reader Preview (375px) to Sheet style width options.
- [x] Wrap Inspector advanced blocks in `<details>` with count badges.
- [x] Add unsaved draft guard (`beforeunload`), provenance badges, unsaved marker in tree.
- [x] Move Generation panel from Writing Surface to Inspector (new Generate tab).
- [ ] Update README and PROJECT_HANDOFF with exact commit and CI state.
- [ ] Implement Corkboard and Plot Grid view switching (preserve branch/selection/unsaved state).

## 8. Deferred API gaps identified by audit

- Agent Role job admission needs a bounded concurrency/history policy and graceful shutdown cancellation.
- Unknown saved Agent Report should be HTTP 404, not generic validation error.
- Impact classification should distinguish direct source, explicit context reference, later downstream Candidate source, unknown stale dependency and not-stale.
- Malformed persisted continuity metadata must be surfaced; absence of parseable declarations is not proof of an unmet prerequisite.
- Validate malformed Agent Role request fields before starting a worker; keep error mapping deterministic.


## 7. Stabilized three-pane authoring UI

- `web/diff.js` contains a local Myers shortest-edit-script implementation. Candidate comparison supports Inline and Side-by-side views and remains read-only.
- Session preferences persist the selected branch and target (scene, chapter or Freeform) alongside pane state, theme and Inspector tab. Startup restores only if the saved branch still exists.
- Audit and Editorial Review findings render severity-aware cards; evidence/source references remain expandable. Character Location and Event Link histories use evidence-linked vertical timelines. Canon Proposals render labelled fields with Raw JSON behind a disclosure.
- **Inspector advanced blocks** (Knowledge, Character Presence, Events, Advanced JSON) are collapsible `<details>` with count badges (e.g., "Knowledge (2)").
- **Provenance badges** in Candidates list: AI Candidate / Human / Manual Patch.
- **Unsaved draft protection**: `beforeunload` guard, unsaved marker (● pulsing red pill) in Navigator tree and targetInfo.
- **Generation panel** relocated to Inspector → Generate tab with prompt, mode (Novel/Co-writer/Universal), revision source selector, runtime profile picker, generate/cancel controls.
- **Sheet style customizer** includes Mobile Reader Preview (375px) width option.
- **Ukrainian locale** added to UI language selector; pipeline names ("Scene turnkey", "Deep review") moved to i18n dictionaries.
- **Locale parity (en/ru/uk)**: all three dictionaries (`locales/en.json`, `ru.json`, `uk.json`) are kept at exact key-set parity — 576 keys each as of 2026-12-09 (573 + `editor.sheetStyle.langDeferred` + recently added `enterCharacterUid`/`sceneHasNoParentChapter` keys + `common.openScene` used by `modules/details.js`; duplicate `app.enterCharacterUid` and dead `agents.roles.run.selectSource` removed; uk previously lagged by 5 editor/canon keys and contained Russian leftovers and machine-translated approve/reject labels; all fixed). Agent report strings are localized via `agents.openReport`, `agents.readOnlyComparison`, `agents.notAccepted` and `agents.noStateChanged` in `modules/agents.js` instead of hard-coded English; the `common.error` label carries no colon, and `modules/canon.js` appends `": "` when using it as a prefix.
- **Sheet-style language (`#cfgEditorLang`)**: single listener owner in `modules/editor.js`. A manual toolbar-language pick sets `cfg.langManual` in `nf_editor_style` and recreates the AutumnNote instance via `onEditorLangChange` (clean editor only). When the editor is dirty the switch is deferred: select, `cfg` and localStorage roll back to the live language and the status line explains (`editor.sheetStyle.langDeferred`). "Reset to defaults" also recreates the editor in `defaults.lang` (same deferred rollback). UI-language switches (`setLang` in `app.js`) sync the editor language only while `langManual` is unset and only when the select offers that option; a dirty editor is never recreated. Both `setEditorContent` and `onEditorLangChange` lazy-retry `initEditor()` so a late/failed AutumnNote load cannot brick the editor.
- **Session restore**: `selectBranch(..., { deferPrefsSave: true })` during startup restore avoids briefly persisting `targetUid: null`; `selectHierarchyTarget`/`selectDocument` save prefs again after re-selection.
- **Details-form safety across navigation**: `saveWriting()` checks `isNavigationContextCurrent` after every `await`; language-switch snapshot/restore of metadata/outline fields is guarded by the captured navigation context, so a mid-load navigation never writes the old scene's values into the new scene's form. `st.metadata` is accepted as JSON string or object. Fully-empty continuity rows are filtered out in `collectContinuityForm()`.
- **Candidate history performance**: draft cards render a 600-character preview (`…` suffix), not full text; the full text lives in the editor/diff. Runtime diagnostics rendering is capped at the last 100 events.
- The static server allowlist includes `/diff.js`; CSP remains self-only with no `unsafe-inline`. No build system or runtime CDN was added.


## 8. @-mention data contract

- Added a branch-scoped `/api/continuity/index` projection from explicit scene metadata, POV and scene location fields. It returns character, location, event and fact IDs with scene/chapter source references and malformed-metadata diagnostics.
- The index explicitly marks `natural_language_inference: false`; it does not mine prose or invent entities. The UI consumes it for `@` suggestions in generation/agent prompts and note text, with keyboard navigation and exact ID insertion.
- The index is loaded on branch change and is not persisted in localStorage. A branch switch replaces the entire suggestion set. A failed background index load only logs to the console and clears entities — it no longer writes into `#detailsStatus`, so it cannot clobber (or be clobbered by) the details panel state.


## 9. Sequential Agent Pipelines

- Added two explicit UI presets: Scene pipeline (Planner → Writer → Continuity Editor) and Deep Review (Line Editor → Reader).
- Each step is a separate `/api/agent-roles/run` job and is polled through the existing status endpoint. The UI displays step states and allows cancellation; a branch/target navigation change requests cancellation.
- Writer output is a Candidate only. The next step receives its exact newly-created Candidate UID; if the UID cannot be identified unambiguously, the pipeline stops rather than guessing. No Candidate is accepted and no Canon Proposal is applied automatically.
- Planner output is passed into the Writer prompt with a bounded prompt length. Review reports remain ephemeral until the author explicitly saves them.
- Named model/provider mixing is not yet supported by this UI: current `profile_override` controls sampling fields, not model/provider selection. Do not present localStorage role labels as actual model switching.


## 10. Chapter Board and central writing views

- Writing Surface now has top-level Editor, Diff and Chapter Timeline views. Candidate selectors and Diff output live in the central workspace rather than the Inspector.
- Chapter Board consumes `/api/writing/timeline` plus the deterministic chapter editorial-review endpoint. Cards show scene order, story-time anchor, POV, location, branch status, Beats, notes and Candidate counts.
- Continuity status distinguishes declared checks with findings, declarations checked without findings, and scenes with no declarations. It does not imply semantic prose validation.
- Selecting a scene from the Board opens that scene through the existing branch-scoped hierarchy API.


## 11. Command palette and keyboard actions

- Ctrl/Cmd+K opens a searchable command palette with navigation to loaded scenes/chapters, writing views, Inspector tabs, Continuity/Audit, Canon proposal extraction, Zen and themes.
- Ctrl/Cmd+S invokes the existing Save as new Candidate action; Ctrl/Cmd+Enter invokes Generate Candidate. These shortcuts do not accept a Candidate or modify Canon.
- The palette is local UI state and does not persist manuscript text or prompt contents.


## 12. Compaction and toolbar stabilization (2026-12-10)

- **Compact header:** `<header class="header-compact">` with a provider badge (dot + `#providerBadgeLabel`, classes `online`/`offline`/`unchecked`), hidden `#connection.sr-only` storage, diagnostics under `<details class="header-diagnostics">`, and a quiet Test model button.
- **Pane toggles:** `#toggleNavigator`/`#toggleInspector` plus hidden edge-restore chips `#restoreNavigator`/`#restoreInspector`; `syncPaneToggleButtons()` (`app.js`) keeps `aria-expanded`, localized collapse/expand labels (`NF_I18N.t`), the `«`/`»` glyph and `restore.hidden` in sync.
- **Freeform document cards:** `.doc-card` with date/UID tail and a quiet copy-UID button (`data-copy-doc`, Clipboard API + fallback, status `navigator.copiedId`).
- **Revision row:** compact `#editParentLabel` via `syncEditParentLabel()`; `revisionReason()` falls back to `editor.revisionReasonPlaceholder` when empty, the field resets to `""` after save, `#editInfo.sr-only` stays hidden.
- **Inspector:** hover-help via `data-i18n-title`, `#reportCompareSection.is-dimmed` below 2 saved reports, `.scene-save-row`, check chips `.check-status.check-good/bad/warn/neutral`.
- **Candidate previews:** list previews use `.preview-clamped` (4-line cap); `#panelCandidates>.panel` is frameless; draft cards use `8px 10px` padding with prose previews (`14px/1.6 var(--ed-font,ui-serif,Georgia,serif)`, transparent background, `max-height:min(420px,55vh)`); side-pane controls are compact (`0.8125rem`, `0.375rem 0.625rem`, `min-height:30px`) sparing tabs (`role="tab"`), `.icon-btn` and restore chips.
- **AutumnNote toolbar:** natural vendor sizing, `toolbarOverflow: "wrap"`, 9-item `bubbleToolbarItems`, vendor `theme` driven by Sheet style (`slate`/`oled` or `data-theme="obsidian"` → `dark`) alongside `themeVars`; legacy `nowrap`/`44px` scroller and fixed-em button sizing removed.
