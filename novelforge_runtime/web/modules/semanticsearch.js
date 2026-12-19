// modules/semanticsearch.js — Phase 4 Semantic Search (alias-boosted FTS5).
// Read-only: expands the query with character aliases so short names reach
// canonical ids, then calls /api/search/semantic. No model calls, no writes.
export function createSemanticSearchFeature(deps) {
  const { $, api, state, status, esc } = deps;

  function t(key, fallback, params) {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  }

  let container = null;
  let input = null;
  let resultsEl = null;
  let statusEl = null;
  let debounceTimer = null;

  function setStatus(msg, bad) {
    if (statusEl) {
      statusEl.textContent = msg || "";
      statusEl.classList.toggle("bad", !!bad);
      statusEl.classList.toggle("good", !bad && !!msg);
    }
  }

  function escapeHtml(unsafe) {
    if (unsafe == null) return "";
    return String(unsafe)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function renderResults(data) {
    if (!resultsEl) return;
    resultsEl.replaceChildren();
    const results = Array.isArray(data.results) ? data.results : [];
    const aliases = Array.isArray(data.aliases) ? data.aliases : [];
    if (!results.length) {
      resultsEl.appendChild(document.createTextNode(t("semanticSearch.empty", "No matches.")));
      return;
    }
    const list = document.createElement("div");
    list.className = "semantic-results stack";
    for (const r of results) {
      const item = document.createElement("div");
      item.className = "search-result-item";
      const kind = r.kind || "scene";
      const title = esc(r.title || r.id || kind);
      const body = esc(String(r.body || r.snippet || "").slice(0, 220));
      const chip = document.createElement("span");
      chip.className = "pill";
      chip.textContent = kind;
      const matchedViaAlias = aliases.length && r.matchedViaAlias;
      const aliasTag = matchedViaAlias
        ? document.createTextNode(" " + t("semanticSearch.matchedViaAlias", "(matched via alias)"))
        : null;
      const h = document.createElement("div");
      h.className = "search-result-head";
      h.appendChild(chip);
      h.appendChild(document.createTextNode(" " + title));
      if (aliasTag) h.appendChild(aliasTag);
      item.appendChild(h);
      if (body) {
        const b = document.createElement("div");
        b.className = "search-result-body";
        b.textContent = body;
        item.appendChild(b);
      }
      list.appendChild(item);
    }
    resultsEl.appendChild(list);
    setStatus(t("semanticSearch.loaded", "{n} result(s)." + (aliases.length ? " Aliases: {aliases}." : ""), {
      n: results.length, aliases: aliases.join(", ")
    }), false);
  }

  async function run(q) {
    if (!q || !q.trim()) {
      if (resultsEl) resultsEl.replaceChildren();
      setStatus("");
      return;
    }
    const branchUid = (state && state.branch) || null;
    if (!branchUid) { setStatus(t("semanticSearch.selectBranch", "Select a branch first.")); return; }
    setStatus(t("semanticSearch.loading", "Searching…"), false);
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(async () => {
      try {
        const data = await api("/api/search/semantic?branch_uid=" + encodeURIComponent(branchUid)
          + "&q=" + encodeURIComponent(q.trim()));
        if (data && data.ok) {
          renderResults(data);
        } else {
          setStatus(t("semanticSearch.error", "Search failed."), true);
        }
      } catch (e) {
        setStatus(e.message || t("semanticSearch.error", "Search failed."), true);
      }
    }, 180);
  }

  function bind() {
    container = $("semanticSearchPanel");
    if (!container) return;
    input = $("semanticSearchInput");
    resultsEl = $("semanticSearchResults");
    statusEl = $("semanticSearchStatus");
    if (input) {
      input.addEventListener("input", (ev) => run(ev.target.value));
    }
    const btn = $("semanticSearchRun");
    if (btn) btn.addEventListener("click", () => run(input ? input.value : ""));
  }

  return { bind };
}
