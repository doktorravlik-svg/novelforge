// modules/details.js — Chapter/Scene metadata, notes, beats, continuity, audit, context preview.
export function createDetailsFeature(deps) {
  const { $, $$, api, state, esc, status, i18n, withLock, withButtonBusy, continuity, loadBranches, captureNavigationContext, isNavigationContextCurrent, findingCards, askText, askConfirm } = deps;

  function clearTargetDetails() {
    state.details = null;
    ["metaTitle", "metaPov", "metaLocation", "metaTime", "metaTargetWords", "metaTargetChars", "outline", "continuityJson", "noteContent", "beatContent", "authorNoteText", "summaryText"].forEach(id => { if ($(id)) $(id).value = ""; });
    ["notesList", "beatsList", "continuity-requires", "continuity-establishes", "continuity-requires_presence", "continuity-establishes_presence", "continuity-arrivals", "continuity-departures", "continuity-requires_events", "continuity-establishes_events", "continuity-event_links"].forEach(id => { if ($(id)) $(id).innerHTML = ""; });
    ["detailsStatus", "sceneTimeline", "locationTimelineOutput", "eventLinksOutput", "impactOutput", "contextOutput", "editorialOutput", "auditOutput"].forEach(id => { if ($(id)) $(id).textContent = ""; });
  }

  async function loadDetails() {
    let context = null;
    try {
      if (!state.branch || !state.targetUid || !["chapter", "scene"].includes(state.targetType)) throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");
      context = captureNavigationContext(state);
      const d = await api("/api/writing/details?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + context.targetType + "&target_uid=" + encodeURIComponent(context.targetUid));
      if (!isNavigationContextCurrent(state, context)) return;
      state.details = d.details;
      const o = state.details.object, st = state.details.state || {};
      $("metaTitle").value = o.title || "";
      $("metaPov").value = o.pov_uid || "";
      $("metaLocation").value = o.location_uid || "";
      const povHint = $("metaPovHint"), locHint = $("metaLocationHint");
      const resolveName = (uid, kind) => { if (!uid) return ""; const items = deps.mentionItems?.() || []; const f = items.find(x => x.id === uid && x.kind === kind); return f ? (f.label || uid) : uid; };
      if (povHint) povHint.textContent = o.pov_uid ? ((window.NF_I18N?.t("inspector.scene.details.fields.povHint", { name: resolveName(o.pov_uid, "characters"), uid: o.pov_uid }) || (resolveName(o.pov_uid, "characters") + " · UID: " + o.pov_uid))) : "";
      if (locHint) locHint.textContent = o.location_uid ? ((window.NF_I18N?.t("inspector.scene.details.fields.locationHint", { name: resolveName(o.location_uid, "locations"), uid: o.location_uid }) || (resolveName(o.location_uid, "locations") + " · UID: " + o.location_uid))) : "";
      $("metaTime").value = state.targetType === "scene" ? (o.story_time_anchor || "") : (o.story_time_start || "");
      $("outline").value = st.outline_text || "";
      const meta = (() => {
        try { const parsed = typeof st.metadata === "string" ? JSON.parse(st.metadata || "{}") : (st.metadata || {}); return (parsed && typeof parsed === "object") ? parsed : {}; } catch { return {} }
      })();
      $("metaTargetWords").value = meta.target_word_count != null ? String(meta.target_word_count) : "";
      $("metaTargetChars").value = meta.target_char_count != null ? String(meta.target_char_count) : "";
      const authorNote = (meta && typeof meta.author_note === "object" && meta.author_note) || null;
      if ($("authorNoteText")) $("authorNoteText").value = authorNote?.text || "";
      if ($("authorNoteDepth")) $("authorNoteDepth").value = String(authorNote?.depth ?? 4);
      if ($("authorNoteRole")) $("authorNoteRole").value = authorNote?.role === "user" ? "user" : "system";
      const summaryKey = state.targetType === "scene" ? "scene_summary" : "chapter_summary";
      const summary = (meta && typeof meta[summaryKey] === "object" && meta[summaryKey]) || null;
      if ($("summaryText")) $("summaryText").value = summary?.text || "";
      if ($("summaryRole")) $("summaryRole").value = summary?.role === "line_editor" ? "line_editor" : "planner";
      const continuityValue = meta.continuity_review || {};
      continuity.renderContinuityForm(continuityValue);
      $("continuityJson").value = JSON.stringify(continuityValue, null, 2);
      $("continuityEditor").classList.toggle("hidden", state.targetType !== "scene");
      // #sceneExtras visibility is owned solely by renderTarget() in
      // navigator.js (scene-only: notes/beats/continuity are scene-scoped).
      // loadDetails() must never unhide it here — for a Chapter target that
      // would resurrect scene blocks renderTarget just hid.
      $("notesList").innerHTML = (state.details.notes || []).map(n => '<div class="item"><b>' + esc(n.note_type) + '</b><p>' + esc(n.content) + '</p><button type="button" class="secondary danger" data-archive-note="' + esc(n.note_uid) + '">' + (window.NF_I18N?.t("app.archive") || "Archive") + '</button></div>').join("") || '<div class="muted">' + (window.NF_I18N?.t("app.noNotes") || "No notes") + '</div>';
      $("beatsList").innerHTML = (state.details.beats || []).map(b => '<div class="item"><b>' + esc(b.beat_order + 1) + '. ' + esc(b.beat_type) + ' · ' + esc(b.status) + '</b><p>' + esc(b.content) + '</p><button type="button" class="secondary danger" data-archive-beat="' + esc(b.beat_uid) + '">' + (window.NF_I18N?.t("app.archive") || "Archive") + '</button></div>').join("") || '<div class="muted">' + (window.NF_I18N?.t("app.noBeats") || "No beats") + '</div>';
      $$("[data-archive-note]", $("notesList")).forEach(b => b.onclick = () => saveWriting("archive_note", { item_uid: b.dataset.archiveNote }));
      $$("[data-archive-beat]", $("beatsList")).forEach(b => b.onclick = () => saveWriting("archive_beat", { item_uid: b.dataset.archiveBeat }));
      status("detailsStatus", window.NF_I18N?.t("forms.detailsLoaded") || "Details loaded");
      deps.onDetailsLoaded?.();
      refreshTargetProgress();
      await loadTimeline();
    } catch (e) {
      if (!context || isNavigationContextCurrent(state, context)) status("detailsStatus", e.message, true);
    }
  }

  async function saveWriting(action, extra = {}) {
    if (!state.branch || !state.targetUid) throw new Error(i18n.t("app.selectBranchAndTarget"));
    const context = captureNavigationContext(state);
    const detailsMatchesContext = state.details
      && (!state.details.target_type || state.details.target_type === context.targetType)
      && (!state.details.target_uid || state.details.target_uid === context.targetUid);
    let expectedVersion = detailsMatchesContext ? state.details?.state?.state_version : null;
    if (expectedVersion == null) {
      const branchRecord = ((await api("/api/branches")).branches || []).find(b => b.branch_uid === context.branch);
      if (!branchRecord) throw new Error(window.NF_I18N?.t("forms.branchNoLongerExists") || "Branch no longer exists");
      expectedVersion = branchRecord.state_version;
    }
    if (!isNavigationContextCurrent(state, context)) return null;
    const d = await api("/api/writing/save", { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, expected_version: expectedVersion, action, ...extra });
    // User may have navigated away while saving — don't reload this form into the new target.
    if (!isNavigationContextCurrent(state, context)) return d;
    await loadDetails();
    if (!isNavigationContextCurrent(state, context)) return d;
    await loadBranches();
    return d;
  }

  async function loadChapterBoard() {
    const context = captureNavigationContext(state);
    try {
      // Central board view (#writingViewTimeline) owns #chapterBoard; the
      // Inspector Checks panel keeps its own #sceneTimeline via loadTimeline().
      const el = $("chapterBoard");
      if (!el) return;
      const detailsObj = state.details?.object;
      if (!context.branch || !detailsObj || !["chapter", "scene"].includes(context.targetType)) {
        el.innerHTML = '<div class="empty">' + (window.NF_I18N?.t("app.selectChapterOrScene") || "Select a Chapter or Scene.") + "</div>";
        return;
      }
      const chapterUid = context.targetType === "chapter" ? context.targetUid : detailsObj.chapter_uid;
      if (!chapterUid) {
        el.innerHTML = '<div class="empty">' + (window.NF_I18N?.t("app.sceneHasNoParentChapter") || "This scene has no parent chapter.") + "</div>";
        return;
      }
      const timeline = await api("/api/writing/timeline?branch_uid=" + encodeURIComponent(context.branch) + "&chapter_uid=" + encodeURIComponent(chapterUid));
      if (!isNavigationContextCurrent(state, context)) return;
      let review = { review: { findings: [] } };
      try {
        review = await api("/api/editorial-review?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=chapter&target_uid=" + encodeURIComponent(chapterUid));
      } catch (e) { console.warn("[chapterBoard] editorial review failed:", e.message); }
      if (!isNavigationContextCurrent(state, context)) return;
      const findings = review?.review?.findings || [], scenes = timeline.timeline?.scenes || [];
      el.innerHTML = '<div class="scene-board">' + scenes.map(s => {
        const own = findings.filter(f => f.source_refs?.scene_uid === s.scene_uid);
        const hasDecl = Object.values(s.continuity_review || {}).some(v => Array.isArray(v) && v.length);
        const check = own.length ? i18n.t("common.hasRemarks") : hasDecl ? i18n.t("common.declarationsVerified") : i18n.t("common.noDeclarations");
        const tone = own.length ? "check-warn" : hasDecl ? "check-good" : "check-neutral";
        return '<article class="scene-card" data-board-scene="' + esc(s.scene_uid) + '"><div class="topline"><b>' + esc(i18n.t("inspector.scene.details.board.sceneTitle", {number: s.scene_number, title: s.title})) + '</b><span class="pill" title="' + esc(s.branch_status) + '">' + esc(s.branch_status) + '</span></div><p class="muted">' + esc(s.story_time_anchor || i18n.t("common.timeNotSet")) + '</p><p>' + esc(i18n.t("inspector.scene.details.board.pov", {name: s.pov_uid || i18n.t("common.notSpecified")})) + " · " + esc(i18n.t("inspector.scene.details.board.location", {name: s.location_uid || i18n.t("common.notSpecified")})) + "</p><p>" + esc(i18n.t("inspector.scene.details.board.counts", {beats: s.beat_count, notes: s.note_count})) + "</p>" + '<p><span class="check-status ' + tone + '">' + esc(check) + '</span></p><button type="button" class="secondary" data-board-open="' + esc(s.scene_uid) + '">' + esc(i18n.t("common.openScene")) + "</button></article>";
      }).join("") + "</div>";
      $$("[data-board-open]").forEach(b => b.onclick = () => selectSceneFromBoard(b.dataset.boardOpen));
    } catch (e) { if (isNavigationContextCurrent(state, context) && $("chapterBoard")) $("chapterBoard").textContent = e.message; }
  }

  // Board/timeline navigation goes through the Navigator via a callback
  // injected by app.js (details -> navigator would be a circular import).
  /** @type {(sceneUid: string) => void} */
  let selectSceneFromBoard = () => {};

  // Target progress lives in the Editor counter, which is created before
  // details in app.js; app.js injects the refresh callback after both exist.
  let refreshTargetProgress = () => {};

  async function loadTimeline() {
    let context = null;
    try {
      const el = $("sceneTimeline");
      context = captureNavigationContext(state);
      const detailsObj = state.details?.object;
      if (!context.branch || !detailsObj || !["chapter", "scene"].includes(context.targetType)) {
        el.innerHTML = '<div class="empty">' + (window.NF_I18N?.t("app.selectChapterOrScene") || "Select a Chapter or Scene.") + "</div>";
        return;
      }
      const chapterUid = context.targetType === "chapter" ? context.targetUid : detailsObj.chapter_uid;
      if (!chapterUid) {
        el.innerHTML = '<div class="empty">' + (window.NF_I18N?.t("app.sceneHasNoParentChapter") || "This scene has no parent chapter.") + "</div>";
        return;
      }
      const d = await api("/api/writing/timeline?branch_uid=" + encodeURIComponent(context.branch) + "&chapter_uid=" + encodeURIComponent(chapterUid));
      if (!isNavigationContextCurrent(state, context)) return;
      const items = d.timeline.scenes || [];
      el.innerHTML = items.length ? items.map(s => '<div class="item ' + (state.targetType === "scene" && state.targetUid === s.scene_uid ? "active" : "") + '"><div class="topline"><b>' + esc(i18n.t("inspector.scene.details.board.sceneTitle", {number: s.scene_number, title: s.title})) + '</b><span class="pill" title="' + esc(s.branch_status) + '">' + esc(s.branch_status) + '</span></div><p class="muted">' + esc(s.story_time_anchor || i18n.t("common.timeNotSet")) + '</p><p class="muted">' + esc(i18n.t("inspector.scene.details.board.timelineCounts", {notes: s.note_count, beats: s.beat_count, drafts: s.draft_count})) + (s.accepted_draft_uid ? " · " + esc(i18n.t("inspector.scene.details.board.accepted", {uid: s.accepted_draft_uid})) : "") + '</p><button type="button" class="secondary" data-timeline-scene="' + esc(s.scene_uid) + '">' + esc(i18n.t("common.openScene")) + '</button></div>').join("") : '<div class="empty">' + esc(i18n.t("inspector.scene.details.board.noScenes")) + '</div>';
      $$("[data-timeline-scene]").forEach(b => b.onclick = () => selectSceneFromBoard(b.dataset.timelineScene));
    } catch (e) { if (!context || isNavigationContextCurrent(state, context)) $("sceneTimeline").textContent = e.message; }
  }

  function bindBoardNavigation(selectHierarchyTarget) {
    selectSceneFromBoard = (sceneUid) => selectHierarchyTarget("scene", sceneUid);
  }

  function bindTargetProgressRefresh(updateEditorWordCount) {
    if (typeof updateEditorWordCount === "function") refreshTargetProgress = updateEditorWordCount;
  }

  function bind() {
    const boardButton = $("refreshBoard");
    if (boardButton) boardButton.onclick = () => loadChapterBoard();
    $("loadDetails").onclick = loadDetails;
    $("saveMetadata").onclick = async () => {
      try {
        /** @type {Record<string, any>} */
        const fields = { title: $("metaTitle").value, pov_uid: $("metaPov").value || null };
        if (state.targetType === "scene") { fields.location_uid = $("metaLocation").value || null; fields.story_time_anchor = $("metaTime").value || null; } else { fields.story_time_start = $("metaTime").value || null; }
        await saveWriting("metadata", { fields });
        status("detailsStatus", window.NF_I18N?.t("forms.metadataSaved") || "Metadata saved");
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    $("continuityEditor").addEventListener("click", event => {
      const target = /** @type {HTMLElement | null} */ (event.target);
      const add = /** @type {HTMLElement | null} */ (target?.closest("[data-continuity-add]"));
      if (add) { continuity.addContinuityRow(add.dataset.continuityAdd); continuity.updateContinuityCounts(); return; }
      const remove = /** @type {HTMLElement | null} */ (target?.closest("[data-continuity-remove]"));
      if (remove) { remove.closest("[data-continuity-row]")?.remove(); continuity.updateContinuityCounts(); }
    });
    $("applyContinuityJson").onclick = () => {
      try {
        const value = JSON.parse($("continuityJson").value || "{}");
        continuity.validateContinuityValue(value);
        continuity.renderContinuityForm(value);
        status("detailsStatus", window.NF_I18N?.t("forms.jsonApplied") || "JSON applied to visual editor");
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    $("saveContinuity").onclick = async () => {
      try {
        const continuityData = continuity.collectContinuityForm();
        $("continuityJson").value = JSON.stringify(continuityData, null, 2);
        await saveWriting("continuity", { continuity: continuityData });
        status("detailsStatus", window.NF_I18N?.t("forms.continuitySaved") || "Continuity declarations saved");
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    $("saveOutline").onclick = async () => {
      try {
        await saveWriting("outline", { outline_text: $("outline").value });
        status("detailsStatus", window.NF_I18N?.t("forms.outlineSaved") || "Outline saved");
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    const parseTargetCount = (value) => {
      const trimmed = (value || "").trim();
      // Blank OR 0 clears the target (0 is stored as null, never as a goal,
      // so the editor progress bar's `> 0` gate stays consistent).
      if (!trimmed || Number(trimmed) === 0) return null;
      const parsed = Number(trimmed);
      if (!Number.isInteger(parsed) || parsed < 1 || parsed > 1000000) throw new Error(window.NF_I18N?.t("forms.invalidTargetCount") || "Target must be a positive integer up to 1,000,000; blank or 0 clears it.");
      return parsed;
    };
    $("saveTargetCount").onclick = () => withLock("saveTargetCount", async () => {
      try {
        const target_counts = { target_word_count: parseTargetCount($("metaTargetWords").value), target_char_count: parseTargetCount($("metaTargetChars").value) };
        await saveWriting("target_count", { target_counts });
        status("detailsStatus", window.NF_I18N?.t("forms.targetCountSaved") || "Target saved");
      } catch (e) { status("detailsStatus", e.message, true); }
    });
    const saveAuthorNote = async (clear) => {
      try {
        const text = ($("authorNoteText")?.value || "").trim();
        const depth = Number($("authorNoteDepth")?.value ?? 4);
        const role = $("authorNoteRole")?.value === "user" ? "user" : "system";
        const author_note = (clear || !text) ? null : { text, depth: Number.isFinite(depth) ? depth : 4, role };
        await saveWriting("author_note", { author_note });
        status("detailsStatus", window.NF_I18N?.t("forms.authorNoteSaved") || "Author's Note saved");
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    if ($("saveAuthorNote")) $("saveAuthorNote").onclick = () => withLock("saveAuthorNote", () => saveAuthorNote(false));
    if ($("clearAuthorNote")) $("clearAuthorNote").onclick = () => withLock("clearAuthorNote", () => saveAuthorNote(true));
    // Phase 6 slice 6 — hierarchical summary of the accepted text. Generation
    // runs the existing planner / line_editor Agent Role against the accepted
    // draft as source Candidate and only fills the textarea (ephemeral);
    // saving is explicit (askConfirm + askText reason) through the same
    // optimistic-locked /api/writing/save path as the Author's Note.
    const summaryStatus = (text) => { if ($("summaryStatus")) $("summaryStatus").textContent = text; };
    const acceptedDraftForSummary = async (context) => {
      if (!["scene", "chapter"].includes(context.targetType) || !context.branch || !context.targetUid) {
        throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.selectTarget") || "Select a Chapter or Scene first");
      }
      const d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + context.targetType + "&target_uid=" + encodeURIComponent(context.targetUid));
      if (!isNavigationContextCurrent(state, context)) return null;
      const accepted = (d.drafts || []).find(x => x.status === "accepted");
      if (!accepted) throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.noAccepted") || "No accepted draft for this target; accept a Candidate first");
      return accepted;
    };
    const generateSummary = async () => {
      const context = captureNavigationContext(state);
      try {
        const role = $("summaryRole")?.value === "line_editor" ? "line_editor" : "planner";
        const accepted = await acceptedDraftForSummary(context);
        if (!accepted || !isNavigationContextCurrent(state, context)) return;
        const prompt = (window.NF_I18N?.t("inspector.scene.details.summary.prompt") || "Summarize the accepted text of this target in at most 200 words, preserving only facts the continuation must remember (events, promises, injuries, locations). Reply with the summary only.") + "\n\n" + (accepted.content || "");
        if (prompt.length > 19000) throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.tooLong") || "Accepted text is too long to summarize in one request");
        const requestUid = "role-" + Date.now() + "-" + Math.random().toString(16).slice(2);
        summaryStatus(window.NF_I18N?.t("inspector.scene.details.summary.generating") || "Generating…");
        await api("/api/agent-roles/run", { role_id: role, branch_uid: context.branch, prompt, target_type: context.targetType, target_uid: context.targetUid, source_draft_uid: accepted.draft_uid, mode: "Novel", request_uid: requestUid, stream: true });
        if (!isNavigationContextCurrent(state, context)) { await api("/api/agent-roles/cancel", { request_uid: requestUid }); return; }
        let job = null;
        while (true) {
          const d = await api("/api/agent-roles/status?request_uid=" + encodeURIComponent(requestUid)); job = d.job;
          if (!isNavigationContextCurrent(state, context)) { await api("/api/agent-roles/cancel", { request_uid: requestUid }); return; }
          if (job.state === "completed") break;
          if (job.state === "failed" || job.state === "cancelled") throw new Error(job.error?.message || (window.NF_I18N?.t("inspector.scene.details.summary.failed") || "Summary generation failed"));
          await new Promise(r => setTimeout(r, 700));
        }
        const result = job.agent_role || {};
        const text = typeof result.report === "string" ? result.report.trim() : "";
        if (!text) throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.empty") || "The role returned no summary text");
        if ($("summaryText")) $("summaryText").value = text.slice(0, 12000);
        summaryStatus(window.NF_I18N?.t("inspector.scene.details.summary.generated") || "Generated — review, then Save summary");
      } catch (e) {
        if (isNavigationContextCurrent(state, context)) summaryStatus(e.message);
      }
    };
    const saveSummary = async (clear) => {
      try {
        const context = captureNavigationContext(state);
        if (!["scene", "chapter"].includes(context.targetType) || !context.branch || !context.targetUid) {
          throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.selectTarget") || "Select a Chapter or Scene first");
        }
        const role = $("summaryRole")?.value === "line_editor" ? "line_editor" : "planner";
        if (!clear) {
          const accepted = await acceptedDraftForSummary(context);
          if (!accepted || !isNavigationContextCurrent(state, context)) return;
          const text = ($("summaryText")?.value || "").trim();
          if (!text) throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.emptyText") || "Summary text is empty");
          if (text.length > 12000) throw new Error(window.NF_I18N?.t("inspector.scene.details.summary.tooBig") || "Summary exceeds 12000 characters");
          const ok = await askConfirm({ title: window.NF_I18N?.t("inspector.scene.details.summary.saveTitle") || "Save summary", message: window.NF_I18N?.t("inspector.scene.details.summary.saveMessage") || "Save this summary for the accepted text? It will be used as context while it still matches the accepted draft." });
          if (!ok || !isNavigationContextCurrent(state, context)) return;
          const reason = await askText({ title: window.NF_I18N?.t("inspector.scene.details.summary.reasonTitle") || "Audit reason", label: window.NF_I18N?.t("inspector.scene.details.summary.reasonLabel") || "Reason (required)", confirmText: window.NF_I18N?.t("inspector.scene.details.summary.save") || "Save summary" });
          if (reason == null || !isNavigationContextCurrent(state, context)) return;
          await saveWriting("summary", { summary: { text, draft_uid: accepted.draft_uid, role }, reason: reason.trim() });
          status("detailsStatus", window.NF_I18N?.t("forms.summarySaved") || "Summary saved");
        } else {
          const reason = await askText({ title: window.NF_I18N?.t("inspector.scene.details.summary.clearTitle") || "Clear summary", label: window.NF_I18N?.t("inspector.scene.details.summary.reasonLabel") || "Reason (required)", confirmText: window.NF_I18N?.t("inspector.scene.details.summary.clear") || "Clear" });
          if (reason == null || !isNavigationContextCurrent(state, context)) return;
          await saveWriting("summary", { summary: null, reason: reason.trim() });
          status("detailsStatus", window.NF_I18N?.t("forms.summarySaved") || "Summary saved");
        }
      } catch (e) { status("detailsStatus", e.message, true); }
    };
    if ($("generateSummary")) $("generateSummary").onclick = () => withLock("generateSummary", () => generateSummary());
    if ($("saveSummary")) $("saveSummary").onclick = () => withLock("saveSummary", () => saveSummary(false));
    if ($("clearSummary")) $("clearSummary").onclick = () => withLock("clearSummary", () => saveSummary(true));
    $("addNote").onclick = () => withLock("addNote", async () => {
      try {
        await saveWriting("note", { note_type: $("noteType").value, content: $("noteContent").value });
        $("noteContent").value = "";
        status("detailsStatus", window.NF_I18N?.t("forms.noteAdded") || "Note added");
      } catch (e) { status("detailsStatus", e.message, true); }
    });
    $("addBeat").onclick = () => withLock("addBeat", async () => {
      try {
        await saveWriting("beat", { beat_type: $("beatType").value, content: $("beatContent").value, is_optional: true });
        $("beatContent").value = "";
        status("detailsStatus", window.NF_I18N?.t("forms.beatAdded") || "Beat added");
      } catch (e) { status("detailsStatus", e.message, true); }
    });
    $("runEditorialReview").onclick = async () => {
    await withButtonBusy("runEditorialReview", async () => {
      const context = captureNavigationContext(state);
      try {
        if (!state.branch || !state.targetUid || !["chapter", "scene"].includes(state.targetType)) throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");
        const d = await api("/api/editorial-review?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + encodeURIComponent(context.targetType) + "&target_uid=" + encodeURIComponent(context.targetUid)), r = d.review;
        if (!isNavigationContextCurrent(state, context)) return;
        $("editorialOutput").innerHTML = '<div class="item"><b>' + esc(i18n.t("inspector.checks.editorialReview.findings", {count: r.finding_count})) + '</b><p class="muted">' + esc(i18n.t("inspector.checks.editorialReview.summary", {targets: r.targets_reviewed.length})) + '</p></div>' + (typeof findingCards === "function" ? findingCards(r.findings, i18n.t("inspector.checks.editorialReview.noFindings")) : "");
        // Phase 8.4: attach receipt subjects to the parsed cards (receipts.js
        // decorates them into clickable "Show in editor & state" buttons).
        if (typeof findingCards === "function") {
          const subjects = findingCards._lastReceiptData || [];
          $("editorialOutput").querySelectorAll(".finding-card").forEach((card, i) => { card._receiptData = subjects[i]; });
          deps.onFindingsRendered?.();
        }
      } catch (e) { if (isNavigationContextCurrent(state, context)) $("editorialOutput").textContent = e.message; }
    });
    };
    $("runAudit").onclick = async () => {
    await withButtonBusy("runAudit", async () => {
      const context = captureNavigationContext(state);
      try {
        if (!state.branch || !state.targetUid || !["chapter", "scene"].includes(state.targetType)) throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");
        const d = await api("/api/audit?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + encodeURIComponent(context.targetType) + "&target_uid=" + encodeURIComponent(context.targetUid)), a = d.audit;
        if (!isNavigationContextCurrent(state, context)) return;
        $("auditOutput").innerHTML = '<div class="item"><b>' + esc(i18n.t("inspector.checks.audit.findings", {count: a.finding_count})) + '</b><p class="muted">' + esc(i18n.t("inspector.checks.audit.summary", {scope: a.scope})) + '</p></div>' + (typeof findingCards === "function" ? findingCards(a.findings, i18n.t("inspector.checks.audit.noFindings")) : "");
        // Phase 8.4: attach receipt subjects to the parsed cards (receipts.js
        // decorates them into clickable "Show in editor & state" buttons).
        if (typeof findingCards === "function") {
          const subjects = findingCards._lastReceiptData || [];
          $("auditOutput").querySelectorAll(".finding-card").forEach((card, i) => { card._receiptData = subjects[i]; });
          deps.onFindingsRendered?.();
        }
        // Phase 8.3: hanging Chekhov guns join the Audit block (read-only;
        // textContent only, click navigates through the board flow).
        try {
          const gridData = await api("/api/plot-grid?branch_uid=" + encodeURIComponent(context.branch));
          if (!isNavigationContextCurrent(state, context)) return;
          const guns = gridData?.grid?.hanging_guns || [];
          const block = document.createElement("div");
          block.className = "item plotgrid-audit-guns";
          const bt = (key, fb, params) => { const v = window.NF_I18N?.t?.(key, params); return v && v !== key ? v : fb; };
          const h = document.createElement("b");
          h.textContent = bt("app.writingViews.plotgrid.hangingTitle", "Hanging Chekhov guns");
          block.append(h);
          if (!guns.length) {
            const p = document.createElement("p");
            p.className = "muted";
            p.textContent = bt("app.writingViews.plotgrid.hangingEmpty", "No hanging guns — every planted thread is paid off.");
            block.append(p);
          } else {
            const list = document.createElement("ul");
            list.className = "plotgrid-gun-list";
            for (const gun of guns) {
              const li = document.createElement("li");
              li.className = "plotgrid-gun-item";
              const btn = document.createElement("button");
              btn.type = "button";
              btn.className = "secondary plotgrid-gun-link";
              btn.dataset.plotOpen = gun.scene_uid || "";
              const kindWord = gun.kind === "tracker"
                ? bt("app.writingViews.plotgrid.gunTracker", "tracker {status}", { status: gun.status || "" })
                : bt("app.writingViews.plotgrid.gunEvent", "event");
              btn.textContent = bt("app.writingViews.plotgrid.gunLine", "{id} ({kind}) — {chapter} · {scene}", {
                id: gun.event_id || "", kind: kindWord,
                chapter: gun.chapter_title || gun.chapter_uid || "",
                scene: gun.scene_title || gun.scene_uid || "",
              });
              if (gun.detail) btn.title = String(gun.detail);
              btn.addEventListener("click", () => {
                if (!btn.dataset.plotOpen) return;
                selectSceneFromBoard(btn.dataset.plotOpen);
              });
              li.append(btn);
              list.append(li);
            }
            block.append(list);
          }
          $("auditOutput").append(block);
        } catch { /* hanging guns are best-effort in Audit; findings above stay */ }
      } catch (e) { if (isNavigationContextCurrent(state, context)) $("auditOutput").textContent = e.message; }
    });
    };
    $("previewContext").onclick = async () => {
    await withButtonBusy("previewContext", async () => {
      const context = captureNavigationContext(state);
      try {
        if (!state.branch || !state.targetUid) throw new Error(i18n.t("app.selectBranchAndTarget"));
        status("contextStatus", window.NF_I18N?.t("app.buildingContextPreview") || "Building context preview…");
        const previewPov=(context.targetType==="scene"||context.targetType==="chapter")?($("generatePov")?.value.trim()||$("metaPov")?.value.trim()||""):"";
        const previewLang=$("generateOutputLang")?.value.trim()||"";
        const q = "/api/context?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + encodeURIComponent(context.targetType) + "&target_uid=" + encodeURIComponent(context.targetUid) + "&mode=" + encodeURIComponent($("contextMode").value) + "&budget=" + encodeURIComponent($("contextBudget").value) + "&pov_char=" + encodeURIComponent(previewPov) + "&output_lang=" + encodeURIComponent(previewLang) + "&include_notes=1&include_beats=1";
        const d = await api(q);
        if (!isNavigationContextCurrent(state, context)) return;
        const c = d.context;
        const budgetBadge = $("tokenBudgetBadge");
        if (budgetBadge) {
          budgetBadge.textContent = "≈" + c.estimated_tokens + " / " + c.budget;
          budgetBadge.hidden = false;
        }
        $("contextOutput").innerHTML = '<div class="item"><b>' + esc(i18n.t("inspector.checks.contextPack.estimated", {tokens: c.estimated_tokens, budget: c.budget})) + '</b><p class="muted">' + esc(i18n.t("inspector.checks.contextPack.blocks", {blocks: c.blocks.length, dropped: c.dropped.length})) + '</p></div>' + c.blocks.map(b => '<details class="item"><summary>' + esc(b.rec_type) + ' · ' + esc(b.field_path) + '</summary><pre>' + esc(b.now_value) + '</pre></details>').join("") + (c.dropped.length ? '<details class="item"><summary>' + esc(i18n.t("inspector.checks.contextPack.droppedSources")) + '</summary><pre>' + esc(JSON.stringify(c.dropped, null, 2)) + '</pre></details>' : '');
        status("contextStatus", i18n.t("inspector.checks.contextPack.ready"));
      } catch (e) { if (isNavigationContextCurrent(state, context)) status("contextStatus", e.message, true); }
    });
    };
  }

  return { bind, loadDetails, saveWriting, clearTargetDetails, loadChapterBoard, loadTimeline, bindBoardNavigation, bindTargetProgressRefresh, refresh: loadDetails };
}