// modules/relationshipmatrix.js — Phase 4 Relationship Matrix.
// Read-only character co-occurrence matrix over the loaded continuity index:
// cells show how many scenes two characters share; declared event_links
// relationships are annotated. No model calls, no writes.
export function createRelationshipMatrixFeature(deps) {
  const { $, api, state, status, esc } = deps;

  function t(key, fallback, params) {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  }

  let container = null;
  let matrixEl = null;
  let statusEl = null;
  let branchUid = null;

  function setStatus(msg, bad) {
    if (statusEl) {
      statusEl.textContent = msg || "";
      statusEl.classList.toggle("bad", !!bad);
      statusEl.classList.toggle("good", !bad && !!msg);
    }
  }

  function charKey(id) {
    return String(id || "");
  }

  function renderMatrix(data) {
    if (!matrixEl) return;
    matrixEl.replaceChildren();
    const characters = Array.isArray(data.characters) ? data.characters : [];
    const matrix = Array.isArray(data.matrix) ? data.matrix : [];
    if (!characters.length || !matrix.length) {
      matrixEl.appendChild(document.createTextNode(t("relationshipMatrix.empty", "No co-occurring character pairs yet.")));
      return;
    }
    const ids = characters.map(c => c.id);
    const labels = {};
    for (const c of characters) labels[c.id] = c.label || c.id;
    const cellMap = new Map();
    for (const m of matrix) {
      cellMap.set(`${m.a}\u0000${m.b}`, m);
    }
    const table = document.createElement("table");
    table.className = "relationship-matrix";
    const thead = document.createElement("thead");
    const hrow = document.createElement("tr");
    const th0 = document.createElement("th");
    th0.textContent = t("relationshipMatrix.character", "Character");
    hrow.appendChild(th0);
    for (const id of ids) {
      const th = document.createElement("th");
      th.textContent = esc(labels[id] || id);
      th.title = esc(labels[id] || id);
      hrow.appendChild(th);
    }
    thead.appendChild(hrow);
    table.appendChild(thead);
    const tbody = document.createElement("tbody");
    for (const a of ids) {
      const row = document.createElement("tr");
      const th = document.createElement("th");
      th.textContent = esc(labels[a] || a);
      th.scope = "row";
      row.appendChild(th);
      for (const b of ids) {
        const td = document.createElement("td");
        if (a === b) {
          td.textContent = "\u2014";
          td.className = "self";
        } else {
          const m = cellMap.get(`${a}\u0000${b}`) || cellMap.get(`${b}\u0000${a}`);
          if (m) {
            td.textContent = String(m.coOccur);
            td.title = t("relationshipMatrix.coOccurTip", "{labelA} and {labelB} share {n} scene(s).", {
              labelA: m.labelA, labelB: m.labelB, n: m.coOccur
            });
            td.className = "co " + (m.coOccur >= 3 ? "high" : m.coOccur >= 2 ? "mid" : "low");
          } else {
            td.textContent = "0";
            td.className = "zero";
          }
        }
        row.appendChild(td);
      }
      tbody.appendChild(row);
    }
    table.appendChild(tbody);
    matrixEl.appendChild(table);
  }

  async function load() {
    if (!branchUid) { setStatus(t("relationshipMatrix.selectBranch", "Select a branch first.")); return; }
    setStatus(t("relationshipMatrix.loading", "Loading relationship matrix…"), false);
    try {
      const data = await api("/api/relationships/matrix?branch_uid=" + encodeURIComponent(branchUid));
      if (data && data.ok) {
        renderMatrix(data);
        setStatus(t("relationshipMatrix.loaded", "Relationship matrix loaded ({pairs} pairs).", { pairs: (data.matrix || []).length }), false);
      } else {
        setStatus(t("relationshipMatrix.error", "Failed to load relationship matrix."), true);
      }
    } catch (e) {
      setStatus(e.message || t("relationshipMatrix.error", "Failed to load relationship matrix."), true);
    }
  }

  function bind() {
    container = $("relationshipMatrixPanel");
    if (!container) return;
    matrixEl = $("relationshipMatrix");
    statusEl = $("relationshipMatrixStatus");
    const btn = $("refreshRelationshipMatrix");
    if (btn) btn.addEventListener("click", () => load());
    const branchSel = $("relationshipMatrixBranch");
    if (branchSel) {
      branchSel.addEventListener("change", (ev) => {
        branchUid = ev.target.value || null;
        load();
      });
    } else {
      branchUid = (state && state.branch) || null;
    }
    load();
  }

  return { bind, load };
}
