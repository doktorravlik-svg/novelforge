// modules/findreplace.js — Phase 8.5 Global Find & Replace (Checks panel).
//
// Two modes, strictly separated:
//  * Local buffer mode — only the open editor buffer, no server write, no
//    Candidate. The author saves explicitly via "Save as new Candidate".
//  * Global mode — preview scenes first (FTS5 over ACCEPTED text via
//    /api/search, kinds scene_draft/chapter_draft, plus freeform_draft only
//    when the author explicitly opts in), then apply scene-by-scene through
//    /api/drafts/manual: every apply creates ONE new child Candidate whose
//    parent is the scene's accepted draft. The accepted manuscript and any
//    unaccepted Candidates are never edited in place; scenes with
//    unaccepted Candidates are flagged in the preview because FTS indexes
//    only accepted text (draft-vs-accepted divergence is shown, not hidden).
//
// Replacement semantics: literal (escaped) by default, whole-word when the
// box is ticked; optional regex mode with a compiled-pattern guard (no
// eval / new Function — RegExp constructor only, length-capped input,
// fail-closed on invalid patterns). All rendering goes through DOM builders
// and textContent; search snippets are plain text (the FTS «» markers are
// stripped, never parsed as HTML).

const SEARCH_LIMIT = 100;
const MAX_APPLY_SCENES = 50;

export function createFindReplaceFeature(deps) {
  const { $, api, state, editor, captureNavigationContext,
    isNavigationContextCurrent, askConfirm, selectSceneFromBoard, selectHierarchyTarget, selectDocument } = deps;

  let previewRows = [];
  let previewFind = "";
  let previewReplace = "";
  let previewSeq = 0;

  const t = (key, fallback, params) => {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function setStatus(msg, bad = false) {
    const holder = $("findReplaceStatus");
    if (holder) {
      holder.textContent = msg;
      holder.classList.toggle("bad", bad);
      holder.classList.toggle("good", !bad);
    }
  }

  function escapeLiteral(value) {
    return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  const WORD_CHAR = /[\p{L}\p{M}\p{N}_]/u;

  function isWordBoundaryOk(text, index, matchLen, wholeWord) {
    if (!wholeWord) return true;
    const prev = index > 0 ? text[index - 1] : "";
    const next = text[index + matchLen] || "";
    return (!prev || !WORD_CHAR.test(prev)) && (!next || !WORD_CHAR.test(next));
  }

  // Compile the find pattern. Returns {regex, error} — never throws out.
  // Length-capped; regex mode uses the RegExp constructor only (no eval).
  function compileFind(find, { regexMode, wholeWord }) {
    if (!find) return { regex: null, error: t("findReplace.emptyFind", "Enter text to find.") };
    if (find.length > 500) {
      return { regex: null, error: t("findReplace.findTooLong", "Find text is too long (max 500 characters).") };
    }
    try {
      const source = regexMode ? find : escapeLiteral(find);
      const wrapped = wholeWord ? "(" + source + ")" : source;
      return { regex: new RegExp(wrapped, wholeWord ? "giu" : (regexMode ? "g" : "gi")), error: null };
    } catch (e) {
      return { regex: null, error: t("findReplace.invalidRegex", "Invalid pattern: {error}", { error: e.message }) };
    }
  }

  function countMatches(text, regex, wholeWord) {
    if (!text || !regex) return 0;
    regex.lastIndex = 0;
    let count = 0;
    let guard = 0;
    let m;
    while ((m = regex.exec(text)) !== null && guard++ < 100000) {
      if (isWordBoundaryOk(text, m.index, m[0].length, wholeWord)) {
        count += 1;
      }
      if (m[0] === "") regex.lastIndex += 1;
    }
    regex.lastIndex = 0;
    return count;
  }

  function applyReplacement(text, regex, replacement, wholeWord) {
    if (!text || !regex) return { text: text || "", count: 0 };
    regex.lastIndex = 0;
    let count = 0;
    const result = text.replace(regex, (...args) => {
      const match = args[0];
      const offset = args[args.length - 2];
      const str = args[args.length - 1];
      if (!isWordBoundaryOk(str, offset, match.length, wholeWord)) {
        return match;
      }
      count += 1;
      return replacement;
    });
    regex.lastIndex = 0;
    return { text: result, count };
  }

  function stripSnippetMarkers(snippet) {
    return String(snippet || "").replace(/«|»/g, "").replace(/…+/g, "…").trim();
  }

  function sceneTitleFromHierarchy(sceneUid) {
    const cache = state.hierarchyCache || {};
    const scenes = Array.isArray(cache.scenes) ? cache.scenes : [];
    const scene = scenes.find(s => s.scene_uid === sceneUid);
    if (scene) return scene.title || sceneUid;
    const chapters = Array.isArray(cache.chapters) ? cache.chapters : [];
    const chapter = chapters.find(c => c.chapter_uid === sceneUid);
    return chapter?.title || sceneUid;
  }

  function readOptions() {
    return {
      wholeWord: !!$("findReplaceWholeWord")?.checked,
      regexMode: !!$("findReplaceRegex")?.checked,
      includeFreeform: !!$("findReplaceFreeform")?.checked,
    };
  }

  // --- Local buffer mode -------------------------------------------------
  function runLocalReplace() {
    if (typeof editor?.replaceBufferKeepingBaseline !== "function") {
      setStatus(t("findReplace.editorUnavailable", "Editor is unavailable."), true);
      return;
    }
    const find = $("findReplaceFind")?.value || "";
    const replacement = $("findReplaceReplace")?.value || "";
    const opts = readOptions();
    const compiled = compileFind(find, opts);
    if (compiled.error) { setStatus(compiled.error, true); return; }
    const buffer = editor.getEditorContent ? editor.getEditorContent() : "";
    if (!buffer) { setStatus(t("findReplace.bufferEmpty", "The editor buffer is empty."), true); return; }
    const { text, count } = applyReplacement(buffer, compiled.regex, replacement, opts.wholeWord);
    if (!count) { setStatus(t("findReplace.noMatches", "No matches in the editor buffer."), true); return; }
    editor.replaceBufferKeepingBaseline(text);
    setStatus(t("findReplace.localDone", "Replaced {count} occurrence(s) in the editor buffer. Save as a new Candidate to keep them.", { count }));
  }

  // --- Global preview ----------------------------------------------------
  async function runPreview() {
    const context = captureNavigationContext(state);
    if (!context.branch) {
      setStatus(t("findReplace.selectBranch", "Select a branch first."), true);
      return;
    }
    const find = ($("findReplaceFind")?.value || "").trim();
    const replacement = $("findReplaceReplace")?.value || "";
    const opts = readOptions();
    const compiled = compileFind(find, opts);
    if (compiled.error) { setStatus(compiled.error, true); return; }
    const seq = ++previewSeq;
    setStatus(t("findReplace.searching", "Searching accepted text…"));
    const kinds = opts.includeFreeform
      ? "scene_draft,chapter_draft,freeform_draft"
      : "scene_draft,chapter_draft";
    let results = [];
    try {
      const data = await api("/api/search?branch_uid=" + encodeURIComponent(context.branch)
        + "&q=" + encodeURIComponent(find)
        + "&limit=" + SEARCH_LIMIT + "&kinds=" + kinds);
      if (!isNavigationContextCurrent(state, context) || seq !== previewSeq) return;
      results = Array.isArray(data?.results) ? data.results : [];
    } catch (e) {
      if (isNavigationContextCurrent(state, context) && seq === previewSeq) {
        setStatus(e.message, true);
      }
      return;
    }
    const byTarget = new Map();
    for (const hit of results) {
      const kind = hit.source_kind || "";
      const targetType = kind === "scene_draft" ? "scene"
        : kind === "chapter_draft" ? "chapter" : "freeform";
      const targetUid = hit.parent_uid || "";
      if (!targetUid) continue;
      const key = targetType + ":" + targetUid;
      const existing = byTarget.get(key);
      if (existing) {
        existing.snippets.push(stripSnippetMarkers(hit.snippet));
      } else {
        byTarget.set(key, {
          targetType, targetUid,
          title: hit.title || sceneTitleFromHierarchy(targetUid),
          acceptedUid: hit.source_uid || null,
          snippets: [stripSnippetMarkers(hit.snippet)],
        });
      }
    }
    previewRows = [...byTarget.values()];
    previewFind = find;
    previewReplace = replacement;
    for (const row of previewRows) {
      try {
        const d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch)
          + "&target_type=" + encodeURIComponent(row.targetType)
          + "&target_uid=" + encodeURIComponent(row.targetUid));
        if (!isNavigationContextCurrent(state, context) || seq !== previewSeq) return;
        const drafts = Array.isArray(d?.drafts) ? d.drafts : [];
        const accepted = drafts.find(x => x.status === "accepted") || null;
        row.acceptedUid = accepted?.draft_uid || row.acceptedUid;
        row.acceptedContent = accepted?.content || "";
        row.occurrences = countMatches(row.acceptedContent, compiled.regex, opts.wholeWord);
        row.hasUnaccepted = drafts.some(x => x.status === "candidate" || x.status === "review");
      } catch {
        row.acceptedContent = "";
        row.occurrences = 0;
        row.hasUnaccepted = false;
        row.loadFailed = true;
      }
    }
    if (!isNavigationContextCurrent(state, context) || seq !== previewSeq) return;
    renderPreview();
    const actionable = previewRows.filter(r => r.occurrences > 0).length;
    setStatus(t("findReplace.previewStatus",
      "{scenes} scene(s) in preview · {hits} with matches in accepted text.",
      { scenes: previewRows.length, hits: actionable }));
  }

  function renderPreview() {
    const holder = $("findReplacePreview");
    if (!holder) return;
    holder.replaceChildren();
    if (!previewRows.length) {
      holder.append(el("div", "empty",
        t("findReplace.previewEmpty", "No accepted text matches. Nothing to preview.")));
      syncApplyButton();
      return;
    }
    const list = el("div", "findreplace-list");
    for (const row of previewRows) {
      const item = el("div", "findreplace-item");
      const head = el("div", "topline");
      head.append(el("span", "findreplace-title", row.title || row.targetUid));
      const meta = [];
      meta.push(row.targetType === "freeform"
        ? t("findReplace.freeformTag", "Freeform document")
        : row.targetType === "chapter"
          ? t("findReplace.chapterTag", "Chapter")
          : t("findReplace.sceneTag", "Scene"));
      if (row.occurrences > 0) {
        meta.push(t("findReplace.occurrences", "{count} match(es) in accepted text", { count: row.occurrences }));
      } else if (row.loadFailed) {
        meta.push(t("findReplace.loadFailed", "could not load accepted text"));
      } else {
        meta.push(t("findReplace.noAcceptedMatches", "no matches in accepted text"));
      }
      head.append(el("span", "muted", meta.join(" · ")));
      item.append(head);
      if (row.hasUnaccepted) {
        item.append(el("span", "pill findreplace-pill-warn",
          t("findReplace.unacceptedWarn", "Has unaccepted Candidate(s) — preview covers accepted text only")));
      }
      for (const snippet of row.snippets.slice(0, 2)) {
        if (snippet) item.append(el("p", "muted findreplace-snippet", snippet));
      }
      const openBtn = el("button", "secondary icon-btn quiet", t("findReplace.openScene", "Open"));
      openBtn.type = "button";
      openBtn.dataset.findReplaceOpen = row.targetUid;
      openBtn.dataset.findReplaceType = row.targetType;
      item.append(openBtn);
      list.append(item);
    }
    holder.append(list);
    holder.querySelectorAll("[data-find-replace-open]").forEach(btn => {
      btn.addEventListener("click", () => {
        const type = btn.dataset.findReplaceType;
        const uid = btn.dataset.findReplaceOpen;
        if (type === "scene" && typeof selectSceneFromBoard === "function") {
          void selectSceneFromBoard(uid);
        } else if (type === "chapter" && typeof selectHierarchyTarget === "function") {
          void selectHierarchyTarget("chapter", uid);
        } else if (type === "freeform" && typeof selectDocument === "function") {
          void selectDocument(uid);
        }
      });
    });
    syncApplyButton();
  }

  function syncApplyButton() {
    const btn = $("findReplaceApply");
    if (!btn) return;
    btn.disabled = !previewRows.some(r => r.occurrences > 0);
  }

  // --- Global apply ------------------------------------------------------
  async function runApply() {
    const context = captureNavigationContext(state);
    if (!context.branch) {
      setStatus(t("findReplace.selectBranch", "Select a branch first."), true);
      return;
    }
    const opts = readOptions();
    const compiled = compileFind(previewFind, opts);
    if (compiled.error) { setStatus(compiled.error, true); return; }
    const actionable = previewRows.filter(r => r.occurrences > 0);
    if (!actionable.length) {
      setStatus(t("findReplace.nothingToApply", "Nothing to apply — run a preview first."), true);
      return;
    }
    if (actionable.length > MAX_APPLY_SCENES) {
      setStatus(t("findReplace.tooManyScenes",
        "Too many scenes ({count}). Narrow the search.", { count: actionable.length }), true);
      return;
    }
    const confirmed = await askConfirm({
      title: t("findReplace.applyTitle", "Apply global replace?"),
      message: t("findReplace.applyMessage",
        "Create one new child Candidate per scene ({scenes} scene(s), {hits} match(es)). Accepted text stays untouched; each Candidate needs your Accept to land.",
        { scenes: actionable.length, hits: actionable.reduce((s, r) => s + r.occurrences, 0) }),
      confirmText: t("findReplace.applyConfirm", "Create Candidates"),
    });
    if (!confirmed) return;
    if (!isNavigationContextCurrent(state, context)) return;
    const applyBtn = $("findReplaceApply");
    if (applyBtn) applyBtn.disabled = true;
    let created = 0;
    let failed = 0;
    for (const row of actionable) {
      if (!isNavigationContextCurrent(state, context)) break;
      // Re-fetch at apply time: the preview may be stale (another
      // tab/session could have accepted meanwhile).
      let replaced;
      let parentUid = row.acceptedUid;
      try {
        const d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch)
          + "&target_type=" + encodeURIComponent(row.targetType)
          + "&target_uid=" + encodeURIComponent(row.targetUid));
        const drafts = Array.isArray(d?.drafts) ? d.drafts : [];
        const accepted = drafts.find(x => x.status === "accepted") || null;
        parentUid = accepted?.draft_uid || parentUid;
        const base = accepted?.content || row.acceptedContent || "";
        replaced = applyReplacement(base, compiled.regex, previewReplace, opts.wholeWord);
      } catch {
        failed += 1;
        continue;
      }
      if (!replaced || !replaced.count || !replaced.text.trim()) { failed += 1; continue; }
      try {
        await api("/api/drafts/manual", {
          branch_uid: context.branch,
          target_type: row.targetType,
          target_uid: row.targetUid,
          content: replaced.text,
          parent_draft_uid: parentUid,
          reason: t("findReplace.reason", "Global find & replace: “{find}” → “{replace}”",
            { find: previewFind, replace: previewReplace }),
        });
        created += 1;
      } catch {
        failed += 1;
      }
    }
    if (applyBtn) applyBtn.disabled = false;
    if (!isNavigationContextCurrent(state, context)) return;
    setStatus(
      failed
        ? t("findReplace.applyPartial", "Created {created} Candidate(s); {failed} scene(s) failed.", { created, failed })
        : t("findReplace.applyDone", "Created {created} new Candidate(s). Review and Accept each one to land the change.", { created }),
      failed > 0);
    if (typeof deps.loadDrafts === "function") {
      try { await deps.loadDrafts(); } catch { /* the open target may differ */ }
    }
  }

  function bind() {
    const previewBtn = $("findReplacePreviewBtn");
    const applyBtn = $("findReplaceApply");
    const localBtn = $("findReplaceLocal");
    if (previewBtn) previewBtn.addEventListener("click", () => { void runPreview(); });
    if (applyBtn) applyBtn.addEventListener("click", () => { void runApply(); });
    if (localBtn) localBtn.addEventListener("click", () => runLocalReplace());
    ["findReplaceFind", "findReplaceWholeWord", "findReplaceRegex"].forEach(id => {
      const input = $(id);
      if (input) input.addEventListener("input", () => {
        previewRows = [];
        renderPreview();
      });
    });
  }

  return { bind, runPreview, runLocalReplace, runApply };
}


