# Third-party notices

These files are unmodified browser distributions. Marked and DOMPurify are extracted from
the exact npm package tarballs; AutumnNote Plus assets are taken from the upstream
`autumnnote-plus` npm package (`dist/autumnnote.umd.js`, `dist/autumnnote.css`,
`dist/i18n/de.umd.js`, `dist/i18n/fr.umd.js`, `dist/i18n/es.umd.js`, `dist/i18n/id.umd.js`,
`dist/i18n/ja.umd.js`, `dist/i18n/ko.umd.js`, `dist/i18n/vi.umd.js`, `dist/i18n/zh.umd.js`),
plus the community `ru.umd.js`/`uk.umd.js` translations, which upstream does not ship. For packages published with npm SRI metadata
(marked, dompurify) the tarball's SHA-512 Subresource Integrity value was compared with the
official npm registry metadata before extraction; for autumnnote-plus the npm SRI/tarball
fields are intentionally left empty in `vendor-manifest.json` because no npm SRI value is
published for these assets.
Exact asset SHA-256 hashes and byte sizes are recorded in `vendor-manifest.json`.

## AutumnNote Plus 4.3.1

- Upstream: https://github.com/habibiahmada/autumnnote-plus
- Package assets: `dist/autumnnote.umd.js`, `dist/autumnnote.css`, `dist/i18n/de.umd.js`, `dist/i18n/fr.umd.js`, `dist/i18n/es.umd.js`, `dist/i18n/id.umd.js`, `dist/i18n/ja.umd.js`, `dist/i18n/ko.umd.js`, `dist/i18n/vi.umd.js`, `dist/i18n/zh.umd.js`
- Community locales (not shipped by upstream): `ru.umd.js`, `uk.umd.js`
- License: MIT; see `LICENSE-AutumnNote-MIT.txt`.
- Unofficial fork of Autumn Note 3.1.0 by Minh Pham, maintained by Habibi Ahmad Aziz.
- Security fixes: re-parse XSS, HTML drag-and-drop sanitization, Markdown export, quadratic regexes.
- Russian (`ru.umd.js`) and Ukrainian (`uk.umd.js`) locales are community translations with
  full key parity with the built-in English locale. The upstream French locale omits five
  keys, Spanish (`es.umd.js`) omits two (`iconDialog.color`, `iconDialog.categories.popular`),
  and Indonesian (`id.umd.js`) omits one (`iconDialog.categories.media`); `app.js` fills all
  of them from English at registration time.
- Local layout: upstream locales (`de`, `fr`, `es`, `id`, `ja`, `ko`, `vi`, `zh`) and the
  community `ru`/`uk` translations live in `vendor/i18n/<code>.umd.js`; the editor core stays
  in `vendor/` (`autumnnote.umd.js`, `autumnnote.css`).

## Marked 18.4.0

- Upstream: https://github.com/markedjs/marked
- Package asset: `package/lib/marked.umd.js`
- License: MIT; see `LICENSE-Marked-MIT.txt`.

## DOMPurify 3.5.1

- Upstream: https://github.com/cure53/DOMPurify
- Package asset: `package/dist/purify.min.js`
- Dual license: MPL-2.0 OR Apache-2.0; see both accompanying license files.

## SortableJS 1.15.7

- Upstream: https://github.com/SortableJS/Sortable
- Package asset: `package/Sortable.min.js` (single standalone UMD bundle, zero transitive dependencies)
- License: MIT; see `LICENSE-SortableJS-MIT.txt`.
- The tarball's npm SRI sha512 was verified against the official npm registry metadata
  before extraction. The file is lazy-loaded only when the Corkboard writing view is
  first opened (`modules/corkboard.js`); it is never requested at cold start.

## Lucide 1.92.0 (SVG sprite)

- Upstream: https://github.com/lucide-icons/lucide
- Asset: `vendor/icons.svg` — custom SVG sprite assembled from 41 individual Lucide SVG assets (menu, chevron-left/right/up/down, x, circle-check, circle-x, info, settings, refresh-ccw, save, pencil, plus, minus, copy, download, upload, trash, search, funnel, layout-grid, list, book-open, file-text, users, user, circle-user, eye, eye-off, link, play, circle-stop, zap, sparkles, shield, lock, anchor, star, clock, maximize).
- Source URLs: https://raw.githubusercontent.com/lucide-icons/lucide/main/icons/<name>.svg
- License: ISC; see `LICENSE-Lucide-ISC.txt`.
- Asset SHA-256: 35b282171f4a15a0c0f7d8c26092b11732387cbbc6dc18450ba0eafab3a53ea9 (11897 bytes).
- Single standalone file, zero transitive dependencies, no eval/new Function, no JS-injected CSS. Loaded eagerly (under 50 KB raw budget).

## Web Fonts (self-hosted subset WOFF2 in vendor/fonts/woff2/, referenced by style.css)

### Literata (SIL Open Font License 1.1)
- Upstream: https://github.com/google/fonts/tree/main/ofl/literata
- Upstream variable font: `Literata[opsz,wght].ttf` (version reported by the upstream
  repository at download time 2026-12-18; download SHA-256 `b41138c9373112f3…`, 955132 bytes).
- Font family used for: editor text (`--ed-font`), display headings (`--font-display`), serif stack (`--font-serif`).
- Local files: `vendor/fonts/woff2/Literata-400.woff2` (39044 bytes,
  SHA-256 `13325644345f77e0…`) and `vendor/fonts/woff2/Literata-700.woff2` (41792 bytes,
  SHA-256 `fcb2adeeac21f40d…`).
- Build: fontTools subset of the upstream variable font, instantiated at `wght=400`/`700`
  with `opsz=16`, subsetted to Latin + Latin Extended + Cyrillic + punctuation/currency/
  letterlike/arrow/math/geometric ranges, then WOFF2-compressed (brotli).
- Serving: `style.css` `@font-face` with `unicode-range` covering the subset; no `local()`
  preference, so Cyrillic never falls back to a system font face.
- License: SIL Open Font License 1.1; see `OFL-Literata.txt`.

### Inter (SIL Open Font License 1.1)
- Upstream: https://github.com/google/fonts/tree/main/ofl/inter
- Upstream variable font: `Inter[opsz,wght].ttf` (download SHA-256 `29160a80ff49ddca…`, 876576 bytes).
- Font family used for: UI sans-serif (`--font-sans`).
- Local files: `vendor/fonts/woff2/Inter-400.woff2` (48616 bytes,
  SHA-256 `64b2f28c64724d03…`) and `vendor/fonts/woff2/Inter-700.woff2` (49928 bytes,
  SHA-256 `a53e8195ff342a99…`).
- Build: fontTools subset of the upstream variable font, instantiated at `wght=400`/`700`
  with `opsz=16`, same Latin + Cyrillic subset and WOFF2 compression as Literata.
- Serving: `style.css` `@font-face` with `unicode-range`; no `local()` preference.
- License: SIL Open Font License 1.1; see `OFL-Inter.txt`.

### Atkinson Hyperlegible Next (SIL Open Font License 1.1)
- Upstream: https://brailleinstitute.org/atkinson-hyperlegible-font/
- Font family used for: accessibility-optimized reading (still pending accessibility audit)
- CSS: `@font-face` with `local()` references only in `style.css` section "1b. Web Font Faces"
- Downloadable WOFF2 files: deliberately not added; the pilot is limited to two families
  (Literata + Inter) per the plan, and Atkinson ships only after the accessibility audit.
- License: SIL Open Font License 1.1; see https://scripts.sil.org/OFL

### Budget & provenance
- Total new font payload: 179380 bytes across 4 WOFF2 files (per-family budget recorded in
  `vendor-manifest.json` entries: Literata 80836 bytes, Inter 98544 bytes).
- All four files are registered in `vendor/vendor-manifest.json` (`loading: eager`,
  `runtime_imports: []`, `bundled_dependencies: []`, `style_mode: null`) and whitelisted in
  `novelforge_runtime/web.py` `_STATIC_FILES`; `tests/test_standalone_web.py` asserts HTTP 200,
  `font/woff2` content type, `wOF2` magic, manifest size/SHA-256, and that the CSS references
  each file with a Cyrillic-inclusive `unicode-range`.
- Upstream verification (2026-12-18): standalone variable TTFs fetched from the google/fonts
  GitHub repositories; OFL 1.1 license texts fetched from the same repos and vendored as
  `OFL-Literata.txt` / `OFL-Inter.txt`.
