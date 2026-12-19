// Entity quick-look: non-destructive entity inspection for the writing surface.
// Uses the already-loaded continuity index (mentionItems) and never mutates the
// editor DOM, so the WYSIWYG Candidate contract stays intact.
export function createEntityFeature(deps) {
  const { $, esc, openInLore, openLoreEntityForm, onPinEntity, api, state, selectHierarchyTarget, editor } = deps;
  let byId = new Map();
  let byLabel = new Map();

  function refresh(items) {
    byId = new Map();
    byLabel = new Map();
    for (const item of Array.isArray(items) ? items : []) {
      if (!item || !item.id) continue;
      byId.set(String(item.id).toLowerCase(), item);
      if (item.label) byLabel.set(String(item.label).toLowerCase(), item);
    }
  }

  function resolve(word) {
    if (!word) return null;
    const key = String(word).toLowerCase();
    return byId.get(key) || byLabel.get(key) || null;
  }

  function hide() {
    const pop = $("entityPopover");
    if (pop) pop.hidden = true;
  }

  function show(entity, x, y) {
    const pop = $("entityPopover");
    if (!pop) return;
    const refs = (entity.source_refs || []).length;
    const sceneRefs = sceneRefList(entity);
    const sceneHtml = sceneRefs.length
      ? '<div class="entity-scene-refs" style="margin-top:8px;"><span class="muted" style="margin-right:6px;">' + esc(window.NF_I18N?.t('entity.popover.scenesLabel', 'Scenes:')) + '</span>' +
        sceneRefs.map(s => '<a href="#" class="entity-scene-link" data-scene-uid="' + esc(s.uid) + '">' + esc(s.label) + '</a>').join(" ") +
        '</div>'
      : '';
    pop.innerHTML = '<div class="topline"><b>' + esc(entity.label || entity.id) + '</b><span class="pill">' + esc(entity.kind || "entity") + '</span></div>'
      + '<p class="muted">' + esc(entity.id) + '</p>'
      + '<p class="muted">' + (window.NF_I18N?.t('entity.popover.references', {count: refs}) || (refs + ' declaration reference(s)')) + '</p>'
      + sceneHtml
      + '<div id="entityLedger" class="entity-ledger" style="margin-top:8px;"></div>'
      + '<button type="button" class="secondary" data-lore-open-tab>' + esc(window.NF_I18N?.t('entity.popover.openInLore') || 'Open in Lore') + '</button>'
      + '<button type="button" class="secondary" data-lore-edit-entity>' + esc(window.NF_I18N?.t('entity.popover.editEntity') || 'Edit') + '</button>';
    const loreBtn = pop.querySelector('[data-lore-open-tab]');
    loreBtn?.addEventListener('click', () => {
      hide();
      if (openInLore) openInLore(entity);
      else document.querySelector('[data-nav-tab="lore"]')?.click();
    });
    const editBtn = pop.querySelector('[data-lore-edit-entity]');
    editBtn?.addEventListener('click', () => {
      hide();
      if (typeof openLoreEntityForm === "function") openLoreEntityForm(entity);
      else document.querySelector('[data-nav-tab="lore"]')?.click();
    });
    // Phase 1: clickable scene references → navigate + reveal paragraph.
    pop.querySelectorAll('.entity-scene-link').forEach(link => {
      link.addEventListener('click', ev => {
        ev.preventDefault();
        const uid = link.dataset.sceneUid;
        if (!uid) return;
        hide();
        void jumpToScene(uid, entity.label || entity.id);
      });
    });
    // Phase 1: ledger progression history (point-in-time entity state).
    renderLedger(entity);
    // Phase 8.4 Pinned Reference: pin this entity card over the corner of the
    // screen so it survives hiding the Inspector (receipts.js owns the
    // pinned card). The button is a DOM node with textContent — no markup
    // injection path, same contract as the rest of the popover.
    const pinBtn = document.createElement("button");
    pinBtn.type = "button";
    pinBtn.className = "secondary";
    pinBtn.dataset.pinEntity = String(entity.id || "");
    pinBtn.textContent = window.NF_I18N?.t("entity.popover.pinReference") || "Pin reference";
    pinBtn.addEventListener("click", () => {
      hide();
      if (typeof onPinEntity === "function") onPinEntity(entity);
    });
    pop.append(pinBtn);
    pop.hidden = false;
    const w = pop.offsetWidth || 260, h = pop.offsetHeight || 120;
    pop.style.setProperty('--pop-x', Math.max(8, Math.min(x, window.innerWidth - w - 8)) + "px");
    pop.style.setProperty('--pop-y', Math.max(8, Math.min(y, window.innerHeight - h - 8)) + "px");
  }

  // Collect up to 5 clickable scene references from entity.source_refs.
  // source_refs may be an object {scene_uid: "…", …} or an array of such
  // objects; resolve labels from the already-loaded continuity index.
  function sceneRefList(entity) {
    const out = [];
    const seen = new Set();
    const raw = entity.source_refs;
    if (!raw) return out;
    const entries = Array.isArray(raw) ? raw : [raw];
    for (const entry of entries) {
      if (!entry || typeof entry !== "object") continue;
      for (const key of Object.keys(entry)) {
        if (key !== "scene_uid" && !key.endsWith("_uid")) continue;
        const uid = String(entry[key] || "");
        if (!uid || seen.has(uid)) continue;
        const item = byId.get(uid.toLowerCase()) || byLabel.get(uid.toLowerCase());
        seen.add(uid);
        out.push({ uid, label: item ? (item.label || item.id) : uid });
        if (out.length >= 5) return out;
      }
    }
    return out;
  }

  // Navigate to a scene and reveal the paragraph mentioning the entity.
  async function jumpToScene(uid, needle) {
    if (!selectHierarchyTarget) return;
    selectHierarchyTarget("scene", uid);
    if (editor?.revealParagraphContaining && needle) {
      // wait briefly for the target draft to load into the editor
      for (let t = 0; t < 20; t++) {
        await new Promise(r => setTimeout(r, 150));
        const said = editor.revealParagraphContaining(needle);
        if (said) break;
      }
    }
  }

  // Render ledger progression history: latest field = value per rec_type.
  async function renderLedger(entity) {
    const box = $("entityLedger");
    if (!box) return;
    if (!api || !state?.branch) {
      box.textContent = "";
      return;
    }
    box.innerHTML = '<p class="muted" style="margin:4px 0 0 0;">' + esc(window.NF_I18N?.t('dom.receiptStateLoading', 'Loading entity state…')) + '</p>';
    try {
      const q = "/api/entity-state?branch_uid=" + encodeURIComponent(state.branch)
        + "&entity_id=" + encodeURIComponent(String(entity.id))
        + "&max_seq=1000000000";
      const payload = await api(q);
      const fields = payload?.entity_state?.fields || [];
      box.innerHTML = "";
      if (!fields.length) {
        box.innerHTML = '<p class="muted" style="margin:4px 0 0 0;">' + esc(window.NF_I18N?.t('dom.receiptStateEmpty', 'No ledger state recorded for this entity yet.')) + '</p>';
        return;
      }
      const list = document.createElement("ul");
      list.className = "entity-ledger-list";
      for (const field of fields) {
        const li = document.createElement("li");
        li.textContent = window.NF_I18N?.t('dom.receiptStateField', '{type} · {field} = {value} (seq {seq})', {
          type: field.rec_type || "", field: field.field || "", value: field.value ?? "", seq: field.at_seq ?? ""
        });
        list.append(li);
      }
      box.append(list);
    } catch (e) {
      box.innerHTML = '<p class="muted" style="margin:4px 0 0 0;color:var(--bad,#c00);">' + esc(window.NF_I18N?.t('dom.receiptStateFailed', 'State slice unavailable: {message}', { message: e.message })) + '</p>';
    }
  }

  function wordFromPoint(x, y) {
    let node = null, offset = 0;
    if (document.caretPositionFromPoint) {
      const pos = document.caretPositionFromPoint(x, y);
      if (pos) { node = pos.offsetNode; offset = pos.offset; }
    } else if (document.caretRangeFromPoint) {
      const range = document.caretRangeFromPoint(x, y);
      if (range) { node = range.startContainer; offset = range.startOffset; }
    }
    if (!node || node.nodeType !== Node.TEXT_NODE) return null;
    const text = node.nodeValue || "";
    // Unicode letter class: names with diacritics (é, ü, ñ) and other
    // scripts must not splinter at the first non-ASCII letter.
    const WORD_CHAR = /[\p{L}\p{M}\p{N}_'-]/u;
    let start = offset, end = offset;
    while (start > 0 && WORD_CHAR.test(text[start - 1])) start--;
    while (end < text.length && WORD_CHAR.test(text[end])) end++;
    return text.slice(start, end).replace(/^['-]+|['-]+$/g, "");
  }

  // The AutumnNote editable root lives in a sibling container next to
  // #editor, not inside it — ``#editor.contains(target)`` is always false
  // for sheet text, which silently disabled both the click and hover
  // paths. Resolve the host the same way editor.js does (the click
  // target's closest editable container relations cover both shapes).
  function editorHostContains(target) {
    if (!target) return false;
    const host = $("editor");
    if (host && host.contains(target)) return true;
    const root = document.querySelector("#editor + .an-container .an-editable");
    return !!(root && root.contains(target));
  }

  function onDocumentClick(event) {
    if (!editorHostContains(event.target)) return;
    if (window.getSelection()?.toString()) return;
    if (event.target instanceof Element && (event.target.closest("button") || event.target.closest("[contenteditable='false']"))) return;
    const entity = resolve(wordFromPoint(event.clientX, event.clientY));
    if (entity) show(entity, event.clientX, event.clientY);
    else hide();
  }

  // Keyboard path: Ctrl+. inspects the word at the caret (the click path
  // alone is unavailable to keyboard-only authors).
  function wordAtCaret() {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0);
    const node = range.startContainer;
    const offset = range.startOffset;
    if (!node || node.nodeType !== Node.TEXT_NODE) return null;
    const text = node.nodeValue || "";
    const WORD_CHAR = /[\p{L}\p{M}\p{N}_'-]/u;
    let start = offset, end = offset;
    while (start > 0 && WORD_CHAR.test(text[start - 1])) start--;
    while (end < text.length && WORD_CHAR.test(text[end])) end++;
    const rect = range.getBoundingClientRect();
    return { word: text.slice(start, end).replace(/^['-]+|['-]+$/g, ""), x: rect.left, y: rect.bottom + 6 };
  }

  // Phase 8.5 hover quick-look: a DELAYED (600 ms) hover preview over the
  // same #entityPopover the click path opens — a separate decision, not a
  // data-help popover for toolbar buttons (help stays native title /
  // data-i18n-title). Rules: only inside the editor, no selection, no drag,
  // Escape / pointerleave / click / scroll all dismiss; it never takes
  // focus and never intercepts the click path (click still toggles the
  // same popover — the hover timer just previews it earlier). The click
  // behaviour itself is unchanged.
  const HOVER_DELAY_MS = 600;
  let hoverTimer = null;
  let hoverPoint = null;
  let hoverShownFor = null;

  function cancelHover() {
    if (hoverTimer) { clearTimeout(hoverTimer); hoverTimer = null; }
    hoverPoint = null;
  }

  function hideHoverPreview() {
    cancelHover();
    hoverShownFor = null;
    hide();
  }

  function onDocumentPointerMove(event) {
    if (!editorHostContains(event.target)) { cancelHover(); return; }
    if (event.buttons) { cancelHover(); return; }
    if (window.getSelection()?.toString()) { cancelHover(); return; }
    if (event.isComposing || event.keyCode === 229) return;
    const pop = $("entityPopover");
    if (pop && !pop.hidden && hoverShownFor) return; // hover preview already up
    const x = event.clientX, y = event.clientY;
    if (hoverPoint && Math.abs(hoverPoint.x - x) < 4 && Math.abs(hoverPoint.y - y) < 4) return;
    hoverPoint = { x, y };
    cancelHover();
    hoverTimer = setTimeout(() => {
      hoverTimer = null;
      const entity = resolve(wordFromPoint(x, y));
      if (!entity) { hoverShownFor = null; return; }
      hoverShownFor = entity.id || entity.label || "";
      show(entity, x, y);
    }, HOVER_DELAY_MS);
  }

  function onDocumentPointerLeave(event) {
    if (editorHostContains(event.relatedTarget)) return;
    if (hoverShownFor) hideHoverPreview();
    else cancelHover();
  }

  function bind() {
    document.addEventListener("click", onDocumentClick);
    document.addEventListener("pointermove", onDocumentPointerMove, { passive: true });
    document.addEventListener("pointerout", onDocumentPointerLeave, { passive: true });
    document.addEventListener("scroll", () => { if (hoverShownFor) hideHoverPreview(); else cancelHover(); }, { passive: true, capture: true });
    document.addEventListener("keydown", event => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Escape") { cancelHover(); hoverShownFor = null; hide(); }
      if (event.key === "." && (event.ctrlKey || event.metaKey)) {
        const editor = $("editor");
        if (!editor || !editorHostContains(document.activeElement)) return;
        const found = wordAtCaret();
        if (!found) return;
        const entity = resolve(found.word);
        if (entity) { event.preventDefault(); show(entity, found.x, found.y); }
      }
    });
  }

  return { refresh, resolve, bind, hide, show, wordFromPoint };
}