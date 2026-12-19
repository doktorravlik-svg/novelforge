// modules/mentions.js — @mention autocomplete for continuity fields.
export function createMentionFeature({ $, api, state, esc, status, entities, captureNavigationContext, isNavigationContextCurrent }) {
  let mentionItems = [];
  let mentionMatches = [];
  let mentionActiveIndex = 0;
  /** @type {HTMLInputElement | HTMLTextAreaElement | null} */
  let mentionTarget = null;
  let mentionStart = -1;
  let mentionEnd = -1;
  let blurTimer = null;

  // Name-based pickers for continuity UID fields: datalists fed from the
  // already-loaded continuity index (no extra fetch on field focus).
  function syncUidDatalists() {
    const byKind = { characters: [], locations: [], items: [], events: [] };
    for (const item of mentionItems) {
      if (byKind[item.kind]) byKind[item.kind].push(item);
    }
    const fill = (id, items) => {
      const list = $(id);
      if (!list) return;
      list.innerHTML = items.map(x => '<option value="' + esc(x.id) + '">' + esc(x.label || x.id) + '</option>').join("");
    };
    fill("uidCharacters", byKind.characters);
    fill("uidLocations", byKind.locations);
    fill("uidItems", byKind.items);
    fill("uidEvents", byKind.events);
  }

  function hideMentionMenu() {
    const menu = $("mentionMenu");
    if (menu) { menu.hidden = true; menu.innerHTML = ""; }
    mentionTarget = null;
    mentionStart = -1;
    mentionMatches = [];
    mentionEnd = -1;
    mentionActiveIndex = 0;
  }

  async function loadContinuityIndex() {
    mentionItems = [];
    hideMentionMenu();
    if (!state.branch) return;
    const context = captureNavigationContext(state);
    const branchSnapshot = context.branch;
    try {
      const d = await api("/api/continuity/index?branch_uid=" + encodeURIComponent(branchSnapshot));
      if (!isNavigationContextCurrent(state, context)) return;
      const idx = d.index || {};
      for (const kind of ["characters", "locations", "items", "events", "facts"]) {
        for (const item of idx[kind] || []) {
          mentionItems.push({ kind, id: item.id, label: item.label || item.id, source_refs: item.source_refs || [] });
        }
      }
      entities.refresh(mentionItems);
      syncUidDatalists();
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        mentionItems = [];
        entities.refresh([]);
        syncUidDatalists();
        // Don't surface a background index-load failure in #detailsStatus unless the
        // user is actually working in the details panel (avoids a stale error
        // clobbering/being clobbered on branch switch). Log for diagnostics.
        console.warn("[mentions] continuity index unavailable:", e.message);
      }
    }
  }

  function chooseMention(item) {
    if (!mentionTarget || mentionStart < 0) return;
    const el = mentionTarget;
    const before = el.value.slice(0, mentionStart);
    const after = el.value.slice(mentionEnd);
    const insert = "@" + item.id + " ";
    el.value = before + insert + after;
    const pos = (before + insert).length;
    el.focus();
    el.setSelectionRange(pos, pos);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    hideMentionMenu();
  }

  // Anchor the menu to the field being edited instead of centering it in
  // the viewport (which covered the editor on phones). Wide screens get a
  // menu under the field's left edge; narrow ones keep the bottom sheet.
  function positionMentionMenu(el) {
    const menu = $("mentionMenu");
    if (!menu) return;
    const rect = el.getBoundingClientRect();
    const menuWidth = Math.min(360, window.innerWidth - 16);
    const narrow = window.innerWidth <= 640;
    if (narrow) {
      menu.style.left = "8px";
      menu.style.bottom = "8px";
      menu.style.top = "auto";
      menu.style.transform = "none";
      menu.style.width = "calc(100vw - 16px)";
      return;
    }
    menu.style.bottom = "auto";
    menu.style.transform = "none";
    menu.style.width = menuWidth + "px";
    menu.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - menuWidth - 8)) + "px";
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    if (spaceBelow < 180 && rect.top > 200) {
      menu.style.top = "auto";
      menu.style.bottom = (window.innerHeight - rect.top + 6) + "px";
    } else {
      menu.style.bottom = "auto";
      menu.style.top = (rect.bottom + 6) + "px";
    }
  }

  function updateMentionMenu(el) {
    const menu = $("mentionMenu");
    if (!menu) return;
    const caret = el.selectionStart ?? el.value.length;
    const before = el.value.slice(0, caret);
    const at = before.lastIndexOf("@");
    if (at < 0 || (at > 0 && !/\s/.test(before[at - 1]))) { hideMentionMenu(); return; }
    const query = before.slice(at + 1);
    if (/[\s@]/.test(query)) { hideMentionMenu(); return; }
    mentionMatches = mentionItems.filter(x => (x.id + " " + x.label).toLowerCase().includes(query.toLowerCase())).slice(0, 10);
    const matches = mentionMatches;
    if (!matches.length) { hideMentionMenu(); return; }
    if (blurTimer) { clearTimeout(blurTimer); blurTimer = null; }
    mentionTarget = el;
    mentionStart = at;
    mentionEnd = caret;
    mentionActiveIndex = 0;
    menu.innerHTML = matches.map((x, i) =>
      '<button type="button" role="option" aria-selected="' + (i === 0 ? "true" : "false") + '" data-mention-index="' + i + '"><span class="pill">' + esc(x.kind) + '</span> <b>' + esc(x.label) + '</b><span class="muted">' + esc(x.id) + '</span></button>'
    ).join("");
    menu.hidden = false;
    positionMentionMenu(el);
    menu.querySelectorAll("[data-mention-index]").forEach(raw => {
      const b = /** @type {HTMLElement} */ (raw);
      b.onmousedown = (e) => { e.preventDefault(); chooseMention(matches[Number(b.dataset.mentionIndex)]); };
    });
  }

  function bindMentionInput(id) {
    const el = $(id);
    if (!el) return;
    el.addEventListener("input", () => updateMentionMenu(el));
    el.addEventListener("click", () => updateMentionMenu(el));
    el.addEventListener("keyup", e => { if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) updateMentionMenu(el); });
    el.addEventListener("keydown", e => {
      if (e.isComposing) return;
      const menu = $("mentionMenu");
      if (!menu || menu.hidden || mentionTarget !== el) return;
      if (e.key === "Tab") { hideMentionMenu(); return; }
      const options = /** @type {HTMLElement[]} */ ([...menu.querySelectorAll("[data-mention-index]")]);
      if (e.key === "Escape") { hideMentionMenu(); e.preventDefault(); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        mentionActiveIndex = (mentionActiveIndex + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
        options.forEach((x, i) => x.setAttribute("aria-selected", String(i === mentionActiveIndex)));
        options[mentionActiveIndex]?.scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter" && options[mentionActiveIndex]) {
        e.preventDefault();
        if (mentionMatches[mentionActiveIndex]) chooseMention(mentionMatches[mentionActiveIndex]);
      }
    });
    el.addEventListener("blur", () => { blurTimer = setTimeout(hideMentionMenu, 150); });
  }

  function bind() {
    bindMentionInput("prompt");
    bindMentionInput("agentPrompt");
    bindMentionInput("noteContent");
    document.addEventListener("click", e => {
      if (e.target instanceof Element && !e.target.closest("#mentionMenu") && e.target !== mentionTarget) hideMentionMenu();
    });
  }

  return { bind, loadContinuityIndex, hideMentionMenu, getItems: () => mentionItems, syncUidDatalists, refresh: loadContinuityIndex };
}
