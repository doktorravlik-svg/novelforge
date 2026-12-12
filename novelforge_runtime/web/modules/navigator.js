// Navigator feature module. Keeps branch/document/tree navigation separate from the app composition root.
export function createNavigator(deps) {
  async function confirmDiscardUnsaved() {
    if (!state.editorDirty) return true;
    return deps.askConfirm({
      title: window.NF_I18N?.t("editor.unsavedChangesTitle"),
      message: window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?",
      confirmText: window.NF_I18N?.t("editor.discardChanges"),
    });
  }
  const {
    api, $, $$, esc, status, notify, state,
    selectBranch, saveUIPrefs, clearTargetDetails, clearEditorSelection, updateEditorWordCount,
    cancelActiveRoleForNavigation, loadDrafts, loadDetails, loadTimeline, loadChapterBoard,
    advanceNavigationContext, setEditorContent,
  } = deps;
  async function loadBranches() {
    const d = await api("/api/branches");
    // Human label: project/book title when the hierarchy cache knows it,
    // otherwise the branch UID tail. Full UID stays in the option title so
    // diagnostics can still copy it; version is shown separately.
    const bookTitle = (state.hierarchyCache?.books || [])[0]?.title || state.hierarchyCache?.project?.title || "";
    const branchLabel = (b) => {
      const label = bookTitle || b.story_uid || b.branch_uid;
      const tail = String(b.branch_uid || "").replace(/[^A-Za-z0-9]/g, "").slice(-6);
      return bookTitle && tail ? label + " · …" + tail : label;
    };
    $("branches").innerHTML = d.branches.length
      ? '<label for="branchSelector">' + (window.NF_I18N?.t("navigator.activeBranch") || "Active branch") + '</label><select id="branchSelector"><option value="">' + (window.NF_I18N?.t("navigator.chooseBranch") || "Choose a branch…") + '</option>' + d.branches.map(b => '<option value="' + esc(b.branch_uid) + '">' + esc(branchLabel(b)) + '</option>').join("") + '</select>'
      : '<div class="empty">' + (window.NF_I18N?.t("navigator.noBranchesYet") || "No branches yet. Create one to begin.") + '</div>';
    const branchSelect = $("branchSelector");
    if (branchSelect) {
      branchSelect.querySelectorAll("option").forEach(o => {
        const b = d.branches.find(x => x.branch_uid === o.value);
        if (b) o.title = String(b.branch_uid) + " · v" + String(b.state_version);
      });
    }
    if ($("branchSelector")) $("branchSelector").value = state.branch || "";
    if ($("branchSelector")) $("branchSelector").onchange = async () => {
      const nextBranch = $("branchSelector").value;
      if (!nextBranch) return;
      if (!(await confirmDiscardUnsaved())) {
        $("branchSelector").value = state.branch || "";
        return;
      }
      selectBranch(nextBranch, { assumeDirtyConfirmed: true });
    };
  }

  async function loadHierarchy() {
    if (!state.branch) { $("hierarchy").innerHTML = ""; return; }
    const branchSnapshot = state.branch;
    const d = await api("/api/hierarchy?branch_uid=" + encodeURIComponent(branchSnapshot));
    if (state.branch !== branchSnapshot) return;
    const h = d.hierarchy;
    state.hierarchyCache = h;
    const add = (type, id) => '<button class="secondary icon-btn" data-add="' + type + '" data-parent="' + esc(id) + '" title="' + esc(window.NF_I18N?.t('navigator.addNodeHint', {type: type}) || ('Add a ' + type + ' under this parent')) + '" aria-label="' + esc(window.NF_I18N?.t('navigator.addNodeHint', {type: type}) || ('Add a ' + type + ' under this parent')) + '"><span aria-hidden="true">+</span></button>';
    const nodeTypeLabel = (type) => {
      const key = "navigator.nodeTypes." + type;
      const label = window.NF_I18N?.t(key);
      return label && label !== key ? label : type;
    };
    const unsavedMarker = (type, uid) => (state.targetType === type && state.targetUid === uid && state.editorDirty)
      ? '<span class="pill unsaved" title="' + esc(window.NF_I18N?.t("editor.unsaved") || "Unsaved changes") + '">● ' + esc(window.NF_I18N?.t("editor.unsaved") || "Unsaved") + '</span>' : '';
    // The container is a plain group (no role="button"): being a button while
    // containing real <button> children broke AT semantics — the aria-label
    // replaced the whole subtree, losing type pill, unsaved marker and the
    // nested actions. The title is its own button that selects the node.
    const node = (type, title, actions, uid) => '<div class="item hierarchy-node' + (state.targetType === type && state.targetUid === uid ? " active" : "") + '" data-node-target="' + esc(type) + '" data-node-id="' + esc(uid) + '"><div class="topline"><button type="button" class="node-title" data-node-select="' + esc(type) + '" data-node-select-id="' + esc(uid) + '">' + esc(title) + '</button><span class="pill">' + esc(nodeTypeLabel(type)) + '</span>' + unsavedMarker(type, uid) + '</div><div class="toolbar">' + actions + '</div></div>';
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
    renderBreadcrumb();
    $$("[data-add]", $("hierarchy")).forEach(b => b.onclick = () => addHierarchy(b.dataset.add, b.dataset.parent));
    $$("[data-target]", $("hierarchy")).forEach(b => b.onclick = () => selectHierarchyTarget(b.dataset.target, b.dataset.id));
    $$("[data-node-select]", $("hierarchy")).forEach(b => b.onclick = () => selectHierarchyTarget(b.dataset.nodeSelect, b.dataset.nodeSelectId));
    // Mouse convenience: clicking the node body (not a button) also selects
    // it; keyboard users tab to the title button — no fake button role.
    $$("[data-node-target]", $("hierarchy")).forEach(n => {
      n.onclick = (ev) => { if (!ev.target.closest("button")) selectHierarchyTarget(n.dataset.nodeTarget, n.dataset.nodeId); };
    });
  }

  async function addHierarchy(type, parent) {
    try {
      if (!state.branch) throw new Error(window.NF_I18N?.t("navigator.selectBranchFirst") || "Select a branch first");
      const nodeTypeKey = "navigator.nodeTypes." + type;
      const nodeTypeLabel = window.NF_I18N?.t(nodeTypeKey);
      const typeLabel = nodeTypeLabel && nodeTypeLabel !== nodeTypeKey ? nodeTypeLabel : type;
      const title = await deps.askText({
        title: window.NF_I18N?.t("navigator.addNode"),
        message: (window.NF_I18N?.t("navigator.nameFor") || "Name for") + " " + typeLabel + ":",
        label: window.NF_I18N?.t("navigator.nodeName"),
      });
      if (!title || !title.trim()) return;
      await api("/api/hierarchy", { branch_uid: state.branch, object_type: type, parent_uid: parent || null, title: title.trim() });
      await loadHierarchy();
      const createdTypeKey = "navigator.nodeTypes." + type;
      const createdType = window.NF_I18N?.t(createdTypeKey);
      const createdLabel = createdType && createdType !== createdTypeKey ? createdType : type;
      const created = window.NF_I18N?.t("navigator.nodeCreated", {type: createdLabel});
      notify(created && created !== "navigator.nodeCreated" ? created : createdLabel + " created");
    } catch (e) {
      notify(e.message, true);
    }
  }

  async function selectHierarchyTarget(type, uid) {
    const isTargetChanged = type !== state.targetType || uid !== state.targetUid;
    if (isTargetChanged && !(await confirmDiscardUnsaved())) {
      // Revert branch selector if needed
      if ($("branchSelector")) $("branchSelector").value = state.branch || "";
      return;
    }

    let navigationEpoch = state.navigationEpoch;
    if (isTargetChanged) {
      navigationEpoch = advanceNavigationContext(state);
      await cancelActiveRoleForNavigation();
      if (state.navigationEpoch !== navigationEpoch) return;
    }

    state.targetType = type;
    state.targetUid = uid;
    state.documentUid = null;
    state.editorDirty = false;
    state.editorOriginalContent = "";
    saveUIPrefs();
    clearEditorSelection();
    clearTargetDetails();
    setEditorContent("");
    updateEditorWordCount();
    renderTarget();
    // Clear diff output immediately
    if ($("diffOutput")) $("diffOutput").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions") + '</div>';
    if ($("draftCount")) $("draftCount").textContent = "";

    await loadDrafts();
    if (state.navigationEpoch !== navigationEpoch) return;
    await loadDetails();
    if (state.navigationEpoch !== navigationEpoch) return;
    if (state.writingView === "timeline") await loadChapterBoard();
  }

  async function loadDocuments() {
    if (!state.branch) { $("documents").innerHTML = ""; return; }
    const branchSnapshot = state.branch;
    const d = await api("/api/documents?branch_uid=" + encodeURIComponent(branchSnapshot));
    if (state.branch !== branchSnapshot) return;
    // Duplicate titles (several "Untitled manuscript") are told apart by
    // updated date + short UID tail; the section heading already says Freeform.
    const docMeta = (x) => {
      const bits = [];
      const stamp = x.updated_at || x.state_updated_at || x.created_at || "";
      const when = stamp ? (window.NF_I18N?.formatDate?.(stamp) || String(stamp)) : "";
      if (when) bits.push(when);
      const tail = String(x.document_uid || "").replace(/[^A-Za-z0-9]/g, "").slice(-6);
      if (tail) bits.push("…" + tail);
      return bits.join(" · ");
    };
    $("documents").innerHTML = d.documents.length
      ? d.documents.map(x => '<div class="item doc-card' + (state.documentUid === x.document_uid ? " active" : "") + '" data-doc="' + esc(x.document_uid) + '" title="' + esc(x.document_uid) + '"><div class="topline"><b title="' + esc(x.document_uid) + '">' + esc(x.title || (window.NF_I18N?.t("app.untitledManuscript") || "Untitled manuscript")) + '</b></div><p class="muted doc-status">' + esc([(x.status || "").trim(), docMeta(x)].filter(Boolean).join(" · ")) + '</p><button class="secondary doc-copy" type="button" data-copy-doc="' + esc(x.document_uid) + '">' + esc(window.NF_I18N?.t("navigator.copyId") || "Copy ID") + '</button></div>').join("")
      : '<div class="empty">' + (window.NF_I18N?.t("navigator.noFreeformDocuments") || "No Freeform documents in this branch.") + '</div>';
    $$("[data-doc]", $("documents")).forEach(n => n.onclick = () => selectDocument(n.dataset.doc));
    $$("[data-copy-doc]", $("documents")).forEach(n => n.onclick = async (ev) => {
      ev.stopPropagation();
      const uid = n.dataset.copyDoc;
      try {
        if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(uid);
        else {
          const area = document.createElement("textarea");
          area.value = uid; area.style.position = "fixed"; area.style.opacity = "0";
          document.body.appendChild(area); area.select();
          document.execCommand("copy"); area.remove();
        }
        notify((window.NF_I18N?.t("navigator.copiedId") || "ID copied") + ": " + uid);
      } catch (e) { notify(e.message, true); }
    });
    if (state.documentUid && !d.documents.some(x => x.document_uid === state.documentUid)) { state.documentUid = null; state.targetUid = null; clearEditorSelection(); setEditorContent(""); }
    renderTarget();
    if (state.documentUid) await loadDrafts();
    else if (!state.targetUid) $("drafts").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("navigator.selectDocument") || "Select a document.") + '</div>';
  }

  async function selectDocument(uid) {
    const isTargetChanged = state.targetType !== "freeform" || uid !== state.targetUid;
    if (isTargetChanged && !(await confirmDiscardUnsaved())) {
      if ($("branchSelector")) $("branchSelector").value = state.branch || "";
      return;
    }

    let navigationEpoch = state.navigationEpoch;
    if (isTargetChanged) {
      navigationEpoch = advanceNavigationContext(state);
      await cancelActiveRoleForNavigation();
      if (state.navigationEpoch !== navigationEpoch) return;
    }

    state.documentUid = uid;
    state.targetType = "freeform";
    state.targetUid = uid;
    state.editorDirty = false;
    state.editorOriginalContent = "";
    saveUIPrefs();
    clearEditorSelection();
    clearTargetDetails();
    setEditorContent("");
    updateEditorWordCount();
    renderTarget();
    // Clear diff output immediately
    if ($("diffOutput")) $("diffOutput").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions") + '</div>';
    if ($("draftCount")) $("draftCount").textContent = "";

    // Selection only moves the active card + loads drafts (no full document
    // list reload). renderTarget() above already pointed the breadcrumb at
    // the card title; here we just sync the active styling locally.
    $$("[data-doc]", $("documents")).forEach(n => n.classList.toggle("active", n.dataset.doc === uid));
    renderBreadcrumb();
    await loadDrafts();
    if (state.navigationEpoch !== navigationEpoch) return;

    const notApplicable = '<div class="empty">' + esc(window.NF_I18N?.t("navigator.freeformNotApplicable") || "Not applicable for a freeform document") + '</div>';
    if ($("detailsStatus")) $("detailsStatus").textContent = window.NF_I18N?.t("navigator.freeformNotApplicable") || "Freeform target — structural metadata is not applicable";
    if ($("notesList")) $("notesList").innerHTML = notApplicable;
    if ($("beatsList")) $("beatsList").innerHTML = notApplicable;
    // Freeform has no structural scene timeline / continuity outputs — say so
    // explicitly instead of leaving blank panels.
    if ($("sceneTimeline")) $("sceneTimeline").innerHTML = notApplicable;
    if ($("locationTimelineOutput")) $("locationTimelineOutput").innerHTML = notApplicable;
    if ($("eventLinksOutput")) $("eventLinksOutput").innerHTML = notApplicable;
    if ($("impactOutput")) $("impactOutput").innerHTML = notApplicable;
    if ($("chapterBoard")) $("chapterBoard").innerHTML = notApplicable;
    if ($("editorialOutput")) $("editorialOutput").innerHTML = notApplicable;
    if ($("auditOutput")) $("auditOutput").innerHTML = notApplicable;
  }

  function renderTarget() {
    const unsavedText = state.editorDirty ? " · " + (window.NF_I18N?.t("editor.unsaved") || "Unsaved") : "";
    $("targetInfo").textContent = state.targetUid ? (window.NF_I18N?.t("navigator.targetSelected", {type: state.targetType}) || (state.targetType + " selected")) + unsavedText : (window.NF_I18N?.t("navigator.noTargetSelected") || "No target selected");
    // #workTitle heads the Generate tab ("Generation"); rewriting it to
    // "Writing workspace" on every target change made the tab lie about
    // its purpose. Its text comes from the static i18n key only.
    const structural = state.targetType === "scene" || state.targetType === "chapter";
    $("loadDetails").disabled = !structural;
    $("saveMetadata").disabled = !structural;
    $("saveOutline").disabled = !structural;
    $("saveTargetCount").disabled = !structural;
    const fieldset = $("sceneDetailsFieldset");
    if (fieldset) fieldset.disabled = !structural;
    const board = $("refreshBoard");
    if (board) board.disabled = !structural;
    const timeline = $("refreshTimeline");
    if (timeline) timeline.disabled = !structural;
    $("sceneExtras").classList.toggle("hidden", state.targetType !== "scene");
    renderBreadcrumb();
  }

  // Breadcrumb: Project → Branch → Target. Project title comes from the
  // hierarchy cache populated by loadHierarchy(); document title is read
  // from the documents list DOM.
  function cachedProjectTitle() {
    return (state.hierarchyCache?.project?.title || "").trim();
  }

  function renderBreadcrumb() {
    const bc = $("breadcrumb");
    if (!bc) return;
    const t = (k, fb) => window.NF_I18N?.t(k) || fb;
    const parts = [];
    const project = cachedProjectTitle() || t("navigator.noProject", "No project yet");
    parts.push(t("navigator.projectLabel", "Project") + ": " + project);
    const branchText = (() => { const s = $("branchSelector"); const o = s?.selectedOptions?.[0]; return o ? o.textContent.split("·")[0].trim() : ""; })();
    parts.push(t("navigator.branchLabel", "Branch") + ": " + (state.branch ? (branchText || state.branch) : t("navigator.noBranch", "No branch selected")));
    let target = t("navigator.noTarget", "No target selected");
    if (state.targetUid) {
      if (state.targetType === "freeform") {
        const el = $("documents")?.querySelector('[data-doc="' + CSS.escape(state.targetUid) + '"] b');
        target = el ? el.textContent.trim() : state.targetUid;
      } else {
        const h = state.hierarchyCache || {};
        const pool = state.targetType === "scene" ? [...(h.scenes || [])] : [...(h.chapters || [])];
        const found = pool.find(x => (x.scene_uid || x.chapter_uid) === state.targetUid);
        target = found ? (found.title || state.targetUid) : state.targetUid;
      }
    }
    bc.textContent = parts.join("  ›  ") + (state.targetUid ? "  ›  " + target : "");
    bc.title = bc.textContent;
  }

  return { loadBranches, loadHierarchy, addHierarchy, selectHierarchyTarget, loadDocuments, selectDocument, renderTarget, renderBreadcrumb };
}
