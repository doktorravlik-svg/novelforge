// modules/lore.js — left-pane Navigator "Lore" tab: entity cards over the
// already-loaded continuity index (mentions.getItems()). No new backend fetch
// and no duplicate index: the same feed entities.refresh() consumes for the
// quick-look popover. Card clicks reuse entities.show() — this module never
// builds a second popover. Escape/focus-return for the popover is owned by
// entities.js; "Open in Lore" arrives here via openInLore(entity).
export function createLoreFeature({ $, esc, mentions, entities, setNavTab, ensureNavigatorVisible }) {
  const t = (/** @type {string} */ k, /** @type {string} */ fb, /** @type {any} */ vars) => window.NF_I18N?.t(k, vars) || fb;
  const KINDS = ["characters", "locations", "events", "facts"];
  const KIND_LABEL_KEY = {
    characters: "navigator.lore.kinds.characters",
    locations: "navigator.lore.kinds.locations",
    events: "navigator.lore.kinds.events",
    facts: "navigator.lore.kinds.facts",
  };
  let kindFilter = "all";
  let query = "";
  let highlightedId = "";

  function items() {
    return (mentions?.getItems?.() || []).slice().sort((a, b) =>
      String(a.label || a.id).localeCompare(String(b.label || b.id)));
  }

  function cardId(x) { return "lore-card-" + String(x.id).replace(/[^A-Za-z0-9_-]/g, "-"); }

  function render() {
    const host = $("loreList");
    if (!host) return;
    const all = items();
    const countEl = $("loreCount");
    if (countEl) countEl.textContent = String(all.length);
    const counts = { all: all.length };
    for (const k of KINDS) counts[k] = all.filter(x => x.kind === k).length;
    const chips = $("loreKindFilters");
    if (chips) {
      chips.querySelectorAll("[data-lore-kind]").forEach(raw => {
        const b = /** @type {HTMLElement} */ (raw);
        b.setAttribute("aria-pressed", String(b.dataset.loreKind === kindFilter));
        const label = b.querySelector("[data-lore-count]");
        if (label) label.textContent = String(counts[b.dataset.loreKind] ?? 0);
      });
    }
    const q = query.trim().toLowerCase();
    const shown = all.filter(x =>
      (kindFilter === "all" || x.kind === kindFilter) &&
      (!q || (String(x.id) + " " + String(x.label || "")).toLowerCase().includes(q)));
    if (!all.length) {
      host.innerHTML = '<div class="empty">' + esc(t("navigator.lore.emptyNoBranch", "Select a branch to load the Lore index.")) + "</div>";
      return;
    }
    if (!shown.length) {
      host.innerHTML = '<div class="empty">' + esc(t("navigator.lore.emptyNoMatches", "No entities match the current filter.")) + "</div>";
      return;
    }
    host.innerHTML = shown.map(x =>
      '<button type="button" role="listitem" id="' + esc(cardId(x)) + '" class="lore-card' + (String(x.id) === highlightedId ? " active" : "") + '" data-lore-id="' + esc(x.id) + '">' +
      '<span class="pill">' + esc(t(KIND_LABEL_KEY[x.kind] || "", x.kind)) + "</span>" +
      '<span class="lore-card-title">' + esc(x.label || x.id) + "</span>" +
      '<span class="muted lore-card-id" translate="no">' + esc(x.id) + "</span>" +
      '<span class="muted">' + esc(t("entity.popover.references", "", { count: (x.source_refs || []).length })) + "</span>" +
      "</button>").join("");
  }

  // Entry from the entity popover ("Open in Lore") and other features: switch
  // the left pane, filter to the entity, highlight its card, focus it.
  function openInLore(entity) {
    if (!entity || !entity.id) return;
    highlightedId = String(entity.id);
    query = String(entity.label || entity.id);
    kindFilter = "all";
    const search = $("loreSearch");
    if (search) search.value = query;
    ensureNavigatorVisible?.();
    setNavTab("lore");
    render();
    const card = /** @type {HTMLElement | null} */ (document.getElementById(cardId(entity)));
    if (card) {
      card.scrollIntoView({ block: "nearest" });
      card.focus();
    } else {
      search?.focus();
    }
  }

  function bind() {
    const search = $("loreSearch");
    search?.addEventListener("input", () => { query = search.value; render(); });
    $("loreKindFilters")?.addEventListener("click", e => {
      const b = e.target instanceof Element ? e.target.closest("[data-lore-kind]") : null;
      if (!b) return;
      kindFilter = b.dataset.loreKind || "all";
      render();
    });
    // Card click: inspect via the existing entity popover (entities.show),
    // anchored under the card. No second popover implementation here.
    $("loreList")?.addEventListener("click", e => {
      const card = e.target instanceof Element ? e.target.closest("[data-lore-id]") : null;
      if (!card) return;
      const entity = entities?.resolve?.(card.dataset.loreId);
      if (!entity) return;
      highlightedId = String(entity.id);
      render();
      // Characters/events feed their queries in the Lore-panel timelines.
      if (entity.kind === "characters") {
        const c = $("locationTimelineCharacter");
        if (c) c.value = String(entity.id);
      } else if (entity.kind === "events") {
        const f = $("eventLinkFilter");
        if (f) f.value = String(entity.id);
      }
      const fresh = /** @type {HTMLElement} */ (document.querySelector('[data-lore-id="' + CSS.escape(String(entity.id)) + '"]')) || /** @type {HTMLElement} */ (card);
      const rect = fresh.getBoundingClientRect();
      entities?.show?.(entity, rect.left, rect.bottom + 6);
    });
    $("navTabLore")?.addEventListener("click", render);
  }

  return { bind, render, openInLore, refresh: render };
}
