// modules/workspace.js — Panel layout, resize, UI prefs.
export function createWorkspaceFeature({ $, state, uiKey, readUIPreferences, writeUIPreferences }) {
  // Single source for pane ranges (also used for aria-valuemin/max below);
  // state.js boundedNumber mirrors these bounds for persisted prefs.
  const PANE_LIMITS = {
    nav: { min: 200, max: 400, handle: "navResize", pane: "navigatorPane" },
    inspector: { min: 280, max: 480, handle: "inspectorResize", pane: "inspectorPane" },
  };

  // remember the user‑controlled widths so we can restore them when the
  // viewport widens again (only if the user has customized the layout)
  let userNavWidth = state.navWidth;
  let userInspectorWidth = state.inspectorWidth;

  // sync the persisted widths into the local copy whenever the panes move
  function syncUserWidths() {
    userNavWidth = state.navWidth;
    userInspectorWidth = state.inspectorWidth;
  }

  // aria-valuenow must be numeric (never "auto"): report the measured pane
  // width in px and mirror it in aria-valuetext for screen readers.
  function syncHandleAria(which) {
    const { handle, pane, min, max } = PANE_LIMITS[which];
    const handleEl = $(handle);
    const paneEl = $(pane);
    if (!handleEl || !paneEl) return;
    const px = Math.round(paneEl.getBoundingClientRect().width);
    handleEl.setAttribute("aria-valuemin", String(min));
    handleEl.setAttribute("aria-valuemax", String(max));
    handleEl.setAttribute("aria-valuenow", String(px));
    handleEl.setAttribute("aria-valuetext", px + " px");
  }

  function applyPaneWidths() {
    const w = $("workspace");
    // Proportional layout: before the user drags a handle, side panes breathe
    // with the viewport via clamp() in style.css. applyPaneWidths() runs on
    // load with the persisted defaults, so clear any inline px width until
    // resizePane() records an explicit user width.
    if (!state.widthsCustomized) {
      w.style.removeProperty("--nav-width");
      w.style.removeProperty("--inspector-width");
    } else {
      w.style.setProperty("--nav-width", state.navWidth + "px");
      w.style.setProperty("--inspector-width", state.inspectorWidth + "px");
    }
    syncHandleAria("nav");
    syncHandleAria("inspector");
  }

  function resizePane(which, value) {
    state.widthsCustomized = true;
    const { min, max } = PANE_LIMITS[which];
    if (which === "nav") state.navWidth = Math.max(min, Math.min(max, value));
    else state.inspectorWidth = Math.max(min, Math.min(max, value));
    syncUserWidths();
    applyPaneWidths();
  }

  function wireResize(id, which) {
    const el = $(id);
    let dragging = false;
    el.addEventListener("pointerdown", e => { dragging = true; el.setPointerCapture(e.pointerId); e.preventDefault(); });
    el.addEventListener("pointermove", e => { if (!dragging) return; const rect = $("workspace").getBoundingClientRect(); resizePane(which, which === "nav" ? e.clientX - rect.left - 12 : rect.right - 12 - e.clientX); });
    const stop = () => { if (dragging) { dragging = false; syncUserWidths(); saveUIPrefs(); } };
    el.addEventListener("pointerup", stop);
    el.addEventListener("pointercancel", stop);
    el.addEventListener("keydown", e => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      e.preventDefault();
      const current = which === "nav" ? state.navWidth : state.inspectorWidth;
      const step = e.shiftKey ? 32 : 12;
      const value = e.key === "Home" ? (which === "nav" ? 200 : 280) : e.key === "End" ? (which === "nav" ? 400 : 480) : current + (e.key === "ArrowRight" ? (which === "nav" ? step : -step) : (which === "nav" ? -step : step));
      resizePane(which, value);
      saveUIPrefs();
    });
  }

  function saveUIPrefs() {
    try {
      const w = $("workspace");
      writeUIPreferences(localStorage, uiKey, {
        nav: w.classList.contains("nav-collapsed"),
        inspector: w.classList.contains("inspector-collapsed"),
        zen: w.classList.contains("zen-mode"),
        theme: document.documentElement.dataset.theme || "obsidian",
        tab: state.inspectorTab,
        navTab: state.navTab,
        navWidth: state.navWidth,
        inspectorWidth: state.inspectorWidth,
        widthsCustomized: state.widthsCustomized === true,
        branchUid: state.branch || null,
        targetType: state.targetType || null,
        targetUid: state.targetUid || null,
        writingView: state.writingView,
        runtimeProfile: state.runtimeProfile,
      });
    } catch (e) { /* ignore */ }
  }

  function loadUIPrefs() {
    const p = readUIPreferences(localStorage, uiKey);
    state.restoredSession = { branchUid: p.branchUid, targetType: p.targetType, targetUid: p.targetUid };
    state.writingView = p.writingView;
    state.runtimeProfile = p.runtimeProfile;
    state.navWidth = p.navWidth;
    state.inspectorWidth = p.inspectorWidth;
    state.widthsCustomized = p.widthsCustomized === true;
    syncUserWidths();
    applyPaneWidths();
    const w = $("workspace");
    w.classList.toggle("nav-collapsed", p.nav);
    w.classList.toggle("inspector-collapsed", p.inspector);
    w.classList.toggle("zen-mode", p.zen);
    document.documentElement.dataset.theme = p.theme;
    const themeSelect = $("themeSelect");
    if (themeSelect && [...themeSelect.options].some(o => o.value === p.theme)) themeSelect.value = p.theme;
    // Set inspector tab without triggering saveUIPrefs
    if (["scene", "agents", "candidates", "checks", "generate"].includes(p.tab)) {
      state.inspectorTab = p.tab;
      document.querySelectorAll("[data-inspector-tab]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.inspectorTab === p.tab; el.setAttribute("aria-selected", String(a)); el.tabIndex = a ? 0 : -1; });
      document.querySelectorAll("[data-inspector-panel]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.inspectorPanel === p.tab; el.classList.toggle("active", a); el.hidden = !a; });
    }
    // Left-pane (Navigator) tab without triggering saveUIPrefs.
    applyNavTab(["manuscript", "lore"].includes(p.navTab) ? p.navTab : "manuscript");
  }

  // Navigator tabs (Manuscript | Lore): same roving-tabindex pattern as the
  // Inspector tabs. Lore is a branch-level reference directory, so it lives
  // in the left pane; the Inspector keeps its five scene-action tabs.
  function applyNavTab(name) {
    if (!["manuscript", "lore"].includes(name)) name = "manuscript";
    state.navTab = name;
    document.querySelectorAll("[data-nav-tab]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.navTab === name; el.setAttribute("aria-selected", String(a)); el.tabIndex = a ? 0 : -1; });
    document.querySelectorAll("[data-nav-panel]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.navPanel === name; el.hidden = !a; });
  }

  function setNavTab(name, focus = false) {
    applyNavTab(name);
    if (focus) /** @type {HTMLElement | null} */ (document.querySelector('[data-nav-tab="' + CSS.escape(state.navTab) + '"]'))?.focus();
    saveUIPrefs();
  }

  function applyWritingView() {
    const views = { editor: $("writingViewEditor"), diff: $("writingViewDiff"), timeline: $("writingViewTimeline"), corkboard: $("writingViewCorkboard"), plotgrid: $("writingViewPlotGrid"), branchgraph: $("writingViewBranchGraph") };
    for (const [k, v] of Object.entries(views)) { if (v) v.hidden = k !== state.writingView; }
    const tabMap = { editor: "viewEditor", diff: "viewDiff", timeline: "viewTimeline", corkboard: "viewCorkboard", plotgrid: "viewPlotGrid", branchgraph: "viewBranchGraph" };
    for (const [k, id] of Object.entries(tabMap)) {
      const btn = $(id);
      if (btn) {
        const active = k === state.writingView;
        btn.setAttribute("aria-selected", String(active));
        btn.tabIndex = active ? 0 : -1; // roving tabindex, like inspector tabs
      }
    }
  }

  function setInspectorTab(name, focus = false) {
    if (!["scene", "agents", "candidates", "checks", "generate"].includes(name)) name = "scene";
    state.inspectorTab = name;
    document.querySelectorAll("[data-inspector-tab]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.inspectorTab === name; el.setAttribute("aria-selected", String(a)); el.tabIndex = a ? 0 : -1; });
    document.querySelectorAll("[data-inspector-panel]").forEach(x => { const el = /** @type {HTMLElement} */ (x); const a = el.dataset.inspectorPanel === name; el.classList.toggle("active", a); el.hidden = !a; });
    if (focus) /** @type {HTMLElement | null} */ (document.querySelector('[data-inspector-tab="' + CSS.escape(name) + '"]'))?.focus();
    saveUIPrefs();
  }

  function setWritingView(name) {
    if (!["editor", "diff", "timeline", "corkboard", "plotgrid", "branchgraph"].includes(name)) return;
    state.writingView = name;
    applyWritingView();
    saveUIPrefs();
  }

  function bind() {
    wireResize("navResize", "nav");
    wireResize("inspectorResize", "inspector");
    window.addEventListener("resize", () => {
      const w = $("workspace");
      if (!w) return;
      const total = w.getBoundingClientRect().width;
      if (!state.widthsCustomized) {
        applyPaneWidths();
        return;
      }
      const desiredNav = Math.max(PANE_LIMITS.nav.min, Math.min(PANE_LIMITS.nav.max, userNavWidth));
      const desiredInspector = Math.max(PANE_LIMITS.inspector.min, Math.min(PANE_LIMITS.inspector.max, userInspectorWidth));
      if (desiredNav + desiredInspector + 200 > total) {
        state.navWidth = Math.max(PANE_LIMITS.nav.min, Math.min(desiredNav, total * 0.25));
        state.inspectorWidth = Math.max(PANE_LIMITS.inspector.min, Math.min(desiredInspector, total * 0.3));
      } else {
        state.navWidth = desiredNav;
        state.inspectorWidth = desiredInspector;
      }
      applyPaneWidths();
    });
    // Inspector tabs: click + keyboard navigation
    document.querySelectorAll("[data-inspector-tab]").forEach(tab => {
      const el = /** @type {HTMLElement} */ (tab);
      el.addEventListener("click", () => setInspectorTab(el.dataset.inspectorTab));
      el.addEventListener("keydown", e => {
        const key = /** @type {KeyboardEvent} */ (e).key;
        const tabs = [...document.querySelectorAll("[data-inspector-tab]")];
        const idx = tabs.indexOf(tab);
        if (key === "Home" || key === "End") {
          e.preventDefault();
          setInspectorTab(tabs[key === "Home" ? 0 : tabs.length - 1].dataset.inspectorTab, true);
        } else if (key === "ArrowRight" || key === "ArrowLeft") {
          e.preventDefault();
          const next = key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
          setInspectorTab(/** @type {HTMLElement} */ (tabs[next]).dataset.inspectorTab, true);
        }
      });
    });
    // Navigator tabs (Manuscript | Lore): click + keyboard navigation.
    document.querySelectorAll("[data-nav-tab]").forEach(tab => {
      const el = /** @type {HTMLElement} */ (tab);
      el.addEventListener("click", () => setNavTab(el.dataset.navTab));
      el.addEventListener("keydown", e => {
        if (e.isComposing || e.keyCode === 229) return;
        const key = /** @type {KeyboardEvent} */ (e).key;
        const tabs = [...document.querySelectorAll("[data-nav-tab]")];
        const idx = tabs.indexOf(tab);
        if (key === "Home" || key === "End") {
          e.preventDefault();
          setNavTab(tabs[key === "Home" ? 0 : tabs.length - 1].dataset.navTab, true);
        } else if (key === "ArrowRight" || key === "ArrowLeft") {
          e.preventDefault();
          const next = key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
          setNavTab(/** @type {HTMLElement} */ (tabs[next]).dataset.navTab, true);
        }
      });
    });
    // Writing-view tabs: click + arrow/Home/End navigation (inspector pattern).
    const viewTabs = [...document.querySelectorAll(".writing-view-tabs [role=\"tab\"]")];
    viewTabs.forEach(tab => {
      const el = /** @type {HTMLElement} */ (tab);
      el.addEventListener("keydown", e => {
        const key = /** @type {KeyboardEvent} */ (e).key;
        const idx = viewTabs.indexOf(tab);
        const nameOf = t => ({ viewEditor: "editor", viewDiff: "diff", viewTimeline: "timeline", viewCorkboard: "corkboard", viewPlotGrid: "plotgrid", viewBranchGraph: "branchgraph" }[t.id]);
        if (key === "Home" || key === "End") {
          e.preventDefault();
          const target = viewTabs[key === "Home" ? 0 : viewTabs.length - 1];
          setWritingView(nameOf(target));
          target.focus();
        } else if (key === "ArrowRight" || key === "ArrowLeft") {
          e.preventDefault();
          const next = viewTabs[(idx + (key === "ArrowRight" ? 1 : -1) + viewTabs.length) % viewTabs.length];
          setWritingView(nameOf(next));
          next.focus();
        }
      });
    });
  }

  return { bind, applyPaneWidths, resizePane, wireResize, saveUIPrefs, loadUIPrefs, applyWritingView, setInspectorTab, setWritingView, applyNavTab, setNavTab, refresh: loadUIPrefs };
}
