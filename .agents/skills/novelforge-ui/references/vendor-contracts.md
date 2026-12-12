# NovelForge Vendor & Module Contracts (`references/vendor-contracts.md`)

Single source of truth for third-party libraries in `novelforge_runtime/web/vendor/` and internal ES2022 modules in `novelforge_runtime/web/modules/*.js`. Read this alongside `references/project-structure.md` and `references/design-tokens.md` before adding, updating, or wiring front-end dependencies.

## 1. Approved Vendor Assets (`novelforge_runtime/web/vendor/`)

### Governance & Packaging Rules
* **Immutable Vendor Files:** Never edit or patch files inside `vendor/*` directly. Treat them as immutable third-party assets verified against `vendor-manifest.json`; all theme, layout, and API adaptations belong in `novelforge_runtime/web/modules/*.js` or `style.css`.
* **Standalone Bundles Only:** Only audited single-file/dist bundles with zero transitive dependencies, zero bare/relative external imports, zero dynamic chunk loaders, and zero manually excised imports are permitted. Accepted licenses: `MIT`, `BSD`, `Apache-2.0`, `ISC`, or `MPL-2.0`.
* **Lazy Loading Threshold (> 50 KB):** Optional vendor bundles or feature modules exceeding 50 KB raw must be lazy-loaded via dynamic `import()` on explicit user action, recorded in `vendor-manifest.json` with `loading: "lazy"` and `load_trigger`, and covered by a cold-start test.
* **Derived Assets:** Copied design tokens, individual SVGs, or partial CSS extracts are tracked separately in `vendor-manifest.json` as `derived-asset` / `token-extract` with upstream provenance and license, introducing zero runtime dependencies.

### Approved Third-Party Inventory
*(Verify exact raw byte sizes, SHA-256 hashes, and audit dates against `novelforge_runtime/web/vendor-manifest.json` when updating vendor files.)*

| Library | Version | License | Local Files | Role & Integration Boundary |
|---|---|---|---|---|
| **AutumnNote Plus** | `4.3.1` | Internal (local bundle) | `vendor/autumnnote.umd.js`, `vendor/autumnnote.css` | Rich/prose editor core; wrapped exclusively by `modules/editor.js` |
| **marked** | `18.4.0` | `MIT` | `vendor/marked-18.4.0.umd.js` | Markdown parser; invoked exclusively inside `modules/markdown.js` |
| **DOMPurify** | `3.5.1` | `MPL-2.0` OR `Apache-2.0` | `vendor/purify-3.5.1.min.js` | HTML sanitizer (`RETURN_DOM_FRAGMENT`); invoked exclusively inside `modules/markdown.js` |
| **Editor Toolbar i18n** | `4.3.1` | Internal (local bundles) | `vendor/i18n/*.umd.js` | 10 toolbar locale bundles (`de`, `es`, `fr`, `id`, `ja`, `ko`, `ru`, `uk`, `vi`, `zh`) + built-in `en` |

## 2. Vendor Integration Contracts & Quirks

### AutumnNote Plus v4.3.1 (`modules/editor.js`)
* **DOM Mount & Z-Index Ladder:** Mounts `.an-container` as a **next sibling** of `#editor` (not a child inside `#editor`) and renders floating dropdowns/modals inside `.an-portal`. Style via `#editor + .an-container ...` and `.an-portal ...`, keeping `.an-portal` in the `1000–1500` z-index tier (above sticky pane headers at `10–15` and diagnostics popovers at `120`, below Command Palette / modal `<dialog>` at `2000`).
* **Theming & Toolbar:** Accepts `themeVars` and `toolbarOverflow: "wrap"` through `modules/editor.js`. Because vendor CSS sets light defaults on `.an-toolbar`, `.an-btn`, and `.an-select`, override them in `style.css` using semantic tokens (`--panel`, `--text`, `--field-line`) for `obsidian`, `paper`, and `sepia` parity.
* **Toolbar Locales vs. App UI Dictionaries:** Keep editor toolbar i18n (`11` total languages: built-in `en` + `10` bundles including `es`, `id`, `vi`) strictly separate from app `ui_lang` dictionaries (`8` languages in `locales/{de,en,fr,ja,ko,ru,uk,zh}.json`). Backfill any missing upstream keys from `en` upon registration and fall back cleanly to `en` when no matching bundle exists.
* **Focus & Keyboard Safety:** Focuses the `contenteditable` root (`.an-editable`), so `:has(> div:focus-within)` will not match individual paragraph blocks. While `.an-editable` or an active `@mention` / `/` popover holds focus, single-key and arrow shortcuts must not intercept typing (only global chords such as `Ctrl+K`, `Ctrl+S`, and `Escape` apply).

### Markdown & Sanitization (`modules/markdown.js`)
* **Fail-Closed Pipeline:** Use `marked` + `DOMPurify` exclusively inside `modules/markdown.js` to return a sanitized `DocumentFragment` (`RETURN_DOM_FRAGMENT`).
* **Zero Direct Raw Sinks:** Never call `marked` or `DOMPurify` directly in `app.js` or other modules, and never assign Markdown output via raw `.innerHTML`. Any allowlist updates in `modules/markdown.js` must remain compatible with the two-layer security tests (`tests/test_markdown_html_safe.py` and `tests/test_markdown_preview_e2e.py`).

## 3. Internal ES2022 Module Contracts (`novelforge_runtime/web/modules/*.js`)

Every existing and future module in `novelforge_runtime/web/modules/` must obey the following contract:
1. **Static Whitelist Registration:** Register every new `.js` file in `_STATIC_FILES` inside `novelforge_runtime/web.py` and cover it with an HTTP 200 delivery test.
2. **Explicit Export Inspection:** Inspect a module's actual exported functions, constants, and signatures before wiring callers in `app.js` or sibling modules.
3. **Zero-Build ES2022 & CSP Compliance:** Use native ES module `import` / `export` with relative `.js` paths, zero CDN URLs, no inline `on*=` attributes, no `<style>` tag injection, no `eval`/`new Function`, and no `navigator.userAgent` sniffing.
4. **IME & Input Safety:** Guard every `keydown` handler with `if (e.isComposing || e.keyCode === 229) return;` and render all untrusted user/LLM strings via `textContent` or safe DOM builders.
5. **Graceful Optionality:** Optional or lazy-loaded modules must plug into `app.js` via explicit initialization hooks or DOM anchors so core authoring (`Book/Chapter/Scene`, `Freeform`, `RP`, saving, themes, and locales) continues working if an optional module is disabled or deferred.
6. **Additive UI Layers Contract:**
   * **Status Bar & i18n Hygiene:** Every key read via `NF_I18N.t(...)` (including status-bar goal counters such as `companion.goalToday`) must be defined in all 8 `locales/*.json` dictionaries. Never render raw key names or placeholder dot strings (`………`) inside active `role="status"` / `aria-live` containers.
   * **Modal Dialog Tier & Legacy Dismissal:** Native `<dialog>` elements created by additive layers (e.g., `dialog.nf-companion-confirm`, shortcuts modal) must sit in the `2000` z-index tier, carry an accessible name (`aria-labelledby` or `aria-label`), set `closedby="any"` alongside explicit `Escape`/backdrop handlers for Chrome 109 / Firefox 115 ESR, and restore focus to `document.activeElement` on close.

### Current ES2022 Modules Inventory (`novelforge_runtime/web/modules/*.js`)
* **Core State, Shell & Navigation:** `state.js`, `workspace.js`, `navigator.js`, `dom.js`, `statusboard.js`, `details.js`, `shortcuts.js`, `palette.js`, `i18n.js`
* **Editor, Prose & Markdown:** `editor.js` (sole AutumnNote wrapper), `mentions.js`, `markdown.js` (sole `marked` + `DOMPurify` adapter)
* **Authoring, Canon & Diagnostics:** `api.js`, `agents.js`, `canon.js`, `entities.js`, `continuity.js`, `diagnostics-bootstrap.js`
* **Future / Pluggable Modules:** Any additional modules added under `novelforge_runtime/web/modules/` (e.g., specialized diff, board, or view modules) must follow the same whitelist, lazy-loading (`> 50 KB`), export-inspection, CSP, and IME rules above.

### Existing Additive Classic Scripts (Do Not Add New Classic Globals)
* `modern-layer.js` + `modern-layer.css` (`NF_TOAST` toast stack kinds `good|info|bad` with optional `{label, onClick}` action, `NF_MODERN_LAYER.openShortcuts`, shortcuts `<dialog closedby="any">`) and `companion.js` + `companion.css` (Pulse productivity dock + Text Lens + compact TTS listen panel merged into `nf-companion-*`; `window.NF_COMPANION = {toggleTab, open, close, isOpen}`; status-bar chip, `nf-pulse-v1` / `nf-lens-v1` `localStorage` state, `.an-editable` input observation, native reset-confirm `<dialog>`).
* Both are loaded after `app.js`, registered in `_STATIC_FILES`, degrade gracefully when absent, use only `NF_I18N.t('companion.*' / 'shortcuts.*')` keys (83 companion keys × 8 locales), build DOM/SVG via `createElement` / `textContent` (zero `innerHTML` sinks), and never mutate `app.js` internals. Legacy prototype files `ui-pulse.*`, `ui-lens.*`, and `ui-proof.*` were removed on 2026-12-11 and must not be loaded.