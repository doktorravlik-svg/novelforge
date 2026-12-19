# NovelForge Project Structure & Extension Modules (`references/project-structure.md`)

Reference for the core repository layout, existing ES2022 modules, and rules for connecting optional/pluggable modules without coupling them into `design-tokens.md`.

## 1. Core Skeleton & Entry Points
* **Repository Root:**
  * `Plan.md` — single living development plan (phase gates, status, changelog, Next Step).
  * `AGENTS.md` — mandatory session protocol, CSP/security rules, git hygiene, and verification commands.
  * `REPORT_AUDIT_FIXES.md` — append-only historical audit log.
  * `AUDIT_CHECKLIST.md` — UI & Runtime quality, compatibility, and security checklist.
  * `novelforge_contract.schema.json` & `novelforge_fields.registry.json` — single source of truth for API/data fields.
  * `NovelForge_v2.2.4.json` & `presets_catalog.json` — read-only baseline presets.
  * `test_novelforge_complete.py` & `tests/` (78 test files) — verification suites (HTTP static delivery, i18n, analytics, JS/AST checks, Markdown XSS/E2E gates, Phase 6–8 suites).
* **Python Packages:**
  * `novelforge_adapter/` — SQLite storage layer, migrations (`Schema 0.1.17`), branches, writing hierarchy, drafts, candidates, canon proposals, `AnalyticsMixin`, `SearchMixin` (FTS5 + `morphology.py`), `AgentRole` reports, and orchestration.
  * `novelforge_runtime/` — loopback HTTP server (`web.py`, `127.0.0.1:8765`), CSP headers, `_STATIC_FILES` asset whitelist, LLM providers/routing, exporter/importer, canon extractor, MCP server, and backups.
  * `runtime_py/` — embedded portable CPython runtime for Windows (`python.exe`, `python314.dll`).
* **Frontend Core (`novelforge_runtime/web/`):**
  * `index.html` — semantic shell, landmarks, `<template>` definitions, and core DOM anchors (`#navigatorPane`, `#writingPane`, `#inspectorPane`, native `<dialog>` overlays).
  * `style.css` — flat CSS cascade (no `@import`, no `@layer`, no native CSS nesting), themes (`obsidian`, `paper`, `sepia`), and primitives defined in `references/design-tokens.md`.
  * `app.js` — application bootstrap, state/version coordination, `WRITING_VIEWS`, global shortcuts, overlay focus management, and orchestration of feature modules.
  * `global.d.ts` & `jsconfig.json` — zero-build JSDoc/TypeScript type checking (`checkJs: true`, `target: ES2022`).
  * `locales/*.json` & `regions.json` — 8 UI localization dictionaries (`de`, `en`, `fr`, `ja`, `ko`, `ru`, `uk`, `zh`, auto-discovered via `/api/locales`) and 12 regional formatting profiles.
  * `vendor/` — audited standalone local libraries (`AutumnNote Plus v4.3.1` [MIT], `marked 18.4.0` [MIT], `DOMPurify 3.5.1` [MPL-2.0 OR Apache-2.0], `SortableJS 1.15.7` [MIT, lazy], `Lucide 1.92.0` `icons.svg` [ISC], and editor toolbar i18n bundles) tracked in `vendor-manifest.json` and `THIRD_PARTY_NOTICES.md`.
  * `companion.css` & `modern-layer.css` — styles for additive UI layers (`companion.js`, `modern-layer.js`). **Rule:** Do not add new classic global scripts; implement all future features as ES2022 modules under `modules/*.js`.

## 2. Active & Pluggable ES2022 Modules (`novelforge_runtime/web/modules/*.js`)
Feature logic is modularized into native browser ES2022 modules (40 modules total; zero bundlers, zero relative bare imports to unwhitelisted files):
* **Core Adapters & Rendering:**
  * `modules/editor.js` — public API, `openDraft()`, Paragraph Focus (`CSS.highlights`), and `--ed-*` theme/sheet wrapper around `AutumnNote Plus v4.3.1`.
  * `modules/markdown.js` — fail-closed two-layer Markdown renderer (`marked` + `DOMPurify` returning a sanitized `DocumentFragment`).
  * `modules/highlights.js`, `modules/mentions.js`, `modules/regexpost.js`, `modules/findreplace.js` — editor overlays, `@mention` popovers, ruby/regex post-processing, and search/replace.
* **Shell, Navigation & State:**
  * `modules/state.js`, `modules/workspace.js`, `modules/navigator.js` (`role="tree"`, DnD, `Alt+Up/Down`), `modules/dom.js`, `modules/statusboard.js`, `modules/details.js`, `modules/shortcuts.js`, `modules/palette.js` (`Ctrl+K`), `modules/i18n.js` (`t()`, `toolbarLangFor()`), `modules/diagnostics-bootstrap.js`.
* **Authoring Views & Story Structure:**
  * `modules/corkboard.js`, `modules/plotgrid.js`, `modules/sceneblueprint.js`, `modules/scenehud.js`, `modules/scenesplitmerge.js`, `modules/rewrite.js`, `modules/branchcompare.js`, `modules/branchgraph.js`.
* **Canon, Agents, Presets & I/O:**
  * `modules/api.js`, `modules/agents.js`, `modules/canon.js`, `modules/entities.js`, `modules/continuity.js`, `modules/lore.js`, `modules/receipts.js`, `modules/worldinfo.js`, `modules/presets.js`, `modules/presets_model.js`, `modules/settings.js`, `modules/help.js`, `modules/import.js`, `modules/export.js`.
* **Additive Layers (ES Module Entry Points):**
  * `modules/companion.js` & `modules/modern-layer.js` — Pulse productivity dock, Text Lens, TTS controls, `NF_TOAST`, and shortcuts `<dialog>`.
* **Future Optional Modules:**
  * Any new feature modules follow the same `novelforge_runtime/web/modules/*.js` convention and plug into `app.js` through explicit initialization hooks, DOM slot anchors, or event delegation rather than mutating internal state of unrelated modules.

## 3. Rules for Connecting Additional Modules
1. **Graceful Degradation (Optionality):** Core authoring (`Book/Chapter/Scene`, `Freeform`, `RP`, draft saving, theme/language switching) must remain operational if an optional module is disabled, absent, or loaded lazily on demand.
2. **Lazy Loading for Heavy Features:** Modules triggered only by specific user actions (or vendor bundles exceeding the 50 KB raw threshold, such as `sortable.min.js`) must load via dynamic `import()` on explicit user action, with manifest metadata (`loading: "lazy"`, `load_trigger`) and cold-start test coverage.
3. **Strict CSP & Input Safety:**
   * No inline `on*=` attributes in HTML templates, no `<style>` injection, no `eval`/`new Function`.
   * Guard all keyboard listeners with `if (e.isComposing || e.keyCode === 229) return;` and avoid intercepting typing while focus is inside `.an-editable` or active popovers.
   * Render untrusted text via `textContent` / safe DOM builders and pass `expected_version` + audit `reason` on state-mutating API calls.
4. **Single Registration & Documentation Gate:**
   * Register every new `.js`, `.css`, or `vendor/` asset in `_STATIC_FILES` inside `novelforge_runtime/web.py`.
   * Document its public exports, DOM hooks, and failure mode in `references/vendor-contracts.md` and the repository layout reference.
   * Add or update an HTTP 200 delivery test (and cold-start / functional test where applicable).
