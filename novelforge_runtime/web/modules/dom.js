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
    return '<div class="item finding-good"><b>✓ Проверка пройдена</b><p>' +
      esc(emptyText || "Замечаний не найдено.") + '</p></div>';
  }
  return findings.map(f => {
    const tone = findingTone(f);
    const label = tone === "critical" ? "Критическое замечание"
      : tone === "warning" ? "Предупреждение"
      : tone === "good" ? "Проверка пройдена" : "Информация";
    return '<article class="item finding-card finding-' + tone +
      '"><div class="topline"><span class="finding-badge">' + label +
      '</span><b>' + esc(f.code || "Finding") + '</b></div><p>' +
      esc(f.message || "") + '</p>' +
      (f.recommendation ? '<p class="muted">Рекомендация: ' +
        esc(f.recommendation) + '</p>' : '') +
      '<details><summary>Доказательства и ссылки</summary><pre>' +
      esc(JSON.stringify({source_refs: f.source_refs || {}, evidence: f.evidence || {}}, null, 2)) +
      '</pre></details></article>';
  }).join("");
}

export function canonRecordMarkup(record) {
  const r = record && typeof record === "object" ? record : {};
  const labels = {
    type: "Тип записи", id: "Идентификатор", field: "Изменяемое поле",
    scope: "Область", ref: "Ссылка на источник", was: "Текущее значение",
    now: "Предлагаемое значение", cause: "Причина", when: "Время истории",
    certainty: "Уверенность", status: "Статус"
  };
  const order = ["type", "id", "field", "was", "now", "ref", "cause",
    "when", "certainty", "status", "scope"];
  return '<dl class="canon-fields">' + order
    .filter(k => r[k] !== undefined && r[k] !== null && r[k] !== "")
    .map(k => '<div><dt>' + labels[k] + '</dt><dd>' +
      esc(typeof r[k] === "object" ? JSON.stringify(r[k]) : r[k]) +
      '</dd></div>').join("") +
    '</dl><details><summary>Raw JSON (для разработчиков)</summary><pre>' +
    esc(JSON.stringify(r, null, 2)) + '</pre></details>';
}
