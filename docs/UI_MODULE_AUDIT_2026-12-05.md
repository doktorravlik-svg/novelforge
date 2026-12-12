# NovelForge — audit of lightweight UI modules

**Date:** 2026-12-05  
**Scope:** standalone Authoring Desk (index.html + style.css + native ES modules), strict same-origin CSP, no CDN, no Vite/Webpack/React requirement.

## Decision summary

Do not add a UI dependency merely to replace existing code. The current Authoring Desk already has native three-pane resizing, keyboard shortcuts, branch-scoped @mentions, Myers Diff, and a local Markdown renderer with DOMPurify. New modules must be vendored locally, pinned, license-noted, added to the explicit static-file allowlist, and covered by CSP/security tests.

| Module | Current assessment | Decision |
|---|---|---|
| Marked 18.4.0 + DOMPurify 3.5.1 | Already vendored locally with exact npm tarball integrity, asset hashes, and license notices. Markdown output is sanitized into a DocumentFragment. | Keep; no duplicate renderer. |
| Tom Select 2.7.0 | Framework-agnostic searchable select, approximately 16 KB gzipped, Apache-2.0. Useful for large model/provider/Candidate/character lists. | Defer until list size or keyboard UX demonstrates a need. Native select is preferable for small lists and accessibility. |
| Fuse.js | Fuzzy search, approximately 8.6 KB gzipped full build / 6.8 KB basic build. Could improve command palette, hierarchy search, and large mention index. | Best future candidate. Benchmark current lists first; if adopted, use local UMD/ESM asset and pin version/hash. |
| Hotkeys.js 4.1.4 | No dependencies, MIT, small browser shortcut library. | Do not add yet: Ctrl/Cmd+K, Ctrl/Cmd+S and Ctrl/Cmd+Enter are already implemented. A second keyboard event layer adds conflict risk with editor inputs. |
| floatype.js 1.2.2 | Tiny, zero-dependency textarea suggestions. | Do not add: overlaps the existing project-aware @mention implementation and its keyboard navigation. |
| textarea-caret 3.1.0 | MIT, zero dependencies; calculates caret coordinates for textarea/input. | Defer. It is old and has documented caret-position edge cases. First test a small native positioning implementation for the mention menu. |
| Split.js 1.6.5 | MIT splitter library. | Do not add: native splitters already support pointer resizing, keyboard resizing, pane collapse and persisted widths. |
| Tribute.js | Mention/autocomplete component. | Do not add: duplicates the current branch-scoped @mention index and menu. |
| jsdiff | Diff library. | Do not add: NovelForge already implements and tests Myers line diff reconstruction. |
| SortableJS | Drag/drop sorting. | Defer until drag reordering is a confirmed product requirement; current hierarchy order is persisted by explicit Adapter operations. |
| autoComplete.js | Lightweight autocomplete. | Optional alternative only if native search/mention UX proves insufficient; do not layer it over existing mentions. |
| Floating UI | Positioning engine. | Not currently needed; no complex floating surfaces requiring its abstraction. |
| Web Awesome Free Core / Shoelace | Web Components design systems. | Prototype/reference only. Not needed for the existing custom three-pane interface; avoid adding a component system and shadow-DOM styling constraints. |
| Arrow.js, Kasper.js, Qite-js, Dagger.js | Small utilities / implementation ideas from prior review. | Treat as design references only; no demonstrated gap justifies a runtime dependency. |

## Other projects reviewed as architecture references

Biz Novel Studio, Vela, Maliang, novel_workflow, Pagekin and StoryMemory-Studio remain sources of workflow/UX ideas, not dependencies to copy wholesale. Lumina is a UX reference only. Preserve NovelForge's own authoring model: Candidate is not Accepted Manuscript, author approval remains explicit, and writing is the primary workflow while Replay is secondary.

## Implementation constraints for any future vendor asset

1. No CDN or runtime network imports.
2. Pin exact version, package path, license and SHA-256 in vendor/vendor-manifest.json; preserve upstream license notices.
3. Add the asset to the explicit _STATIC_FILES allowlist in novelforge_runtime/web.py.
4. Keep same-origin CSP unchanged; do not introduce inline scripts/styles or unsafe-eval.
5. Add syntax, keyboard, accessibility, XSS and regression tests for the exact UI feature being improved.
6. Prefer a small targeted module over a general UI framework.

## Sources

- Tom Select: https://tom-select.js.org/ and https://github.com/orchidjs/tom-select
- Fuse.js: https://www.fusejs.io/getting-started.html
- Hotkeys.js: https://github.com/jaywcjlove/hotkeys-js
- floatype.js: https://github.com/knadh/floatype.js
- textarea-caret: https://github.com/component/textarea-caret-position
- Split.js: https://github.com/nathancahill/split
- Marked: https://github.com/markedjs/marked
- DOMPurify: https://github.com/cure53/DOMPurify
