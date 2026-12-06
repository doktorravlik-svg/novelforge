# Third-party notices

These files are unmodified browser distributions extracted from the exact npm package
tarballs (AutumnNote Plus assets are taken from the upstream `autumnnote-plus` npm package
and GitHub release). For packages published with npm SRI metadata (marked, dompurify) the
tarball's SHA-512 Subresource Integrity value was compared with the official npm registry
metadata before extraction; for autumnnote-plus the npm SRI/tarball fields are intentionally
left empty in `vendor-manifest.json` because no npm SRI value is published for these assets.
Exact asset SHA-256 hashes and byte sizes are recorded in `vendor-manifest.json`.

## AutumnNote Plus 4.3.1

- Upstream: https://github.com/habibiahmada/autumnnote-plus
- Package assets: `dist/autumnnote.umd.js`, `dist/autumnnote.css`, `dist/i18n/uk.umd.js`
- License: MIT; see `LICENSE-AutumnNote-MIT.txt`.
- Unofficial fork of Autumn Note 3.1.0 by Minh Pham, maintained by Habibi Ahmad Aziz.
- Security fixes: re-parse XSS, HTML drag-and-drop sanitization, Markdown export, quadratic regexes.
- Ukrainian locale (`uk.umd.js`) is a community translation, not shipped by upstream.

## Marked 18.4.0

- Upstream: https://github.com/markedjs/marked
- Package asset: `package/lib/marked.umd.js`
- License: MIT; see `LICENSE-Marked-MIT.txt`.

## DOMPurify 3.5.1

- Upstream: https://github.com/cure53/DOMPurify
- Package asset: `package/dist/purify.min.js`
- Dual license: MPL-2.0 OR Apache-2.0; see both accompanying license files.
