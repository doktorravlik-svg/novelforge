// modules/workspace.js — Panel layout, resize, UI prefs.
export function createWorkspaceFeature({ $, state, uiKey, readUIPreferences, writeUIPreferences }) {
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
    $("navResize").setAttribute("aria-valuenow", state.widthsCustomized ? String(state.navWidth) : "auto");
    $("inspectorResize").setAttribute("aria-valuenow", state.widthsCustomized ? String(state.inspectorWidth) : "auto");
  }

  function resizePane(which, value) {
    state.widthsCustomized = true;
    if (which === "nav") state.navWidth = Math.max(200, Math.min(400, value));
    else state.inspectorWidth = Math.max(280, Math.min(480, value));
    applyPaneWidths();
  }

  function wireResize(id, which) {
    const el = $(id);
    let dragging = false;
    el.addEventListener("pointerdown", e => { dragging = true; el.setPointerCapture(e.pointerId); e.preventDefault(); });
    el.addEventListener("pointermove", e => { if (!dragging) return; const rect = $("workspace").getBoundingClientRect(); resizePane(which, which === "nav" ? e.clientX - rect.left - 12 : rect.right - 12 - e.clientX); });
    const stop = () => { if (dragging) { dragging = false; saveUIPrefs(); } };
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
  }

  function applyWritingView() {
    const views = { editor: $("writingViewEditor"), diff: $("writingViewDiff"), timeline: $("writingViewTimeline") };
    for (const [k, v] of Object.entries(views)) { if (v) v.hidden = k !== state.writingView; }
    const tabMap = { editor: "viewEditor", diff: "viewDiff", timeline: "viewTimeline" };
    for (const [k, id] of Object.entries(tabMap)) {
      const btn = $(id);
      if (btn) btn.setAttribute("aria-selected", String(k === state.writingView));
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
    if (!["editor", "diff", "timeline"].includes(name)) return;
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
      if (state.navWidth + state.inspectorWidth + 200 > total) {
        state.navWidth = Math.max(200, Math.min(state.navWidth, total * 0.25));
        state.inspectorWidth = Math.max(280, Math.min(state.inspectorWidth, total * 0.3));
        applyPaneWidths();
      }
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
  }

  return { bind, applyPaneWidths, resizePane, wireResize, saveUIPrefs, loadUIPrefs, applyWritingView, setInspectorTab, setWritingView, refresh: loadUIPrefs };
}
