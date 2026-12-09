# NovelForge — Agent Architecture & UI Rules

## Living Plan
- Единственный живой план разработки находится в `Plan.md` в корне репозитория. Читать его перед началом работы, после компакции контекста и перед коммитом; обновлять дату/время, журнал, чекбоксы и «Следующий шаг» по ходу работы. Исторические аудиты не переписывать — они остаются в `REPORT_AUDIT_FIXES.md`.

## 1. Repository & Stack Invariants
- **Frontend Location:** `novelforge_runtime/web/` (`index.html`, `style.css`, `app.js`, optional `modules/*.js`, and local `vendor/` assets).
- **Zero-Build & Zero-CDN:** Strictly vanilla HTML5, CSS3 (CSS Custom Properties), and native ES6+ JavaScript. Never introduce React, Vue, Tailwind CSS, npm/Vite build pipelines, or external CDN URLs.
- **Native Modularity:** When splitting large UI features out of `app.js` (e.g., `modules/tree_dnd.js`, `modules/diff_view.js`, `modules/corkboard.js`), use native browser `<script type="module">` without bundlers.
- **Static Asset Whitelist:** The Python loopback server (`novelforge_runtime`) serves **only explicitly whitelisted static files**. Every new `.js`, `.css`, or `vendor/` file MUST be registered in the server's static asset whitelist and covered by a test verifying HTTP 200 delivery.
- **Strict CSP (`script-src 'self'`):** Never generate inline `onclick`, `onchange`, `oninput`, or inline `<script>` tags. Bind all events via `addEventListener` or event delegation in JS.

## 2. Security & Anti-XSS Rendering
- **Untrusted Text Sanitization:** Manuscript titles, `Scene Notes`, `Beats`, LLM outputs (`Agent Roles`, `Candidate` drafts), and `FTS5` search snippets may contain `<`, `>`, `&`, or raw HTML.
- **Safe DOM Updates:** Always render plain text via `textContent` or safe DOM builders. For HTML prose inside the editor, rely on `AutumnNote Plus` sanitization; for `search_narrative` highlights, escape all text segments outside explicit highlight markers.

## 3. Editor & Local Vendor Integration
- **AutumnNote Plus v4.3.1:** Preserve `vendor/autumnnote.umd.js` and `vendor/autumnnote.css`. Always use its public API and `themeVars` for `Sheet style` instead of mutating internal editor DOM directly.
- **Approved Vendor Pattern:** Only self-contained, zero-dependency MIT/BSD/Apache-2.0 bundles placed in `novelforge_runtime/web/vendor/` are permitted when justified (e.g., `Sortable Tree` for nested drag-and-drop, `jsdiff` for client-side diff).

## 4. Backend Contract, Modes & Data Safety
- **Optimistic Locking & Audit Trail:** Every state-mutating API call (hierarchy reorder, draft `review`/`reject`/`accept`, notes/beats update, canon proposal actions) must pass the current branch `expected_version`, include `reason` where required by `writing_audit`, and handle `VersionConflict` gracefully without losing unsaved editor text.
- **Mode Isolation:** Preserve separation between `Book/Chapter/Scene` hierarchy, `Freeform` documents (`writing_freeform_drafts`), and `RP` mode (L1–L5 context only). Scene/Chapter UI controls (Beats, Outline, Plot Grid) must never break Freeform workflows.
- **Reuse Backend Capabilities:** Do not reimplement logic already provided by `SearchMixin` (`/api/search`, FTS5 + `morphology.py`), `AnalyticsMixin` (metrics, sentence diff, repeated phrases, narrative thread audit, point-in-time state), `Branch Manager`, or `Agent Roles`.
- **Single Source of Truth:** Respect `novelforge_contract.schema.json` and `novelforge_fields.registry.json`. Never bypass explicit Canon Proposal `approve` → `apply` flows.

## 5. Verification Before Finishing UI Changes
1. Confirm zero inline JS handlers (`on*=`) and zero unescaped `innerHTML` sinks for user/LLM data.
2. Confirm every new static asset in `web/` or `vendor/` is whitelisted in `novelforge_runtime` and tested.
3. Verify visual contrast and layout across all 3 themes (`Paper`, `Obsidian`, `Sepia`) and short viewports (`<= 720px` height).
4. Run relevant runtime/UI tests (`python test_novelforge_complete.py` and `novelforge_runtime` test suites).