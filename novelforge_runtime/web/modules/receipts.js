// modules/receipts.js — Phase 8.4: clickable continuity/integrity receipts
// (finding card button -> editor paragraph highlight + point-in-time state
// slice) and the Pinned Reference card anchored over a screen corner when
// the Inspector is hidden. Read-only: no manuscript/Candidate/Canon writes;
// all text via textContent; highlight via the public editor API only.
export function createReceiptFeature(deps) {
  const { $, api, state, editor, mentions, selectSceneFromBoard,
    captureNavigationContext, isNavigationContextCurrent } = deps;
  // Scene switches only list Candidates (loadDrafts never opens one), so a
  // receipt that jumps scenes opens the target's accepted draft itself
  // through the public editor API (openDraft loads the list if needed).
  const openDraft = deps.openDraft
    || ((uid) => editor?.openDraft?.(uid));

  function t(key, fallback, vars) {
    const v = window.NF_I18N?.t?.(key, vars);
    return v && v !== key ? v : fallback;
  }

  const receiptText = (value) => String(value ?? "").trim();

  // The actionable subject of a finding lives in its source_refs (declared
  // continuity) or evidence (deterministic integrity): character_uid first,
  // then location_uid, then the fact/event id. The Lore label (when the
  // mention index knows the id) is the better paragraph needle — prose
  // usually names the label, not the uid.
  function receiptSubject(finding) {
    const refs = finding?.source_refs || {};
    const ev = finding?.evidence || {};
    const req = ev.requirement || {};
    const characterUid = receiptText(refs.character_uid || req.character_uid);
    const locationUid = receiptText(refs.location_uid || req.location_uid);
    const factId = receiptText(refs.fact_id || req.fact_id);
    const eventId = receiptText(refs.event_id || req.event_id);
    const entityId = characterUid || locationUid || factId || eventId;
    let needle = entityId;
    if (entityId) {
      const hit = (mentions?.getItems?.() || []).find(
        item => String(item?.id || "").toLowerCase() === entityId.toLowerCase());
      const label = receiptText(hit?.label);
      if (label && label.length >= 2) needle = label;
    }
    return { entityId, needle, locationUid, factId, eventId };
  }

  // findingCards() (dom.js) renders static cards; decorate each card with a
  // "Show in editor & state" button carrying the resolved subject, so one
  // delegated observer covers Audit + Editorial Review outputs.
  function decorateFindingsOutput() {
    const hosts = [
      ["auditOutput", "receiptSliceAudit"],
      ["editorialOutput", "receiptSliceEditorial"],
    ];
    for (const [hostId, slotId] of hosts) {
      const host = $(hostId);
      if (!host) continue;
      host.querySelectorAll(".finding-card").forEach(card => {
        if (card.querySelector("[data-receipt]")) return;
        const data = card._receiptData;
        if (!data) return;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "secondary receipt-btn";
        btn.dataset.receipt = "1";
        btn.dataset.scene = data.sceneUid || "";
        btn.dataset.needle = data.needle || "";
        btn.dataset.entity = data.entityId || "";
        btn.dataset.location = data.locationUid || "";
        btn.dataset.fact = data.factId || "";
        btn.dataset.event = data.eventId || "";
        btn.textContent = t("dom.receiptShow", "Show in editor & state");
        btn.addEventListener("click", () => openReceipt({ ...data, slotId }));
        card.append(btn);
      });
    }
  }

  async function openReceipt(data) {
    const sceneUid = data.sceneUid || "";
    if (sceneUid && sceneUid !== state.targetUid) {
      selectSceneFromBoard(sceneUid);
      // The jump is async (targetUid flips only once details/drafts land),
      // so wait for the target to become current before capturing context —
      // a snapshot taken during the jump would look stale immediately.
      const jumpDeadline = Date.now() + 3000;
      while (Date.now() < jumpDeadline && state.targetUid !== sceneUid) {
        await new Promise(resolve => setTimeout(resolve, 120));
      }
      // Capture the context AFTER the jump: one taken before would
      // (correctly) look stale after it and the receipt would never paint.
      // openDraft of the accepted candidate is what actually fills the
      // sheet (loadDrafts alone only lists); fail-soft if it is absent.
      const contextAfterJump = captureNavigationContext(state);
      try {
        const draftsPayload = await api(
          "/api/drafts?branch_uid=" + encodeURIComponent(contextAfterJump.branch)
          + "&target_type=scene&target_uid=" + encodeURIComponent(sceneUid));
        if (isNavigationContextCurrent(state, contextAfterJump)) {
          const accepted = (draftsPayload?.drafts || [])
            .find(d => d.status === "accepted");
          if (accepted?.draft_uid) await openDraft(accepted.draft_uid);
        }
      } catch { /* accepted draft unreachable: paint will fail closed below */ }
    }
    const context = captureNavigationContext(state);
    const painted = data.needle
      ? editor?.revealParagraphContaining?.(data.needle) : false;
    renderReceiptSlice(data, painted);
    if (data.entityId && state.branch) {
      await loadEntityStateSlice(data, context);
    }
  }

  function sliceSlot(data) {
    return data?.slotId ? $(data.slotId)
      : $("receiptSliceAudit") || $("receiptSliceEditorial");
  }

  function renderReceiptSlice(data, painted) {
    const slot = sliceSlot(data);
    if (!slot) return;
    slot.hidden = false;
    slot.replaceChildren();
    const box = document.createElement("section");
    box.className = "receipt-slice";
    box.setAttribute("aria-label", t("dom.receiptTitle", "Contradiction receipt"));
    const heading = document.createElement("b");
    heading.textContent = t("dom.receiptTitle", "Contradiction receipt");
    box.append(heading);
    const line = document.createElement("p");
    line.className = "muted";
    const subject = data.needle || data.entityId || data.factId || data.eventId || "";
    line.textContent = painted
      ? t("dom.receiptPainted", "Highlighted paragraph mentioning {subject}.", { subject })
      : t("dom.receiptNotFound", "No paragraph mentioning “{subject}” in the current editor text.", { subject });
    box.append(line);
    slot.append(box);
  }


  async function loadEntityStateSlice(data, context) {
    const box = sliceSlot(data)?.querySelector(".receipt-slice");
    if (!box) return;
    const statusLine = document.createElement("p");
    statusLine.className = "muted";
    statusLine.textContent = t("dom.receiptStateLoading", "Loading entity state…");
    box.append(statusLine);
    try {
      const q = "/api/entity-state?branch_uid=" + encodeURIComponent(context.branch)
        + "&entity_id=" + encodeURIComponent(data.entityId)
        + "&max_seq=1000000000";
      const payload = await api(q);
      if (!isNavigationContextCurrent(state, context)) return;
      const fields = payload?.entity_state?.fields || [];
      statusLine.textContent = fields.length
        ? t("dom.receiptStateFields", "{count} state field(s) at latest event.", { count: fields.length })
        : t("dom.receiptStateEmpty", "No ledger state recorded for this entity yet.");
      if (fields.length) {
        const list = document.createElement("ul");
        list.className = "receipt-state-list";
        for (const field of fields) {
          const li = document.createElement("li");
          li.textContent = t("dom.receiptStateField", "{type} · {field} = {value} (seq {seq})", {
            type: field.rec_type || "", field: field.field || "",
            value: field.value ?? "", seq: field.at_seq ?? "",
          });
          list.append(li);
        }
        box.append(list);
      }
    } catch (e) {
      statusLine.textContent = t("dom.receiptStateFailed", "State slice unavailable: {message}", { message: e.message });
    }
  }

  // ---- Pinned Reference (Plan 8.4, point 2) -------------------------------
  // A floating entity card anchored at --pin-x/--pin-y (setProperty only, no
  // inline styles, no <style> injection). It collapses to its header in one
  // click, drags by that header, and — WCAG 2.2 §2.4.11 Focus Not Obscured —
  // auto-collapses whenever focus enters the editor sheet or a caret is
  // active, so it can never cover the caret line or the focused element.
  const PIN_PREF_KEY = "nf_pinned_reference_v1";
  const PIN_MARGIN = 8;

  function loadPinPref() {
    try {
      const parsed = JSON.parse(localStorage.getItem(PIN_PREF_KEY) || "null");
      if (parsed && typeof parsed === "object") return parsed;
    } catch { /* storage unavailable */ }
    return null;
  }

  function savePinPref(value) {
    try { localStorage.setItem(PIN_PREF_KEY, JSON.stringify(value)); } catch { /* storage unavailable */ }
  }

  // The static shell lives in index.html (#entityPinCard); receipts.js owns
  // its content/position. Fall back to creating it if the markup is absent.
  const pinCard = $("entityPinCard") || (() => {
    const el = document.createElement("section");
    el.id = "entityPinCard";
    el.className = "entity-pin-card";
    el.hidden = true;
    document.body.append(el);
    return el;
  })();
  pinCard.setAttribute("aria-label", t("entity.pin.title", "Pinned reference"));
  let pinState = null; // { entity, collapsed, x, y }

  function clampPin(x, y) {
    const w = pinCard.offsetWidth || 280;
    const h = pinCard.offsetHeight || 120;
    return {
      x: Math.max(PIN_MARGIN, Math.min(x, Math.max(PIN_MARGIN, window.innerWidth - w - PIN_MARGIN))),
      y: Math.max(PIN_MARGIN, Math.min(y, Math.max(PIN_MARGIN, window.innerHeight - h - PIN_MARGIN))),
    };
  }

  function applyPinPosition() {
    if (!pinState) return;
    const { x, y } = clampPin(pinState.x, pinState.y);
    pinState.x = x; pinState.y = y;
    pinCard.style.setProperty("--pin-x", x + "px");
    pinCard.style.setProperty("--pin-y", y + "px");
    savePinPref({ entity: pinState.entity, collapsed: pinState.collapsed, x, y });
  }

  function renderPinCard() {
    pinCard.replaceChildren();
    if (!pinState) { pinCard.hidden = true; return; }
    const { entity } = pinState;
    const header = document.createElement("div");
    header.className = "entity-pin-head";
    const title = document.createElement("b");
    title.textContent = entity.label || entity.id || "";
    header.append(title);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "icon-btn";
    toggle.dataset.pinCollapse = "1";
    toggle.setAttribute("aria-expanded", String(!pinState.collapsed));
    toggle.textContent = pinState.collapsed ? "▾" : "▴";
    toggle.addEventListener("click", () => setPinCollapsed(!pinState.collapsed));
    header.append(toggle);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "icon-btn";
    close.dataset.pinClose = "1";
    close.textContent = "×";
    close.setAttribute("aria-label", t("entity.pin.close", "Close pinned reference"));
    close.addEventListener("click", unpinEntity);
    header.append(close);
    pinCard.append(header);
    if (!pinState.collapsed) {
      const body = document.createElement("div");
      body.className = "entity-pin-body";
      const kindLine = document.createElement("p");
      kindLine.className = "muted";
      kindLine.textContent = entity.kind || "entity";
      body.append(kindLine);
      const idLine = document.createElement("p");
      idLine.className = "muted";
      idLine.textContent = entity.id || "";
      body.append(idLine);
      const refs = (entity.source_refs || []).length;
      const refsLine = document.createElement("p");
      refsLine.className = "muted";
      refsLine.textContent = t("entity.pin.references", "{count} declaration reference(s)", { count: refs });
      body.append(refsLine);
      pinCard.append(body);
    }
    pinCard.hidden = false;
    bindPinDrag(header);
    applyPinPosition();
  }

  function setPinCollapsed(collapsed) {
    if (!pinState) return;
    pinState.collapsed = !!collapsed;
    pinCard.classList.toggle("collapsed", pinState.collapsed);
    renderPinCard();
  }

  function pinEntity(entity) {
    if (!entity?.id) return;
    const saved = loadPinPref();
    pinState = {
      entity, collapsed: false,
      x: saved?.x ?? (window.innerWidth - 300),
      y: saved?.y ?? 72,
    };
    pinCard.classList.remove("collapsed");
    renderPinCard();
  }

  function unpinEntity() {
    pinState = null;
    pinCard.hidden = true;
    try { localStorage.removeItem(PIN_PREF_KEY); } catch { /* storage unavailable */ }
  }

  function bindPinDrag(handle) {
    let drag = null;
    handle.addEventListener("pointerdown", event => {
      if (event.target.closest("button")) return;
      drag = { startX: event.clientX, startY: event.clientY, x: pinState.x, y: pinState.y };
      handle.setPointerCapture?.(event.pointerId);
    });
    handle.addEventListener("pointermove", event => {
      if (!drag || !pinState) return;
      const next = clampPin(drag.x + (event.clientX - drag.startX), drag.y + (event.clientY - drag.startY));
      pinState.x = next.x; pinState.y = next.y;
      pinCard.style.setProperty("--pin-x", next.x + "px");
      pinCard.style.setProperty("--pin-y", next.y + "px");
    });
    handle.addEventListener("pointerup", () => { drag = null; applyPinPosition(); });
    handle.addEventListener("pointercancel", () => { drag = null; applyPinPosition(); });
  }

  function maybeCollapseForFocus() {
    if (!pinState || pinState.collapsed) return;
    const active = document.activeElement;
    const editorRoot = document.querySelector("#editor + .an-container .an-editable");
    const inEditor = active && editorRoot && editorRoot.contains(active);
    const sel = window.getSelection?.();
    const caretInEditor = sel && sel.rangeCount && editorRoot
      && editorRoot.contains(sel.getRangeAt(0).startContainer);
    const activeInput = active && active.matches?.("input, textarea, select");
    if (inEditor || caretInEditor || activeInput) setPinCollapsed(true);
  }

  function isPinned() { return !!pinState; }

  function bind() {
    for (const hostId of ["auditOutput", "editorialOutput"]) {
      const host = $(hostId);
      if (!host) continue;
      const observer = new MutationObserver(() => decorateFindingsOutput());
      observer.observe(host, { childList: true, subtree: true });
    }
    decorateFindingsOutput();
    document.addEventListener("selectionchange", maybeCollapseForFocus);
    document.addEventListener("focusin", maybeCollapseForFocus);
    window.addEventListener("resize", applyPinPosition);
    const saved = loadPinPref();
    if (saved?.entity?.id) pinEntity(saved.entity);
  }

  return { bind, pinEntity, unpinEntity, isPinned, decorateFindingsOutput, _test: { receiptSubject, renderReceiptSlice } };
}
