// Entity quick-look: non-destructive entity inspection for the writing surface.
// Uses the already-loaded continuity index (mentionItems) and never mutates the
// editor DOM, so the WYSIWYG Candidate contract stays intact.
export function createEntityFeature(deps) {
  const { $, esc, openInLore } = deps;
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
    pop.innerHTML = '<div class="topline"><b>' + esc(entity.label || entity.id) + '</b><span class="pill">' + esc(entity.kind || "entity") + '</span></div>'
      + '<p class="muted">' + esc(entity.id) + '</p>'
      + '<p class="muted">' + (window.NF_I18N?.t('entity.popover.references', {count: refs}) || (refs + ' declaration reference(s)')) + '</p>'
      + '<button type="button" class="secondary" data-lore-open-tab>' + esc(window.NF_I18N?.t('entity.popover.openInLore') || 'Open in Lore') + '</button>';
    const loreBtn = pop.querySelector('[data-lore-open-tab]');
    loreBtn?.addEventListener('click', () => {
      hide();
      if (openInLore) openInLore(entity);
      else document.querySelector('[data-nav-tab="lore"]')?.click();
    });
    pop.hidden = false;
    const w = pop.offsetWidth || 260, h = pop.offsetHeight || 120;
    pop.style.left = Math.max(8, Math.min(x, window.innerWidth - w - 8)) + "px";
    pop.style.top = Math.max(8, Math.min(y, window.innerHeight - h - 8)) + "px";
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

  function onDocumentClick(event) {
    const editor = $("editor");
    if (!editor || !editor.contains(event.target)) return;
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

  function bind() {
    document.addEventListener("click", onDocumentClick);
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") hide();
      if (event.key === "." && (event.ctrlKey || event.metaKey)) {
        const editor = $("editor");
        if (!editor || !editor.contains(document.activeElement)) return;
        const found = wordAtCaret();
        if (!found) return;
        const entity = resolve(found.word);
        if (entity) { event.preventDefault(); show(entity, found.x, found.y); }
      }
    });
  }

  return { refresh, resolve, bind, hide, show, wordFromPoint };
}