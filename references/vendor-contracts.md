# NovelForge Vendor & Module Contracts

Reference for audited third-party libraries and optional module contracts used in `novelforge_runtime/web/vendor/` and `novelforge_runtime/web/modules/*.js`.

## 1. Approved Vendor Libraries
Only official standalone single-file/dist bundles are permitted (zero transitive dependencies, no relative/bare imports, no chunk loading, no manually excised imports). Accepted licenses: MIT / BSD / Apache-2.0 / ISC.

| Library | Version | License | Raw Size | SHA-256 | Check Date | Upstream URL | Notes |
|---|---|---|---|---|---|---|---|
| AutumnNote Plus | v4.3.1 | Internal (no npm SRI) | — | — | — | Local `vendor/autumnnote.umd.js` + `autumnnote.css` | Preserved as-is; never patched internally |
| marked | 18.4.0 | MIT | — | — | — | npm SRI published | Used only via `modules/markdown.js` |
| DOMPurify | 3.5.1 | MPL-2.0 OR Apache-2.0 | — | — | — | npm SRI published | Used only via `modules/markdown.js` |
| Editor toolbar i18n bundles | — | — | — | — | — | `vendor/i18n/*.umd.js` | `es`/`id`/`vi` have toolbar locale but no UI dictionary |

## 2. Module Contract Guidelines
* Every new module is documented here with its public exports, DOM hooks, and failure mode.
* Modules over 50 KB raw are lazy-loaded via dynamic `import()` on explicit user action, recorded in `vendor-manifest.json` as `loading: "lazy"` with `load_trigger`, and covered by a cold-start test.
* Derived assets (copied design tokens, individual SVGs, partial CSS) are recorded separately as `derived-asset`/`token-extract` with provenance and license, with no runtime dependency.