// modules/branchcompare.js — Phase 7 slice 6 (п. 335): Cross-Branch Compare
// with word-level inline diff. Compares the ACCEPTED text of the current
// target (scene/chapter/freeform) in the current branch against the accepted
// text of the same target in another branch of the same story. Forks do not
// remap scene/chapter/document UIDs (only draft UIDs), so matching by
// target_uid is exact; a target merged away in the other branch simply has
// no accepted draft there and renders as an honest empty state.
// Rendering is Unified or Split (the shared #diffMode select) over the rich
// segments from web/diff.js: token parts become <del>/<ins> DOM nodes built
// with textContent only, so LLM/manuscript text can never break markup.
// Picking paragraphs (Keep mine / Use theirs per change block) and applying
// creates ONE new child Candidate in the CURRENT branch via
// /api/drafts/manual (parent = current accepted draft); both source
// versions stay immutable and the accepted pointer does not move.
export function createBranchCompareFeature(deps) {
  const { $, api, state, status, notify, loadDrafts,
    captureNavigationContext, isNavigationContextCurrent,
    askConfirm, askText, withLock } = deps;
  let inFlight = false;
  let lastCompare = null; // {context, otherUid, acceptedA, segments, choices:Map, aSideText, fallback}

  function t(key, vars) {
    const v = window.NF_I18N?.t(key, vars);
    return typeof v === "string" && v && v !== key ? v : null;
  }
  function diffApi() { return window.NovelForgeDiff || null; }
  function acceptedDraft(drafts) {
    return (drafts || []).find(x => x.status === "accepted") || null;
  }
  function normLines(text) {
    const t2 = String(text == null ? "" : text).replace(/\r\n?/g, "\n");
    return t2 === "" ? [] : t2.split("\n");
  }
  function setStatus(text, bad) {
    status("branchCompareStatus", text, !!bad);
  }

  // --- Branch list (same story only) ---------------------------------------
  async function refreshBranches() {
    const sel = $("branchCompareSelect");
    if (!sel) return;
    const prev = sel.value;
    let branches = [];
    try {
      const d = await api("/api/branches");
      branches = d.branches || [];
    } catch { branches = []; }
    const current = branches.find(b => b.branch_uid === state.branch);
    const story = current ? current.story_uid : null;
    const others = branches.filter(b => b.branch_uid && b.branch_uid !== state.branch
      && (!story || !b.story_uid || b.story_uid === story));
    sel.replaceChildren();
    for (const b of others) {
      const opt = document.createElement("option");
      opt.value = b.branch_uid;
      opt.textContent = b.branch_uid;
      sel.appendChild(opt);
    }
    if (prev && others.some(b => b.branch_uid === prev)) sel.value = prev;
    if (!others.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = t("app.writingViews.diff.branch.noBranches") || "No other branch in this story";
      sel.appendChild(opt);
    }
    syncButtons();
  }


  // --- Rendering (DOM builders + textContent only) --------------------------
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function markerRow(kind, parts, lineText) {
    // kind: 'equal' | 'delete' | 'insert'. Marker char carries meaning beyond
    // color (same convention as editor.js renderCandidateDiff).
    const row = el("div", "diff-line diff-" + kind);
    const marker = el("span", "diff-marker", kind === "insert" ? "+" : kind === "delete" ? "−" : " ");
    marker.setAttribute("aria-hidden", "true");
    row.appendChild(marker);
    const body = el("span");
    if (parts && parts.length) {
      for (const p of parts) {
        if (p.type === "delete") body.appendChild(el("del", "diff-tok-del", p.value));
        else if (p.type === "insert") body.appendChild(el("ins", "diff-tok-ins", p.value));
        else body.appendChild(document.createTextNode(p.value));
      }
    } else {
      body.textContent = lineText || "";
    }
    row.appendChild(body);
    return row;
  }
  function partsCell(parts, lineText) {
    const td = el("td");
    if (parts && parts.length) {
      for (const p of parts) {
        if (p.type === "delete") td.appendChild(el("del", "diff-tok-del", p.value));
        else if (p.type === "insert") td.appendChild(el("ins", "diff-tok-ins", p.value));
        else td.appendChild(document.createTextNode(p.value));
      }
    } else {
      td.textContent = lineText || " ";
    }
    return td;
  }
  function hunkActions(blockIdx) {
    const wrap = el("div", "diff-hunk-actions");
    const mk = (side, label) => {
      const b = el("button", "secondary", label);
      b.type = "button";
      b.dataset.hunk = String(blockIdx);
      b.dataset.side = side;
      b.setAttribute("aria-pressed", (lastCompare.choices.get(blockIdx) || "a") === side ? "true" : "false");
      b.addEventListener("click", () => {
        lastCompare.choices.set(blockIdx, side);
        wrap.querySelectorAll("button[data-hunk]").forEach(x =>
          x.setAttribute("aria-pressed", x.dataset.side === side ? "true" : "false"));
        syncApplyButton();
      });
      return b;
    };
    wrap.appendChild(mk("a", t("app.writingViews.diff.branch.keepMine") || "Keep mine"));
    wrap.appendChild(mk("b", t("app.writingViews.diff.branch.useTheirs") || "Use theirs"));
    return wrap;
  }
  function renderUnified(out, segments) {
    let blockIdx = -1;
    for (const seg of segments) {
      if (seg.kind === "equal") {
        for (const line of seg.lines) out.appendChild(markerRow("equal", null, line));
        continue;
      }
      blockIdx += 1;
      const block = el("div", "diff-change-block");
      const paired = seg.pairs.length;
      for (const pair of seg.pairs) {
        block.appendChild(markerRow("delete", pair.aParts, pair.a));
        block.appendChild(markerRow("insert", pair.bParts, pair.b));
      }
      for (let i = paired; i < seg.a.length; i++) block.appendChild(markerRow("delete", null, seg.a[i]));
      for (let i = paired; i < seg.b.length; i++) block.appendChild(markerRow("insert", null, seg.b[i]));
      block.appendChild(hunkActions(blockIdx));
      out.appendChild(block);
    }
  }
  function renderSplit(out, segments, labelA, labelB) {
    const table = el("table", "diff-table");
    const thead = el("thead");
    const hrow = el("tr");
    hrow.appendChild(el("th", null, labelA));
    hrow.appendChild(el("th", null, labelB));
    thead.appendChild(hrow);
    table.appendChild(thead);
    const tbody = el("tbody");
    for (const seg of segments) {
      if (seg.kind === "equal") {
        for (const line of seg.lines) {
          const tr = el("tr");
          tr.appendChild(partsCell(null, line));
          tr.appendChild(partsCell(null, line));
          tbody.appendChild(tr);
        }
        continue;
      }
      const paired = seg.pairs.length;
      for (const pair of seg.pairs) {
        const tr = el("tr");
        tr.appendChild(partsCell(pair.aParts, pair.a));
        tr.appendChild(partsCell(pair.bParts, pair.b));
        tbody.appendChild(tr);
      }
      const extra = Math.max(seg.a.length, seg.b.length) - paired;
      for (let i = 0; i < extra; i++) {
        const tr = el("tr");
        tr.appendChild(partsCell(null, seg.a[paired + i]));
        tr.appendChild(partsCell(null, seg.b[paired + i]));
        tbody.appendChild(tr);
      }
    }
    table.appendChild(tbody);
    out.appendChild(table);
  }
  function mergedText() {
    if (!lastCompare) return "";
    const out = [];
    let blockIdx = -1;
    for (const seg of lastCompare.segments) {
      if (seg.kind === "equal") { out.push(...seg.lines); continue; }
      blockIdx += 1;
      out.push(...((lastCompare.choices.get(blockIdx) || "a") === "b" ? seg.b : seg.a));
    }
    return out.join("\n");
  }
  function syncApplyButton() {
    const btn = $("applyBranchMergeBtn");
    if (!btn) return;
    btn.hidden = !lastCompare;
    btn.disabled = !lastCompare || inFlight || mergedText() === lastCompare.aSideText;
  }

  // --- Compare --------------------------------------------------------------
  async function runCompare() {
    if (inFlight) return;
    const sel = $("branchCompareSelect");
    const otherUid = sel ? sel.value : "";
    if (!state.branch || !state.targetUid) {
      notify(t("app.writingViews.diff.branch.selectTargetFirst") || "Select a branch and writing target first.", true);
      return;
    }
    if (!otherUid || otherUid === state.branch) {
      notify(t("app.writingViews.diff.branch.pickBranch") || "Pick another branch of this story first.", true);
      return;
    }
    const diff = diffApi();
    if (!diff || typeof diff.diffRich !== "function") {
      setStatus(t("app.writingViews.diff.branch.diffUnavailable") || "Diff module unavailable", true);
      return;
    }
    const context = captureNavigationContext(state);
    inFlight = true;
    syncButtons(); syncApplyButton();
    try {
      const qs = (b) => "/api/drafts?branch_uid=" + encodeURIComponent(b)
        + "&target_type=" + encodeURIComponent(context.targetType)
        + "&target_uid=" + encodeURIComponent(context.targetUid);
      const [respA, respB] = await Promise.all([api(qs(context.branch)), api(qs(otherUid))]);
      if (!isNavigationContextCurrent(state, context)) return;
      const acceptedA = acceptedDraft(respA.drafts || []);
      const acceptedB = acceptedDraft(respB.drafts || []);
      const out = $("branchDiffOutput");
      if (out) out.replaceChildren();
      lastCompare = null;
      if (!acceptedA) {
        const msg = t("app.writingViews.diff.branch.noAcceptedA") || "No accepted text in this branch for the current target; accept a Candidate first.";
        setStatus(msg, true);
        if (out) out.appendChild(el("div", "empty", msg));
        return;
      }
      if (!acceptedB) {
        const msg = t("app.writingViews.diff.branch.noAcceptedB", { branch: otherUid })
          || ("No accepted text in branch " + otherUid + " for this target (it may be merged away there).");
        setStatus(msg, true);
        if (out) out.appendChild(el("div", "empty", msg));
        return;
      }
      const aText = String(acceptedA.content ?? "");
      const bText = String(acceptedB.content ?? "");
      const aLines = normLines(aText), bLines = normLines(bText);
      if (aLines.join("\n") === bLines.join("\n")) {
        const msg = t("app.writingViews.diff.branch.identical") || "Accepted texts are identical — nothing to pick.";
        setStatus(msg, false);
        if (out) out.appendChild(el("div", "empty", msg));
        return;
      }
      const segments = diff.diffRich(aText, bText);
      const fallback = segments.some(s => s.kind === "change" && s.pairs.some(p => !p.tokenized));
      lastCompare = {
        context, otherUid, acceptedA, segments,
        choices: new Map(), aSideText: aLines.join("\n"), fallback,
      };
      const split = $("diffMode") && $("diffMode").value === "side-by-side";
      if (out) {
        if (split) renderSplit(out, segments, context.branch, otherUid);
        else renderUnified(out, segments);
      }
      let msg = t("app.writingViews.diff.branch.done", { branch: otherUid })
        || ("Compared with branch " + otherUid + ". Pick paragraphs, then create a Candidate.");
      if (fallback) msg += " " + (t("app.writingViews.diff.branch.fallbackNote")
        || "Some lines are too long for word-level diff and show at line level.");
      if (split) msg += " " + (t("app.writingViews.diff.branch.hintSplit")
        || "Side-by-side is review-only — switch Diff mode to Inline to pick paragraphs.");
      setStatus(msg, false);
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) setStatus(e.message, true);
    } finally {
      inFlight = false;
      syncButtons(); syncApplyButton();
    }
  }

  // --- Apply picked paragraphs as a new child Candidate ---------------------
  async function askReason() {
    const reason = await askText({
      title: t("app.writingViews.diff.branch.reasonTitle") || "Audit reason",
      label: t("app.writingViews.diff.branch.reasonLabel") || "Reason (required)",
      message: t("app.writingViews.diff.branch.reasonLabel") || "Reason (required)",
    });
    if (reason == null) return null;
    const trimmed = String(reason).trim();
    if (!trimmed) {
      notify(t("app.writingViews.diff.branch.reasonRequired") || "An audit reason is required.", true);
      return null;
    }
    return trimmed;
  }
  async function applyMerge() {
    if (inFlight || !lastCompare) return;
    if (!isNavigationContextCurrent(state, lastCompare.context)) {
      notify(t("app.writingViews.diff.branch.stale") || "Context changed — compare again before applying.", true);
      return;
    }
    const content = mergedText();
    if (content === lastCompare.aSideText) {
      notify(t("app.writingViews.diff.branch.identical") || "Accepted texts are identical — nothing to pick.", true);
      return;
    }
    const context = lastCompare.context;
    const otherUid = lastCompare.otherUid;
    inFlight = true;
    syncButtons(); syncApplyButton();
    try {
      const ok = await askConfirm({
        title: t("app.writingViews.diff.branch.applyTitle") || "Create Candidate from picked paragraphs?",
        message: t("app.writingViews.diff.branch.applyMessage", { branch: otherUid })
          || ("A new Candidate will be created in this branch from the paragraphs you picked from branch " + otherUid + ". Both branch versions stay unchanged; accepting it remains a separate explicit step."),
      });
      if (!ok || !isNavigationContextCurrent(state, context)) return;
      const reason = await askReason();
      if (reason == null || !isNavigationContextCurrent(state, context)) return;
      const d = await api("/api/drafts/manual", {
        branch_uid: context.branch,
        target_type: context.targetType,
        target_uid: context.targetUid,
        content,
        parent_draft_uid: lastCompare.acceptedA.draft_uid,
        reason,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      setStatus((t("app.writingViews.diff.branch.applied") || "Candidate created from picked paragraphs")
        + " · " + (d.draft?.draft_uid || ""), false);
      notify(t("app.writingViews.diff.branch.applied") || "Candidate created from picked paragraphs");
      if (loadDrafts) await loadDrafts();
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) setStatus(e.message, true);
    } finally {
      inFlight = false;
      syncButtons(); syncApplyButton();
    }
  }

  function syncButtons() {
    const btn = $("compareBranchesBtn");
    const sel = $("branchCompareSelect");
    const ready = !!state.branch && !!state.targetUid && !!(sel && sel.value);
    if (btn) btn.disabled = inFlight || !ready;
    if (sel) sel.disabled = inFlight || !state.branch;
  }

  function bind() {
    const btn = $("compareBranchesBtn");
    const applyBtn = $("applyBranchMergeBtn");
    if (btn) btn.addEventListener("click", () => { withLock ? withLock("compareBranchesBtn", runCompare) : runCompare(); });
    if (applyBtn) applyBtn.addEventListener("click", () => { withLock ? withLock("applyBranchMergeBtn", applyMerge) : applyMerge(); });
    const modeSel = $("diffMode");
    if (modeSel) modeSel.addEventListener("change", () => { if (lastCompare) runCompare(); });
    // Target/branch switches re-render the desk without a dedicated hook, so
    // re-sync on selectionchange and editor replacement (slice 5 pattern);
    // a stale comparison is invalidated by the navigation-context guard.
    document.addEventListener("selectionchange", () => syncButtons());
    document.addEventListener("nf-editor-content-replaced", () => { syncButtons(); refreshBranches(); });
    refreshBranches();
    syncButtons(); syncApplyButton();
  }

  return { bind, runCompare, applyMerge, refreshBranches, syncButtons, _test: { mergedText, acceptedDraft, normLines } };
}
