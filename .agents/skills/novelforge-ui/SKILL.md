---
name: novelforge-ui
description: Design, build, and audit NovelForge UI 2.1 Authoring Desk (3-pane workspace, AutumnNote Plus editor, Paper/Obsidian/Sepia themes, Corkboard/Plot Grid, Inline Diff, and global writing ergonomics) in strict vanilla HTML/CSS/JS.
compatibility: Vanilla HTML5/CSS3/ES6+ in novelforge_runtime/web/ only. No React, Tailwind, build steps, or CDNs. Strict CSP script-src 'self'.
---

# NovelForge UI 2.1 — Authoring Desk Skill

Apply these rules whenever designing, implementing, refactoring, or auditing `novelforge_runtime/web/`.

## 1. Architecture, Security & Engine Contract
- **Zero-Build Local Stack:** Strictly vanilla HTML/CSS/JS (`index.html`, `style.css`, `app.js`) served over loopback (`127.0.0.1:8765`). Any new static asset in `novelforge_runtime/web/` MUST be added to the Python server static whitelist.
- **AutumnNote Plus v4.3.1:** Use local `vendor/autumnnote.umd.js` and `vendor/autumnnote.css` (supports Ukrainian + 9 locales and `themeVars` API for the 5 `Sheet style` parameters).
- **Strict CSP & XSS Safety:** Zero inline `<script>` or `onclick` handlers (`script-src 'self'`). Never assign untrusted user/LLM prose or entity fields to raw `innerHTML`; use `textContent`, safe DOM builders, or AutumnNote's built-in sanitizer.
- **Optimistic Locking & Audit:** Every mutating REST call MUST pass `expected_version` (handling `VersionConflict` cleanly) and a clear `reason`.

## 2. Dual-Mode Surface Philosophy ("Operate" + "Read")
- **Chrome Panels (`Navigator` & `Inspector` — Operate Mode):** Compact 8pt grid (`4px/8px/12px/16px`), `1px` hairline borders, clear active indicators, and subtle tonal steps so sidebars stay visually quieter than the central sheet.
- **Writing Surface (`AutumnNote Plus` & `Sheet style` — Read Mode):** Distraction-free editorial canvas respecting user sheet background, font family, font size, line height, and readable measure (`45ch–75ch`). Keep AI controls, diffs, and metadata unobtrusive until invoked.
- **Quiet Status Bar:** Keep bottom status indicators (word count, verified SQLite backup status, active profile/provider) at `opacity: 0.65` during active typing and restore full opacity on hover.
- **Anti-Slop Rule:** Never use generic AI decorative gradients, glassmorphism blur over prose, oversized rounded cards, or bouncy spring animations.

## 3. Theme Tokens, Typography & WCAG 2.2 Ergonomics (`Paper` / `Obsidian` / `Sepia`)
- **Reuse Existing CSS Variables:** Inspect `novelforge_runtime/web/style.css` first; never hardcode hex/rgb colors.
- **Refined Palettes & Contrast:**
  - `Paper`: warm off-white sheet (avoid harsh `#FFFFFF`), deep charcoal ink (prose contrast 7:1 or higher), slate hairlines.
  - `Sepia`: warm parchment background with high-contrast dark umber ink (contrast 4.5:1 or higher on muted tabs and badges).
  - `Obsidian`: deep neutral graphite (avoid `#000000` halation) with soft off-white prose text.
  - Muted metadata, timestamps, and tree connectors must maintain at least 3:1 contrast across all themes.
- **Typographic Precision:** Apply `font-variant-numeric: tabular-nums` to word counts, draft versions (`v1`, `v2`), event IDs (`E#`), and timelines so numbers never jitter.
- **Touch, Pointer & Focus Targets:** Keep interactive targets (tree toggles, tabs, candidate actions) at least `28px` high with clear `:focus-visible` outlines (never `outline: none` without replacement) and consistent `1.5px`-stroke SVG icons.
- **Motion Performance:** Animate ONLY `transform` and `opacity` (`120ms–180ms ease-out`); never animate `width`, `height`, `top`, or `left`. Honor `prefers-reduced-motion`.

## 4. Layout, Scale & Short Viewports
- **3-Pane Geometry:** Maintain independent scroll containers for `Navigator`, `Writing Surface`, and `Inspector`. Never let body scroll break pane docking or `Zen` mode.
- **Resizing & Persistence:** Preserve splitter resizing and `localStorage` state restoration with safe `min-width` bounds.
- **Short Viewports (720px height or less):** Keep header bars compact, allow Inspector tabs and modals to scroll internally, and keep primary actions (`Accept`, `Reject`, `Save`, `Generate`) visible without clipping.
- **View Switching (`Editor` / `Corkboard` / `Plot Grid` / `Split-Screen`):** Switching central views must preserve current branch, active selection, and unsaved draft state.
- **Large Manuscripts & Empty/Error States:** Use virtualized rendering or batched DOM fragments for large manuscripts (50+ chapters / 200+ scenes). Every list, timeline, and search panel must render an actionable empty state and non-destructive error banner on API failure.

## 5. Backend-Backed Authoring & Canon Patterns (Adapter 0.1.16)
- **Nested Tree & Drag-and-Drop (`Project → Series → Book → Arc → Chapter → Scene`):** Show explicit drop indicators (`before` / `inside` / `after`), enforce optional Series/Arc rules, roll back optimistically on `VersionConflict`, and provide keyboard move shortcuts (`Alt+Up/Down`) plus context menu actions.
- **Backend Analytics Overlays (Do Not Re-implement in JS):**
  - Wire editorial highlights and Inspector diagnostics to `AnalyticsMixin`: `find_repeated_phrases()` (tautology overlay), `analyze_writing_metrics()` (dialogue/character frequency), `audit_narrative_threads()` (unclosed promises/seeds), `get_entity_state_at_event()` (point-in-time continuity receipts), and `SCENE.hooks` cliffhanger indicators.
  - Support clicking entity mentions inside the editor to open the quick entity card, and provide a `Mobile Reader Preview` preset (`~375px` column width) inside `Sheet style`.
- **Inline Diff & Cross-Branch Compare:** Wire `diff_drafts()` (`Unified` / `Split` toggle) using theme-aware tints + border cues (never color-only) with 1-click child Candidate creation and non-destructive `Split / Merge Scene` or `Darlings` snippet recovery.
- **Writer Trust & Archivist Clarity:** Clearly distinguish non-destructive actions (`Canon Extract` → `Approve` → explicit `Apply` via `/api/canon-proposals`, `Continuity`, `Integrity Audit`) from `Writer` prose generation. Support streaming progress, cancellation, and explicit saving of ephemeral `Planner` / `Continuity Editor` / `Line Editor` / `Reader` reports into `agent_reports`.
- **Global Serialization & Publishing Ergonomics (Asia / NA / EU / AU Standards):**
  - **Mobile Pacing & Episode Target (Asia):** Inside `Mobile Reader Preview` (`~375px`), highlight overly dense paragraphs (exceeding ~5 mobile lines) and show an optional episode word/character target meter in the status bar.
  - **Provenance Badges & Clean Export (North America):** Display clear origin badges (`Human`, `AI Candidate`, `Manual Patch`) in draft history using `writing_scene_drafts` provenance, and offer `Clean Manuscript` vs `Full Story Bible` presets for `export_branch_markdown()`.
  - **Passive Thread Reminders (Europe):** Surface unclosed `audit_narrative_threads()` (`promise`/`thread`/`seed`) passively in the Inspector on scene load without interrupting active typing.
  - **Unsaved Draft Guard (Offline Resilience):** Protect dirty editor buffers with a `beforeunload` guard and clear unsaved state markers on the active tree item.



## 6. Keyboard Coexistence, ARIA & Multilingual Resilience (i18n)
- **Protect Editor Input:** When focus is inside `AutumnNote Plus` (`contenteditable` or active `@mention`/`/` popover), single-key or arrow shortcuts MUST NOT intercept typing. Only reserved global shortcuts (`Ctrl+K`, `Ctrl+S`, `Escape`) may trigger.
- **Command Palette (`Ctrl+K`) & Modals:** Trap focus inside open dialogs, restore focus on `Escape`, and distinguish workspace commands (`>`) from FTS5 `/api/search` results (manuscript, notes, canon).
- **ARIA Roles:** Use semantic roles (`tree`, `treeitem`, `tablist`, `tab`, `tabpanel`, `dialog`).
- **Multilingual Resilience (i18n):** Accommodate longer strings (Ukrainian, Russian, German) without overflowing tabs or tree rows (`text-overflow: ellipsis` + `title`).

## 7. Two-Pass Implementation & Audit Loop
1. **Pass 1 (Structure & Contract):** Build semantic HTML, safe DOM rendering (zero raw `innerHTML` for user/LLM text), `expected_version` + `reason` wiring, static asset whitelist updates, and keyboard navigation.
2. **Pass 2 (Critique & Polish):** Audit across `Paper` / `Obsidian` / `Sepia` and `720px` height; remove visual clutter and apply progressive disclosure (`<details>`/accordions) to advanced diagnostics so the writing surface stays calm.
