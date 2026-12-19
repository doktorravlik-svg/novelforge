// modules/palette.js — Command palette (Ctrl+K) and manuscript search.
export function createPaletteFeature({ $, $$, api, state, esc, setWritingView, setInspectorTab, selectHierarchyTarget, selectDocument, loadDetails, loadDrafts, loadCanonProposals, loadTimeline, loadChapterBoard, editor, openDraft, getMentionItems }) {
  let commandItems = [];
  let commandIndex = 0;
  let searchResults = [];
  let currentItems = [];
  let searchSeq = 0;
  let searchTimer = null;

  const t = (key, fallback = "") => {
    const v = window.NF_I18N?.t?.(key);
    return typeof v === "string" && v && v !== key ? v : fallback;
  };

  function buildCommandItems() {
    commandItems = [
      { label: t("commands.openEditor", "Open Editor"), hint: t("commands.writingSurface", "Writing Surface"), run: () => setWritingView("editor") },
      { label: t("commands.openDiff", "Open Diff"), hint: t("commands.compareCandidates", "Compare Candidates"), run: () => setWritingView("diff") },
      { label: t("commands.openTimeline", "Open Chapter Timeline"), hint: t("commands.sceneBoard", "Scene Board"), run: () => setWritingView("timeline") },
      { label: t("commands.openContinuityChecks", "Open Continuity Checks"), hint: t("commands.deterministicReadonly", "Deterministic · read-only"), run: () => { setInspectorTab("checks"); loadChapterBoard(); } },
      { label: t("commands.openCanonExtraction", "Open Canon Extraction"), hint: t("commands.fromSelectedCandidate", "From selected Candidate"), run: () => { setInspectorTab("scene"); } },
      { label: t("commands.switchTheme", "Switch Theme"), hint: "Obsidian → Paper → Sepia", run: () => { const sel = $("themeSelect"); if (!sel) return; const v = ["obsidian", "paper", "sepia"]; const i = v.indexOf(sel.value); sel.value = v[(i + 1) % v.length]; sel.dispatchEvent(new Event("change")); } },
      { label: t("commands.toggleZen", "Toggle Zen Mode"), hint: t("commands.writingSurface", "Writing Surface"), run: () => $("zenToggle")?.click() },
      { label: t("commands.openAgentsInspector", "Open Agents Inspector"), hint: t("commands.agentRolesPipelines", "Agent Roles and Pipelines"), run: () => setInspectorTab("agents") },
      { label: t("commands.openCandidatesInspector", "Open Candidates Inspector"), hint: t("commands.candidateVersions", "Candidate versions"), run: () => setInspectorTab("candidates") },
      { label: t("commands.openChecksInspector", "Open Checks Inspector"), hint: t("commands.auditContinuity", "Audit and continuity"), run: () => setInspectorTab("checks") },
      { label: t("commands.openShortcuts", "Keyboard shortcuts"), hint: "?", run: () => window.NF_MODERN_LAYER?.openShortcuts?.() },
      { label: t("commands.openPulse", "Writing pulse"), hint: "Ctrl+\\", run: () => window.NF_COMPANION?.toggleTab?.("pulse") },
      { label: t("commands.openLens", "Text lens"), hint: "Alt+L", run: () => window.NF_COMPANION?.toggleTab?.("lens") },
    ];
    $$("#hierarchy [data-target]").forEach(b => {
      const label = b.closest(".item")?.querySelector("b")?.textContent || b.dataset.id;
      commandItems.push({ label: t("commands.open", "Open") + " " + label, hint: t("commands.openSceneChapter", "Scene / Chapter"), run: () => selectHierarchyTarget(b.dataset.target, b.dataset.id) });
    });
  }

  // Phase 7 Quick Switcher preview: renders the ACTIVE item from data
  // already in memory (search hit fields + already-loaded mentionItems).
  // No new endpoint and no request per arrow move; arrows only repaint.
  // All text goes through textContent builders — FTS snippets arrive with
  // «» markers, rendered as plain segments (never innerHTML).
  function mentionItemFor(hit) {
    const items = typeof getMentionItems === "function" ? (getMentionItems() || []) : [];
    const keys = [hit?.title, hit?.source_uid, hit?.parent_uid].filter(Boolean).map(String);
    return items.find(item => keys.includes(String(item.id)) || keys.includes(String(item.label))) || null;
  }

  function previewKindFor(item) {
    if (!item) return null;
    if (item.previewKind) return item.previewKind;
    if (item.source_kind) {
      if (item.source_kind === "scene_draft") return "scene";
      if (item.source_kind === "scene_note") return "note";
      if (item.source_kind === "ledger") return "entity";
      return "snippet";
    }
    return "command";
  }

  function appendSnippet(body, snippet) {
    const text = String(snippet || "");
    const paragraph = document.createElement("p");
    paragraph.className = "command-preview-snippet";
    const parts = text.split("«");
    parts.forEach((part, partIndex) => {
      if (partIndex > 0) {
        const closeAt = part.indexOf("»");
        if (closeAt >= 0) {
          const mark = document.createElement("mark");
          mark.textContent = part.slice(0, closeAt);
          paragraph.append(mark, document.createTextNode(part.slice(closeAt + 1)));
          return;
        }
      }
      paragraph.append(document.createTextNode(part));
    });
    body.append(paragraph);
  }

  function renderCommandPreview(item) {
    const body = $("commandPreviewBody");
    if (!body) return;
    body.replaceChildren();
    const kind = previewKindFor(item);
    if (!item || !kind) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = t("commands.previewEmpty", "No preview");
      body.append(empty);
      return;
    }
    const heading = document.createElement("h4");
    const titleKey = {
      scene: "commands.previewScene", note: "commands.previewNote",
      snippet: "commands.previewSnippet", entity: "commands.previewEntity",
      command: "commands.previewCommand",
    }[kind] || "commands.previewTitle";
    const fallbackTitle = {
      scene: "Scene preview", note: "Note preview", snippet: "Search result preview",
      entity: "Lore entity preview", command: "Command preview",
    }[kind] || "Preview";
    heading.textContent = t(titleKey, fallbackTitle);
    body.append(heading);
    const title = document.createElement("p");
    title.className = "command-preview-title";
    title.textContent = String(item.label || item.title || "");
    body.append(title);
    if (item.snippet) appendSnippet(body, item.snippet);
    else if (item.hint) {
      const hint = document.createElement("p");
      hint.className = "muted";
      hint.textContent = String(item.hint);
      body.append(hint);
    }
    if (kind === "entity" || item.source_kind === "ledger") {
      const entity = item.entity || mentionItemFor(item.hit || item);
      if (entity) {
        const card = document.createElement("div");
        card.className = "command-preview-entity";
        const line = document.createElement("p");
        line.textContent = String(entity.label || entity.id || "");
        const meta = document.createElement("p");
        meta.className = "muted";
        meta.textContent = String(entity.kind || "") + (entity.id ? " · " + String(entity.id) : "");
        card.append(line, meta);
        body.append(card);
      } else {
        const missing = document.createElement("p");
        missing.className = "muted";
        missing.textContent = t("commands.previewEntityMissing", "This Canon hit has no Lore card loaded.");
        body.append(missing);
      }
    }
    const hint = document.createElement("p");
    hint.className = "muted command-preview-hint";
    hint.textContent = t("commands.previewOpenHint", "Enter opens this result; the editor buffer is untouched.");
    body.append(hint);
  }

  function searchResultItem(hit) {
    const kind = hit.source_kind || "result";
    let hint = kind, run = () => {};
    if (kind === "scene_draft") { hint = t("commands.scene", "Scene") + " · " + kind; run = async () => { if (!hit.parent_uid) return; await selectHierarchyTarget("scene", hit.parent_uid); if (hit.source_uid && typeof openDraft === "function") await openDraft(hit.source_uid); }; }
    else if (kind === "scene_note") { hint = t("commands.scene", "Scene") + " · " + kind; run = () => { if (hit.parent_uid) selectHierarchyTarget("scene", hit.parent_uid); }; }
    else if (kind === "chapter_draft") { hint = t("commands.chapter", "Chapter") + " · " + kind; run = async () => { if (!hit.parent_uid) return; await selectHierarchyTarget("chapter", hit.parent_uid); if (hit.source_uid && typeof openDraft === "function") await openDraft(hit.source_uid); }; }
    else if (kind === "freeform_draft") { hint = t("commands.document", "Document") + " · " + kind; run = async () => { if (!hit.parent_uid) return; await selectDocument(hit.parent_uid); if (hit.source_uid && typeof openDraft === "function") await openDraft(hit.source_uid); }; }
    else { hint = t("commands.canon", "Canon") + " · " + kind; }
    return {
      label: hit.title || hit.source_uid || kind,
      hint: hint + (hit.snippet ? " · " + hit.snippet.replace(/[«»]/g, '') : ""),
      run: run,
      source_kind: hit.source_kind, title: hit.title, snippet: hit.snippet,
      parent_uid: hit.parent_uid, source_uid: hit.source_uid, hit,
      entity: kind === "ledger" ? mentionItemFor(hit) : null,
    };
  }

  async function renderCommandResults(doSearch) {
    const q = $("commandSearch").value.trim();
    const ql = q.toLowerCase();
    const seq = ++searchSeq;
    const base = commandItems.filter(x => (x.label + " " + x.hint).toLowerCase().includes(ql));
    searchResults = [];
    if (doSearch !== false && q && state.branch) {
      try {
        const d = await api("/api/search?branch_uid=" + encodeURIComponent(state.branch) + "&q=" + encodeURIComponent(q) + "&limit=8");
        if (seq !== searchSeq) return;
        searchResults = (d.results || []).map(searchResultItem);
      } catch (e) { if (seq === searchSeq) searchResults = []; }
    }
    if (seq !== searchSeq) return;
    const items = [...base, ...searchResults];
    currentItems = items;
    commandIndex = Math.min(commandIndex, Math.max(0, items.length - 1));
    $("commandResults").innerHTML = items.length
      ? items.map((x, i) => '<button type="button" tabindex="-1" role="option" id="command-option-' + i + '" class="command-result' + (i === commandIndex ? " active" : "") + '" aria-selected="' + (i === commandIndex ? "true" : "false") + '" data-command-index="' + i + '"><b>' + esc(x.label) + '</b><span class="muted">' + esc(x.hint) + '</span></button>').join("")
      : '<div class="empty">' + esc(t("commands.noMatches", "No matches")) + '</div>';
    syncComboboxState(items);
    renderCommandPreview(items[commandIndex] || null);
    $$("[data-command-index]", $("commandResults")).forEach(b => {
      b.onclick = () => { const item = items[Number(b.dataset.commandIndex)]; closeCommandPalette(); item?.run(); };
      b.onmouseenter = () => {
        commandIndex = Number(b.dataset.commandIndex);
        $$("[data-command-index]", $("commandResults")).forEach((x, i) => {
          x.classList.toggle("active", i === commandIndex);
          x.setAttribute("aria-selected", String(i === commandIndex));
        });
        syncComboboxState(items);
        renderCommandPreview(items[commandIndex] || null);
      };
    });
    return items;
  }

  // Combobox pattern: the search input advertises the listbox and tracks
  // the active option via aria-activedescendant (options are buttons, so
  // focus itself stays in the input while arrows move the selection).
  function syncComboboxState(items) {
    const input = $("commandSearch");
    if (!input) return;
    input.setAttribute("aria-expanded", String(Boolean(items?.length)));
    if (items?.length) input.setAttribute("aria-activedescendant", "command-option-" + commandIndex);
    else input.removeAttribute("aria-activedescendant");
  }

  function trapPaletteTab(event) {
    const palette = $("commandPalette");
    if (!palette || palette.hidden) return;
    // Modal dialog: Tab must never leave the palette. Only tabIndex>=0
    // controls participate (options are tabindex="-1" and stay out of the
    // Tab order — selection moves with arrows, APG combobox pattern).
    const focusables = [...palette.querySelectorAll("input, button:not([disabled])")]
      .filter(el => el.tabIndex >= 0 && (el.offsetParent !== null || el === document.activeElement));
    if (!focusables.length) return;
    const first = focusables[0], last = focusables[focusables.length - 1];
    const active = document.activeElement;
    if (!palette.contains(active)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && active === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus(); }
  }

  /** @type {HTMLElement | null} */
  let previousFocus = null;
  function openCommandPalette() {
    const palette = $("commandPalette");
    const search = $("commandSearch");
    if (!palette || !search) return;
    previousFocus = /** @type {HTMLElement | null} */ (document.activeElement);
    buildCommandItems();
    palette.hidden = false;
    search.value = "";
    commandIndex = 0;
    renderCommandResults();
    search.focus();
  }

  function closeCommandPalette() {
    clearTimeout(searchTimer);
    searchTimer = null;
    searchSeq++;
    const palette = $("commandPalette");
    if (palette) palette.hidden = true;
    const back = previousFocus && previousFocus.isConnected && !previousFocus.closest("[hidden]")
      ? previousFocus : $("openSearchPalette");
    try { back?.focus?.({ preventScroll: true }); } catch { back?.focus?.(); }
    previousFocus = null;
  }

  function bind() {
    const searchInput = $("commandSearch");
    if (searchInput) {
      searchInput.addEventListener("input", () => {
        commandIndex = 0;
        renderCommandResults(false);
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => renderCommandResults(true), 130);
      });
      searchInput.addEventListener("keydown", e => {
        if (e.isComposing || e.keyCode === 229) return;
        const options = [...$("commandResults").querySelectorAll("[data-command-index]")];
        if (e.key === "Tab") {
          trapPaletteTab(e);
        } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!options.length) return;
          commandIndex = (commandIndex + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
          options.forEach((x, i) => {
            x.classList.toggle("active", i === commandIndex);
            x.setAttribute("aria-selected", String(i === commandIndex));
          });
          options[commandIndex]?.scrollIntoView({ block: "nearest" });
          syncComboboxState(options);
          renderCommandPreview(currentItems[commandIndex] || null);
        } else if (e.key === "Enter" && options[commandIndex]) {
          e.preventDefault();
          options[commandIndex].click();
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          closeCommandPalette();
        }
      });
    }

    const palette = $("commandPalette");
    if (palette) {
      palette.addEventListener("click", e => { if (e.target === palette) closeCommandPalette(); });
      // Options keep DOM focus after a mouse click (tabindex=-1): Tab/Enter/
      // Space from an option must trap or run just like from the input.
      palette.addEventListener("keydown", e => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "Tab") { trapPaletteTab(e); return; }
        const opt = e.target?.closest?.("[data-command-index]");
        if (opt && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          const idx = Number(opt.dataset.commandIndex);
          commandIndex = idx;
          $$("[data-command-index]", $("commandResults")).forEach((x, i) => {
            x.classList.toggle("active", i === idx);
            x.setAttribute("aria-selected", String(i === idx));
          });
          syncComboboxState([...$("commandResults").querySelectorAll("[data-command-index]")]);
          opt.click();
        }
      });
    }
    const searchBtn = $("openSearchPalette");
    if (searchBtn) searchBtn.onclick = openCommandPalette;

    // Публичный API: аддитивные слои закрывают палитру только через него,
    // иначе фокус не возвращается и отложенный поиск пишет в скрытый DOM.
    window.NF_PALETTE = {
      open: openCommandPalette,
      close: closeCommandPalette,
      isOpen: () => { const p = $("commandPalette"); return !!p && !p.hidden; },
    };
  }

  return { bind, openCommandPalette, closeCommandPalette, buildCommandItems, renderCommandResults, refresh: buildCommandItems };
}
