# Lightweight UI options for NovelForge Standalone — 2026-12-04

## Decision context

NovelForge already has a working three-pane Authoring Desk served by the Python loopback server. The UI consists of local `index.html`, `style.css`, `app.js` and `diff.js`. The server exposes static assets through an explicit allowlist. CSP is self-only for scripts/styles and intentionally excludes `unsafe-inline` and `unsafe-eval`.

The goal is not to replace the current UI or introduce a framework. Evaluate optional, locally vendored components that can be used without Webpack, Vite, a Node.js runtime at launch, a CDN, or changes to the Adapter/Runtime API.

## Hard constraints

1. Keep Standalone KoboldCPP operation; SillyTavern remains optional.
2. Keep Python as the local API/server layer and preserve existing API contracts.
3. Keep all third-party assets local and version-pinned. No runtime CDN.
4. Preserve self-only CSP; do not add `unsafe-inline` or `unsafe-eval`.
5. Keep the current Paper / Obsidian / Sepia theme tokens and three-pane layout.
6. Integrate only isolated components; do not replace the application shell or state model.
7. All manuscript hierarchy moves and state changes remain server-validated, branch-scoped and optimistic-version checked.
8. No library may write Candidates, accepted manuscript or Canon automatically.

## Shortlist

| Option | Fit | Intended use | Risks / decision |
|---|---|---|---|
| Native HTML/CSS/JS + ES Modules | Excellent | Default application architecture | Preferred. No new dependency; split the current app entry into domain modules first. |
| Web Awesome | Good, needs CSP/browser proof | Optional dialog, tooltip, menu, select, toast and accessible controls | Self-hostable; its `dist-cdn` distribution is intended for direct browser loading without a build tool. Vendor only selected assets after checking its license, transitive assets, CSP behavior, keyboard behavior and theme integration. Do not replace the existing shell. |
| Vanilla UI Kit | Interesting, experimental | Candidate Toast, Modal, Tabs, Drawer, Command Palette, Autocomplete | Claims standalone zero-dependency components and a headless mode. Repository currently has very low adoption evidence; audit source, release/version pinning, license, accessibility and CSP before any production use. Treat as a prototype candidate, not a selected dependency. |
| Bootstrap 5.3 compiled assets | Technically compatible | Optional CSS primitives or isolated components | Compiled CSS/JS can be dropped into a page without a build step. Avoid global adoption: likely CSS/token conflicts and unnecessary weight for an already custom writing workspace. CSS-only evaluation is safer than enabling its JS layer. |
| SortableJS | Good for one bounded feature | Drag-and-drop reorder within the manuscript navigator | Framework-independent, no jQuery required. Use only after a validated move API exists; drag preview must not itself mutate persisted order. Keyboard move controls must remain available. |
| Alpine.js CSP build | Not selected | Small declarative interactions | The normal build requires eval-like behavior; CSP build avoids unsafe-eval but restricts expression syntax and adds a second state model. Existing imperative JS already works under the current CSP. |
| Pico CSS | Reject for new dependency | None | Official docs now state that the project is no longer maintained and v2.1.1 is the final release. |
| Shoelace | Do not start new integration | None | Web Awesome is the current successor/migration path; evaluate Web Awesome instead if web components are needed. |
| Tailwind / DaisyUI / Flowbite | Reject for this constraint set | None | Their normal authoring workflows require a CSS build step; they do not match the no-bundler requirement. |

## Recommended integration order

### 0. Keep the current stack

Do not add a general-purpose component framework yet. The current UI already has a coherent shell, theme system, tab semantics, pane resizing, Zen mode, local preferences, Candidate comparison, timelines and report views.

### 1. Split app.js into native ES modules

Before adding more components, divide the 68 KB application entry into modules with explicit imports and a small composition root. Suggested domains:

- `api.js`: fetch wrapper, error normalization and request helpers.
- `state.js`: active branch/target, selected Candidate, request IDs and session preferences.
- `navigator.js`: branch selector, hierarchy, Freeform documents and future validated move interactions.
- `editor.js`: editor buffer, word count, generation, Candidate selection and manual revision.
- `inspector.js`: tabs, metadata, Canon proposals and checks.
- `agents.js`: Agent Roles, pipelines, progress, cancellation and report history.
- `continuity.js`: declarations, timelines, event links and impact.
- `reports.js`: report formatting, copy/export and comparisons.
- `app.js`: initialization and event wiring only.

Do not blindly move functions: first map shared mutable state and function dependencies. Avoid a global namespace and avoid circular imports. Keep `<script type="module" src="/app.js">`; allowlist each module path in the Python server and add MIME/CSP/unknown-path tests.

### 2. Build a tiny native component layer

Prefer small local components implemented with HTML templates and DOM methods for:
- Toast/status notifications.
- Confirmation dialog using native `<dialog>`.
- Accessible dropdown/context menu using native Popover API where browser support is acceptable.
- Empty states, badges and finding cards.

This may eliminate the need for a general UI kit entirely.

### 3. Evaluate Web Awesome in an isolated prototype

Test only one or two components (for example, dialog and tooltip) in a disposable branch/demo page. Required checks:
- Fully local self-hosted assets; no network requests after page load.
- Current CSP remains unchanged.
- No inline handlers, eval, Function constructor or external font/CDN dependency.
- Paper/Obsidian/Sepia tokens can style components.
- Keyboard focus, screen-reader labels, Escape behavior and narrow-screen behavior.
- Measured asset size and startup cost.
- No interference with existing DOM IDs, handlers or Candidate state.

If it fails any hard constraint, reject it without migrating the application.

### 4. Evaluate SortableJS only when hierarchy drag-and-drop is scheduled

The drag operation must produce a proposed move, not commit it directly. Before saving:
- validate the legal parent/type relationship;
- submit branch UID, object UID, destination parent/order and expected state version;
- let Adapter reject cross-story/cross-branch or stale moves;
- reload the hierarchy from the server after success or conflict;
- provide keyboard-accessible move-up/down or move-to controls as an alternative.

## CSP and local-serving notes

Current CSP is:
`default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:`

Any new static module or vendor asset must be served from the same origin by an explicit allowlist entry. Do not expose the entire web directory. If a component injects styles at runtime, test it in the actual browser under the existing policy; do not weaken CSP to make it work. Consider adding `object-src 'none'` and `base-uri 'none'` as a separately tested hardening change, not as part of a UI-library migration.

## Final recommendation

**Do not install a broad UI framework now.** Keep native HTML/CSS/ES Modules as the foundation. First modularize `app.js`; then prototype Web Awesome selectively, and use SortableJS only for the future validated hierarchy-reorder feature. Vanilla UI Kit remains an experimental comparison, not a production dependency. Bootstrap CSS is a fallback toolkit, not a design-system replacement. Reject Pico CSS, ordinary Alpine.js, and build-dependent Tailwind stacks for this project.

## Sources checked

- Web Awesome installation and self-hosting: https://webawesome.com/docs
- Web Awesome support and Shoelace migration: https://webawesome.com/support/
- Vanilla UI Kit repository and component contract: https://github.com/vanilla-ui-kit/components
- Vanilla UI Kit installation modes: https://vanilla-ui-kit.github.io/install.html
- Bootstrap 5.3 compiled assets: https://getbootstrap.com/docs/5.3/getting-started/download/
- SortableJS: https://github.com/SortableJS/Sortable
- Alpine CSP build: https://alpinejs.dev/advanced/csp
- Pico CSS maintenance status: https://picocss.com/docs
- MDN CSP restrictions: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy
