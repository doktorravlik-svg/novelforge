---
name: novelforge-ui
description: >
  Frontend engineering, refactoring, and visual craft contract for NovelForge 2.1 Authoring Desk
  (novelforge_runtime/web/index.html, style.css, app.js, modules/*.js, locales/*.json).
  Use for any changes to HTML, CSS, client-side JS, Paper/Obsidian/Sepia themes,
  responsive layouts, or reference-based UI implementation. Do NOT use for Python
  backend logic, SQLite migrations, or LLM system prompts unless they alter the UI contract.
---

# NovelForge UI & Frontend Skill (Cross-Model Contract — Dec 2026 Standards)

This skill extends `AGENTS.md` and `Plan.md`. Before starting any UI task, read `Plan.md`, `AGENTS.md`, [references/design-tokens.md](references/design-tokens.md), [references/project-structure.md](references/project-structure.md), and [references/vendor-contracts.md](references/vendor-contracts.md).

## 1. Zero-Build Stack & OWASP CSP Constraints

* **File Separation & Local Loopback:** Keep markup in `novelforge_runtime/web/index.html`, styles in `novelforge_runtime/web/style.css`, and logic in `app.js` plus native browser ES modules under `novelforge_runtime/web/modules/*.js` served over loopback (`127.0.0.1:8765`).
* **No `@import` & No Bundlers:** Never split `style.css` via `@import`. Never introduce React, Vue, Tailwind CSS, Bootstrap, SCSS, npm/Vite pipelines, or external CDN URLs.
* **Static Asset Whitelist:** Register every new `.js`, `.css`, or `vendor/` file in `_STATIC_FILES` inside `novelforge_runtime/web.py` and verify HTTP 200 delivery.
* **Strict CSP (`script-src 'self'`, `style-src 'self' 'unsafe-inline'`):**
  * Never generate inline HTML event-handler attributes (`onclick=`, `onchange=`, `oninput=`, ...), inline `<script>` tags, `javascript:` URLs, `eval`, or `new Function` in `novelforge_runtime/web/`.
  * Bind events via `addEventListener`, event delegation (`e.target.closest('[data-action]')`), or same-origin JS DOM property assignments (`el.onclick = fn`, `select.onchange = ...`); prefer `addEventListener` when handler removal or bubbling control matters. Removing `'unsafe-inline'` from `style-src` is a separate phase after a real-browser probe.
  * Do not create `<style>` elements, use `adoptedStyleSheets`, or inject CSS text from JS in `novelforge_runtime/web/`. Use CSS classes and `el.style.setProperty('--var', value)`. Mark dynamic geometry (`style.left`/`style.top`/`style.transform`) in `novelforge_runtime/web/vendor/vendor-manifest.json` as `style_mode: dynamic-geometry`.
* **Anti-XSS Rendering:** Treat manuscript titles, `Scene Notes`, `Beats`, LLM outputs (`Agent Roles`, `Candidate` drafts), and `FTS5` search snippets as untrusted. Render plain text via `textContent` or safe DOM builders, escape non-highlight segments in `search_narrative`, and render Agent-report Markdown strictly through `modules/markdown.js` (`RETURN_DOM_FRAGMENT`, fail-closed).

## 2. Browser Compatibility: Dual-Layer Strategy (Legacy-OS Core + Modern 2026)

Users on Windows 7/8.1 run either legacy engines (**Chrome/Edge 109, Firefox 115 ESR, Safari 16.0**) or custom builds with modern Chromium cores (**Cent Browser, Supermium**). **NEVER sniff `navigator.userAgent`** — rely strictly on CSS cascading fallbacks, `@supports`, and JS feature detection.

### Layer 1: Mandatory Structural Core (Works on Chrome 109 / Firefox 115 ESR / Safari 16+)

* **Supported Directly:** `@container` (`container-type: inline-size`), `<dialog>` (`.showModal()`), `inert`, `:focus-visible`, `100dvh` (always preceded by `100vh`), Flexbox `gap`, CSS Grid, `clamp()`, CSS logical properties (`margin-inline`, `padding-block`), `scroll-padding-top`, and ES2022 (`structuredClone()`, `.at()`, `Object.hasOwn()`, `replaceAll()`).
* **Flat Selectors Only:** Native CSS Nesting (`& .child`) is **forbidden** in base stylesheets because legacy parsers drop adjacent rules.
* **Overflow & Sticky Scroll Guards:** Set `min-width: 0` / `min-height: 0` on flex/grid panes, `overscroll-behavior: contain` on independent scroll containers, and `scroll-padding-top` on panes with sticky headers (WCAG 2.2 Focus Not Obscured).
* **Unlayered Vendor & `@layer` Guard:** Because `vendor/autumnnote.css` loads via `<link>` without a cascade layer (`<link layer="...">` is unsupported in Chrome 109 / Firefox 115 ESR) and unlayered CSS always beats `@layer` rules, **do NOT wrap `style.css` in `@layer`**. Keep a flat, deterministic cascade and edit rules in-place.
* **Legacy Parser Safety (Chrome 109 / Firefox 115 ESR):**
  * Never group modern selectors with legacy ones in a comma-separated list (e.g., `.a, :has(.b)` or `.a, :popover-open`) — Firefox 115 ESR drops the entire rule block on an unknown selector. Always isolate `:has()` inside `@supports selector(:has(*))`.
  * Never use `color-mix()` without a solid `background` / `border-color` fallback declaration immediately before it (Chrome 109 ignores `color-mix()`).
  * Never use CSS Anchor Positioning or container query units (`cqi`/`cqw`) in `:root` tokens; use standard `min-width` / `max-width` `@container` queries on **all** resizable panes (`#navigatorPane` and `#inspectorPane`).
* **Windows 7/8.1 DPI Scaling Ceiling:** Assume logical viewport height can drop to `540px–640px` at 125%–150% DPI scaling; bound every `<dialog>` and floating popover with `max-height: calc(100vh - 24px); overflow-y: auto;`.

### Layer 2: Modern 2023–2026 Features & Zero-Bloat Rule

* **Zero-Bloat Rule:** Never duplicate whole CSS blocks or write multi-line JS polyfills for old vs. new browsers.
* **Single-Property Fallbacks (do NOT wrap single properties in `@supports`):**
  * `color-mix()` / `light-dark()` -> precede with `rgba(...)` or theme `var(--...)`.
  * `field-sizing: content` on `<textarea>` -> precede with `min-height` + `resize: vertical`.
  * `text-wrap: balance` / `pretty` -> precede with standard wrapping rules.
  * `content-visibility: auto; contain-intrinsic-size: auto 120px;` on repeating cards (`.draft`, `.timeline-item`, `.scene-card`) -> works in Chromium 109+ and is safely ignored in Firefox 115 ESR.
* **Multi-Property `@supports` Blocks:** Reserve `@supports (...)` strictly for multi-property enhancements (`@supports selector(:has(*))`, `@supports (transition-behavior: allow-discrete)` for `@starting-style` entry animations).
* **JS Feature Detection:** Gate post-2022 APIs (`HTMLElement.prototype.popover`, `Object.groupBy`, `toSorted()`, `Intl.Segmenter`) behind `typeof` / `in` checks with concise ES2022 fallbacks. Editor segmentation (`segmentText`/`getSelectionSegments` in `modules/editor.js`) feature-detects `Intl.Segmenter` and falls back to `getSelectionText()`/whitespace splits for the Firefox 115 ESR baseline; never sniff the user agent or patch AutumnNote internals.

## 3. HTML Standards, Modules & Prototyping Protocol

* **Explicit Button Types:** Always add `type="button"` on non-submit `<button>` elements.
* **Inert Collapsed Panes:** Apply `inert` to collapsed `#navigatorPane` / `#inspectorPane` (and `zen-mode` hidden panes) so keyboard `Tab` focus never lands inside hidden panels.
* **Zero-JS Accordions (`<details name="...">`):** Group related `<details>` blocks with a shared `name` attribute for automatic single-open accordions in modern engines while keeping standard toggle behavior in legacy engines.
* **Semantic Landmarks & `<search>`:** Use `<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`, and `<search>` (with `display: block` in CSS). Never use bare `<div>`/`<span>` as clickable buttons.
* **Input Hints & CLS Guards:** Add `inputmode` / `enterkeyhint` on numeric/search fields and explicit `width` + `height` + `loading="lazy"` on images.
* **Third-Party Modules, Budgets & Clean-Room Prototyping:**
  * **Verify Local Source & Upstream First:** Inspect `vendor/*`, `modules/*.js`, `vendor-manifest.json`, and `references/vendor-contracts.md` before calling vendor APIs or styling vendor DOM. Before adopting or upgrading any external library, verify upstream online (version, license, changelog/security, standalone path, raw size, imports, SRI/hash where published) and record metadata in `vendor-manifest.json`, `THIRD_PARTY_NOTICES.md` (if present), and `Plan.md`.
  * **Adapter Isolation & Budgets:** Wrap third-party libraries in dedicated adapters (`modules/editor.js` for `AutumnNote Plus v4.3.1`, `modules/markdown.js` for `marked` 18.4.0 + `DOMPurify` 3.5.1); never mutate `vendor/*`. Respect raw file-size budgets (`<= 50 KB` normal module, `<= 100 KB` total new eager weight above baseline; `> 50 KB` requires explicit lazy `import()` on user action, `loading: "lazy"` + `load_trigger` in manifest, and a cold-start test).
  * **Partial Adoption / Prototyping:** Extract only the behavioral spec and implement cleanly in NovelForge's ES2022 + CSP + CSS-variable architecture (preserving upstream license headers when code is reused).
* **Explicit Label & Hint Association:** Pair every `<label>` with `for="<id>"` and link field hints or validation errors via `aria-describedby="<hint-id>"` + `aria-invalid="true"`.
* **SVG Icon Hygiene:** Mark all decorative inline `<svg>` elements inside buttons with `aria-hidden="true" focusable="false"`, and ensure every icon-only button carries `aria-label` + `title` + `data-i18n*`.
* **Complete Tablist Semantics:** Wire `.inspector-tabs` and `.writing-view-tabs` with full WAI-ARIA tab attributes (`role="tablist"`, `role="tab"`, `aria-selected`, `aria-controls` <-> `role="tabpanel"`, `aria-labelledby`). Never use `<a href="#">` as a button; add `rel="noopener noreferrer"` to any `target="_blank"` link.
* **Form Autofill & Spellcheck Hygiene:** Add `autocomplete="off" spellcheck="false"` on search/filter/UID inputs, and `spellcheck="true"` on prose/note inputs.
* **Declarative `<template>` Cloning:** Prefer `<template>` tags in `index.html` cloned via `tpl.content.cloneNode(true)` + `.textContent` for dynamic lists/cards over building complex HTML strings in JS.
* **Tree & Navigation Semantics:** Structure hierarchical manuscript/branch lists in `#navigatorPane` with `role="tree"`, `role="treeitem"`, `aria-expanded="true|false"`, and `aria-selected="true|false"`.
* **Keyboard-Scrollable Regions & Data Tables:** Add `tabindex="0"` (plus `role="region"` and `aria-label`) to scrollable `<pre>` blocks, long report containers, and `.diff-table-wrap` wrappers so keyboard users can scroll without a mouse. Always mark table headers with `<th scope="col">`. Never use positive `tabindex="1+"`.
* **Structured `<select>` Grouping:** Group long `<select>` option lists with `<optgroup label="...">`; optional `<hr>` dividers inside `<select>` degrade cleanly in legacy engines.
* **Progressive `<dialog>` Enhancements:** Give every `<dialog>` an accessible name (`aria-labelledby` or `aria-label`). Add `closedby="any"` on modal `<dialog>` elements for native light-dismiss in modern engines alongside mandatory `Escape` and backdrop/close-button handlers for Chrome 109 / Firefox 115 ESR.

## 4. Universal Visual Invariants, Dual-Mode Surface & WCAG 2.2 AA

These architectural rules apply to **every** new component, refactored pane, or future UI iteration:

* **Dual-Mode Surface ("Operate" vs. "Read"):**
  * **Operate Mode (`Navigator` & `Inspector`):** Compact 8pt grid (`4px/8px/12px/16px`), `1px` hairline borders, clear active indicators, and subtle tonal steps so sidebars stay visually quieter than the central sheet.
  * **Read Mode (`AutumnNote` & `Sheet style`):** Distraction-free editorial canvas respecting user sheet background, font family, font size, line height, and readable measure (`45ch–72ch` / `var(--ed-max-w)`). Keep AI controls, diffs, and metadata unobtrusive until invoked.
  * **Quiet Status Bar & Anti-Slop:** Keep bottom status indicators (word count, verified SQLite backup status, active profile/provider) unobtrusive during active typing (`opacity: 0.65`, full opacity on hover). Never use generic AI decorative gradients, glassmorphism blur over prose, oversized rounded cards, or bouncy spring animations.
* **Theme Surface Inheritance (No Light-Theme Leaks):** Every native or third-party control (`button`, `select`, `input`, vendor toolbars, popovers) MUST explicitly bind `background-color`, `color`, and `border-color` to theme tokens (`--panel`, `--panel2`, `--text`, `--field-line`). Override AutumnNote light defaults via `#editor + .an-container ...` and `.an-portal ...` so `Paper`, `Sepia`, and `Obsidian` switch live without reload.
* **Safe Text Truncation (No Half-Cut Glyphs):** Never clamp multi-line text with `max-height` + `overflow: hidden` alone. Either allow vertical scrolling (`overflow-y: auto`), use single-line ellipsis (`white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0`), or use true multi-line clamping (`display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: <N>; overflow: hidden`).
* **Intrinsic Control Sizing (No Stretched Selects):** Never stretch `<select>` or `<button>` to `width: 100%` inside wide containers (`> 340px`, such as `#writingPane`). Full-width controls belong only inside narrow sidebars (`#navigatorPane`, `#inspectorPane`) or for free-text inputs (`textarea`, `input[type="text"]`). Cap option `<select>`s in wide areas at `width: auto; max-width: 240px`, keeping localized labels concise so options do not clip.
* **Collision-Free Header Pattern (`.topline`):** Pair headings with right-aligned metadata/badges using `.topline` (`gap: 10px`), giving the heading `flex: 1 1 auto; min-width: 0` and constraining right-side metadata (`max-width: 52%; text-align: right`).
* **Concentric Geometry, Z-Index & 60/30/10 Color Discipline:**
  * Reuse classes from `references/design-tokens.md` first. Maintain concentric radii (`12px` panes/modals -> `8px` cards/controls -> `4px–6px` code/kbd -> `20px` pills), `4px/8px` spatial rhythm (outer spacing > inner padding), and flat hierarchy (no nested "matryoshka" borders).
  * Respect the fixed `z-index` ladder (`6` pane-restore, `10–15` sticky headers, `120` diagnostics popover, `1000–1500` mention/entity popovers & `.an-portal`, `2000` command palette/modals).
  * Separate layers via surface lightness steps (`--bg` -> `--panel` -> `--panel2`), avoid pure `#000`/`#fff` glare, use drop shadows in light themes (`Paper`, `Sepia`) vs. surface elevation + subtle top highlights in `Obsidian`, and reserve `--accent` for active tabs, focus rings, and at most 1 primary CTA per panel.
* **Three-Voice Typography & Quiet Canvas:** Separate UI chrome (`system-ui`), author prose (`ui-serif, Georgia` constrained to `max-width: min(100%, 72ch)` or `var(--ed-max-w)` with `1.6–1.75` line-height), and technical metadata (`ui-monospace` + `tabular-nums` for word counts, draft versions `v1`/`v2`, event IDs `E#`, timelines). Avoid continuous looping animations that distract during writing; group secondary fields (`> 5`) inside `.advanced-details`. Apply `tabular-nums`, `@media (prefers-reduced-motion)`, and `@media (prefers-contrast: more)` on all new/changed UI work without claiming they already exist everywhere in legacy `style.css` (`AGENTS.md` §6).
* **Optical Alignment, 5-State Interaction & WCAG 2.2 AA:** Nudge asymmetric icons by `1px`, keep horizontal button padding ~2x vertical padding, and define `default`, `:hover`, `:focus-visible`, `active/[aria-selected="true"]`, and `:disabled` states. Enforce `>= 4.5:1` text contrast (`>= 3:1` muted and non-text UI boundaries, `>= 7:1` prose on `Paper`), project interactive target size `>= 28×28 px` (exceeding the `24×24 px` WCAG 2.2 AA minimum), `@media (prefers-reduced-motion: reduce)`, `@media (prefers-contrast: more)`, and touch visibility for quiet actions (`@media (hover: none)`).
* **Flat Sidebar Architecture & Canvas-to-Chrome Ratio (2026 Standard):**
  * Avoid nested card borders ("matryoshka frames") inside `#navigatorPane` and `#inspectorPane`: attach sidebars cleanly to viewport edges and separate internal sections with `1px solid var(--line)` dividers rather than double-padded `.panel` boxes.
  * Reserve at least **65% of vertical viewport height** for the central writing canvas on desktop screens (`>= 768px` height) by pairing `[role="tablist"]` with trailing action buttons (`#btnEditorStyle`) in a shared `.tabbar-row` flex wrapper.
  * Never truncate structural section headings in narrow sidebars with `text-overflow: ellipsis` (which produces broken stubs like `"Man..."` in RU/DE/CJK locales); adapt layout via `@container` instead.

## 5. Backend-Backed Authoring & Domain Ergonomics

* **Optimistic Locking & Audit:** Every mutating REST call MUST pass `expected_version` and a clear `reason` where required by `writing_audit`. On `VersionConflict`, roll back optimistic UI changes cleanly and surface reload/merge options without losing unsaved editor text.
* **Mode Isolation, View Switching & Unsaved Draft Guard:** Preserve isolation between `Book/Chapter/Scene`, `Freeform` (`writing_freeform_drafts`), and `RP` (L1–L5 context only) so Scene/Chapter controls never break Freeform workflows. Switching central views (`Editor` / `Corkboard` / `Plot Grid` / `Split-Screen`) must preserve current branch, active selection, and unsaved draft state. Protect dirty editor buffers with a `beforeunload` guard and clear unsaved state markers on the active tree item.
* **Nested Tree (`Project → Series → Book → Arc → Chapter → Scene`):** Show explicit drop indicators (`before` / `inside` / `after`) on Drag-and-Drop, enforce optional Series/Arc rules, and provide keyboard move shortcuts (`Alt+Up/Down`) plus context menu actions. Use batched DOM fragments or virtualized rendering for large manuscripts (50+ chapters / 200+ scenes).
* **Backend Analytics Overlays (Do Not Re-implement in JS):**
  * Wire editorial highlights and Inspector diagnostics to `AnalyticsMixin`: `find_repeated_phrases()` (tautology overlay), `analyze_writing_metrics()` (dialogue/character frequency), `audit_narrative_threads()` (passive unclosed promises/seeds reminders on scene load), `get_entity_state_at_event()` (point-in-time continuity receipts), and `SCENE.hooks` cliffhanger indicators.
  * Support clicking entity mentions inside the editor to open the quick entity card.
* **Inline Diff, Archivist Clarity & Publishing Ergonomics:**
  * Wire `diff_drafts()` (`Unified` / `Split` toggle) using theme-aware tints + border cues (never color-only) with 1-click child Candidate creation and non-destructive `Split / Merge Scene` or `Darlings` snippet recovery.
  * Clearly distinguish non-destructive actions (`Canon Extract` → `Approve` → explicit `Apply` via `/api/canon-proposals`, `Continuity`, `Integrity Audit`) from `Writer` prose generation. Support streaming progress, cancellation, and explicit saving of ephemeral `Planner` / `Continuity Editor` / `Line Editor` / `Reader` reports into `agent_reports` (append-only).
  * Lore audit alias actions are reachable from the audit-output toolbar, but they only confirm (`askConfirm` shows source/target) and create a pending Canon Proposal via `extract_records` with `expected_version` + audit `reason` (`character.name`/`location.name`); Canon changes only on `approve → apply`. The current UI proposes the first duplicate pair only — do not document per-pair buttons. LLM Canon Extract forwards `target_lang` and surfaces script-level `lang_mismatch` without blocking validated proposals; MCP write-lite (`list_canon_proposals`/`propose_canon_records`) is likewise proposals-only, never review/apply.
  * Provide a `Mobile Reader Preview` preset (`~375px` column width) inside `Sheet style` highlighting overly dense paragraphs (> ~5 mobile lines), an optional episode word/character target meter in the status bar, and `Clean Manuscript` vs `Full Story Bible` presets for `export_branch_markdown()` (respecting backend ACL visibility).

## 6. Bidirectional Zoom (50%–200%), Half-Screen & Ultrawide Reflow

* **Zoom In (100%–200%) & Half-Screen (`<= 1180px` / height `<= 620px`–`720px`):** Use `rem`/`em` for typography and spacing without horizontal overflow or content clipping. Never hardcode subtracted pixel heights like `calc(100dvh - 126px)` when `body` is a `100dvh` flex column — let `main.workspace-grid` flex (`flex: 1 1 auto; min-height: 0`). Keep editor width `>= 320px`, reserve `>= 60%` height for writing on short screens, keep primary actions (`Accept`, `Reject`, `Save`, `Generate`) visible without clipping, and bound modals/popovers with `max-height: calc(100dvh - 24px); overflow-y: auto`.
* **Zoom Out (50%–90%) & Ultrawide (`>= 2200px` effective width):**
  * Cap side-pane widths with upper bounds (`clamp(250px, 19vw, 360px)` / `clamp(310px, 24vw, 460px)`) and center prose inside `max-width: min(100%, 72ch)` so lines never stretch across 250+ characters.
  * Never use bare `vw`/`vh` units for font sizes, padding, or modal offsets without `clamp(min, val, max)`.
  * Constrain wide central form/diff toolbars (`#panelDiff`, form stacks) to `max-width: 72rem` or left-aligned gap clusters rather than `space-between` across ultrawide canvases.

## 7. System Accessibility, Three Language Contours, IME & Print Standards

* **Windows High Contrast (`forced-colors: active`):** Always use `outline` (never `box-shadow` alone) for focus rings. Include `@media (forced-colors: active)` overrides for active tabs (`Highlight`/`HighlightText`), borders, and status indicators (`forced-color-adjust: none` paired with visible text labels).
* **Three Language Contours & `ui_lang` Auto-Translate Guard:**
  * Keep `ui_lang` (`nf_lang`, 8 UI dictionaries in `novelforge_runtime/web/locales/{de,en,fr,ja,ko,ru,uk,zh}.json` discovered via `/api/locales`; 12 selectable codes in `#langSelect` including `en-US`/`en-AU`/`en-GB`/`en-CA` backed by `regions.json`) separate from the 11 AutumnNote toolbar languages (`#cfgEditorLang`, built-in `en` + 10 bundles in `vendor/i18n/*.umd.js` with `es`/`id`/`vi` and `toolbarLangFor` normalization), `prompt_lang` (default `en`; do not claim unimplemented `zh` system-prompt profiles exist), and `output_lang` (prose/report language from project `metadata` / Generate override).
  * Synchronize every new UI string across all 8 `locales/*.json` files with identical keys, sync `<html lang="...">` on language change, and add `translate="no"` to technical tokens (`.an-toolbar`, `.uid-hint`, `<kbd>`, `.pill.provenance`, `#editorWordCount`).
* **Canonical Provenance Tags:** Preserve `[AI]`, `[Author]`, `[AI+Author]`, `[Import]`, `[?]` (`aiTag`, `humanTag`, `mixedTag`, `importTag`, `unknownTag`); never rename them to `Human` or `Mixed` in UI text.
* **Keyboard Coexistence & IME Composition Safety (`ja`/`ko`/`zh` & Dead Keys):**
  * When focus is inside `AutumnNote` (`.an-editable` `contenteditable` or active `@mention`/`/` popover), single-key or arrow shortcuts MUST NOT intercept typing; only reserved global shortcuts (`Ctrl+K`, `Ctrl+S`, `Escape`) may trigger.
  * Every `keydown` handler (`Enter`, `Escape`, `ArrowLeft`/`ArrowRight`, shortcuts) in `app.js` and `modules/*.js` MUST guard with `if (e.isComposing || e.keyCode === 229) return;`.
* **Command Palette (`Ctrl+K`), WAI-ARIA APG Keyboard & Print:** Distinguish workspace commands (`>`) from FTS5 `/api/search` results (manuscript, notes, canon). Use roving `tabindex` (`ArrowLeft`/`ArrowRight`) for `.inspector-tabs` and `.writing-view-tabs`, `aria-live="polite"` on async status regions, and a clean `@media print` rule that hides chrome panes/toolbars to print manuscript prose cleanly.

## 8. Maintainability, Patching & Verification Gate

* **Selector & ID Stability:** Keep styling classes separate from behavioral hooks (`id`, `data-action`, `data-testid`). Never rename or remove existing `id` or `data-action` attributes without updating all JS callers and Playwright assertions in `tests/`.
* **New & Optional Module Checklist (`modules/*.js`):** Follow [references/project-structure.md](references/project-structure.md) — when adding a module under `novelforge_runtime/web/modules/`, use native ES2022 exports + IME-safe listeners, register it in `_STATIC_FILES` inside `novelforge_runtime/web.py`, document its contract in `references/vendor-contracts.md`, and add/verify HTTP 200 test coverage. An optional module must degrade gracefully (core authoring stays operational when it is absent, disabled, or lazily loaded); the registration point in `app.js` must guard optional imports/hooks cleanly and avoid tight coupling to internal module state.
