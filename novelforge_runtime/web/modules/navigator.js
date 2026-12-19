// Navigator feature module. Keeps branch/document/tree navigation separate from the app composition root.
import { copyTextSafe } from "./dom.js";
export function createNavigator(deps) {
  async function confirmDiscardUnsaved() {
    if (!state.editorDirty) return true;
    const ok = await deps.askConfirm({
      title: window.NF_I18N?.t("editor.unsavedChangesTitle"),
      message: window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?",
      confirmText: window.NF_I18N?.t("editor.discardChanges"),
    });
    if (ok && typeof discardBufferForTarget === "function") discardBufferForTarget();
    return ok;
  }
  const {
    api, $, $$, esc, status, notify, state,
    selectBranch, saveUIPrefs, clearTargetDetails, clearEditorSelection, updateEditorWordCount,
    cancelActiveRoleForNavigation, loadDrafts, loadDetails, loadTimeline, loadChapterBoard, loadCorkboard, loadPlotGrid, loadBranchGraph,
    advanceNavigationContext, setEditorContent,
    attemptRestoreEditorBuffer, discardBufferForTarget, askConfirm, askText,
  } = deps;
  // Phase 8 slice 8.1 helpers are declared before loadHierarchy: the move
  // renderer (node/moveBtns) runs during the first render, so mt/moveParentType
  // must not sit in a temporal dead zone below it.
  const mt = (key, fb, vars) => {
    const v = window.NF_I18N?.t(key, vars);
    return typeof v === "string" && v && v !== key ? v : fb;
  };
  const moveParentType = (type) => (type === "chapter" ? "book" : "chapter");
  let moveInFlight = false;
  let moveDrag = null;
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
    // Phase 8 slice 8.1: only Chapter/Scene nodes are movable. data-move-parent
    // / data-move-index carry the author-visible position within the parent
    // (chapter_number/order_index order from the payload), which is exactly the
    // new_index contract of POST /api/writing/save action="move".
    const treeLevel = { project: 1, series: 2, book: 2, arc: 3, chapter: 3, scene: 4 };
    const chapterIndexByUid = {};
    const sceneIndexByUid = {};
    const chaptersByBook = new Map();
    const scenesByChapter = new Map();
    const groupPush = (map, key, value) => { if (!map.has(key)) map.set(key, []); map.get(key).push(value); };
    for (const c of h.chapters || []) groupPush(chaptersByBook, c.book_uid, c);
    for (const s of h.scenes || []) groupPush(scenesByChapter, s.chapter_uid, s);
    for (const list of chaptersByBook.values()) list.forEach((c, i) => { chapterIndexByUid[c.chapter_uid] = i; });
    for (const list of scenesByChapter.values()) list.forEach((s, i) => { sceneIndexByUid[s.scene_uid] = i; });
    const moveBtns = (type, uid, index, count) => {
      const lbl = (k, fb) => { const v = window.NF_I18N?.t(k); return v && v !== k ? v : fb; };
      return '<button type="button" class="secondary node-move-btn" data-move-up="' + esc(type) + '" data-move-id="' + esc(uid) + '"' + (index == null || index === 0 ? " disabled" : "") + ' aria-label="' + esc(lbl("navigator.move.up", "Move up")) + '" title="' + esc(lbl("navigator.move.up", "Move up")) + '"><span aria-hidden="true">↑</span></button>'
        + '<button type="button" class="secondary node-move-btn" data-move-down="' + esc(type) + '" data-move-id="' + esc(uid) + '"' + (index == null || index >= count - 1 ? " disabled" : "") + ' aria-label="' + esc(lbl("navigator.move.down", "Move down")) + '" title="' + esc(lbl("navigator.move.down", "Move down")) + '"><span aria-hidden="true">↓</span></button>'
        + '<button type="button" class="secondary node-move-btn" data-move-to="' + esc(type) + '" data-move-id="' + esc(uid) + '" aria-label="' + esc(lbl("navigator.move.moveTo", "Move to…")) + '" title="' + esc(lbl("navigator.move.moveTo", "Move to…")) + '"><span aria-hidden="true">⇄</span></button>';
    };
    const node = (type, title, actions, uid, parentUid = "", moveIndex = null) => {
      const movable = type === "chapter" || type === "scene";
      return '<div class="item hierarchy-node' + (state.targetType === type && state.targetUid === uid ? " active" : "")
        + '" role="treeitem" aria-level="' + (treeLevel[type] || 1) + '" aria-selected="' + String(state.targetType === type && state.targetUid === uid) + '"'
        + ' data-node-target="' + esc(type) + '" data-node-id="' + esc(uid) + '"'
        + (movable ? ' draggable="true" data-move-type="' + esc(type) + '" data-move-uid="' + esc(uid) + '" data-move-parent="' + esc(parentUid) + '" data-move-index="' + String(moveIndex ?? "") + '" aria-label="' + esc(mt("navigator.move.dragHint", "Drag to reorder, or use the move buttons") + " · " + title) + '"' : "")
        + '><div class="topline"><button type="button" class="node-title" data-node-select="' + esc(type) + '" data-node-select-id="' + esc(uid) + '">' + esc(title) + '</button><span class="pill">' + esc(nodeTypeLabel(type)) + '</span>' + unsavedMarker(type, uid) + '</div><div class="toolbar">' + actions + '</div></div>';
    };
    let out = "";
    if (!h.project) {
      out = '<div class="empty">' + (window.NF_I18N?.t("navigator.noProjectYet") || "No Project yet.") + '</div><button data-add="project" data-parent="">' + (window.NF_I18N?.t("navigator.createProject") || "Create Project") + '</button>';
    } else {
      out += node("project", h.project.title, add("series", h.project.project_uid) + add("book", h.project.project_uid), h.project.project_uid);
      for (const s of h.series) out += node("series", s.title, add("book", s.series_uid), s.series_uid);
      for (const b of h.books) out += node("book", b.title, add("arc", b.book_uid) + add("chapter", b.book_uid), b.book_uid);
      for (const a of h.arcs) out += node("arc", a.title, add("chapter", a.arc_uid), a.arc_uid);
      for (const c of h.chapters) out += node("chapter", (window.NF_I18N?.t("navigator.chapterLabel") || "Chapter") + " " + c.chapter_number + " · " + c.title, moveBtns("chapter", c.chapter_uid, chapterIndexByUid[c.chapter_uid], (chaptersByBook.get(c.book_uid) || []).length) + '<button class="secondary" data-target="chapter" data-id="' + esc(c.chapter_uid) + '">' + (window.NF_I18N?.t("navigator.writeInChapter") || "Write in chapter") + '</button>' + add("scene", c.chapter_uid), c.chapter_uid, c.book_uid, chapterIndexByUid[c.chapter_uid]);
      for (const s of h.scenes) out += node("scene", (window.NF_I18N?.t("navigator.sceneLabel") || "Scene") + " " + s.scene_number + " · " + s.title, moveBtns("scene", s.scene_uid, sceneIndexByUid[s.scene_uid], (scenesByChapter.get(s.chapter_uid) || []).length) + '<button class="secondary" data-target="scene" data-id="' + esc(s.scene_uid) + '">' + (window.NF_I18N?.t("navigator.writeInScene") || "Write in scene") + '</button>', s.scene_uid, s.chapter_uid, sceneIndexByUid[s.scene_uid]);
    }
    $("hierarchy").innerHTML = out;
    $("hierarchy").setAttribute("role", "tree");
    $("hierarchy").setAttribute("aria-label", window.NF_I18N?.t("navigator.hierarchy.title") || "Manuscript hierarchy");
    renderBreadcrumb();
    bindMoveControls($("hierarchy"));
    $$("[data-add]", $("hierarchy")).forEach(b => b.onclick = () => addHierarchy(b.dataset.add, b.dataset.parent));
    $$("[data-target]", $("hierarchy")).forEach(b => b.onclick = () => selectHierarchyTarget(b.dataset.target, b.dataset.id));
    $$("[data-node-select]", $("hierarchy")).forEach(b => b.onclick = () => selectHierarchyTarget(b.dataset.nodeSelect, b.dataset.nodeSelectId));
    // Mouse convenience: clicking the node body (not a button) also selects
    // it; keyboard users tab to the title button — no fake button role.
    $$("[data-node-target]", $("hierarchy")).forEach(n => {
      n.onclick = (ev) => { if (!ev.target.closest("button")) selectHierarchyTarget(n.dataset.nodeTarget, n.dataset.nodeId); };
    });
  }

  function moveDropAllowed(drag, target) {
    if (!drag || !target) return null;
    if (drag.objectType !== target.targetType) return null;
    if (drag.objectUid === target.targetUid) return null;
    const targetParent = target.targetType === "chapter" ? (state.hierarchyCache?.chapters || []).find(c => c.chapter_uid === target.targetUid)?.book_uid
      : (state.hierarchyCache?.scenes || []).find(s => s.scene_uid === target.targetUid)?.chapter_uid;
    if (!targetParent) return null;
    let index = target.targetIndex;
    if (target.dropZone === "after") index += 1;
    if (drag.parentUid === targetParent && drag.index < index) index -= 1;
    return { parentUid: targetParent, index: Math.max(0, index) };
  }
  function clearDropMarks(root) {
    root.querySelectorAll(".drop-before,.drop-after,.drop-inside,.drop-allowed").forEach(el => el.classList.remove("drop-before", "drop-after", "drop-inside", "drop-allowed"));
  }
  function markAllowedZones(root, drag) {
    clearDropMarks(root);
    if (!drag) return;
    root.querySelectorAll("[data-move-type]").forEach(el => {
      if (el.dataset.moveType !== drag.objectType || el.dataset.moveUid === drag.objectUid) return;
      el.classList.add("drop-allowed");
    });
  }
  function resolveDropTarget(el, ev) {
    if (!el || !el.dataset.moveUid) return null;
    const rect = el.getBoundingClientRect();
    const y = ev.clientY - rect.top;
    const zone = y < rect.height * 0.3 ? "before" : (y > rect.height * 0.7 ? "after" : "inside");
    return { targetType: el.dataset.moveType, targetUid: el.dataset.moveUid, targetIndex: Number(el.dataset.moveIndex) || 0, dropZone: zone };
  }

  async function openMoveMenu(objectType, objectUid) {
    const dlg = $("moveNodeDialog");
    if (!dlg || typeof dlg.showModal !== "function") { notify(mt("navigator.move.unavailable", "Move menu unavailable"), true); return; }
    const src = moveLoc(objectType, objectUid);
    if (!src) return;
    const parentSelect = $("moveNodeParent");
    const posSelect = $("moveNodePosition");
    parentSelect.replaceChildren();
    const parents = objectType === "chapter" ? moveParents("book") : moveParents("chapter");
    for (const p of parents) {
      const opt = document.createElement("option");
      opt.value = objectType === "chapter" ? p.book_uid : p.chapter_uid;
      opt.textContent = p.title || opt.value;
      parentSelect.appendChild(opt);
    }
    parentSelect.value = src.parentUid;
    const fillPositions = () => {
      posSelect.replaceChildren();
      const siblings = moveSiblings(objectType, parentSelect.value);
      const sameParent = src.parentUid === parentSelect.value;
      const count = siblings.length + (sameParent ? 0 : 1);
      for (let i = 0; i < count; i++) {
        const opt = document.createElement("option");
        opt.value = String(i);
        opt.textContent = mt("navigator.move.position", "Position {position}", { position: i + 1 });
        posSelect.appendChild(opt);
      }
      posSelect.value = String(sameParent ? src.index : 0);
    };
    fillPositions();
    parentSelect.onchange = fillPositions;
    $("moveNodeTitle").textContent = mt("navigator.move.menuTitle", "Move node");
    $("moveNodeMessage").textContent = mt("navigator.move.menuMessage", "Choose the new parent and position for “{title}”.", { title: src.title });
    $("moveNodeParentLabel").textContent = mt("navigator.move.parent", "Parent");
    $("moveNodePositionLabel").textContent = mt("navigator.move.positionLabel", "Position");
    $("moveNodeOk").textContent = mt("navigator.move.confirm", "Move");
    $("moveNodeCancel").textContent = window.NF_I18N?.t("common.cancel") || "Cancel";
    const form = $("moveNodeForm");
    const onSubmit = async (ev) => {
      ev.preventDefault();
      form.removeEventListener("submit", onSubmit);
      dlg.close("ok");
      await requestMove(objectType, objectUid, parentSelect.value, Number(posSelect.value) || 0);
    };
    const onCancel = () => { form.removeEventListener("submit", onSubmit); };
    $("moveNodeCancel").onclick = () => dlg.close("cancel");
    form.addEventListener("submit", onSubmit);
    dlg.addEventListener("close", onCancel, { once: true });
    dlg.showModal();
    parentSelect.focus();
  }

  function bindMoveControls(root) {
    if (!root) return;
    root.querySelectorAll("[data-move-up]").forEach(b => b.addEventListener("click", ev => {
      ev.stopPropagation();
      const loc = moveLoc(b.dataset.moveUp, b.dataset.moveId);
      if (loc) void requestMove(b.dataset.moveUp, b.dataset.moveId, loc.parentUid, loc.index - 1);
    }));
    root.querySelectorAll("[data-move-down]").forEach(b => b.addEventListener("click", ev => {
      ev.stopPropagation();
      const loc = moveLoc(b.dataset.moveDown, b.dataset.moveId);
      if (loc) void requestMove(b.dataset.moveDown, b.dataset.moveId, loc.parentUid, loc.index + 1);
    }));
    root.querySelectorAll("[data-move-to]").forEach(b => b.addEventListener("click", ev => {
      ev.stopPropagation();
      void openMoveMenu(b.dataset.moveTo, b.dataset.moveId);
    }));
    root.querySelectorAll("[data-move-type]").forEach(el => {
      el.addEventListener("dragstart", ev => {
        if (moveInFlight) { ev.preventDefault(); return; }
        moveDrag = { objectType: el.dataset.moveType, objectUid: el.dataset.moveUid, parentUid: el.dataset.moveParent, index: Number(el.dataset.moveIndex) || 0 };
        try {
          ev.dataTransfer.setData("text/plain", el.dataset.moveUid);
          ev.dataTransfer.effectAllowed = "move";
        } catch { /* in-memory state rules */ }
        el.classList.add("dragging");
        markAllowedZones(root, moveDrag);
      });
      el.addEventListener("dragend", () => {
        el.classList.remove("dragging");
        moveDrag = null;
        clearDropMarks(root);
      });
      el.addEventListener("dragover", ev => {
        if (!moveDrag) return;
        const target = resolveDropTarget(el, ev);
        const allowed = moveDropAllowed(moveDrag, target);
        if (!allowed) { el.classList.remove("drop-before", "drop-after", "drop-inside"); return; }
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
        el.classList.toggle("drop-before", target.dropZone === "before");
        el.classList.toggle("drop-after", target.dropZone === "after");
        el.classList.toggle("drop-inside", target.dropZone === "inside");
      });
      el.addEventListener("dragleave", () => el.classList.remove("drop-before", "drop-after", "drop-inside"));
      el.addEventListener("drop", ev => {
        ev.preventDefault();
        const drag = moveDrag;
        moveDrag = null;
        clearDropMarks(root);
        el.classList.remove("dragging");
        const allowed = drag ? moveDropAllowed(drag, resolveDropTarget(el, ev)) : null;
        if (!allowed) return;
        void requestMove(drag.objectType, drag.objectUid, allowed.parentUid, allowed.index);
      });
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
    if (typeof attemptRestoreEditorBuffer === "function") {
      await attemptRestoreEditorBuffer({ branch: state.branch, targetType: state.targetType, targetUid: state.targetUid, epoch: navigationEpoch });
      if (state.navigationEpoch !== navigationEpoch) return;
      renderTarget();
    }
    await loadDetails();
    if (state.navigationEpoch !== navigationEpoch) return;
    if (state.writingView === "timeline") await loadChapterBoard();
    if (state.writingView === "corkboard" && typeof loadCorkboard === "function") await loadCorkboard();
if (state.writingView === "plotgrid" && typeof loadPlotGrid === "function") await loadPlotGrid();
    if (state.writingView === "branchgraph" && typeof loadBranchGraph === "function") await loadBranchGraph();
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
        await copyTextSafe(uid);
        notify((window.NF_I18N?.t("navigator.copiedId") || "ID copied") + ": " + uid);
      } catch (e) { notify(e.message, true); }
    });
    if (state.documentUid && !d.documents.some(x => x.document_uid === state.documentUid)) {
      state.documentUid = null;
      state.targetUid = null;
      state.editorDirty = false;
      state.editorOriginalContent = "";
      clearEditorSelection();
      setEditorContent("");
      updateEditorWordCount();
    }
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
    if (typeof attemptRestoreEditorBuffer === "function") {
      await attemptRestoreEditorBuffer({ branch: state.branch, targetType: state.targetType, targetUid: state.targetUid, epoch: navigationEpoch });
      if (state.navigationEpoch !== navigationEpoch) return;
      renderTarget();
    }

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
    if (typeof deps.updateGenerateEffectiveHint === "function") deps.updateGenerateEffectiveHint(state.targetType);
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
    const project = cachedProjectTitle() || t("navigator.noProject", "No project yet");
    const projectText = t("navigator.projectLabel", "Project") + ": " + project;
    const branchName = (() => {
      const s = $("branchSelector");
      const o = s?.selectedOptions?.[0];
      return o ? o.textContent.split("·")[0].trim() : "";
    })();
    const branchText = t("navigator.branchLabel", "Branch") + ": " + (state.branch ? (branchName || state.branch) : t("navigator.noBranch", "No branch selected"));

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

    const makeSpan = (cls, text) => {
      const span = document.createElement("span");
      span.className = cls;
      span.textContent = text;
      return span;
    };

    const nodes = [
      makeSpan("crumb-project", projectText),
      makeSpan("crumb-sep", "›"),
      makeSpan("crumb-branch", branchText),
    ];

    if (state.targetUid) {
      nodes.push(makeSpan("crumb-sep", "›"), makeSpan("crumb-target", target));
    }

    bc.replaceChildren(...nodes);
    bc.title = [projectText, branchText, ...(state.targetUid ? [target] : [])].join("  ›  ");
  }


  // Alt+↑/↓ scene stepping (Phase 7): neighbour scene of the CURRENT chapter
  // by order_index (scene_number then scene_uid break ties deterministically).
  // The hierarchy payload is already branch-scoped and hides tombstoned
  // scenes, so the order here matches the Navigator tree. The actual switch
  // goes through selectHierarchyTarget, which owns the unsaved-buffer
  // confirm, so a declined discard aborts the step with the buffer untouched.
  // Synchronous lookup so the keyboard handler can decide — before any async
  // confirm — whether the keypress is consumed at all, and (at the chapter
  // boundary) announce via "first"/"last" instead of silently scrolling.
  function sortedSiblingScenes() {
    if (state.targetType !== "scene" || !state.targetUid) return null;
    const scenes = state.hierarchyCache?.scenes || [];
    const current = scenes.find(s => s.scene_uid === state.targetUid);
    if (!current) return null;
    const siblings = scenes
      .filter(s => s.chapter_uid === current.chapter_uid)
      .sort((a, b) =>
        (Number(a.order_index) || 0) - (Number(b.order_index) || 0) ||
        (Number(a.scene_number) || 0) - (Number(b.scene_number) || 0) ||
        String(a.scene_uid).localeCompare(String(b.scene_uid)));
    const index = siblings.findIndex(s => s.scene_uid === current.scene_uid);
    return index < 0 ? null : { siblings, index };
  }

  function findSiblingSceneUid(delta) {
    const located = sortedSiblingScenes();
    if (!located) return null;
    return located.siblings[located.index + delta]?.scene_uid || null;
  }

  // "first" when Alt+↑ is pressed on the first scene of the chapter, "last"
  // when Alt+↓ is pressed on the last one; null elsewhere (neighbour exists,
  // no scene target, or the selected scene is absent from the cache). The
  // caller consumes the keypress at a boundary and notifies the author;
  // there is never a wrap-around into another chapter.
  function siblingSceneBoundary(delta) {
    const located = sortedSiblingScenes();
    if (!located) return null;
    const target = located.index + delta;
    if (target >= 0 && target < located.siblings.length) return null;
    return delta < 0 ? "first" : "last";
  }

  async function selectSiblingScene(delta) {
    const uid = findSiblingSceneUid(delta);
    if (!uid) return false;
    const before = state.targetUid;
    await selectHierarchyTarget("scene", uid);
    return state.targetUid === uid && state.targetUid !== before;
  }

  // --- Phase 8 slice 8.1: chapter/scene move (DnD + keyboard/menu) ----------
  // Drag only PROPOSES a move: allowed drop zones are highlighted before the
  // drop, then confirm + audit reason gate the POST. The editor buffer and the
  // current selection are never touched by a move, so a VersionConflict reply
  // rolls the preview back (highlight classes cleared, tree reloaded) without
  // any risk to unsaved text. Alt+↑/↓ scene stepping above is separate and
  // unchanged — it navigates, it does not reorder. (+mt/moveParentType/state
  // are declared beside the deps destructuring above, before loadHierarchy.)
  function moveSiblings(type, parentUid) {
    const h = state.hierarchyCache || {};
    const rows = (type === "chapter" ? h.chapters || [] : h.scenes || [])
      .filter(r => (type === "chapter" ? r.book_uid : r.chapter_uid) === parentUid);
    return rows;
  }
  function moveLoc(type, uid) {
    const h = state.hierarchyCache || {};
    const row = (type === "chapter" ? h.chapters || [] : h.scenes || []).find(r => (type === "chapter" ? r.chapter_uid : r.scene_uid) === uid);
    if (!row) return null;
    const parentUid = type === "chapter" ? row.book_uid : row.chapter_uid;
    const siblings = moveSiblings(type, parentUid);
    const index = siblings.findIndex(r => (type === "chapter" ? r.chapter_uid : r.scene_uid) === uid);
    return index < 0 ? null : { parentUid, index, count: siblings.length, title: row.title || uid };
  }
  function moveNodeTitle(type, uid) {
    const h = state.hierarchyCache || {};
    const pools = { book: h.books || [], chapter: h.chapters || [] };
    const row = (pools[type] || []).find(r => (type === "book" ? r.book_uid : r.chapter_uid) === uid);
    return row ? (row.title || uid) : uid;
  }
  function moveParents(parentType) {
    const h = state.hierarchyCache || {};
    if (parentType === "book") return h.books || [];
    // Scene parents: every chapter in the payload is visible in this branch
    // (tombstoned scenes are filtered server-side; chapters have no hiding),
    // so the payload list IS the legal destination set.
    return h.chapters || [];
  }
  async function moveExpectedVersion() {
    const d = await api("/api/branches");
    const rec = (d.branches || []).find(b => b.branch_uid === state.branch);
    if (!rec) throw new Error(mt("navigator.move.branchGone", "Branch no longer exists"));
    return rec.state_version;
  }
  async function requestMove(objectType, objectUid, newParentUid, newIndex) {
    if (moveInFlight) return false;
    if (!state.branch) { notify(mt("navigator.selectBranchFirst", "Select a branch first"), true); return false; }
    const src = moveLoc(objectType, objectUid);
    if (!src) return false;
    newIndex = Math.max(0, Math.min(Number(newIndex) || 0, objectType === "scene" || objectType === "chapter" ? moveSiblings(objectType, newParentUid).length : 0));
    if (src.parentUid === newParentUid && src.index === newIndex) {
      notify(mt("navigator.move.alreadyThere", "Already at this position"));
      return false;
    }
    const ok = await askConfirm({
      title: mt("navigator.move.confirmTitle", "Move node?"),
      message: mt("navigator.move.confirmMessage", "Move “{title}” to position {position} in “{parent}”?", { title: src.title, position: newIndex + 1, parent: moveNodeTitle(moveParentType(objectType), newParentUid) }),
      confirmText: mt("navigator.move.confirm", "Move"),
    });
    if (!ok) return false;
    const reasonRaw = await askText({
      title: mt("navigator.move.reasonTitle", "Audit reason"),
      label: mt("navigator.move.reasonLabel", "Reason (required)"),
      message: mt("navigator.move.reasonLabel", "Reason (required)"),
      confirmText: mt("navigator.move.confirm", "Move"),
    });
    if (reasonRaw == null) return false;
    const reason = String(reasonRaw).trim();
    if (!reason) { notify(mt("navigator.move.reasonRequired", "An audit reason is required."), true); return false; }
    moveInFlight = true;
    try {
      const expected = await moveExpectedVersion();
      const res = await api("/api/writing/save", {
        branch_uid: state.branch, target_type: objectType, target_uid: objectUid,
        expected_version: expected, action: "move",
        new_parent_uid: newParentUid, new_index: newIndex, reason,
      });
      await loadHierarchy();
      await loadBranches();
      if (res?.result && res.result.moved === false) notify(mt("navigator.move.alreadyThere", "Already at this position"));
      else notify(mt("navigator.move.done", "Node moved"));
      return true;
    } catch (e) {
      // Rollback: the drop preview was only CSS highlight classes (cleared by
      // the drop/dragend handlers); reload the authoritative tree. The editor
      // buffer/selection were never touched, so nothing unsaved can be lost.
      if (e?.code === "VersionConflict") {
        notify(mt("navigator.move.conflict", "The manuscript changed elsewhere — the move was rolled back. Your editor text is untouched."), true);
        try { await loadHierarchy(); await loadBranches(); } catch { /* keep the error visible */ }
      } else {
        notify(e.message, true);
      }
      return false;
    } finally {
      moveInFlight = false;
    }
  }

  return { loadBranches, loadHierarchy, addHierarchy, selectHierarchyTarget, selectSiblingScene, findSiblingSceneUid, siblingSceneBoundary, loadDocuments, selectDocument, renderTarget, renderBreadcrumb, requestMove, moveLoc };
}
