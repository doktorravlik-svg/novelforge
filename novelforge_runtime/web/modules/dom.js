/**
 * @param {string} id
 * @returns {any}
 */
export const $ = id => document.getElementById(id);
/**
 * @param {string} sel
 * @param {ParentNode} [root]
 * @returns {any[]}
 */
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));

export function status(id, msg, bad = false) {
  const el = $(id);
  if (!el) return;
  el.textContent = msg;
  // Preserve layout classes such as sr-only (hidden #connection) — only the
  // tone classes are owned here; a full className replace would unhide it.
  el.classList.remove("good", "bad");
  el.classList.add("status", bad ? "bad" : "good");
}

/**
 * App-wide live announcements in the footer (#appStatus role="status" for
 * progress/success, #appAlert role="alert" for errors). Panel-scoped
 * status() stays for messages tied to a visible panel; anything global
 * (Candidate saved/accepted/rejected, navigation errors, language
 * notices) must go through notify() so it is visible and announced even
 * when the Generate inspector tab is not active.
 */
export function notify(msg, bad = false) {
  const el = $(bad ? "appAlert" : "appStatus");
  if (!el) return;
  el.textContent = "";
  // Force a fresh announcement even for repeated identical messages.
  requestAnimationFrame(() => { el.textContent = msg; });
  el.classList.toggle("bad", bad);
  el.classList.toggle("good", !bad);
}

function dialogStrings() {
  const t = window.NF_I18N?.t?.bind(window.NF_I18N);
  return {
    ok: t?.("common.ok") || "OK",
    cancel: t?.("common.cancel") || "Cancel",
  };
}

/**
 * Shared modal prompt/confirm built on the native <dialog id="promptDialog">
 * (showModal gives focus trapping + Esc handling; focus returns to the
 * trigger on close). Replaces window.prompt/window.confirm: localized
 * title/message/buttons, Promise-based, cancel resolves null/false.
 */
export function askText(opts) {
  const { title, message = "", label = "", initial = "", confirmText } = opts || {};
  return new Promise(resolve => {
    const dlg = $("promptDialog");
    if (!dlg || typeof dlg.showModal !== "function") { resolve(null); return; }
    const strings = dialogStrings();
    $("promptDialogTitle").textContent = title || "";
    $("promptDialogMessage").textContent = message;
    $("promptDialogMessage").hidden = !message;
    const fieldLabel = $("promptDialogFieldLabel");
    const input = $("promptDialogInput");
    fieldLabel.hidden = !label;
    $("promptDialogFieldText").textContent = label;
    input.value = initial;
    const ok = $("promptDialogOk"), cancel = $("promptDialogCancel");
    ok.textContent = confirmText || strings.ok;
    cancel.textContent = strings.cancel;
    let done = false;
    const finish = value => { if (done) return; done = true; dlg.removeEventListener("close", onClose); resolve(value); };
    const onClose = () => finish(dlg.returnValue === "ok" && input.value.trim() ? input.value : (dlg.returnValue === "ok" ? input.value : null));
    ok.onclick = () => { dlg.returnValue = "ok"; dlg.close(); };
    cancel.onclick = () => { dlg.returnValue = "cancel"; dlg.close(); };
    dlg.addEventListener("close", onClose);
    dlg.showModal();
    if (label) input.focus(); else ok.focus();
  });
}

export function askConfirm(opts) {
  const { title, message = "", confirmText, cancelText } = opts || {};
  return new Promise(resolve => {
    const dlg = $("promptDialog");
    if (!dlg || typeof dlg.showModal !== "function") { resolve(false); return; }
    const strings = dialogStrings();
    $("promptDialogTitle").textContent = title || "";
    $("promptDialogMessage").textContent = message;
    $("promptDialogMessage").hidden = !message;
    $("promptDialogFieldLabel").hidden = true;
    const ok = $("promptDialogOk"), cancel = $("promptDialogCancel");
    ok.textContent = confirmText || strings.ok;
    cancel.textContent = cancelText || strings.cancel;
    let done = false;
    const finish = value => { if (done) return; done = true; dlg.removeEventListener("close", onClose); resolve(value); };
    const onClose = () => finish(dlg.returnValue === "ok");
    ok.onclick = () => { dlg.returnValue = "ok"; dlg.close(); };
    cancel.onclick = () => { dlg.returnValue = "cancel"; dlg.close(); };
    dlg.addEventListener("close", onClose);
    dlg.showModal();
    ok.focus();
  });
}

export async function withLock(buttonOrId, fn) {
  const btn = typeof buttonOrId === "string" ? $(buttonOrId) : buttonOrId;
  if (btn?.disabled) return;
  if (btn) btn.disabled = true;
  try {
    return await fn();
  } finally {
    if (btn) btn.disabled = false;
  }
}

/**
 * Double-click guard for read-only Checks runs: marks the button busy
 * (disabled + aria-busy) for the duration of fn, then restores it.
 * Unlike withLock this keeps working when the button is re-enabled by
 * another render during the request (renderTarget does not touch Checks
 * buttons), and the aria-busy state is observable by AT during the run.
 */
export async function withButtonBusy(buttonOrId, fn) {
  const btn = typeof buttonOrId === "string" ? $(buttonOrId) : buttonOrId;
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  btn.setAttribute("aria-busy", "true");
  try {
    return await fn();
  } finally {
    btn.disabled = false;
    btn.removeAttribute("aria-busy");
  }
}

export function findingTone(f) {
  const s = String(f?.severity || "").toLowerCase();
  return s === "critical" || s === "error" || s === "fatal" ? "critical"
    : s === "warning" || s === "warn" ? "warning"
    : s === "success" || s === "passed" ? "good" : "info";
}

export function findingCards(findings, emptyText) {
  if (!Array.isArray(findings) || !findings.length) {
    return '<div class="item finding-good"><b>✓ ' + (window.NF_I18N?.t('dom.checkPassed') || 'Check passed') + '</b><p>' +
      esc(emptyText || (window.NF_I18N?.t('dom.noFindings') || 'No findings.')) + '</p></div>';
  }
  // Phase 8.4 contradiction receipts: the card markup stays static (esc-only),
  // but the resolved subject travels with the DOM node so receipts.js can
  // decorate the card with a "Show in editor & state" button without parsing
  // the evidence <pre>. _receiptData is never serialized into markup.
  const receiptData = findings.map(f => {
    const refs = f.source_refs || {};
    const req = (f.evidence && f.evidence.requirement) || {};
    const sceneUid = String(refs.scene_uid || f.target_uid || "");
    const characterUid = String(refs.character_uid || req.character_uid || "");
    const locationUid = String(refs.location_uid || req.location_uid || "");
    const factId = String(refs.fact_id || req.fact_id || "");
    const eventId = String(refs.event_id || req.event_id || "");
    const entityId = characterUid || locationUid || factId || eventId;
    return { sceneUid, entityId, needle: entityId, locationUid, factId, eventId };
  });
  const cards = findings.map((f, i) => {
    const tone = findingTone(f);
    const label = tone === "critical" ? (window.NF_I18N?.t("dom.criticalFinding") || "Critical finding")
      : tone === "warning" ? (window.NF_I18N?.t("dom.warning") || "Warning")
      : tone === "good" ? (window.NF_I18N?.t("dom.checkPassed") || "Check passed") : (window.NF_I18N?.t("dom.info") || "Info");
    return '<article class="item finding-card finding-' + tone +
      '"><div class="topline"><span class="finding-badge">' + esc(label) +
      '</span><b>' + esc(f.code || (window.NF_I18N?.t("dom.finding") || "Finding")) + '</b></div><p>' +
      esc(f.message || "") + '</p>' +
      (f.recommendation ? '<p class="muted">' + (window.NF_I18N?.t('dom.recommendation') || 'Recommendation') + ': ' +
        esc(f.recommendation) + '</p>' : '') +
      '<details><summary>' + (window.NF_I18N?.t('dom.evidenceAndRefs') || 'Evidence and references') + '</summary><pre>' +
      esc(JSON.stringify({source_refs: f.source_refs || {}, evidence: f.evidence || {}}, null, 2)) +
      '</pre></details></article>';
  });
  // Receipt subjects ride the parsed DOM nodes (set below in details.js via
  // findingCards._lastReceiptData) — never markup, so no esc() hole opens.
  findingCards._lastReceiptData = receiptData;
  return cards.join("");
}

export function canonRecordMarkup(record) {
  const r = record && typeof record === "object" && !Array.isArray(record) ? record : {};
  const labels = {
    type: window.NF_I18N?.t("dom.recordType") || "Record type", id: window.NF_I18N?.t("dom.identifier") || "Identifier", field: window.NF_I18N?.t("dom.mutableField") || "Mutable field",
    scope: window.NF_I18N?.t("dom.scope") || "Scope", ref: window.NF_I18N?.t("dom.sourceRef") || "Source ref", was: window.NF_I18N?.t("dom.currentValue") || "Current value",
    now: window.NF_I18N?.t("dom.proposedValue") || "Proposed value", cause: window.NF_I18N?.t("dom.reason") || "Reason", when: window.NF_I18N?.t("dom.storyTime") || "Story time",
    certainty: window.NF_I18N?.t("dom.certainty") || "Certainty", status: window.NF_I18N?.t("dom.status") || "Status"
  };
  const order = ["type", "id", "field", "was", "now", "ref", "cause",
    "when", "certainty", "status", "scope"];
  let rawJson = "";
  try { rawJson = JSON.stringify(r, null, 2); } catch (e) { rawJson = String(r); }
  return '<dl class="canon-fields">' + order
    .filter(k => r[k] !== undefined && r[k] !== null && r[k] !== "")
    .map(k => {
      let val = r[k];
      if (typeof val === "object" && val !== null) {
        try { val = JSON.stringify(val); } catch (e) { val = String(val); }
      }
      return '<div><dt>' + esc(labels[k] || k) + '</dt><dd>' + esc(val) + '</dd></div>';
    }).join("") +
    '</dl><details><summary>' + (window.NF_I18N?.t('dom.rawJsonDev') || 'Raw JSON (for developers)') + '</summary><pre>' +
    esc(rawJson) + '</pre></details>';
}

/**
 * Shared word-boundary matching without lookbehind (Safari < 16.4 compatible).
 * Returns array of {index, length} for each whole-word match of pattern in text.
 * @param {string} text
 * @param {RegExp} pattern - regex with 'g' flag, matching the word itself (no boundary assertions)
 * @returns {Array<{index: number, length: number}>}
 */
export function findWordMatches(text, pattern) {
  const WORD_CHAR = /[\p{L}\p{M}\p{N}_]/u;
  const matches = [];
  let m;
  pattern.lastIndex = 0;
  while ((m = pattern.exec(text)) !== null) {
    const idx = m.index;
    const len = m[0].length;
    const prev = idx > 0 ? text[idx - 1] : "";
    const next = text[idx + len] || "";
    if ((!prev || !WORD_CHAR.test(prev)) && (!next || !WORD_CHAR.test(next))) {
      matches.push({ index: idx, length: len });
    }
  }
  return matches;
}

/**
 * Safe clipboard copy with navigator.clipboard + execCommand fallback for iOS.
 * @param {string} text
 * @returns {Promise<void>}
 */
export async function copyTextSafe(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  area.readOnly = true;
  document.body.appendChild(area);
  area.focus();
  area.select();
  area.setSelectionRange(0, text.length);
  document.execCommand("copy");
  area.remove();
}

if (typeof window !== "undefined") {
  window.NF_DOM = window.NF_DOM || {};
  window.NF_DOM.copyTextSafe = copyTextSafe;
  window.NF_DOM.findWordMatches = findWordMatches;
}
