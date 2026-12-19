# Safe Markdown Preview — integration and security plan

**Date:** 2026-12-04  
**Repository:** doktorravlik-svg/novelforge  
**Branch:** `work/novelforge-output-contract-e1-e8`  
**Status:** first Agent Report Preview implementation slice is committed and CI-verified; manual Windows/browser validation remains pending.

## 1. Current-state findings

- The standalone UI has no Markdown renderer or Markdown preview today.
- Agent Reports are already exported as Markdown, but the live UI deliberately displays report text in escaped `<pre>` elements. Candidate content is also escaped in the Candidate list and edited through a textarea. This is safe plain-text presentation, not a current Markdown-XSS defect.
- The local server uses an explicit static asset allowlist in `novelforge_runtime/web.py`; every new JS asset must be added there and tested through HTTP.
- Response CSP is self-only for scripts/styles (`script-src 'self'; style-src 'self'`), with no `unsafe-inline`, `unsafe-eval`, CDN or dynamic script loading. Local vendor files fit this model without changing CSP.
- Native ES modules already work without a bundler. The preview feature must not introduce a framework, build step, npm runtime requirement or changes to Adapter/Runtime APIs.

## 2. Library assessment

### Marked

- Official project: https://github.com/markedjs/marked
- Current release checked: **18.4.0** (2026-11-30); package metadata reports zero runtime dependencies.
- License: **MIT**.
- Marked supports browser use and ESM/UMD package builds. The generated browser distribution is not committed in the source Git tree; it is distributed in the npm package. Vendor the exact browser build from the pinned package release, not source files assembled by hand.
- **Security constraint:** Marked explicitly does not sanitize HTML. Never assign its output directly to `innerHTML`; always pass output through DOMPurify.

### DOMPurify

- Official project: https://github.com/cure53/DOMPurify
- Version checked: **3.5.1**.
- License: **Apache-2.0 OR MPL-2.0** (dual-licensed; retain both upstream license texts/notices).
- The official `dist/purify.min.js` file is **31,296 bytes** in the tagged Git tree. The ESM distribution is substantially larger (89,068 bytes); prefer the minified browser build if the UMD integration path is selected.
- DOMPurify is DOM-based and allowlist-driven. It supports returning a DocumentFragment, which allows the UI to insert sanitized nodes with `replaceChildren` rather than assigning a string to an HTML sink.
- Do not disable sanitization or enable unknown protocols, data URIs, SVG, MathML, custom elements, style attributes or template parsing.

## 3. Recommended integration boundary

Start with **Agent Report Preview only**. Agent Reports already have a Markdown export representation and currently appear as plain text. Do not silently reinterpret manuscript Candidate text as Markdown in this slice. Candidate preview can be considered separately after authoring UX review.

Proposed files:

- `novelforge_runtime/web/modules/markdown.js` — small wrapper exposing `renderMarkdownFragment(source)` and a documented size limit.
- `novelforge_runtime/web/vendor/marked-18.4.0.min.js` — pinned upstream browser build.
- `novelforge_runtime/web/vendor/purify-3.5.1.min.js` — pinned upstream minified browser build.
- `novelforge_runtime/web/vendor/THIRD_PARTY_NOTICES.md` — exact versions, upstream URLs, licenses and local modifications (ideally none).
- Agent Reports UI — explicit Preview / Plain text toggle; preserve Copy and Export Markdown actions.
- `web.py` — explicit allowlist entries for the vendor assets and `modules/markdown.js`.

Use classic external script tags for the two pinned UMD assets before the existing `type="module"` app entry, then import the small local wrapper from `app.js`. This avoids build tooling and avoids depending on package-internal ESM resolution. If package artifact verification reveals a compatibility issue, stop and reassess rather than hand-assembling a bundle.

## 4. Rendering and security contract

1. Treat every Agent Report body as untrusted model output.
2. Configure Marked with GFM enabled and raw HTML handled by a custom `html` renderer that returns escaped text. Raw model HTML must be shown as text, never interpreted as markup.
3. Do not enable arbitrary Marked extensions or custom renderer hooks from model data.
4. Sanitize the generated HTML with DOMPurify **after** Marked parsing.
5. Use an explicit HTML tag allowlist for common document structure only: paragraphs, headings, emphasis, deletion, lists, blockquotes, code/pre, horizontal rules, tables and links. Exclude images, SVG, MathML, forms, inputs, buttons, iframes, media, style and custom elements.
6. Use an explicit attribute allowlist limited to link `href` and optional `title`; no `style`, event handlers, `id`, `name`, `target`, `src`, `srcset`, `data-*` or `aria-*`.
7. Restrict URL protocols to HTTP(S), mailto and safe relative/hash links. Reject `javascript:`, `vbscript:`, `data:`, protocol-relative URLs and unknown schemes.
8. Prefer DOMPurify's `RETURN_DOM_FRAGMENT` and insert with `container.replaceChildren(fragment)`. Do not add a second post-sanitization string transformation.
9. Keep CSP unchanged. Do not add `unsafe-inline`, `unsafe-eval`, `blob:`, CDN hosts or remote image sources.
10. Add a conservative input-length bound; oversized content stays available through the existing plain-text view/export and is not parsed into a large DOM.
11. If the sanitizer is missing or unsupported, fail closed to escaped plain text. Never fall back to raw Marked HTML.

## 5. Required security/regression coverage

- Positive Markdown: headings, paragraphs, nested lists, emphasis, blockquotes, fenced code, tables and ordinary links.
- Raw HTML: script, iframe, object/embed, SVG/MathML, custom elements and malformed/nested HTML must remain inert text or be removed.
- Attributes: `onerror`, `onclick`, `onload`, `style`, `srcdoc`, `formaction`, `srcset`, DOM-clobbering `id/name`.
- URLs: `javascript:`, mixed-case and whitespace-obfuscated schemes, `data:`, `vbscript:`, protocol-relative URLs, safe HTTPS/mailto/relative/hash links.
- Image payloads: remote tracking images and data URI images must not render.
- Mutation-XSS-oriented malformed nesting and SVG namespace cases.
- Sanitizer unavailable / unsupported and input over the configured limit must fall back to escaped text.
- Ensure preview toggle does not alter saved reports, Candidate state, branch state, Canon, or exported Markdown.
- HTTP tests must verify vendor asset MIME types, exact local paths, and 404 for unlisted assets.
- Node syntax checks must cover every new module. Add a real DOM sanitizer test harness (prefer the same DOM implementation used by DOMPurify's supported Node test path) before treating the XSS test matrix as CI-verified. Static source assertions alone are not an XSS test.

## 6. Rollout gates

1. Verify exact npm package tarballs, checksums, browser build filenames, file sizes and license texts for both pinned versions.
2. Add vendor assets and the isolated wrapper; do not touch CSP.
3. Add Preview / Plain text controls only for Agent Reports.
4. Add sanitizer behavior tests and UI regression tests; verify CI on the exact code head.
5. Review rendered output in a real browser on Windows and the supported local runtime. This is separate from KoboldCPP generation testing; no provider behavior should be changed.
6. Update UI inventory and project handoff with the exact vendor checksums, tested browser, CI run and any remaining limitations.

**Not in scope:** Fuse.js, Tom Select, new frontend frameworks, Candidate editor redesign, automatic Markdown rewriting, server-side Markdown conversion, changes to the report persistence format, or weakening CSP.


## 7. Follow-up artifact verification — 2026-12-04

- Rechecked the exact-head Actions run for documentation commit `41c36390aa494faa09f728dff257fe3d1017a524`: run **#1321** (`47387354309`) completed with **success**. This run contains no Markdown Preview implementation; it only verifies the current branch baseline and documentation update.
- Marked 18.4.0 npm metadata confirms `browser: ./lib/marked.umd.js`, `module: ./lib/marked.esm.js`, MIT license and zero runtime dependencies. The official npm README explicitly warns that Marked does not sanitize HTML. Its browser UMD file is in the npm package tarball and is not tracked in the upstream source Git tree.
- DOMPurify 3.5.1's signed GitHub release lists browser distribution assets and published SHA-256 values for release files. The exact tagged source tree also contains `dist/purify.min.js`; do not confuse the release asset checksums with the SHA-256 of that separate minified file. Preserve the Apache-2.0 and MPL-2.0 license texts.
- The current connected GitHub file-fetch capability cannot retrieve npm registry/jsDelivr/unpkg artifacts (it only accepts GitHub-hosted URLs), and the exact Marked UMD artifact was not obtained from an official source during this pass. Therefore **do not vendor a guessed, third-party mirror, or hand-built Marked bundle**. No runtime dependency or application code was added in this pass.
- Next implementation gate: obtain the exact official `marked-18.4.0.tgz` and extract `package/lib/marked.umd.js` with its integrity metadata, or obtain an independently verifiable official artifact. Then obtain the exact DOMPurify 3.5.1 `dist/purify.min.js` and both upstream license files, record checksums, and only then commit the vendor assets and UI integration.
- Current status is intentionally **research complete / implementation blocked on verifiable vendor artifact acquisition**, not a completed Markdown Preview feature.



## Additional acquisition investigation — 2026-12-05

The artifact gate was investigated beyond the package metadata:

- Official Marked `v18.4.0` Git tag tree has no generated `lib/marked.umd.js` or `lib/marked.esm.js`; the generated browser files are package artifacts, not source-tree files.
- Official GitHub release `v18.4.0` has no release assets.
- The latest inspected upstream Marked Actions run (`47303996481`) exposes no downloadable workflow artifacts.
- Therefore the current GitHub-only retrieval route cannot supply the exact browser UMD bytes. The remaining valid route is the official npm tarball with its registry integrity metadata (or another independently verifiable official artifact).
- DOMPurify's official `3.5.1` source tag contains `dist/purify.min.js` (31,296 bytes), `LICENSE` and `LICENSE-MPL`. Keep its release asset provenance/checksum distinct from the Git blob/source-tree hash.
- No assets were added and no application code changed. Do not weaken the gate or substitute an unverified mirror. Use a temporary package staging area to verify/extract Marked; the NovelForge runtime must remain npm-free and bundler-free.


## Implementation checkpoint — 2026-12-05

The first slice is implemented on `work/novelforge-output-contract-e1-e8` and verified by exact-head push/PR CI:

- Push run [#1356 / 47435408802](https://github.com/doktorravlik-svg/novelforge/actions/runs/47435408802): success.
- PR run [#1357 / 47435419130](https://github.com/doktorravlik-svg/novelforge/actions/runs/47435419130): success.

### Completed rollout gates

1. Official npm package tarballs for Marked 18.4.0 and DOMPurify 3.5.1 were retrieved and their SHA-512 SRI values verified against npm registry metadata before extraction.
2. Exact UMD/minified browser assets, both DOMPurify license texts, Marked MIT license, third-party notices and `vendor-manifest.json` are committed under `novelforge_runtime/web/vendor/`. Asset sizes and SHA-256 hashes are recorded in the manifest.
3. Local vendor scripts are loaded before the native app module. `web.py` serves them and `modules/markdown.js` only through the explicit static allowlist. CSP was not weakened.
4. The Report-only Preview / Plain text toggle is implemented for saved and ephemeral Agent Reports. Plain text is the default; Candidate/manuscript semantics and persistence are unchanged.
5. DOM-based sanitizer tests run with jsdom installed into the CI runner's temporary directory only. The suite verifies the required positive Markdown and hostile-input cases; no npm runtime dependency or frontend build system was added.
6. Handoff and implementation plan record exact vendor checksums, CI runs and limitations.

### Remaining rollout gate

Manual review on Windows in a real browser remains outstanding: verify the Preview toggle, report length boundary, responsive layout, console/CSP behavior and a KoboldCPP-connected authoring session. Do not mark this local gate complete based on GitHub CI.
