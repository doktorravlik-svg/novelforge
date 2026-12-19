// modules/highlights.js — Phase 7 slice 2: toggleable editor overlays over the
// CSS Custom Highlight API. Repeated-phrase tautologies (stems from the server
// /api/repeated-phrases) and Lore entity names (mentions.getItems()) are
// painted as Range highlights on the .an-editable text nodes. Ranges never
// mutate the AutumnNote DOM, never serialize into the saved buffer, and do
// not touch the undo stack. Where CSS.highlights/Highlight are unavailable
// (Firefox 115 ESR baseline, older Safari) the feature degrades to a silent
// no-op with an honest status line — never fallback <span>s in the editor.
export function createHighlightFeature({ $, api, state, status, esc, getEditorRoot, getItems, editor, captureNavigationContext, isNavigationContextCurrent }) {
  const REPEAT_KEY = "nf-repeat-highlight";
  const ENTITY_KEY = "nf-entity-highlight";
  const CLICHE_KEY = "nf-cliche-highlight";
  const STYLE_KEY = "nf-style-highlight";
  const CLICHE_STORAGE_KEY = "nf_author_cliches_v1";
  const DEFAULT_CLICHES_RU = ["вдруг", "было", "стало", "как бы", "буквально", "на самом деле", "пожал плечами"];
  const DEFAULT_CLICHES_EN = ["suddenly", "very", "just", "really", "shrugged", "let out a breath"];
  // Filter words (telling instead of showing) and adverbs surfaced by the
  // Filter-Word & Adverb Radar (#toggleHighlightStyle -> nf-style-highlight).
  const FILTER_WORDS = ["saw", "hear", "heard", "felt", "felt like", "thought",
    "knew", "realized", "realised", "noticed", "smelled", "tasted", "seemed",
    "watched", "looked", "looked at", "wanted", "decided", "remembered", "wondered"];
  const SYNONYM_MAP = {
    "suddenly": "abruptly", "very": "deeply", "just": "merely", "really": "genuinely",
    "shrugged": "shrugged", "saw": "caught sight of", "heard": "caught the sound of",
    "felt": "touched", "knew": "understood", "realized": "realized",
    "realised": "realised", "noticed": "perceived", "seemed": "appeared",
    "looked": "gazed", "looked at": "gazed at", "wanted": "yearned", "decided": "resolved",
    "remembered": "recalled", "wondered": "questioned",
    "вдруг": "внезапно", "было": "было", "стало": "стало", "как бы": "словно",
    "буквально": "прямо", "на самом деле": "по факту", "пожал плечами": "пожал плечами",
  };
  const PREF_KEY = "nf_highlight_prefs";
  const DEBOUNCE_MS = 350;
  const MAX_RANGES = 400;

  const supported = () =>
    typeof CSS !== "undefined" && typeof CSS.highlights !== "undefined" && typeof Highlight === "function";

  let prefs = { repeats: false, entities: false, cliches: false, styles: false };
  try { prefs = { ...prefs, ...(JSON.parse(localStorage.getItem(PREF_KEY) || "{}") || {}) }; } catch { /* defaults */ }
  let dirtyTimer = null;
  let lastRepeatStems = new Set();
  let lastEntityTerms = [];
  let lastClichePrefs = [];
  let lastClicheTerms = new Set();
  let lastStyleCount = 0;
  let lastTargetKey = "";

  function persist() {
    try { localStorage.setItem(PREF_KEY, JSON.stringify(prefs)); } catch { /* storage unavailable */ }
  }

  function t(key, vars) {
    return window.NF_I18N?.t(key, vars) || "";
  }

  function showStatus() {
    const el = $("highlightsStatus");
    if (!el) return;
    if (!supported()) {
      el.textContent = t("editor.highlights.unsupported");
      el.classList.toggle("bad", true);
      return;
    }
    el.classList.remove("bad");
    if (!prefs.repeats && !prefs.entities && !prefs.cliches) { el.textContent = ""; return; }
    const parts = [];
    if (prefs.repeats) parts.push(t("editor.highlights.repeatsOn", { count: lastRepeatStems.size }));
    if (prefs.entities) parts.push(t("editor.highlights.entitiesOn", { count: lastEntityTerms.length }));
    if (prefs.cliches) parts.push(t("editor.cliches.on", { count: lastClicheTerms.size }));
    if (prefs.styles) parts.push(t("editor.styleRadar.on", { count: lastStyleCount }));
    el.textContent = parts.filter(Boolean).join(" · ");
  }

  // Flat text-node index of the editable root: concatenates textNodes in
  // document order. Block boundaries between paragraphs/breaks contribute a
  // single "\n" separator so flat offsets stay meaningful across blocks.
  function collectTextNodes(root) {
    const nodes = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return node.nodeValue && node.nodeValue.length ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      },
    });
    let node;
    let flat = "";
    const segments = [];
    while ((node = walker.nextNode())) {
      const parent = node.parentElement;
      const atBlockStart = parent && (parent !== root) && parent.firstChild === node;
      if (atBlockStart && flat && !flat.endsWith("\n")) flat += "\n";
      const start = flat.length;
      flat += node.nodeValue;
      segments.push({ node, start, end: flat.length });
    }
    return { flat, segments };
  }

  function rangeFor(segments, start, end) {
    const range = document.createRange();
    let placed = false;
    for (const seg of segments) {
      if (end <= seg.start || start >= seg.end) continue;
      const from = Math.max(start, seg.start) - seg.start;
      const to = Math.min(end, seg.end) - seg.start;
      if (!placed) { range.setStart(seg.node, from); placed = true; }
      range.setEnd(seg.node, to);
    }
    return placed ? range : null;
  }

  const WORD_CHAR = /[\p{L}\p{M}\p{N}_]/u;

  function wordSpansIn(text, terms) {
    // terms: lowercase strings; returns [start,end] pairs over word-bounded,
    // case-insensitive matches. Uses a Unicode letter/number boundary so
    // Cyrillic/German names do not match inside longer words.
    const spans = [];
    if (!terms.size) return spans;
    const ordered = [...terms].sort((a, b) => b.length - a.length);
    const pattern = new RegExp("(" + ordered.map(escapeRe).join("|") + ")", "giu");
    let m;
    while ((m = pattern.exec(text)) && spans.length < MAX_RANGES) {
      const prev = m.index > 0 ? text[m.index - 1] : "";
      const next = text[m.index + m[1].length] || "";
      if ((!prev || !WORD_CHAR.test(prev)) && (!next || !WORD_CHAR.test(next))) {
        spans.push([m.index, m.index + m[1].length]);
      }
    }
    return spans;
  }

  function escapeRe(s) {
    return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  // ---- Clichés & Overused Words Radar (author-editable list) ---------------
  // Stored as [{term, enabled}] in localStorage under nf_author_cliches_v1.
  // Seeded with language-appropriate defaults on first run; author may add,
  // edit, toggle, delete or reset via the management panel in the UI.
  function defaultClichesForLang() {
    const lang = window.NF_I18N?.getLang?.() || "en";
    if (lang.startsWith("ru") || lang.startsWith("uk")) return DEFAULT_CLICHES_RU;
    return DEFAULT_CLICHES_EN;
  }

  function loadCliches() {
    try {
      const raw = localStorage.getItem(CLICHE_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          const cleaned = parsed.filter(x => x && typeof x.term === "string" && String(x.term).trim());
          if (cleaned.length) {
            lastClichePrefs = cleaned.map(x => ({ term: String(x.term).trim(), enabled: x.enabled !== false }));
            return;
          }
        }
      }
    } catch {}
    lastClichePrefs = defaultClichesForLang().map(term => ({ term, enabled: true }));
    saveCliches();
  }

  function saveCliches() {
    try { localStorage.setItem(CLICHE_STORAGE_KEY, JSON.stringify(lastClichePrefs)); } catch { /* storage unavailable */ }
  }

  function clicheEnabled(term) {
    return lastClichePrefs.some(x => String(x.term).toLowerCase() === String(term).toLowerCase() && x.enabled);
  }

  function addCliche(term) {
    const t = String(term).trim();
    if (!t) return false;
    if (lastClichePrefs.some(x => String(x.term).toLowerCase() === t.toLowerCase())) return false;
    lastClichePrefs.push({ term: t, enabled: true });
    saveCliches();
    return true;
  }

  function toggleCliche(index, enabled) {
    if (lastClichePrefs[index]) lastClichePrefs[index].enabled = !!enabled;
    saveCliches();
  }

  function deleteCliche(index) {
    lastClichePrefs.splice(index, 1);
    saveCliches();
  }

  function resetCliches() {
    lastClichePrefs = defaultClichesForLang().map(term => ({ term, enabled: true }));
    saveCliches();
  }

  function refreshCliches() {
    if (!prefs.cliches || !supported()) {
      lastClicheTerms = new Set();
      paint();
      return;
    }
    const terms = new Set();
    for (const c of lastClichePrefs) {
      if (c.enabled) {
        const v = String(c.term).toLowerCase().trim();
        if (v) terms.add(v);
      }
    }
    lastClicheTerms = terms;
    paint();
  }

  function renderClicheList() {
    const container = $("clicheList");
    if (!container) return;
    container.replaceChildren();
    if (!lastClichePrefs.length) {
      container.appendChild(document.createTextNode(t("editor.cliches.emptyList", "No clichés tracked yet.")));
      return;
    }
    const template = $("clicheRowTemplate");
    if (!template) return;
    for (let i = 0; i < lastClichePrefs.length; i++) {
      const c = lastClichePrefs[i];
      const row = template.cloneNode(true);
      row.style.display = "";
      const cb = row.querySelector("input");
      cb.checked = !!c.enabled;
      cb.dataset.clicheIndex = String(i);
      cb.addEventListener("change", (ev) => {
        toggleCliche(i, (ev.target instanceof HTMLInputElement ? ev.target.checked : false));
        refreshCliches();
        renderClicheList();
      });
      const span = row.querySelector("span");
      span.textContent = esc(c.term);
      const del = row.querySelector("button");
      del.textContent = t("common.delete", "Delete");
      del.dataset.clicheIndex = String(i);
      del.addEventListener("click", () => {
        deleteCliche(i);
        refreshCliches();
        renderClicheList();
      });
      container.appendChild(row);
    }
  }

  // Filter-Word & Adverb Radar: filter words (fixed list) + -ly adverbs
  // detected in the current text. Returns a Set of lowercased terms.
  function buildStyleTerms(flat) {
    const terms = new Set();
    for (const fw of FILTER_WORDS) if (fw.length >= 2) terms.add(fw.toLowerCase());
    const adverb = /\b([A-Za-z]{4,}ly)\b/giu;
    let m;
    while ((m = adverb.exec(flat)) && terms.size < MAX_RANGES) {
      terms.add(m[1].toLowerCase());
    }
    return terms;
  }

  // Deterministic synonym replacement: swap the first occurrence of the
  // given term with a synonym from SYNONYM_MAP. Returns the new text or null.
  function synonymReplace(text, term) {
    if (typeof text !== "string" || !term) return null;
    const key = String(term).toLowerCase();
    const syn = SYNONYM_MAP[key];
    if (!syn) return null;
    const idx = text.toLowerCase().indexOf(key);
    if (idx < 0) return null;
    return text.slice(0, idx) + syn + text.slice(idx + key.length);
  }

  function paint() {
    if (!supported()) { showStatus(); return; }
    CSS.highlights.delete(REPEAT_KEY);
    CSS.highlights.delete(ENTITY_KEY);
    const root = getEditorRoot?.();
    if (!root) { showStatus(); return; }
    const { flat, segments } = collectTextNodes(root);
    if (prefs.repeats && lastRepeatStems.size) {
      // Match on the original flat text: wordSpansIn is case-insensitive
      // (iu flags), and lowercasing here could shift offsets for characters
      // whose lowercase form has a different length (e.g. U+0130).
      const spans = wordSpansIn(flat, lastRepeatStems);
      const ranges = spans.map(([s, e]) => rangeFor(segments, s, e)).filter(Boolean);
      if (ranges.length) CSS.highlights.set(REPEAT_KEY, new Highlight(...ranges.slice(0, MAX_RANGES)));
    }
    if (prefs.entities && lastEntityTerms.length) {
      const termSet = new Set(lastEntityTerms.map(x => String(x).toLowerCase()).filter(Boolean));
      const spans = wordSpansIn(flat, termSet);
      const ranges = spans.map(([s, e]) => rangeFor(segments, s, e)).filter(Boolean);
      if (ranges.length) CSS.highlights.set(ENTITY_KEY, new Highlight(...ranges.slice(0, MAX_RANGES)));
    }
    if (prefs.cliches && lastClicheTerms.size) {
      const spans = wordSpansIn(flat, lastClicheTerms);
      const ranges = spans.map(([s, e]) => rangeFor(segments, s, e)).filter(Boolean);
      if (ranges.length) CSS.highlights.set(CLICHE_KEY, new Highlight(...ranges.slice(0, MAX_RANGES)));
    }
    if (prefs.styles) {
      const styleTerms = buildStyleTerms(flat);
      lastStyleCount = styleTerms.size;
      const spans = wordSpansIn(flat, styleTerms);
      const ranges = spans.map(([s, e]) => rangeFor(segments, s, e)).filter(Boolean);
      if (ranges.length) CSS.highlights.set(STYLE_KEY, new Highlight(...ranges.slice(0, MAX_RANGES)));
      else CSS.highlights.delete(STYLE_KEY);
    } else {
      lastStyleCount = 0;
      CSS.highlights.delete(STYLE_KEY);
    }
    showStatus();
  }

  async function refreshRepeats() {
    if (!prefs.repeats || !supported()) return;
    if (!state.branch || !state.targetUid || !["scene", "chapter"].includes(state.targetType)) {
      lastRepeatStems = new Set();
      paint();
      return;
    }
    const context = captureNavigationContext(state);
    try {
      const d = await api("/api/repeated-phrases?branch_uid=" + encodeURIComponent(context.branch)
        + "&target_type=" + encodeURIComponent(context.targetType)
        + "&target_uid=" + encodeURIComponent(context.targetUid));
      if (!isNavigationContextCurrent(state, context)) return;
      const stems = new Set();
      for (const rep of d?.repeats?.repeats || []) {
        for (const s of rep?.shared_stems || []) {
          if (typeof s === "string" && s.length >= 4) stems.add(s.toLowerCase());
        }
      }
      lastRepeatStems = stems;
      paint();
    } catch (e) {
      // Fail-soft: a stale/failed stems fetch clears the overlay instead of
      // painting a wrong picture over the author's text.
      lastRepeatStems = new Set();
      paint();
      console.warn("[highlights] repeated-phrases unavailable:", e.message);
    }
  }

  function refreshEntities() {
    if (!prefs.entities || !supported()) return;
    const items = getItems?.() || [];
    const terms = new Set();
    for (const item of items) {
      if (!item || !["characters", "locations"].includes(item.kind)) continue;
      for (const cand of [item.label, item.id]) {
        const v = String(cand || "").trim();
        if (v.length >= 2) terms.add(v.toLowerCase());
      }
    }
    lastEntityTerms = [...terms];
    paint();
  }

  function targetKey() {
    return [state.branch || "", state.targetType || "", state.targetUid || ""].join("|");
  }

  function refreshAll() {
    const key = targetKey();
    if (key !== lastTargetKey) {
      lastTargetKey = key;
      lastRepeatStems = new Set();
      lastEntityTerms = [];
      lastClicheTerms = new Set();
      lastStyleCount = 0;
      if (supported()) {
        CSS.highlights.delete(REPEAT_KEY);
        CSS.highlights.delete(ENTITY_KEY);
        CSS.highlights.delete(CLICHE_KEY);
        CSS.highlights.delete(STYLE_KEY);
      }
    }
    refreshRepeats();
    refreshEntities();
    if (!prefs.repeats && !prefs.entities && !prefs.styles) showStatus();
  }

  function clear() {
    if (supported()) {
      CSS.highlights.delete(REPEAT_KEY);
      CSS.highlights.delete(ENTITY_KEY);
      CSS.highlights.delete(CLICHE_KEY);
      CSS.highlights.delete(STYLE_KEY);
    }
    lastRepeatStems = new Set();
    lastEntityTerms = [];
    lastClicheTerms = new Set();
    lastStyleCount = 0;
    lastTargetKey = targetKey();
    showStatus();
  }

  function scheduleRefresh() {
    if (dirtyTimer) clearTimeout(dirtyTimer);
    dirtyTimer = setTimeout(() => { dirtyTimer = null; refreshAll(); }, DEBOUNCE_MS);
  }

  function bindToggle(id, key, on) {
    const el = $(id);
    if (!el) return;
    el.checked = !!prefs[key];
    el.addEventListener("change", () => {
      prefs[key] = el.checked;
      persist();
      on(el.checked);
    });
  }

  // Deterministic synonym replacement: swap the first occurrence of a
  // repeated/cliché/filter-word stem with a synonym from SYNONYM_MAP in the
  // editor buffer, keeping the baseline so the author saves it as a new
  // Candidate explicitly (same contract as the inline rewrite / find-replace).
  function applySynonymReplace() {
    if (!editor?.replaceBufferKeepingBaseline) return false;
    const full = editor.getEditorContent ? editor.getEditorContent() : "";
    if (!full || !full.trim()) return false;
    const terms = new Set();
    if (prefs.repeats) for (const s of lastRepeatStems) if (s) terms.add(s);
    for (const c of lastClichePrefs) if (c.enabled) terms.add(String(c.term).toLowerCase());
    for (const fw of FILTER_WORDS) if (fw.length >= 2) terms.add(fw.toLowerCase());
    for (const k of Object.keys(SYNONYM_MAP)) terms.add(k);
    for (const term of terms) {
      const syn = SYNONYM_MAP[term];
      if (!syn || syn === term) continue;
      const idx = full.toLowerCase().indexOf(term);
      if (idx < 0) continue;
      const prev = idx > 0 ? full[idx - 1] : "";
      const next = full[idx + term.length] || "";
      if ((!prev || !WORD_CHAR.test(prev)) && (!next || !WORD_CHAR.test(next))) {
        const newText = synonymReplace(full, term);
        if (newText === null) continue;
        editor.replaceBufferKeepingBaseline(newText);
        return true;
      }
    }
    return false;
  }

  function bind() {
    bindToggle("toggleHighlightRepeats", "repeats", checked => {
      if (checked) refreshRepeats();
      else { lastRepeatStems = new Set(); paint(); }
    });
    bindToggle("toggleHighlightEntities", "entities", checked => {
      if (checked) refreshEntities();
      else { lastEntityTerms = []; paint(); }
    });
    bindToggle("toggleHighlightCliches", "cliches", checked => {
      if (checked) refreshCliches();
      else { lastClicheTerms = new Set(); paint(); }
    });
    bindToggle("toggleHighlightStyle", "styles", checked => {
      // Style terms are computed from the current text in paint(); toggling
      // just needs a repaint (paint deletes STYLE_KEY when unchecked).
      paint();
    });
    // Clichés management panel: render list once on bind, then re-render on
    // every change. Event delegation on #clicheList for per-row toggle/delete.
    loadCliches();
    renderClicheList();
    const list = $("clicheList");
    if (list) {
      list.addEventListener("change", (ev) => {
        const cb = ev.target instanceof HTMLInputElement ? ev.target : null;
        if (!cb || !cb.dataset.clicheIndex) return;
        toggleCliche(Number(cb.dataset.clicheIndex), cb.checked);
        refreshCliches();
        renderClicheList();
      });
      list.addEventListener("click", (ev) => {
        const btn = ev.target instanceof Element ? ev.target.closest("[data-cliche-index]") : null;
        if (!btn) return;
        deleteCliche(Number(btn.dataset.clicheIndex));
        refreshCliches();
        renderClicheList();
      });
    }
    const addBtn = $("clicheAddBtn");
    if (addBtn) addBtn.addEventListener("click", () => {
      const input = $("clicheNewTerm");
      const term = input ? input.value : "";
      if (!addCliche(term)) return;
      if (input) input.value = "";
      refreshCliches();
      renderClicheList();
    });
    const addSelBtn = $("clicheAddSelected");
    if (addSelBtn) addSelBtn.addEventListener("click", () => {
      const t = editor?.getSelectionText?.()?.trim() || "";
      if (!t) return;
      if (!addCliche(t)) return;
      refreshCliches();
      renderClicheList();
    });
    const resetBtn = $("clicheResetBtn");
    if (resetBtn) resetBtn.addEventListener("click", () => {
      resetCliches();
      refreshCliches();
      renderClicheList();
    });
    const synonymBtn = $("synonymReplaceBtn");
    if (synonymBtn) synonymBtn.addEventListener("click", () => {
      const replaced = applySynonymReplace();
      if (!replaced) showStatus(t("editor.styleRadar.noSynonym") || "No synonym available for a repeated word.");
    });
    // Re-paint after typing pauses (debounced) and whenever the editor
    // content is replaced wholesale (candidate select / branch switch runs
    // through setEditorContent, which re-renders the editable root and
    // dispatches nf-editor-content-replaced). The input listener is
    // delegated from document because AutumnNote can recreate the
    // .an-editable root (editor language switch); a listener pinned to the
    // bind-time node would silently go stale.
    document.addEventListener("input", (event) => {
      const root = getEditorRoot?.();
      if (root && root.contains(event.target)) scheduleRefresh();
    });
    document.addEventListener("nf-editor-content-replaced", () => {
      if (dirtyTimer) { clearTimeout(dirtyTimer); dirtyTimer = null; }
      refreshAll();
    });
    showStatus();
  }

  return { bind, refresh: refreshAll, clear, paint, isSupported: supported,
    addCliche, toggleCliche, deleteCliche, resetCliches, refreshCliches, renderClicheList, getCliches: () => [...lastClichePrefs],
    applySynonymReplace, _test: { collectTextNodes, wordSpansIn, rangeFor, loadCliches, saveCliches, buildStyleTerms, synonymReplace } };
}
