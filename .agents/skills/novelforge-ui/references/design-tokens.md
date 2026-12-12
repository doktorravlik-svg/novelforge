# NovelForge Design Tokens & UI Primitives

Reference for visual tokens, layout rules, scaling behavior, and reusable UI primitives in `novelforge_runtime/web/style.css`. Read this before adding or changing HTML/CSS so new rules reuse existing tokens and primitives instead of duplicating styles. Project file layouts and optional/pluggable module maps belong in a separate structure reference (`references/project-structure.md`) when they evolve independently.

## 1. Themes, Semantic Tokens & Contrast Pairs

Themes are switched via `<html data-theme="...">`:
* **Default (`:root`):** `obsidian` (`color-scheme: dark`)
* **Light Themes:** `:root[data-theme="paper"]` and `:root[data-theme="sepia"]` (`color-scheme: light`)

### Surface, Ink & Contrast Pairs
Define literal color values only inside theme variable blocks (`:root` / `:root[data-theme="..."]`), never hardcoded inside component rules. Pair background, foreground, and border tokens across all themes to satisfy WCAG 2.2 AA (`>= 4.5:1` for normal text, `>= 3:1` for large text, muted labels, icons, and UI boundaries):

| Surface / Role Token | Paired Text / Accent Token | Structural Role & Usage |
|---|---|---|
| `--bg` | `--text` / `--muted` | Page backdrop, recessed surfaces |
| `--panel` | `--text` / `--muted` | Main panes, cards, containers |
| `--panel2` | `--text` / `--muted` | Inputs, selects, textareas, secondary buttons, accordions |
| `--item-active-bg` | `--text` | Selected or hovered list/tree items |
| `--pre-bg` | `--text` | Monospace blocks, raw text/log/diff containers |
| `--accent` | `--accent-fg` | Active tabs (`[aria-selected="true"]`), focus indicators, primary highlights |
| `--btn-bg` | `--btn-fg` | Primary action buttons |
| `--good` (tint/border) | `--good` / `--text` | Enabled / active / ready / valid indicators |
| `--danger` (tint/border) | `--danger` / `--text` | Error / forbidden / conflict / destructive indicators |

### Extended Semantic, Typography & Scrollbar Tokens
All extended tokens must stay synchronized across `:root` (`obsidian`), `:root[data-theme="paper"]`, and `:root[data-theme="sepia"]`:

| Token | Role & Usage |
|---|---|
| `--warn` | Caution badges, open narrative threads, non-critical warnings |
| `--info` | Informational highlights, Text Lens / analytics neutral charts |
| `--accent-2` | Secondary chart/timeline accent distinct from primary `--accent` |
| `--shadow-2` | Elevated overlays, floating docks, and modal drop shadows |
| `--font-display` | Editorial display serif stack for headings (`"Iowan Old Style", Georgia, ui-serif, serif`) |
| `--font-mono` | Technical metadata, IDs, diffs, and `tabular-nums` counters (`ui-monospace, Consolas, monospace`) |
| `--scroll-track` / `--scroll-thumb` | Theme-matched custom scrollbar colors (`scrollbar-color`) |

### Borders & Dynamic Sizing Tokens
* `--line`: Subtle structural dividers (`header`, tab bars, status bars, internal separators).
* `--field-line`: Higher-contrast borders (`>= 3:1` boundary contrast) for form controls (`input`, `select`, `textarea`) and card outlines.
* `--ed-*`: Editor sheet tokens (`--ed-font`, `--ed-size`, `--ed-line`, `--ed-max-w`, `--ed-bg`, `--ed-fg`, `--ed-bar`, `--mention-underline`).
* `--nav-width`, `--inspector-width`: Pane sizing variables with `clamp(...)` fallbacks.

### Compatibility & Preference Rules (Do / Don't)
* **DO** keep ghost/icon/menu controls on `color: var(--text)` so they remain readable across `obsidian`, `paper`, and `sepia`.
* **DO** use `outline` (never `box-shadow` alone) for `:focus-visible`, and support `@media (forced-colors: active)`, `@media (prefers-contrast: more)`, and `@media (prefers-reduced-motion: reduce)` on new/updated UI rules (without claiming legacy rules already include them where unverified).
* **DO** set `forced-color-adjust: none` only on specific color markers/badges when paired with clear text/labels.
* **DON'T** use `color-mix()` without a solid fallback rule before it for legacy engines (`Chrome 109`, `Firefox 115 ESR`, `Safari 16+`).
* **DON'T** put `container-type: inline-size` on content-autosized elements or rely on `cqi` in `:root` tokens as if scoped to a child pane.

## 2. Indicators & Statuses

### Color Is Never the Only Signal (WCAG 1.4.1, 1.4.11)
Never rely on color alone for states — pair color with text, icon, badge, or structural attribute:

| Signal | Visual Pairing | Example ARIA / State |
|---|---|---|
| Enabled / Active / Ready | Clear `:hover`, `:focus-visible`, `[aria-selected="true"]` / `.active` | `aria-selected="true"` on active tab or treeitem |
| Attention / Warning | Noticeable, non-intrusive marker (unsaved edits, open plot threads) | `role="status"` or `aria-live="polite"` |
| Forbidden / Error / Conflict | Clear blocked/error cue + explanation and recovery path (preserve unsaved text) | `role="alert"` for error/conflict banners; `aria-invalid="true"` + `aria-describedby` on invalid inputs |
| Confirmation | Explicit confirmation step before destructive or state-applying action | `<dialog>` with `aria-labelledby` and explicit confirm/cancel buttons |
| Relationships | Explicit structural/semantic tie (label↔field, tab↔panel, treeitem↔state) | `aria-controls`, `aria-describedby`, `for`/`id` |

### Live Regions (ARIA)
* **Background Statuses & Counters:** Use `role="status"` or `aria-live="polite"` so updates announce politely without interrupting active typing.
* **Critical Errors & Conflicts:** Use `role="alert"` for urgent errors/conflicts, and avoid combining `role="alert"` with `aria-live="assertive"` on the same element (some screen readers announce duplicate alerts).
* **Initial Page Load:** Keep live-region containers empty on initial render so screen readers do not announce stale placeholder noise on startup.

### Foreground / Contrast Note
Define component contrast through semantic theme token pairs (`>= 4.5:1` for normal text, `>= 3:1` for muted labels, icons, and boundaries) rather than substituting unrelated button tokens (e.g., pair `--danger` surfaces with `--danger` or `--text` so contrast stays valid across `obsidian`, `paper`, and `sepia`).

## 3. Scaling, Window Sizes, Scroll & State Hiding

### Browser Zoom (50%–200%) & Viewport / Window Adaptation
* **Flex/Grid Shrink & Reflow:** Allow flex/grid children and scroll containers to shrink (`min-width: 0`, `min-height: 0`) and support zooming up to 200% and narrow/short windows without horizontal overflow or lost primary actions.
* **Target Size:** Keep interactive controls at `>= 28×28 px` across desktop and touch viewports (exceeding the `24×24 px` WCAG 2.2 AA minimum).
* **Avoid Fragile Height Math:** Prefer flex/grid growth (`flex: 1 1 auto; min-height: 0`) over hardcoded `calc(100vh - ...)` / `calc(100dvh - ...)` offsets.
* **Wide & Ultrawide Bounds:** Cap side panels with `clamp(...)` upper limits and keep prose/form measure comfortable (`<= 72ch` for prose; bounded width or grouped alignment for wide toolbars) instead of stretching lines endlessly.
* **Header & Tab Strips:** Keep headers compact so they do not crowd the workspace at zoom or with long translations; use proper tablist semantics (`role="tablist"`, `role="tab"`, `aria-selected`, `role="tabpanel"`).

### Typography Roles, Fields, Overflow & Hiding Technical Info
* **Font Roles:** Separate UI chrome (`system-ui`), prose/reading sheet (`--ed-font`, e.g. `ui-serif, Georgia, serif`), and numeric/technical readouts (`monospace` with `font-variant-numeric: tabular-nums` where alignment matters).
* **Text Fields & Overflow:** Set `type="button"` on non-submit buttons; pair labels and hints (`for`/`id`, `aria-describedby`); configure `spellcheck` and `autocomplete` according to field type (prose vs. search/code/ID); provide fallback sizing before `field-sizing: content`.
* **Scrolling & Clamping:** Use `overflow-y: auto` + `overscroll-behavior: contain` (and `tabindex="0"` without positive `tabindex > 0` where keyboard scrolling of a non-focusable region is needed) for long text, diffs, logs, and tables. Never truncate multi-line text with `max-height` + `overflow: hidden` alone — use proper line clamping or scrolling without cutting glyphs mid-line.
* **Technical Info, Help & Quiet Mode:** Keep diagnostic details, secondary settings, and help text collapsed or unobtrusive by default, and keep active typing calm without distracting or continuous motion.

## 4. Skeleton Anchors, Z-Index Scale & Reusable Primitives

### Fixed Z-Index Scale
* `6`: Collapsed pane restore controls
* `10–15`: Sticky section/pane headers
* `120`: Anchored diagnostics popovers
* `1000–1500`: Contextual popovers, menus, and editor floating portals
* `2000`: Modal dialogs and command palettes

### Skeleton Anchors & Reusable Primitives
Keep layout anchors stable across structural changes and reuse existing primitives first (verify exact class/ID names in `index.html` and `style.css` when editing):
* **Skeleton Landmarks:** Compact top header, main multi-pane workspace (left navigation pane, central editing/view area, right inspector pane, collapse/zen state modifiers), status footer, and tab panels.
* **Reusable Primitives:** Surface cards/panels, flex/grid stack & row helpers, `.topline` headers, typography micro-labels (`.eyebrow`, `.muted`, `.status`, `.empty`, breadcrumbs), list/tree items, status/provenance pills, buttons (`.primary`, `.secondary`, `.danger`, `.icon-btn`), accordions/details, diff/timeline blocks, and overlays/popovers.
* **Tab-Strip + Action Wrapper (`.tabbar-row`):** Flex wrapper (`display: flex; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid var(--line)`) pairing a borderless `[role="tablist"]` with trailing non-tab buttons (such as `#btnEditorStyle` `Aa`).
* **Flat Sidebar Sections:** Inside `#navigatorPane` and `#inspectorPane`, separate blocks with `1px solid var(--line)` dividers instead of nested bordered `.panel` wrappers.