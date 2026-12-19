// modules/corkboard.js — Phase 8.2 Corkboard writing view: scene cards with
// synopsis/POV/hook/Stale derived server-side by get_scene_timeline, lazy
// SortableJS drag that only PROPOSES a reorder (committed through the
// Navigator's requestMove: confirm + audit reason + expected_version),
// and ↑/↓ keyboard fallback buttons on every card. All user text reaches
// the DOM via textContent only — this module has zero innerHTML sinks.

export function createCorkboardFeature(deps) {
  const { $, api, state, captureNavigationContext, isNavigationContextCurrent } = deps;

  let sortableCtor = null;
  let sortablePromise = null;
  let sortables = [];
  let loadInFlight = false;
  let loadQueued = false;

  const t = (key, fallback, params) => {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function setStatus(msg, bad = false) {
    const elStatus = $("corkboardStatus");
    if (elStatus) {
      elStatus.textContent = msg;
      elStatus.classList.toggle("bad", bad);
      elStatus.classList.toggle("good", !bad);
    }
  }

  // Lazy vendor load (manifest: loading=lazy, trigger = first Corkboard
  // open). The UMD bundle assigns window.Sortable when imported as a
  // module; failure degrades to button-only reordering, never blocks.
  function ensureSortable() {
    if (sortableCtor) return Promise.resolve(sortableCtor);
    if (!sortablePromise) {
      sortablePromise = import("/vendor/sortable.min.js")
        .then(mod => {
          const ctor = mod?.default || mod?.Sortable || globalThis.Sortable;
          if (ctor && typeof ctor.create === "function") sortableCtor = ctor;
          return sortableCtor;
        })
        .catch(() => null);
    }
    return sortablePromise;
  }

  function currentChapterUid() {
    const detailsObj = state.details?.object;
    if (state.targetType === "chapter") return state.targetUid;
    if (detailsObj?.chapter_uid) return detailsObj.chapter_uid;
    const scene = (state.hierarchyCache?.scenes || []).find(s => s.scene_uid === state.targetUid);
    return scene?.chapter_uid || null;
  }

  function bookOrder() {
    const order = new Map();
    (state.hierarchyCache?.books || []).forEach((b, i) => order.set(b.book_uid, i));
    return order;
  }

  function sortedChapters() {
    const books = bookOrder();
    return [...(state.hierarchyCache?.chapters || [])].sort((a, b) =>
      ((books.get(a.book_uid) ?? 0) - (books.get(b.book_uid) ?? 0))
      || ((Number(a.chapter_number) || 0) - (Number(b.chapter_number) || 0))
      || String(a.chapter_uid || "").localeCompare(String(b.chapter_uid || "")));
  }

  function destroySortables() {
    for (const s of sortables) { try { s.destroy?.(); } catch { /* already gone */ } }
    sortables = [];
  }

  function chapterGroups(scope) {
    const chapters = sortedChapters();
    if (scope === "book") {
      const chapterUid = currentChapterUid();
      const current = chapters.find(c => c.chapter_uid === chapterUid);
      if (!current) return [];
      return chapters.filter(c => c.book_uid === current.book_uid);
    }
    if (scope === "project") return chapters;
    const chapterUid = currentChapterUid();
    return chapters.filter(c => c.chapter_uid === chapterUid);
  }

  function cardFor(scene, chapterUid, index, total) {
    const card = el("article", "scene-card corkboard-card");
    card.dataset.corkScene = scene.scene_uid;
    card.dataset.corkChapter = chapterUid;

    const topline = el("div", "topline");
    const handle = el("span", "corkboard-handle", "⠿");
    handle.setAttribute("aria-hidden", "true");
    handle.title = t("app.writingViews.corkboard.dragHint", "Drag to reorder");
    topline.append(handle);
    const titleText = t("inspector.scene.details.board.sceneTitle", "Scene {number} · {title}",
      { number: scene.scene_number, title: scene.title || scene.scene_uid });
    topline.append(el("b", "", titleText));
    const statusPill = el("span", "pill", String(scene.branch_status || ""));
    statusPill.title = String(scene.branch_status || "");
    topline.append(statusPill);
    if (scene.summary_stale) {
      topline.append(el("span", "pill corkboard-stale",
        t("app.writingViews.corkboard.stale", "Stale summary")));
    }
    card.append(topline);

    card.append(el("p", "muted", scene.story_time_anchor
      || t("common.timeNotSet", "time not set")));
    card.append(el("p", "",
      t("inspector.scene.details.board.pov", "POV: {name}",
        { name: scene.pov_uid || t("common.notSpecified", "not specified") })
      + " · "
      + t("inspector.scene.details.board.location", "Location: {name}",
        { name: scene.location_uid || t("common.notSpecified", "not specified") })));
    const synopsis = typeof scene.synopsis === "string" ? scene.synopsis.trim() : "";
    card.append(el("p", "corkboard-synopsis", synopsis
      || t("app.writingViews.corkboard.noSynopsis", "No accepted-text summary yet.")));
    if (scene.hook) {
      card.append(el("p", "corkboard-hook",
        t("app.writingViews.corkboard.hook", "Hook: {text}", { text: scene.hook })));
    }
    card.append(el("p", "muted",
      t("inspector.scene.details.board.counts", "{beats} beats · {notes} notes",
        { beats: scene.beat_count ?? 0, notes: scene.note_count ?? 0 })));

    const actions = el("div", "row corkboard-actions");
    const up = el("button", "secondary icon-btn", "↑");
    up.type = "button";
    up.dataset.corkUp = scene.scene_uid;
    up.disabled = index <= 0;
    up.title = t("app.writingViews.corkboard.moveUp", "Move up");
    up.setAttribute("aria-label", t("app.writingViews.corkboard.moveUp", "Move up"));
    const down = el("button", "secondary icon-btn", "↓");
    down.type = "button";
    down.dataset.corkDown = scene.scene_uid;
    down.disabled = index >= total - 1;
    down.title = t("app.writingViews.corkboard.moveDown", "Move down");
    down.setAttribute("aria-label", t("app.writingViews.corkboard.moveDown", "Move down"));
    const open = el("button", "secondary", t("common.openScene", "Open scene"));
    open.type = "button";
    open.dataset.corkOpen = scene.scene_uid;
    actions.append(up, down, open);
    card.append(actions);
    return card;
  }

  function gridScenes(grid) {
    return [...grid.querySelectorAll("[data-cork-scene]")].map(n => n.dataset.corkScene);
  }

  // The drag only PROPOSES: requestMove owns confirm + audit reason +
  // expected_version + rollback. Whatever the answer, the board reloads
  // to the authoritative server order afterwards.
  async function proposeMove(sceneUid, chapterUid, newIndex) {
    const ok = await deps.requestMove("scene", sceneUid, chapterUid, newIndex);
    await loadCorkboard();
    return ok;
  }

  function bindCardButtons(board) {
    board.querySelectorAll("[data-cork-open]").forEach(b => {
      b.addEventListener("click", () => {
        void Promise.resolve(deps.openScene(b.dataset.corkOpen))
          .then(() => deps.showEditor?.())
          .catch(() => { /* selection aborted (e.g. unsaved-buffer guard) */ });
      });
    });
    board.querySelectorAll("[data-cork-up],[data-cork-down]").forEach(b => {
      b.addEventListener("click", () => {
        const card = b.closest("[data-cork-scene]");
        const grid = card?.parentElement;
        if (!card || !grid) return;
        const ids = gridScenes(grid);
        const idx = ids.indexOf(card.dataset.corkScene);
        const target = b.dataset.corkUp ? idx - 1 : idx + 1;
        if (target < 0 || target >= ids.length) return;
        void proposeMove(card.dataset.corkScene, card.dataset.corkChapter, target);
      });
    });
  }

  function attachSortable(board) {
    if (!sortableCtor) return;
    board.querySelectorAll(".corkboard-grid").forEach(grid => {
      const chapterUid = grid.dataset.corkChapter;
      sortables.push(sortableCtor.create(grid, {
        animation: 150,
        handle: ".corkboard-handle",
        draggable: ".scene-card",
        ghostClass: "corkboard-ghost",
        chosenClass: "corkboard-chosen",
        dragClass: "corkboard-drag",
        onEnd: evt => {
          if (evt.oldIndex === evt.newIndex || !evt.item?.dataset?.corkScene) return;
          void proposeMove(evt.item.dataset.corkScene, chapterUid, evt.newIndex);
        },
      }));
    });
  }

  async function loadCorkboard() {
    // Coalesce overlapping triggers (navigation + drag-commit reloads):
    // a call during a load queues exactly one fresh render instead of
    // being silently dropped, so the board never keeps stale-context cards.
    if (loadInFlight) { loadQueued = true; return; }
    loadInFlight = true;
    try {
      do { loadQueued = false; await renderBoard(); } while (loadQueued);
    } finally { loadInFlight = false; }
  }

  async function renderBoard() {
    const board = $("corkboardBoard");
    if (!board) return;
    const context = captureNavigationContext(state);
    const scopeSelect = $("corkboardScope");
    const scope = ["chapter", "book", "project"].includes(scopeSelect?.value)
      ? scopeSelect.value : "chapter";
    destroySortables();
    try {
      if (!context.branch || !["chapter", "scene"].includes(context.targetType) || !currentChapterUid()) {
        board.replaceChildren(el("div", "empty",
          t("app.selectChapterOrScene", "Select a Chapter or Scene.")));
        setStatus("");
        return;
      }
      const groups = chapterGroups(scope);
      if (!groups.length) {
        board.replaceChildren(el("div", "empty",
          t("app.writingViews.corkboard.empty", "Select a Chapter or Scene to view its scenes as cards.")));
        setStatus("");
        return;
      }
      const timelines = await Promise.all(groups.map(ch =>
        api("/api/writing/timeline?branch_uid=" + encodeURIComponent(context.branch)
          + "&chapter_uid=" + encodeURIComponent(ch.chapter_uid))));
      if (!isNavigationContextCurrent(state, context)) return;
      board.replaceChildren();
      groups.forEach((chapter, gi) => {
        const scenes = timelines[gi]?.timeline?.scenes || [];
        const section = el("section", "corkboard-group");
        section.append(el("h3", "", chapter.title || chapter.chapter_uid));
        const grid = el("div", "scene-board corkboard-grid");
        grid.dataset.corkChapter = chapter.chapter_uid;
        if (!scenes.length) {
          grid.append(el("div", "empty",
            t("inspector.scene.details.board.noScenes", "No scenes in this chapter yet.")));
        }
        scenes.forEach((scene, i) => grid.append(cardFor(scene, chapter.chapter_uid, i, scenes.length)));
        section.append(grid);
        board.append(section);
      });
      bindCardButtons(board);
      const ctor = await ensureSortable();
      if (!isNavigationContextCurrent(state, context)) return;
      if (ctor) attachSortable(board);
      else setStatus(t("app.writingViews.corkboard.sortableUnavailable",
        "Drag unavailable — use the ↑ / ↓ buttons to reorder."), true);
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        board.replaceChildren(el("div", "empty", e.message));
        setStatus(e.message, true);
      }
    }
  }

  function bind() {
    const scopeSelect = $("corkboardScope");
    if (scopeSelect) scopeSelect.addEventListener("change", () => { void loadCorkboard(); });
    const refresh = $("refreshCorkboard");
    if (refresh) refresh.addEventListener("click", () => { void loadCorkboard(); });
  }

  return { loadCorkboard, bind };
}

