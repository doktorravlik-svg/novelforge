# Local Vendor & Internal Module Contracts

## 1. Local Vendor Assets (`novelforge_runtime/web/vendor/`)
* **Never Modify `vendor/`:** Treat `vendor/*` files as immutable third-party assets verified against `vendor-manifest.json` (`autumnnote-plus` 4.3.1, `marked` 18.4.0, `dompurify` 3.5.1). Never edit files inside `vendor/` directly; wrap and adapt them in `modules/*.js`.
* **AutumnNote Plus v4.3.1 (`vendor/autumnnote.umd.js` + `vendor/autumnnote.css`):**
  * **DOM Quirks & Z-Index Ladder:** Mounts `.an-container` as a **next sibling** of `#editor` (not inside `#editor`), and mounts floating dropdowns/modals in `.an-portal`. Style via `#editor + .an-container ...` or `.an-portal ...`, keeping `.an-portal` in the `1000–1500` z-index tier (above sticky headers `10–15` and diagnostics popovers `120`, below Command Palette / modal `<dialog>` at `2000`).
  * **Theming & Toolbar:** Accepts `themeVars` and `toolbarOverflow: "wrap"` via `modules/editor.js`. Vendor CSS defines light defaults on `.an-toolbar`, `.an-btn`, and `.an-select` — override them in `style.css` using `--panel`, `--text`, and `--field-line` for `Obsidian` theme parity.
  * **Features & Toolbar Locales (`vendor/i18n/*.umd.js`):** Supports bubble toolbar, `@mention` trigger (`.an-mention`), slash commands, find & replace, and 10 local i18n bundles (`de`, `fr`, `es`, `id`, `ja`, `ko`, `vi`, `zh` from upstream plus local `ru` and `uk` bundles alongside built-in `en`). Keep toolbar i18n strictly separate from app `ui_lang` (`locales/{de,en,fr,ja,ko,ru,uk,zh}.json`), fill any upstream missing keys from `en` on registration, and fall back cleanly to `en` when no matching bundle exists.
  * **Focus & Keyboard Limitation:** Focuses the `contenteditable` root (`.an-editable`), so `:has(> div:focus-within)` does not match individual paragraph blocks. When `.an-editable` or an active `@mention`/`/` popover holds focus, do not let single-key or arrow shortcuts intercept typing (only `Ctrl+K`, `Ctrl+S`, `Escape`).
* **Markdown & Sanitization (`vendor/marked-18.4.0.umd.js` + `vendor/purify-3.5.1.min.js`):** Used exclusively through `modules/markdown.js` to produce sanitized DOM fragments (`RETURN_DOM_FRAGMENT`). Never invoke `marked` or `DOMPurify` directly with raw `.innerHTML` outside `modules/markdown.js`[cite: 2, 3, 4].

## 2. Internal ES Modules (`novelforge_runtime/web/modules/*.js`)
Because `novelforge_runtime/web/modules/` is actively expanding alongside new features, every existing and future module must follow these rules:

* **Static Whitelist Registration:** Register every new `.js` file in `novelforge_runtime/web/modules/` inside `_STATIC_FILES` in `novelforge_runtime/web.py` and verify HTTP 200 delivery.
* **Inspect Exports Before Calling:** Always check exported functions/constants and signatures in a module before wiring callers in `app.js` or other modules.
* **Zero-Build ES2022 & Input Safety:** Use native ES modules (`import` / `export`) with relative `.js` paths, zero external CDN URLs, no `navigator.userAgent` sniffing, safe DOM builders / `textContent` for untrusted text, and `if (e.isComposing || e.keyCode === 229) return;` in every `keydown` handler.

### Current Modules Inventory
* **Core State, Shell & Navigation:** `state.js`, `workspace.js`, `navigator.js`, `dom.js`, `statusboard.js`, `details.js`, `shortcuts.js`, `palette.js`, `i18n.js`
* **Editor, Prose & Markdown:** `editor.js` (sole AutumnNote wrapper), `mentions.js`, `markdown.js` (sole `marked` + `DOMPurify` / `RETURN_DOM_FRAGMENT` adapter)
* **Authoring, Canon & Diagnostics:** `api.js`, `agents.js`, `canon.js`, `entities.js`, `continuity.js`, `diagnostics-bootstrap.js`
* **Future Modules:** Any new module added to `novelforge_runtime/web/modules/` (such as view/diff/board modules when introduced) must obey the same whitelist, export-inspection, CSP, and IME rules above[cite: 2, 3, 4].