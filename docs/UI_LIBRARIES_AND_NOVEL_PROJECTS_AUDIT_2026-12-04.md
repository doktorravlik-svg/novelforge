# UI Libraries and Novel-Writing Projects Audit — 2026-12-04

Branch: `work/novelforge-output-contract-e1-e8`

Scope: evaluate the named browser libraries and novel-writing repositories against the existing NovelForge Standalone Authoring Desk. This is a source/documentation audit, not a local browser qualification. No dependency was installed and no runtime/CSP test is claimed by this report.

## 1. Existing NovelForge constraints

The Standalone UI currently uses:
- Python loopback HTTP server.
- `index.html`, `style.css`, `app.js`, `diff.js`.
- Three-pane CSS Grid layout with custom resize and collapse behavior.
- A custom command palette.
- A branch-scoped `@mention` index and suggestion menu.
- Local Candidate/Diff/Timeline/Inspector workflows.
- Strict self-only CSP, no `unsafe-inline` or `unsafe-eval`.
- Explicit static asset allowlist.

The goal is selective improvement, not a framework rewrite. A new package must be vendored locally, pinned, licensed, allowlisted, and tested under the actual CSP. No runtime CDN, no new bundler, no Node.js requirement for the end user.

## 2. Browser library assessment

Legend: **Adopt candidate** = useful isolated dependency, pending local test; **Prototype only** = promising but not production-approved; **Do not adopt** = redundant, weak fit, unclear maturity/license, or unnecessary framework replacement.

| Library | What it does / fit | Decision |
|---|---|---|
| Tom Select 2.6+ (current npm result 2.7.0) | Framework-agnostic select enhancement: searchable dropdowns, multi-select/tagging, async option loading, keyboard navigation, diacritics. Prebuilt `dist` files can be served locally. Complete build includes dependencies/plugins; base build is smaller but plugins need deliberate inclusion. | **Adopt candidate** for future large character/location/event/role selectors and multi-tag metadata. Do not replace simple branch/target selects with it. Pin version and vendor JS/CSS; escape all render values. |
| light-cmd-palette | Vanilla JS + CSS, MIT, no heavy framework, can be served as static source modules. 32 stars / 11 commits at review; existing app already has a custom command palette. | **Adapt / compare only.** Keep existing palette. Compare focus trap, command registration, accessibility and styling; take small ideas rather than replacing current behavior. |
| Web Awesome Core (Free Core) | Free/open-source Web Components foundation with themes, utilities and controls; self-hostable from npm archive. | **Prototype only.** Potentially useful for a few dialogs/tooltips/menus, but custom element Shadow DOM styling, focus behavior, asset size and strict `style-src 'self'` need browser testing. Do not adopt the full design system or weaken CSP. Native `<dialog>` remains the simpler first option. |
| Kasper.js | MIT, zero runtime dependencies, roughly 16 KB script, fine-grained signals, component lifecycle cleanup, HTML-first directives and custom expression parser (not eval/new Function). | **Prototype only; do not replace app.js.** Strong ideas: AbortController-scoped listeners, lifecycle cleanup, explicit signals and granular updates. It introduces a second component/state/template model and has a small ecosystem (10 GitHub stars at review). |
| ArrowJS (`arrow-js.com`, `@arrow-js/core`) | MIT, zero-dependency reactive core under 5 KB per project docs, no build required for core; tagged-template rendering and reactive objects. Full stack optionally adds async components, SSR, hydration and WASM sandbox. | **Prototype only.** Core can run as a local ES module without Vite. Avoid sandbox package in this app unless separately reviewed; do not scaffold a Vite app. The framework would still replace/restructure existing DOM logic and state. Note: unrelated older `pbojinov/arrow-js` is an arrow pointing at browser download UI, not this framework. |
| Tribute.js | ES6, no runtime dependencies, native `@mention` engine. MIT. Mature codebase, but current upstream activity is low (the commonly referenced repo's last substantial activity is old). | **Do not replace current mentions.** NovelForge already has a branch-scoped mention index with explicit IDs and source references. Keep Tribute as a fallback comparison if current custom menu proves deficient, but test input/textarea/contenteditable behavior and lifecycle. |
| Suggestify.js | MIT, input-field suggestions, multi-word values, token/array input, Unicode and keyboard selection. Repo has 1 star and a small maintenance footprint. Its primary model is a static string array for input fields. | **Do not adopt.** Too limited for async branch-scoped character/event/fact suggestions and textareas. |
| floatype.js | MIT, zero dependencies, approximately 1.2 KB min+gzip; floating async suggestions for textareas through an `onQuery` callback. Last npm release found was 1.2.2, published roughly two years ago. | **Optional targeted prototype** if the existing mention menu has caret/positioning problems in textarea fields. It does not replace the current entity index or ID/source-reference contract. |
| Split.js | MIT, zero dependencies, about 2 KB gzip, resize utilities for float/flex layouts. The project also identifies Split Grid as the successor for CSS Grid. | **Do not replace current pane resizing.** NovelForge already has custom CSS Grid resize handles, collapse, responsive behavior and keyboard support. If future maintenance becomes difficult, evaluate Split Grid rather than assuming Split.js fits Grid. |
| Hotkeys.js | MIT, no dependencies, current npm result 4.0.8, roughly 3.8 KB gzip. Centralized keyboard shortcut registration. | **Adopt candidate only if shortcut count grows.** Existing command palette and keyboard handlers are functional. If introduced, define scopes and exclusions for editor/textarea/select/dialog, avoid stealing browser/OS shortcuts, and test Windows combinations. |
| marked + DOMPurify | Marked is a zero-dependency Markdown parser; DOMPurify is a maintained DOM-based XSS sanitizer. Marked explicitly does not sanitize its output. Both have browser-ready distributables. | **Strong adopt candidate as a pair** for Markdown preview of notes, Agent Reports, imported documentation and project descriptions. Always sanitize *after* parsing. Use a narrow HTML profile/allowlist; do not allow arbitrary raw HTML, scripts, event handlers or untrusted URLs. Vendor both locally and test the exact version pair. Do not use this to treat model HTML as trusted. |
| textarea-caret | MIT, zero dependencies; returns caret coordinates for textarea/input. Useful for positioning floating suggestions. Repository documentation lists several old browser edge cases and says more tests are needed. | **Optional helper** only if caret positioning bugs are confirmed. It is a positioning primitive, not an autocomplete engine. Existing UI already has a mention-positioning implementation; avoid adding it without a reproducible bug. |
| Fuse.js | Apache-2.0, zero dependencies, browser and server compatible; fuzzy search with weighted keys and match indices. Basic build about 6.8 KB gzip; full about 8.6 KB. | **Adopt candidate** for local UI search: command palette, scene/chapter titles, character/location names, report labels and project navigation. Not a replacement for semantic RAG, canonical ID matching, or evidence-based continuity checks. For large corpora, keep retrieval server-side. |
| Dagger.js (`daggerjs.org`, `dagger8224/dagger.js`) | MIT, lightweight HTML-first runtime framework, directives for binding/list/conditional/event handling, no build step. Repo is small (170 stars / 22 commits at review). | **Do not adopt as app framework.** The `*html` raw-HTML directive is a security-sensitive sink; expression/runtime behavior and strict CSP compatibility need code-level proof. Duplicates current state/rendering and introduces another directive system. Can be studied for declarative UI patterns only. |
| Qite.js (`qitejs.qount25.dev`) | DOM-first, SSR-friendly component/state/event framework; no build step or npm requirement; selectively imports components as plain ES modules and can be vendored. Documentation describes fields, flags, state engines, roles and explicit events. | **Prototype / architecture study only.** Its DOM-as-source-of-truth model is conceptually close to the current server-rendered HTML. However, license and repository maintenance/release guarantees were not independently confirmed in the accessible documentation during this audit. Do not vendor until license is verified. It also introduces its own component/state/event abstractions. |
| Lumina (`luminawrite.com`, assumed identity) | Commercial/cloud writing product: focus writing, writing sprints, character bible, word count/progress, AI brainstorming and EPUB/PDF export. Not an open-source local component library. | **UX inspiration only.** Useful concepts: writing sprint/session timer, daily word goal, character bible access, low-distraction writing mode. Cloud sync and subscription model do not fit NovelForge's local-first constraints. If a different Lumina was intended, identify its URL before assessing it. |

### 2.1 Important distinctions

- "No build step" does not mean "no framework migration." Kasper, Arrow, Qite and Dagger can run in a browser, but adopting them would still change how state, rendering and event ownership work.
- Local hosting does not automatically prove CSP compatibility. Test Web Components, dynamically inserted styles, custom expression engines and all script assets under the real response headers.
- Do not add both Tribute, Suggestify and floatype. NovelForge already has a branch-scoped suggestion index; one positioning helper may be enough if a defect is found.
- Do not add Split.js while the existing grid splitter works.
- Do not add a keyboard library just to centralize a handful of shortcuts.
- The most practical additions are Markdown rendering with sanitization, fuzzy local search, and possibly a richer select for genuinely large datasets.

## 3. Novel-writing projects

These are reference implementations and workflow studies, not UI dependencies.

| Project | Architecture / useful ideas | Limitations for NovelForge | Decision |
|---|---|---|---|
| ExplosiveCoderflome/AI-Novel-Writing-Assistant (Biz Novel Studio) | Large agent-driven novel production system; React/Vite, TypeScript, LangChain/LangGraph, Qdrant, SQLite/Postgres, desktop packaging. Strong ideas: explicit V1/V2 director split, chapter task/scene planning, prompt/style engine, knowledge base, model routing, task recovery, usage visibility, chapter state updates, reference-work analysis. README reports v0.8.14 on 2026-12-03. | AGPL-3.0 with additional NOTICE/commercial terms; React/Vite stack; not a drop-in module. Its automated director behavior must not override NovelForge's Candidate-first, author-controlled lifecycle. | **High-priority architecture reference; no direct code copy.** Study workflows, task recovery, and model usage contracts. |
| heider-x/vela | GPL-3.0 Electron desktop IDE; React 18 + TypeScript + Zustand + Tailwind + Radix + Vite; local SQLite and RAG; multi-provider routing, outline/draft/rewrite/review pipelines. | Build-heavy frontend and desktop-specific IPC. GPL obligations apply to derivative distribution. | **Architecture/UX reference.** Study provider routing, RAG library, prompt/task flow and desktop diagnostics; do not port the app shell. |
| Deng-m1/MaliangAINovalWriter | Apache-2.0; Flutter Web + Spring Boot 3/WebFlux + Java 21 + LangChain4j + MongoDB + Chroma + RabbitMQ; Flutter Quill editor, SSE, multi-agent orchestration. Strong ideas: three-level outline, knowledge-graph consistency, long serial management, observability. | Large web/platform architecture, cloud service assumptions, different language/runtime and data stores. Not compatible as a local HTML/JS module. | **Conceptual reference.** Study graph consistency and usage observability; do not port UI or backend. |
| yomai-hiyashidewa/novel_workflow | Small experimental Python CLI. Director orchestrates independent Step classes; YAML config and external Markdown prompts; Gemini API; separate Writer, Editor, FinalWriter and Illustrator steps. | Low adoption and experimental status; Gemini-oriented; file-based output model rather than NovelForge's branch/Candidate/Canon contracts. | **Useful pattern reference.** Apply separation of workflow definitions, prompt files, and explicit step contracts to Agent Roles/pipelines. |
| EthanYoQ/Pagekin (formerly AI Novel Writer) | GPL-3.0 desktop app; Electron/React/Vite, local book files/SQLite, user-supplied providers including Ollama; planning, chapter blueprints, draft/review/revision/finalization; version history, compare/restore as new draft, pause/cancel batches, recoverable partial output, exports and backup. Writing skills import is prompt-only and reviewable. | Requires Node/pnpm for source development; desktop framework; GPL-3.0; documented provider protocol limitations (KoboldAI/native endpoints need a dedicated adapter). | **Very high workflow/UX reference.** Study recovery cards, pause/resume, chapter stage navigation, revision merge and skill import. Do not copy code into the differently licensed runtime. |
| Jackeyhate9/StoryMemory-Studio | MIT, local-first Python/Streamlit/PyInstaller/SQLite; structured story memory, Context Builder priority layers S/A/B/C/D, foreshadow/timeline/character state, consistency review, style profiling, AI-tone cleanup and export. | Small MVP (14 commits at review), Streamlit UI and its own schema. Its large-context token budgets are project settings/claims, not a guarantee of model recall. NovelForge already has Core, Context Builder and continuity modules. | **Highest-priority memory architecture comparison.** Compare its memory priority ranking, chapter feedback loop and local-first data handling with NovelForge L1–L5; port only demonstrably missing concepts. MIT permits code reuse subject to license/notice obligations, but no code is copied in this audit. |

### 3.1 Lumina identity note

The name "Lumina" is ambiguous. This audit assumes `https://luminawrite.com/`, a commercial writing workspace advertising writing sprints, a character bible, goals and EPUB/PDF export. It is not the same as Lumina Press or unrelated Lumina AI agent projects. Only UX concepts are relevant under the assumed identity.

## 4. Licensing and provenance rules

Before copying any implementation code:
- Verify the exact license file and any additional NOTICE, CLA or commercial terms at the commit being used.
- Preserve copyright and license notices.
- AGPL/GPL projects (Biz Novel Studio, Vela, Pagekin) are treated as architecture/behavior references only unless a deliberate license review approves code reuse.
- Apache-2.0 (Maliang) requires license/NOTICE preservation and attribution.
- MIT (StoryMemory Studio and the small MIT UI utilities) still requires preserving the relevant notice.
- Qite.js remains blocked from vendoring until its license is verified.
- Never copy prompts, text, artwork, branding or proprietary content just because a repository is publicly readable.

## 5. Recommended NovelForge shortlist

### Approved candidates for isolated local qualification

1. **marked + DOMPurify** — Markdown preview of Agent Reports, notes, imported docs and project descriptions. Security tests required.
2. **Fuse.js basic build** — fuzzy command palette and local navigator search.
3. **Tom Select** — only for large multi-value selectors (characters, locations, events, role/profile assignment) if native controls become inadequate.
4. **Hotkeys.js** — only if keyboard shortcut inventory grows beyond a few simple handlers.

### Conditional / optional

5. **floatype.js or textarea-caret** — investigate only if existing @mention caret positioning has a reproducible bug. Do not add both by default.
6. **Web Awesome Core** — isolated dialog/tooltip prototype, only after CSP, focus, theme and local asset checks.
7. **Split Grid** — fallback only if custom CSS Grid pane resizing becomes hard to maintain; not Split.js for the current Grid shell.

### Do not integrate as frameworks or replacements

- ArrowJS, Kasper.js, Dagger.js, Qite.js: no framework replacement during the app.js module split. They remain architecture studies/prototypes.
- Tribute.js, Suggestify.js: no replacement of the existing branch-scoped mention implementation.
- light-cmd-palette: keep the existing command palette.
- Split.js: keep existing grid resize logic.
- Lumina: UX inspiration only.

## 6. Practical integration order

1. Keep the current app shell and API unchanged.
2. Split `app.js` into native ES modules, beginning with API and pure DOM helpers. Do not introduce a reactive framework during this refactor.
3. Add a Markdown preview module only when a concrete Markdown preview surface is scheduled; pair Marked with DOMPurify from day one.
4. Add Fuse.js only to local search/command ranking; preserve deterministic ID selection and source references.
5. Add Tom Select only where native selectors demonstrably fail at scale.
6. Evaluate Web Awesome and any framework only in disposable prototypes.
7. Preserve all existing API, branch isolation, Candidate lifecycle, Canon approval boundaries, and strict CSP.

## 7. Local qualification gates before adding any dependency

- Vendor exact pinned production artifacts under a dedicated static directory.
- Add only explicit asset paths to the Python static allowlist; verify correct MIME types and unknown-path 404.
- Verify no CDN, remote font, telemetry or runtime update request.
- Run in Chromium under the actual self-only CSP; inspect console and network failures.
- Check for `eval`, `new Function`, inline event handlers, injected inline styles and dynamic script execution.
- Verify Paper / Obsidian / Sepia styling, focus visibility, keyboard-only navigation and narrow-window layout.
- Measure raw and gzip asset size and page startup.
- Add deterministic unit/browser tests, including hostile Markdown/HTML fixtures for any renderer.
- Keep the dependency removable without changing Adapter, Runtime or data schema.

## 8. Source links

### UI libraries
- Tom Select: https://tom-select.js.org/docs/ ; https://www.npmjs.com/package/tom-select
- light-cmd-palette: https://github.com/julianmateu/light-cmd-palette
- Web Awesome Core: https://webawesome.com/docs ; https://webawesome.com/support/
- Kasper.js: https://github.com/eugenioenko/kasper-js
- ArrowJS: https://arrow-js.com/ ; https://github.com/standardagents/arrow-js
- Tribute.js: https://github.com/zurb/tribute
- Suggestify.js: https://github.com/L1keACat/suggestify
- floatype.js: https://github.com/knadh/floatype.js ; https://www.npmjs.com/package/@knadh/floatype
- Split.js / Split Grid: https://github.com/nathancahill/split
- Hotkeys.js: https://github.com/jaywcjlove/hotkeys-js
- marked: https://marked.js.org/ ; https://github.com/markedjs/marked
- DOMPurify: https://github.com/cure53/DOMPurify
- textarea-caret: https://github.com/component/textarea-caret-position
- Fuse.js: https://github.com/krisk/Fuse
- Dagger.js: https://daggerjs.org/ ; https://github.com/dagger8224/dagger.js
- Qite.js: https://qitejs.qount25.dev/
- Lumina (assumed): https://luminawrite.com/

### Novel-writing projects
- https://github.com/ExplosiveCoderflome/AI-Novel-Writing-Assistant
- https://github.com/heider-x/vela
- https://github.com/Deng-m1/MaliangAINovalWriter
- https://github.com/yomai-hiyashidewa/novel_workflow
- https://github.com/EthanYoQ/Pagekin
- https://github.com/Jackeyhate9/StoryMemory-Studio
