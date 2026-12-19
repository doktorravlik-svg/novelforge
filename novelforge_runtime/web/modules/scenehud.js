// modules/scenehud.js — Phase 7 scene HUD, Swipe Picker and Split-Screen.
// HUD is read-only over state.details (POV/location/time/status/notes) and
// never mutates manuscript or Canon. Swipe navigates Candidates through the
// existing editor.openDraft (which owns the unsaved-confirm + discard).
// Split shows a SECOND, different entity/scene read-only: accepted text or
// a Lore card, never a second editable buffer of the same document.
export function createSceneHudFeature(deps) {
  const {
    $, api, state, status, esc, editor, getMentionItems,
    captureNavigationContext, isNavigationContextCurrent,
  } = deps;

  function t(key, vars) {
    const value = window.NF_I18N?.t(key, vars);
    return typeof value === "string" && value && value !== key ? value : "";
  }

  function notSet() { return t("sceneHud.notSet") || "Not set"; }

  function resolveLabel(uid, kind) {
    if (!uid) return "";
    const items = typeof getMentionItems === "function" ? (getMentionItems() || []) : [];
    const found = items.find(x => String(x.id) === String(uid) && (!kind || x.kind === kind));
    return found ? String(found.label || found.id) : String(uid);
  }

  // ---- Forgotten-characters detector ---------------------------------------
  // Scans the editor text for known character names and flags characters that
  // are mentioned but are not the current POV ("in frame"). These are
  // characters the author referenced without establishing them as present.
  function characterNames() {
    const items = typeof getMentionItems === "function" ? (getMentionItems() || []) : [];
    return items.filter(x => x.kind === "characters");
  }

  function wordRegex(name) {
    const safe = String(name).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp("\\b" + safe + "\\b", "iu");
  }

  function detectForgottenCharacters() {
    const pov = (state.details && state.details.object && state.details.object.pov_uid) || null;
    const povStr = pov ? String(pov) : "";
    const content = editor && typeof editor.getEditorContent === "function"
      ? String(editor.getEditorContent() || "")
      : "";
    const found = [];
    for (const ch of characterNames()) {
      const uid = String(ch.id || "");
      const label = String(ch.label || ch.id || "");
      if (!label || uid === povStr) continue;
      const names = new Set([label]);
      // also match the uid if it looks like a name
      if (uid && uid !== label && /^[A-Za-zÀ-ÿЁ-яё]+$/.test(uid)) names.add(uid);
      let mentioned = false;
      for (const name of names) {
        if (wordRegex(name).test(content)) { mentioned = true; break; }
      }
      if (mentioned) found.push({ uid, label });
    }
    return found;
  }

  function renderForgotten() {
    const el = $("sceneHudForgotten");
    if (!el) return;
    const isScene = state.targetType === "scene" && !!state.targetUid && !!state.branch;
    if (!isScene) { el.hidden = true; return; }
    const forgotten = detectForgottenCharacters();
    el.hidden = !forgotten.length;
    if (!forgotten.length) return;
    el.textContent = forgotten.map(x => x.label).join(", ");
    el.title = t("sceneHud.forgotten.title", "Mentioned but not in frame") + ": " + forgotten.map(x => x.label).join(", ");
  }

  // ---- Scene HUD -----------------------------------------------------------
  function hudValues() {
    const details = state.details || {};
    const object = details.object || {};
    const sceneState = details.state || {};
    const notes = Array.isArray(details.notes) ? details.notes : [];
    const who = object.pov_uid ? resolveLabel(object.pov_uid, "characters") : "";
    const location = object.location_uid ? resolveLabel(object.location_uid, "locations") : "";
    const time = String(object.story_time_anchor || object.story_time_start || "").trim();
    const statusText = String(sceneState.status || "").trim();
    const inventory = notes.map(n => String(n.content || "").trim()).filter(Boolean).join("; ");
    return { who, location, time, status: statusText, inventory };
  }

  function renderHud() {
    const hud = $("sceneHud");
    if (!hud) return;
    const isScene = state.targetType === "scene" && !!state.targetUid && !!state.branch;
    hud.hidden = !isScene;
    const setText = (id, value) => {
      const el = $(id);
      if (el) el.textContent = value || notSet();
    };
    if (!isScene) return;
    const values = hudValues();
    setText("sceneHudWho", values.who);
    setText("sceneHudLocation", values.location);
    setText("sceneHudTime", values.time);
    setText("sceneHudStatus", values.status);
    setText("sceneHudInventory", values.inventory ? values.inventory.slice(0, 240) : "");
    renderForgotten();
  }

  // ---- Swipe Picker ----------------------------------------------------------
  function orderedDrafts() {
    const drafts = typeof editor?.getDrafts === "function" ? (editor.getDrafts() || []) : [];
    return drafts.slice().sort((a, b) => (Number(a.version_no) || 0) - (Number(b.version_no) || 0));
  }

  function renderSwipe() {
    const countEl = $("swipeCount");
    const prev = $("swipePrev");
    const next = $("swipeNext");
    if (!countEl || !prev || !next) return;
    const drafts = orderedDrafts();
    const selectedUid = editor?.getSelected?.() || null;
    const index = drafts.findIndex(d => d.draft_uid === selectedUid);
    if (!drafts.length) {
      countEl.textContent = t("editor.swipe.empty") || "No Candidates";
      prev.disabled = true;
      next.disabled = true;
      return;
    }
    const current = index >= 0 ? index + 1 : (drafts.length ? 1 : 0);
    countEl.textContent = t("editor.swipe.count", { current, total: drafts.length })
      || ("v" + current + " / " + drafts.length);
    prev.disabled = index <= 0;
    next.disabled = index < 0 || index >= drafts.length - 1;
  }

  async function swipe(delta) {
    const drafts = orderedDrafts();
    const selectedUid = editor?.getSelected?.() || null;
    const index = drafts.findIndex(d => d.draft_uid === selectedUid);
    const targetIndex = index + delta;
    if (index < 0 || targetIndex < 0 || targetIndex >= drafts.length) return;
    const target = drafts[targetIndex];
    const context = captureNavigationContext(state);
    countLoading();
    try {
      const opened = await editor.openDraft(target.draft_uid);
      if (!opened || !isNavigationContextCurrent(state, context)) {
        renderSwipe();
        return;
      }
      renderSwipe();
    } catch (e) {
      renderSwipe();
      status("appStatus", e.message, true);
    }
  }

  function countLoading() {
    const el = $("swipeCount");
    if (el) el.textContent = t("editor.swipe.loading") || "Loading Candidate…";
  }
  // ---- Split-Screen (read-only second pane) --------------------------------
  let splitOpen = false;
  let splitValue = "";

  function splitOptions() {
    const scenes = (state.hierarchyCache?.scenes || [])
      .filter(s => s.scene_uid && s.scene_uid !== state.targetUid)
      .slice()
      .sort((a, b) => (Number(a.scene_number) || 0) - (Number(b.scene_number) || 0)
        || String(a.scene_uid).localeCompare(String(b.scene_uid)));
    const options = scenes.map(s => ({
      value: "scene:" + s.scene_uid,
      label: (s.title || s.scene_uid),
    }));
    const items = typeof getMentionItems === "function" ? (getMentionItems() || []) : [];
    for (const item of items) {
      if (!item || !item.id) continue;
      options.push({
        value: "entity:" + item.kind + ":" + item.id,
        label: String(item.label || item.id) + " (" + String(item.kind || "") + ")",
      });
    }
    return options;
  }

  function renderSplitOptions() {
    const select = $("editorSplitSelect");
    if (!select) return;
    const options = splitOptions();
    select.replaceChildren();
    for (const option of options) {
      const el = document.createElement("option");
      el.value = option.value;
      el.textContent = option.label;
      select.append(el);
    }
    if (splitValue && options.some(o => o.value === splitValue)) select.value = splitValue;
    else if (options.length) { splitValue = options[0].value; select.value = splitValue; }
    else splitValue = "";
  }

  function renderSplitText(text) {
    const body = $("editorSplitBody");
    if (!body) return;
    body.replaceChildren();
    const pre = document.createElement("pre");
    pre.className = "editor-split-text";
    pre.textContent = String(text || "");
    body.append(pre);
  }

  function renderSplitEntity(item) {
    const body = $("editorSplitBody");
    if (!body) return;
    body.replaceChildren();
    const card = document.createElement("div");
    card.className = "command-preview-entity";
    const title = document.createElement("b");
    title.textContent = String(item.label || item.id || "");
    const meta = document.createElement("p");
    meta.className = "muted";
    meta.textContent = String(item.kind || "") + (item.id ? " · " + String(item.id) : "");
    const refs = document.createElement("p");
    refs.className = "muted";
    refs.textContent = String((item.source_refs || []).length);
    card.append(title, meta, refs);
    body.append(card);
  }

  async function loadSplitPreview() {
    const body = $("editorSplitBody");
    if (!splitOpen || !splitValue || !body) return;
    const context = captureNavigationContext(state);
    if (splitValue.startsWith("scene:")) {
      const sceneUid = splitValue.slice("scene:".length);
      try {
        const d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch)
          + "&target_type=scene&target_uid=" + encodeURIComponent(sceneUid));
        if (!isNavigationContextCurrent(state, context) || !splitOpen) return;
        const accepted = (d.drafts || []).find(x => x.status === "accepted");
        renderSplitText(accepted ? String(accepted.content || "") : (t("editor.splitScreen.empty") || "Nothing to preview yet."));
      } catch (e) {
        if (isNavigationContextCurrent(state, context)) renderSplitText(e.message);
      }
      return;
    }
    if (splitValue.startsWith("entity:")) {
      const rest = splitValue.slice("entity:".length);
      const kindEnd = rest.indexOf(":");
      const kind = kindEnd >= 0 ? rest.slice(0, kindEnd) : "";
      const id = kindEnd >= 0 ? rest.slice(kindEnd + 1) : rest;
      const items = typeof getMentionItems === "function" ? (getMentionItems() || []) : [];
      const found = items.find(x => String(x.id) === id && (!kind || x.kind === kind));
      if (found) renderSplitEntity(found);
      else renderSplitText(t("commands.previewEntityMissing") || "This Canon hit has no Lore card loaded.");
    }
  }

  function setSplitOpen(open) {
    splitOpen = !!open;
    const pane = $("editorSplitPane");
    const toggle = $("editorSplitToggle");
    const wrap = $("editorSplitWrap");
    if (pane) pane.hidden = !splitOpen;
    if (wrap) wrap.classList.toggle("split-open", splitOpen);
    if (toggle) toggle.setAttribute("aria-expanded", String(splitOpen));
    if (splitOpen) {
      renderSplitOptions();
      void loadSplitPreview();
    }
  }

  function bind() {
    $("swipePrev")?.addEventListener("click", () => void swipe(-1));
    $("swipeNext")?.addEventListener("click", () => void swipe(1));
    $("editorSplitToggle")?.addEventListener("click", () => setSplitOpen(!splitOpen));
    $("editorSplitClose")?.addEventListener("click", () => setSplitOpen(false));
    $("editorSplitSelect")?.addEventListener("change", (event) => {
      splitValue = event.target.value;
      void loadSplitPreview();
    });
    document.addEventListener("nf-editor-content-replaced", () => {
      renderHud();
      renderSwipe();
    });
    renderHud();
    renderSwipe();
  }

  return {
    bind, renderHud, renderSwipe, hudValues, setSplitOpen,
    _test: { orderedDrafts, splitOptions },
  };
}
