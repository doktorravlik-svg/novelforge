// Editor/Candidate feature module. Candidate state is private to this domain.
export function createEditor(deps) {
  const { api, $, esc, status, state, captureNavigationContext, isNavigationContextCurrent, updateEditorWordCount, diff, getEditorContent, setEditorContent } = deps;
  let drafts = [];
  let selected = null;

  function provenanceBadgeLabel(sourceType) {
    switch (sourceType) {
      case "generation": return window.NF_I18N?.t("editor.provenance.ai") || "AI Candidate";
      case "revision": return window.NF_I18N?.t("editor.provenance.revision") || "Manual Patch";
      case "manual": return window.NF_I18N?.t("editor.provenance.human") || "Human";
      default: return sourceType || "—";
    }
  }

  async function loadDrafts() {
    if (!state.branch || !state.targetUid) return;
    const context = captureNavigationContext(state);
    let d;
    try {
      d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + encodeURIComponent(context.targetType) + "&target_uid=" + encodeURIComponent(context.targetUid));
    } catch (e) {
      if (!isNavigationContextCurrent(state, context)) return;
      drafts = []; selected = null;
      $("drafts").innerHTML = '<div class="empty">' + (window.NF_I18N?.t('editor.couldNotLoadCandidates') || 'Could not load Candidates.') + '</div>';
      status("genStatus", e.message, true);
      return;
    }
    if (!isNavigationContextCurrent(state, context)) return;
    drafts = d.drafts || [];
    if (selected && !drafts.some(x => x.draft_uid === selected)) selected = null;
    $("draftCount").textContent = window.NF_I18N ? window.NF_I18N.t("inspector.candidates.count", {count: drafts.length}) : drafts.length + " versions";
    $("agentSourceDraft").innerHTML = '<option value="">'+(window.NF_I18N?.t("inspector.agents.roles.run.selectSource")||"Select source Candidate…")+'</option>' + drafts.map(x => '<option value="' + esc(x.draft_uid) + '">v' + esc(x.version_no) + ' · ' + esc(x.status) + ' · ' + esc(x.draft_uid.slice(0, 18)) + '</option>').join("");
    if (selected) $("agentSourceDraft").value = selected;
    $("revision").innerHTML = '<option value="">'+(window.NF_I18N?.t("editor.generate.newGeneration")||"New generation (no revision source)")+'</option>' + drafts.map(x => '<option value="' + esc(x.draft_uid) + '">v' + esc(x.version_no) + ' · ' + esc(x.status) + ' · ' + esc(x.draft_uid.slice(0, 18)) + '</option>').join("");
    const prevA = $("compareA").value;
    const prevB = $("compareB").value;
    $("compareA").innerHTML = drafts.map(x => '<option value="' + esc(x.draft_uid) + '">v' + esc(x.version_no) + ' · ' + esc(x.status) + '</option>').join("");
    $("compareB").innerHTML = drafts.map(x => '<option value="' + esc(x.draft_uid) + '">v' + esc(x.version_no) + ' · ' + esc(x.status) + '</option>').join("");
    if (drafts.length < 2) {
      $("diffOutput").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("editor.needTwoVersions", {count: drafts.length}) || ("At least 2 versions (Candidates) are needed for comparison. Available: " + drafts.length + ".")) + '</div>';
    } else {
      if (prevA && drafts.some(x => x.draft_uid === prevA)) $("compareA").value = prevA;
      else if (drafts.length >= 2) $("compareA").value = drafts[0].draft_uid;
      if (prevB && drafts.some(x => x.draft_uid === prevB)) $("compareB").value = prevB;
      else if (drafts.length >= 2) $("compareB").value = drafts[drafts.length - 1].draft_uid;
      compareCandidates();
    }
    $("drafts").innerHTML = drafts.length
      ? drafts.slice().reverse().map(x => '<div class="draft ' + (selected === x.draft_uid ? "selected" : "") + '" data-draft="' + esc(x.draft_uid) + '"><div class="topline"><b>Version ' + esc(x.version_no) + '</b><span class="pill">' + esc(x.status) + '</span><span class="pill provenance">' + esc(provenanceBadgeLabel(x.source_type)) + '</span></div><p class="muted">' + esc(x.draft_uid) + ' · ' + esc(x.created_at) + (x.parent_draft_uid ? ' · parent: ' + esc(x.parent_draft_uid) : ' · ' + (window.NF_I18N?.t('editor.draftCard.rootCandidate') || 'root Candidate')) + '</p><pre>' + esc(x.content) + '</pre><div class="toolbar"><button class="secondary" data-action="select" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.select") || "Edit / inspect") + '</button>' + (x.status === "candidate" ? '<button class="secondary" data-action="review" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.review") || "Review") + '</button>' : "") + (["candidate", "review"].includes(x.status) ? '<button class="secondary danger" data-action="reject" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.reject") || "Reject") + '</button><button data-action="accept" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.accept") || "Accept") + '</button>' : "") + '</div></div>').join("")
      : '<div class="empty">' + (window.NF_I18N?.t('editor.noCandidatesYet') || 'No Candidates yet. Write an instruction above and generate, or create a manual revision.') + '</div>';
    $("drafts").querySelectorAll("[data-action]").forEach(b => b.onclick = () => draftAction(b.dataset.action, b.dataset.id));
  }

  async function draftAction(action, uid) {
    try {
      if (action === "select") {
        if (state.editorDirty) {
          const ok = window.confirm(window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?");
          if (!ok) return;
        }
        selected = uid;
        const d = drafts.find(x => x.draft_uid === uid);
        setEditorContent(d?.content || "");
        state.editorDirty = false;
        state.editorOriginalContent = d?.content || "";
        updateEditorWordCount();
        $("revision").value = uid;
        if (deps.showEditor) deps.showEditor();
        highlightSelectedDraft(uid);
        return;
      }
      const reason = action === "accept" ? (window.NF_I18N?.t("editor.authorAcceptedCandidate") || "Author accepted Candidate") : action === "reject" ? (window.NF_I18N?.t("editor.authorRejectedCandidate") || "Author rejected Candidate") : (window.NF_I18N?.t("editor.authorSentToReview") || "Author sent Candidate to review");
      const context = captureNavigationContext(state);
      await api("/api/drafts/" + encodeURIComponent(uid) + "/" + action, { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, reason });
      if (!isNavigationContextCurrent(state, context)) return;
      status("genStatus", (window.NF_I18N?.t("editor.candidate") || "Candidate ") + action + " " + (window.NF_I18N?.t("agents.completed") || "completed"));
      state.editorDirty = false;
      state.editorOriginalContent = "";
      await loadDrafts();
    } catch (e) {
      status("genStatus", e.message, true);
    }
  }

  function renderCandidateDiff(a, b) {
    if (!window.NovelForgeDiff?.diffLines) { $("diffOutput").textContent = window.NF_I18N?.t("editor.diffUnavailable") || "Diff module unavailable"; return; }
    const diff = window.NovelForgeDiff;
    const edits = diff.diffLines(String(a.content ?? ""), String(b.content ?? ""));
    if ($("diffMode").value === "side-by-side") {
      let rows = [], left = [], right = [];
      const flush = () => {
        for (let i = 0; i < Math.max(left.length, right.length); i++) {
          const l = left[i] === undefined ? "\u00A0" : esc(left[i]) || "\u00A0";
          const r = right[i] === undefined ? "\u00A0" : esc(right[i]) || "\u00A0";
          rows.push("<tr><td>" + l + "</td><td>" + r + "</td></tr>");
        }
        left = []; right = [];
      };
      for (const e of edits) {
        if (e.type === "equal") {
          flush();
          const v = esc(e.value);
          rows.push("<tr><td>" + v + "</td><td>" + v + "</td></tr>");
        } else if (e.type === "delete") left.push(e.value);
        else right.push(e.value);
      }
      flush();
      $("diffOutput").innerHTML = "<table class=diff-table><thead><tr><th>" + (window.NF_I18N?.t("editor.versionA") || "Version A") + "</th><th>" + (window.NF_I18N?.t("editor.versionB") || "Version B") + "</th></tr></thead><tbody>" + rows.join("") + "</tbody></table>";
    } else {
      $("diffOutput").innerHTML = edits.map(e => '<div class="diff-' + e.type + '">' + esc(e.value) + '</div>').join("");
    }
  }

  function compareCandidates() {
    const a = drafts.find(x => x.draft_uid === $("compareA").value);
    const b = drafts.find(x => x.draft_uid === $("compareB").value);
    if (!a || !b) { $("diffOutput").textContent = window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions"; return; }
    if (a.draft_uid === b.draft_uid) { $("diffOutput").textContent = window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions"; return; }
    renderCandidateDiff(a, b);
  }

  async function saveRevision() {
    try {
      if (!state.branch || !state.targetUid) throw new Error(window.NF_I18N?.t("editor.selectBranchAndTarget") || "Select a branch and writing target first");
      const content = getEditorContent();
      if (!content.trim()) throw new Error(window.NF_I18N?.t("editor.candidateTextEmpty") || "Candidate text is empty");
      const context = captureNavigationContext(state);
      const d = await api("/api/drafts/manual", { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, content, parent_draft_uid: selected, reason: $("editReason").value });
      if (!isNavigationContextCurrent(state, context)) return;
      selected = d.draft.draft_uid;
      status("genStatus", window.NF_I18N?.t("editor.newCandidateSaved") || "New immutable Candidate saved");
      state.editorDirty = false;
      state.editorOriginalContent = content;
      $("editReason").value = "manual author revision";
      await loadDrafts();
      const created = drafts.find(x => x.draft_uid === selected);
      setEditorContent(created?.content || content);
      updateEditorWordCount();
    } catch (e) {
      status("genStatus", e.message, true);
    }
  }

  function bind() {
    $("compare").onclick = compareCandidates;
    $("diffMode").onchange = compareCandidates;
    $("compareA").onchange = compareCandidates;
    $("compareB").onchange = compareCandidates;
    $("saveRevision").onclick = saveRevision;
  }

  function highlightSelectedDraft(uid) {
    $("drafts").querySelectorAll("[data-draft]").forEach(el => {
      el.classList.toggle("selected", el.dataset.draft === uid);
    });
  }

  async function openDraft(uid) {
    if (!uid) return null;
    if (state.editorDirty) {
      const ok = window.confirm(window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?");
      if (!ok) return null;
    }
    const context = captureNavigationContext(state);
    if (!drafts.some(item => item.draft_uid === uid)) await loadDrafts();
    if (!isNavigationContextCurrent(state, context)) return null;
    const draft = drafts.find(item => item.draft_uid === uid);
    if (!draft) return null;
    selected = uid;
    setEditorContent(draft.content || "");
    state.editorDirty = false;
    state.editorOriginalContent = draft.content || "";
    updateEditorWordCount();
    $("revision").value = uid;
    highlightSelectedDraft(uid);
    return draft;
  }

  function clearSelection() { selected = null; }
  function resetForBranch() { drafts = []; selected = null; }
  function getSelected() { return selected; }

  return { loadDrafts, draftAction, renderCandidateDiff, bind, clearSelection, resetForBranch, getSelected, openDraft, saveRevision };
}
