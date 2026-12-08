// Navigator feature module. Keeps branch/document/tree navigation separate from the app composition root.
export function createNavigator(deps) {
  const {
    api, $, esc, status, state,
    selectBranch, saveUIPrefs, clearTargetDetails, clearEditorSelection, updateEditorWordCount,
    cancelActiveRoleForNavigation, loadDrafts, loadDetails, loadTimeline, loadChapterBoard,
    advanceNavigationContext, ask, setEditorContent,
  } = deps;
  async function loadBranches() {
    const d = await api("/api/branches");
    $("branches").innerHTML = d.branches.length
      ? '<label for="branchSelector">' + (window.NF_I18N?.t("navigator.activeBranch") || "Active branch") + '</label><select id="branchSelector"><option value="">' + (window.NF_I18N?.t("navigator.chooseBranch") || "Choose a branch…") + '</option>' + d.branches.map(b => '<option value="' + esc(b.branch_uid) + '">' + esc(b.branch_uid) + ' · ' + esc(b.story_uid) + ' · v' + esc(b.state_version) + '</option>').join("") + '</select>'
      : '<div class="empty">' + (window.NF_I18N?.t("navigator.noBranchesYet") || "No branches yet. Create one to begin.") + '</div>';
    if ($("branchSelector")) $("branchSelector").value = state.branch || "";
    if ($("branchSelector")) $("branchSelector").onchange = () => {
      if ($("branchSelector").value) selectBranch($("branchSelector").value);
    };
  }

  async function loadHierarchy() {
    if (!state.branch) { $("hierarchy").innerHTML = ""; return; }
    const branchSnapshot = state.branch;
    const d = await api("/api/hierarchy?branch_uid=" + encodeURIComponent(branchSnapshot));
    if (state.branch !== branchSnapshot) return;
    const h = d.hierarchy;
    const add = (type, id) => '<button class="secondary" data-add="' + type + '" data-parent="' + esc(id) + '">' + (window.NF_I18N?.t('navigator.addNode', {type: type}) || ('+ ' + type)) + '</button>';
    const unsavedMarker = (type, uid) => (state.targetType === type && state.targetUid === uid && state.editorDirty) ? '<span class="pill unsaved" title="Unsaved changes">●</span>' : '';
    const node = (type, title, actions, uid) => '<div class="item"><div class="topline"><b>' + esc(title) + '</b><span class="pill">' + type + '</span>' + unsavedMarker(type, uid) + '</div><div class="toolbar">' + actions + '</div></div>';
    let out = "";
    if (!h.project) {
      out = '<div class="empty">' + (window.NF_I18N?.t("navigator.noProjectYet") || "No Project yet.") + '</div><button data-add="project" data-parent="">' + (window.NF_I18N?.t("navigator.createProject") || "Create Project") + '</button>';
    } else {
      out += node("project", h.project.title, add("series", h.project.project_uid) + add("book", h.project.project_uid), h.project.project_uid);
      for (const s of h.series) out += node("series", s.title, add("book", s.series_uid), s.series_uid);
      for (const b of h.books) out += node("book", b.title, add("arc", b.book_uid) + add("chapter", b.book_uid), b.book_uid);
      for (const a of h.arcs) out += node("arc", a.title, add("chapter", a.arc_uid), a.arc_uid);
      for (const c of h.chapters) out += node("chapter", (window.NF_I18N?.t("navigator.chapterLabel") || "Chapter") + " " + c.chapter_number + " · " + c.title, '<button class="secondary" data-target="chapter" data-id="' + esc(c.chapter_uid) + '">' + (window.NF_I18N?.t("navigator.writeInChapter") || "Write in chapter") + '</button>' + add("scene", c.chapter_uid), c.chapter_uid);
      for (const s of h.scenes) out += node("scene", (window.NF_I18N?.t("navigator.sceneLabel") || "Scene") + " " + s.scene_number + " · " + s.title, '<button class="secondary" data-target="scene" data-id="' + esc(s.scene_uid) + '">' + (window.NF_I18N?.t("navigator.writeInScene") || "Write in scene") + '</button>', s.scene_uid);
    }
    $("hierarchy").innerHTML = out;
    $("hierarchy").querySelectorAll("[data-add]").forEach(b => b.onclick = () => addHierarchy(b.dataset.add, b.dataset.parent));
    $("hierarchy").querySelectorAll("[data-target]").forEach(b => b.onclick = () => selectHierarchyTarget(b.dataset.target, b.dataset.id));
  }

  async function addHierarchy(type, parent) {
    try {
      if (!state.branch) throw new Error(window.NF_I18N?.t("navigator.selectBranchFirst") || "Select a branch first");
      const title = ask((window.NF_I18N?.t("navigator.nameFor") || "Name for") + " " + type + ":");
      if (!title || !title.trim()) return;
      await api("/api/hierarchy", { branch_uid: state.branch, object_type: type, parent_uid: parent || null, title: title.trim() });
      await loadHierarchy();
      status("genStatus", window.NF_I18N?.t("navigator.nodeCreated", {type: type}) || (type + " created"));
    } catch (e) {
      status("genStatus", e.message, true);
    }
  }

  async function selectHierarchyTarget(type, uid) {
    if (type !== state.targetType || uid !== state.targetUid) {
      const navigationEpoch = advanceNavigationContext(state);
      await cancelActiveRoleForNavigation();
      if (state.navigationEpoch !== navigationEpoch) return;
    }
    state.targetType = type;
    state.targetUid = uid;
    saveUIPrefs();
    state.documentUid = null;
    clearEditorSelection();
    clearTargetDetails();
    setEditorContent("");
    updateEditorWordCount();
    renderTarget();
    await loadDrafts();
    await loadDetails();
    await loadTimeline();
    if (state.writingView === "timeline") await loadChapterBoard();
  }

  async function loadDocuments() {
    if (!state.branch) { $("documents").innerHTML = ""; return; }
    const branchSnapshot = state.branch;
    const d = await api("/api/documents?branch_uid=" + encodeURIComponent(branchSnapshot));
    if (state.branch !== branchSnapshot) return;
    $("documents").innerHTML = d.documents.length
      ? d.documents.map(x => '<div class="item ' + (state.documentUid === x.document_uid ? "active" : "") + '" data-doc="' + esc(x.document_uid) + '"><b>' + esc(x.title || (window.NF_I18N?.t("navigator.untitledDocument") || "Untitled document")) + '</b><p class="muted">' + esc(x.document_uid) + ' · ' + esc(x.status) + '</p></div>').join("")
      : '<div class="empty">' + (window.NF_I18N?.t("navigator.noFreeformDocuments") || "No Freeform documents in this branch.") + '</div>';
    $("documents").querySelectorAll("[data-doc]").forEach(n => n.onclick = () => selectDocument(n.dataset.doc));
    if (state.documentUid && !d.documents.some(x => x.document_uid === state.documentUid)) state.documentUid = null;
    renderTarget();
    if (state.documentUid) await loadDrafts();
    else if (!state.targetUid) $("drafts").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("navigator.selectDocument") || "Select a document.") + '</div>';
  }

  async function selectDocument(uid) {
    if (state.targetType !== "freeform" || uid !== state.targetUid) {
      const navigationEpoch = advanceNavigationContext(state);
      await cancelActiveRoleForNavigation();
      if (state.navigationEpoch !== navigationEpoch) return;
    }
    state.documentUid = uid;
    state.targetType = "freeform";
    state.targetUid = uid;
    saveUIPrefs();
    clearEditorSelection();
    clearTargetDetails();
    setEditorContent("");
    updateEditorWordCount();
    renderTarget();
    await loadDocuments();
    $("detailsStatus").textContent = window.NF_I18N?.t("navigator.freeformNotApplicable") || "Freeform target — structural metadata is not applicable";
    $("notesList").innerHTML = "";
    $("beatsList").innerHTML = "";
  }

  function renderTarget() {
    const unsavedText = state.editorDirty ? " · " + (window.NF_I18N?.t("editor.unsaved") || "Unsaved") : "";
    $("targetInfo").textContent = state.targetUid ? (window.NF_I18N?.t("navigator.targetSelected", {type: state.targetType}) || (state.targetType + " selected")) + unsavedText : (window.NF_I18N?.t("navigator.noTargetSelected") || "No target selected");
    $("workTitle").textContent = window.NF_I18N?.t("navigator.writingWorkspace") || "Writing workspace";
    const structural = state.targetType === "scene" || state.targetType === "chapter";
    $("loadDetails").disabled = !structural;
    $("saveMetadata").disabled = !structural;
    $("saveOutline").disabled = !structural;
    $("sceneExtras").classList.toggle("hidden", state.targetType !== "scene");
  }

  return { loadBranches, loadHierarchy, addHierarchy, selectHierarchyTarget, loadDocuments, selectDocument, renderTarget };
}
