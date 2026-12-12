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
