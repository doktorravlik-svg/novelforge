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
  return findings.map(f => {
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
  }).join("");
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
