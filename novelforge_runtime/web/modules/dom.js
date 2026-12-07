export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));

export function status(id, msg, bad = false) {
  const el = $(id);
  if (!el) return;
  el.textContent = msg;
  el.className = "status " + (bad ? "bad" : "good");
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

export function findingTone(f) {
  const s = String(f?.severity || "").toLowerCase();
  return s === "critical" || s === "error" || s === "fatal" ? "critical"
    : s === "warning" || s === "warn" ? "warning"
    : s === "success" || s === "passed" ? "good" : "info";
}

export function findingCards(findings, emptyText) {
  if (!Array.isArray(findings) || !findings.length) {
    return '<div class="item finding-good"><b>✓ ' + (window.NF_I18N?.t('dom.checkPassed') || '✓ Проверка пройдена') + '</b><p>' +
      esc(emptyText || (window.NF_I18N?.t('dom.noFindings') || 'Замечаний не найдено.')) + '</p></div>';
  }
  return findings.map(f => {
    const tone = findingTone(f);
    const label = tone === "critical" ? (window.NF_I18N?.t("dom.criticalFinding") || "Критическое замечание")
      : tone === "warning" ? (window.NF_I18N?.t("dom.warning") || "Предупреждение")
      : tone === "good" ? (window.NF_I18N?.t("dom.checkPassed") || "Проверка пройдена") : (window.NF_I18N?.t("dom.info") || "Информация");
    return '<article class="item finding-card finding-' + tone +
      '"><div class="topline"><span class="finding-badge">' + label +
      '</span><b>' + esc(f.code || (window.NF_I18N?.t("common.empty") || "Finding")) + '</b></div><p>' +
      esc(f.message || "") + '</p>' +
      (f.recommendation ? '<p class="muted">' + (window.NF_I18N?.t('dom.recommendation') || 'Рекомендация') + ': ' +
        esc(f.recommendation) + '</p>' : '') +
      '<details><summary>' + (window.NF_I18N?.t('dom.evidenceAndRefs') || 'Доказательства и ссылки') + '</summary><pre>' +
      esc(JSON.stringify({source_refs: f.source_refs || {}, evidence: f.evidence || {}}, null, 2)) +
      '</pre></details></article>';
  }).join("");
}

export function canonRecordMarkup(record) {
  const r = record && typeof record === "object" ? record : {};
  const labels = {
    type: window.NF_I18N?.t("dom.recordType") || "Тип записи", id: window.NF_I18N?.t("dom.identifier") || "Идентификатор", field: window.NF_I18N?.t("dom.mutableField") || "Изменяемое поле",
    scope: window.NF_I18N?.t("dom.scope") || "Область", ref: window.NF_I18N?.t("dom.sourceRef") || "Ссылка на источник", was: window.NF_I18N?.t("dom.currentValue") || "Текущее значение",
    now: window.NF_I18N?.t("dom.proposedValue") || "Предлагаемое значение", cause: window.NF_I18N?.t("dom.reason") || "Причина", when: window.NF_I18N?.t("dom.storyTime") || "Время истории",
    certainty: window.NF_I18N?.t("dom.certainty") || "Уверенность", status: window.NF_I18N?.t("dom.status") || "Статус"
  };
  const order = ["type", "id", "field", "was", "now", "ref", "cause",
    "when", "certainty", "status", "scope"];
  return '<dl class="canon-fields">' + order
    .filter(k => r[k] !== undefined && r[k] !== null && r[k] !== "")
    .map(k => '<div><dt>' + labels[k] + '</dt><dd>' +
      esc(typeof r[k] === "object" ? JSON.stringify(r[k]) : r[k]) +
      '</dd></div>').join("") +
    '</dl><details><summary>' + (window.NF_I18N?.t('dom.rawJsonDev') || 'Raw JSON (для разработчиков)') + '</summary><pre>' +
    esc(JSON.stringify(r, null, 2)) + '</pre></details>';
}
