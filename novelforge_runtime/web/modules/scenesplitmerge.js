// modules/scenesplitmerge.js — Phase 7 slice 5 (п. 333 tail): Split / Merge Scene.
// "Split at caret" splits the accepted scene text at the editor caret into a
// new scene right after the current one; "Merge with previous" concatenates
// the accepted texts of this scene and its previous visible sibling into one
// new accepted Candidate here and hides the previous scene for this branch.
// Both go through POST /api/writing/save (actions split_scene / merge_scene)
// with expected_version + audit reason, after explicit confirmation. The
// editor buffer is never mutated by these actions; an unsaved (dirty) buffer
// blocks split because the server offset must land on the ACCEPTED text.
export function createSceneSplitMergeFeature(deps) {
  const { $, api, state, status, notify, esc, editor, loadDrafts, loadHierarchy,
    loadDetails, loadBranches, selectSceneFromBoard, captureNavigationContext,
    isNavigationContextCurrent, askConfirm, askText, withLock } = deps;
  let inFlight = false;

  function t(key, vars) {
    const v = window.NF_I18N?.t(key, vars);
    return typeof v === "string" && v && v !== key ? v : null;
  }

  // Version source mirrors details.js saveWriting: prefer the loaded details
  // state_version, else refresh /api/branches and use the branch record.
  async function expectedVersionFor(context) {
    const details = state.details;
    const matches = details
      && (!details.target_type || details.target_type === context.targetType)
      && (!details.target_uid || details.target_uid === context.targetUid);
    const fromDetails = matches ? details?.state?.state_version : null;
    if (fromDetails != null) return fromDetails;
    const d = await api("/api/branches");
    const rec = (d.branches || []).find(b => b.branch_uid === context.branch);
    if (!rec) throw new Error(t("forms.branchNoLongerExists") || "Branch no longer exists");
    return rec.state_version;
  }

  function acceptedDraft(drafts) {
    return (drafts || []).find(x => x.status === "accepted") || null;
  }

  function sceneTitle(uid) {
    const scene = (state.hierarchyCache?.scenes || []).find(x => x.scene_uid === uid);
    return scene ? (scene.title || uid) : uid;
  }

  function previousVisibleScene(uid) {
    const chapterUid = state.details?.object?.chapter_uid;
    const scenes = (state.hierarchyCache?.scenes || [])
      .filter(s => !chapterUid || !s.chapter_uid || s.chapter_uid === chapterUid)
      .sort((a, b) => (a.order_index - b.order_index) || String(a.scene_uid).localeCompare(String(b.scene_uid)));
    const idx = scenes.findIndex(s => s.scene_uid === uid);
    return idx > 0 ? scenes[idx - 1] : null;
  }

  async function askReason(titleKey, fbTitle, labelKey, fbLabel) {
    const reason = await askText({
      title: t(titleKey) || fbTitle,
      label: t(labelKey) || fbLabel,
      message: t(labelKey) || fbLabel,
    });
    if (reason == null) return null;
    const trimmed = String(reason).trim();
    if (!trimmed) {
      notify(t("sceneSplitMerge.reasonRequired") || "An audit reason is required.", true);
      return null;
    }
    return trimmed;
  }

  async function refreshAfter(context) {
    if (loadHierarchy) await loadHierarchy();
    if (!isNavigationContextCurrent(state, context)) return;
    if (loadDrafts) await loadDrafts();
    if (!isNavigationContextCurrent(state, context)) return;
    if (loadDetails) await loadDetails();
    if (!isNavigationContextCurrent(state, context)) return;
    if (loadBranches) await loadBranches();
  }

  async function runSplit() {
    if (inFlight) return;
    if (state.targetType !== "scene" || !state.targetUid || !state.branch) {
      notify(t("sceneSplitMerge.selectSceneFirst") || "Select a Scene first.", true);
      return;
    }
    if (state.editorDirty) {
      notify(t("sceneSplitMerge.dirtyBuffer") || "Save or discard the unsaved editor changes before splitting — the split point must match the accepted text.", true);
      return;
    }
    const anchor = editor.getCaretAnchor ? editor.getCaretAnchor() : null;
    if (!anchor || !Number.isInteger(anchor.offset) || anchor.offset < 1) {
      notify(t("sceneSplitMerge.noCaret") || "Place the caret inside the scene text first.", true);
      return;
    }
    const context = captureNavigationContext(state);
    const sceneUid = context.targetUid;
    inFlight = true;
    try {
      const draftsResp = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch)
        + "&target_type=scene&target_uid=" + encodeURIComponent(sceneUid));
      if (!isNavigationContextCurrent(state, context)) return;
      const accepted = acceptedDraft(draftsResp.drafts || []);
      if (!accepted) {
        notify(t("sceneSplitMerge.noAccepted") || "No accepted draft for this scene; accept a Candidate first.", true);
        return;
      }
      // Resolve the caret offset against the ACCEPTED text. Buffer and
      // accepted text can differ only by editor normalization (markdown
      // round-trip); a clean buffer is the accepted text modulo that
      // normalization, so clamp into range and let the server validate.
      let offset = anchor.offset;
      const acceptedText = String(accepted.content || "");
      if (offset >= acceptedText.length) offset = acceptedText.length - 1;
      if (offset < 1) {
        notify(t("sceneSplitMerge.noCaret") || "Place the caret inside the scene text first.", true);
        return;
      }
      const headPreview = acceptedText.slice(Math.max(0, offset - 24), offset);
      const tailPreview = acceptedText.slice(offset, offset + 24);
      const ok = await askConfirm({
        title: t("sceneSplitMerge.splitTitle") || "Split scene here?",
        message: (t("sceneSplitMerge.splitMessage", { before: headPreview, after: tailPreview })
          || ("The accepted text will be split at the caret. Before: …" + headPreview + " | After: " + tailPreview + "… The tail becomes a new scene.")),
      });
      if (!ok || !isNavigationContextCurrent(state, context)) return;
      const reason = await askReason("sceneSplitMerge.reasonTitle", "Audit reason",
        "sceneSplitMerge.reasonLabel", "Reason (required)");
      if (reason == null || !isNavigationContextCurrent(state, context)) return;
      const expected = await expectedVersionFor(context);
      if (!isNavigationContextCurrent(state, context)) return;
      const result = await api("/api/writing/save", {
        branch_uid: context.branch, target_type: "scene", target_uid: sceneUid,
        expected_version: expected, action: "split_scene",
        split_offset: offset, reason,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      status("sceneSplitMergeStatus",
        (t("sceneSplitMerge.splitDone") || "Scene split") + " · " + esc(sceneTitle(result?.result?.new_scene_uid || "")),
        false);
      notify(t("sceneSplitMerge.splitDone") || "Scene split");
      await refreshAfter(context);
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) status("sceneSplitMergeStatus", e.message, true);
    } finally {
      inFlight = false;
    }
  }

  async function runMerge() {
    if (inFlight) return;
    if (state.targetType !== "scene" || !state.targetUid || !state.branch) {
      notify(t("sceneSplitMerge.selectSceneFirst") || "Select a Scene first.", true);
      return;
    }
    const context = captureNavigationContext(state);
    const sceneUid = context.targetUid;
    const previous = previousVisibleScene(sceneUid);
    if (!previous) {
      notify(t("sceneSplitMerge.noPrevious") || "This scene has no previous scene to merge with.", true);
      return;
    }
    inFlight = true;
    try {
      const ok = await askConfirm({
        title: t("sceneSplitMerge.mergeTitle") || "Merge scenes?",
        message: t("sceneSplitMerge.mergeMessage", {
          previous: previous.title || previous.scene_uid,
          current: sceneTitle(sceneUid),
        }) || ("Merge the previous scene into this one? The combined text becomes the accepted text here; the previous scene is hidden in this branch (its history is kept)."),
      });
      if (!ok || !isNavigationContextCurrent(state, context)) return;
      const reason = await askReason("sceneSplitMerge.reasonTitle", "Audit reason",
        "sceneSplitMerge.reasonLabel", "Reason (required)");
      if (reason == null || !isNavigationContextCurrent(state, context)) return;
      const expected = await expectedVersionFor(context);
      if (!isNavigationContextCurrent(state, context)) return;
      const result = await api("/api/writing/save", {
        branch_uid: context.branch, target_type: "scene", target_uid: sceneUid,
        expected_version: expected, action: "merge_scene", reason,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      status("sceneSplitMergeStatus",
        (t("sceneSplitMerge.mergeDone") || "Scenes merged") + " · " + esc(sceneTitle(result?.result?.previous_scene_uid || "")), false);
      notify(t("sceneSplitMerge.mergeDone") || "Scenes merged");
      await refreshAfter(context);
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) status("sceneSplitMergeStatus", e.message, true);
    } finally {
      inFlight = false;
    }
  }

  function syncButtons() {
    const splitBtn = $("splitSceneBtn");
    const mergeBtn = $("mergeSceneBtn");
    const isScene = state.targetType === "scene" && !!state.targetUid && !!state.branch;
    if (splitBtn) splitBtn.disabled = inFlight || !isScene;
    if (mergeBtn) mergeBtn.disabled = inFlight || !isScene;
  }

  function bind() {
    const splitBtn = $("splitSceneBtn");
    const mergeBtn = $("mergeSceneBtn");
    if (splitBtn) splitBtn.addEventListener("click", () => { withLock ? withLock("splitSceneBtn", runSplit) : runSplit(); });
    if (mergeBtn) mergeBtn.addEventListener("click", () => { withLock ? withLock("mergeSceneBtn", runMerge) : runMerge(); });
    // Target switches re-render the tree/details without a dedicated hook,
    // so re-sync on selectionchange and editor replacement (same pattern as
    // the rewrite feature's selectionchange subscription).
    document.addEventListener("selectionchange", () => syncButtons());
    document.addEventListener("nf-editor-content-replaced", () => syncButtons());
    syncButtons();
  }

  return { bind, runSplit, runMerge, syncButtons, _test: { previousVisibleScene, acceptedDraft } };
}
