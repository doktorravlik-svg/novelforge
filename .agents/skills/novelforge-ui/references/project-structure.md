# NovelForge Project Structure & Extension Modules (`references/project-structure.md`)

Reference for the core skeleton, directory layout, and rules for connecting optional/pluggable modules without coupling them into `design-tokens.md`.

## 1. Core Skeleton & Entry Points
* **Repository Root:**
  * `Plan.md` — single living development plan (phase gates, status, changelog, Next Step).
  * `AGENTS.md` — mandatory session protocol, CSP/security rules, git hygiene, and verification commands.
  * `REPORT_AUDIT_FIXES.md` — append-only historical audit log.
  * `test_novelforge_complete.py` & `tests/` — verification suites (HTTP static delivery, i18n, analytics, JS/AST checks, Markdown XSS/E2E gates).
* **Frontend Core (`novelforge_runtime/web/`):**
  * `index.html` — semantic shell, landmarks, `<template>` definitions, and core DOM anchors (`#navigatorPane`, `#writingPane`, `#inspectorPane`, `<dialog>` overlays).
  * `style.css` — flat CSS cascade (no `@import`, no native CSS nesting), themes (`obsidian`, `paper`, `sepia`), and primitives defined in `references/design-tokens.md`.
  * `app.js` — application bootstrap, state/version coordination, global shortcuts, overlay focus management, and orchestration of feature modules.
  * `locales/*.json` & `regions.json` — UI localization dictionaries (`ui_lang`, auto-discovered via `/api/locales`) and regional formatting profiles.
  * `vendor/` — audited standalone local libraries (`AutumnNote Plus v4.3.1`, `marked`, `DOMPurify`, editor toolbar i18n bundles) tracked in `vendor-manifest.json`.
* **Backend Server & Whitelist (`novelforge_runtime/`):**
  * `web.py` — local loopback server (`127.0.0.1:8765`), CSP headers, API routing, and the explicit `_STATIC_FILES` asset whitelist.
  * `modern-layer.js` + `modern-layer.css` & `companion.js` + `companion.css` — additive classic scripts loaded after `app.js` providing toast notifications (`NF_TOAST`), shortcuts `<dialog>`, Pulse productivity dock, Text Lens, and TTS controls without mutating `app.js` internals. **Rule:** Do not add new classic global scripts; implement all future features as ES2022 modules under `modules/*.js`.


## 2. Pluggable & Feature Modules (`novelforge_runtime/web/modules/*.js`)
Feature logic is split out of `app.js` into native browser ES2022 modules (zero bundlers, zero relative bare imports to unwhitelisted files):
* **Core Adapters:**
  * `modules/editor.js` — public API and `--ed-*` theme/sheet wrapper around `AutumnNote Plus v4.3.1`.
  * `modules/markdown.js` — fail-closed Markdown renderer (`marked` + `DOMPurify` returning a sanitized `DocumentFragment`).
* **Domain & Workspace Modules (existing and optional):**
  * Existing feature modules (e.g., `tree_dnd.js`, `diff_view.js`, `corkboard.js`, or additional domain views/overlays) live under `novelforge_runtime/web/modules/*.js`.
  * New optional modules follow the same directory convention and plug into `app.js` through explicit initialization hooks, DOM slot anchors, or event delegation rather than mutating internal state of unrelated modules.

## 3. Rules for Connecting Additional Modules
1. **Graceful Degradation (Optionality):** Core authoring (`Book/Chapter/Scene`, `Freeform`, `RP`, draft saving, theme/language switching) must remain operational if an optional module is disabled, absent, or loaded lazily on demand.
2. **Lazy Loading for Heavy Features:** Modules triggered only by specific user actions (or vendor bundles exceeding the 50 KB raw threshold) should load via dynamic `import()` on explicit user action, with manifest metadata (`loading: "lazy"`, `load_trigger`) and cold-start test coverage.
3. **Strict CSP & Input Safety:**
   * No inline `on*=` attributes in HTML templates, no `<style>` injection, no `eval`/`new Function`.
   * Guard all keyboard listeners with `if (e.isComposing || e.keyCode === 229) return;` and avoid intercepting typing while focus is inside `.an-editable` or active popovers.
   * Render untrusted text via `textContent` / safe DOM builders and pass `expected_version` + audit `reason` on state-mutating API calls.
4. **Single Registration & Documentation Gate:**
   * Register every new `.js`, `.css`, or `vendor/` asset in `_STATIC_FILES` inside `novelforge_runtime/web.py`.
   * Document its public exports, DOM hooks, and failure mode in `references/vendor-contracts.md`.
   * Add or update an HTTP 200 delivery test (and cold-start / functional test where applicable).