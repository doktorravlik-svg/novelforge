// Editor/Candidate feature module. Candidate state is private to this domain.
import { findWordMatches } from "./dom.js";
export function createEditor(deps) {
  const { api, $, $$, esc, status, notify, state, captureNavigationContext, isNavigationContextCurrent, diff, getEditorContent, setEditorContent, withLock, toolbarLangFor, onCandidateAccepted } = deps;
  let drafts = [];
  let selected = null;
  // Mutation guards: withLock disables the clicked button only, so programmatic
  // re-entry (keyboard shortcut, double-click racing a re-render) still needs
  // these in-flight flags. Without them a fast double-click could POST twice:
  // saveRevision would create two identical child Candidates and a second
  // accept would fail on the already-accepted draft.
  let saveRevisionInFlight = false;
  let draftActionInFlight = false;

  // Phase 7 slice 3: quiet draft buffer in localStorage.
  // The buffer remembers the accepted Candidate version it was based on
  // (`baseVersion`); on return we never auto-apply it when the server has
  // since advanced (`state.editorBufferVersion` carries the loaded accepted
  // version, set by loadDrafts). Key shape: prefix once, then
  // branch:targetType:targetUid (no double colon after the prefix).
  const BUFFER_KEY_PREFIX = "nf_draft_buffer";
  let bufferSaveTimer = null;
  let bufferRestoreInFlight = false;

  function draftBufferKeyFor(branch, targetType, targetUid) {
    if (!branch || !targetUid) return null;
    return BUFFER_KEY_PREFIX + ":" + branch + ":" + targetType + ":" + targetUid;
  }
  function draftBufferKey() {
    return draftBufferKeyFor(state.branch, state.targetType, state.targetUid);
  }

  function readEditorBuffer(key) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return null;
      const obj = JSON.parse(raw);
      if (!obj || typeof obj !== "object") return null;
      return {
        content: typeof obj.content === "string" ? obj.content : "",
        savedAt: typeof obj.saved_at === "string" ? obj.saved_at : null,
        baseVersion: obj.version === null || obj.version === undefined ? null : obj.version,
      };
    } catch { return null; }
  }

  function writeEditorBuffer(content, baseVersion, key = draftBufferKey()) {
    if (!key || typeof content !== "string") return null;
    try {
      const savedAt = new Date().toISOString();
      localStorage.setItem(key, JSON.stringify({ content, saved_at: savedAt, version: baseVersion ?? null }));
      state.editorBufferSavedAt = savedAt;
      return savedAt;
    } catch { return null; }
  }

  function clearEditorBuffer(key = draftBufferKey()) {
    if (!key) return;
    try { localStorage.removeItem(key); } catch { /* storage unavailable */ }
    if (key === draftBufferKey()) {
      state.editorBufferSavedAt = null;
      state.editorFixedVersion = null;
    }
  }

  function syncBufferStatusFromStorage() {
    const key = draftBufferKey();
    const saved = key ? readEditorBuffer(key) : null;
    state.editorBufferSavedAt = saved ? saved.savedAt : null;
    updateBufferStatus();
  }

  async function attemptRestoreEditorBuffer(ctx = null) {
    if (bufferRestoreInFlight) return null;
    const key = draftBufferKey();
    if (!key) return null;
    const saved = readEditorBuffer(key);
    if (!saved || !saved.savedAt || !saved.content.trim()) return null;
    const context = ctx || (typeof captureNavigationContext === "function" ? captureNavigationContext(state) : null);
    const t = (k, vars) => { const v = window.NF_I18N?.t(k, vars); return typeof v === "string" && v ? v : null; };
    const time = bufferTimeString(saved.savedAt);
    const acceptedVersion = state.editorBufferVersion ?? null;
    const conflict = saved.baseVersion !== null && saved.baseVersion !== undefined
      && acceptedVersion !== null && acceptedVersion !== undefined
      && String(saved.baseVersion) !== String(acceptedVersion);
    if (conflict) {
      state.editorBufferConflict = acceptedVersion;
      state.editorBufferSavedAt = saved.savedAt;
      updateBufferStatus();
      return null;
    }
    bufferRestoreInFlight = true;
    try {
      const ok = await deps.askConfirm({
        title: t("editor.draftBufferStatus.restoreTitle") || "Restore draft buffer?",
        message: t("editor.draftBufferStatus.restoreMessage", { time }) || ("An unsaved draft buffer from " + time + " was found for this target."),
        confirmText: t("editor.draftBufferStatus.restoreConfirm") || "Restore buffer",
        cancelText: t("editor.draftBufferStatus.restoreCancel") || "Discard buffer",
      });
      if (context && typeof isNavigationContextCurrent === "function" && !isNavigationContextCurrent(state, context)) return null;
      if (!ok) {
        clearEditorBuffer(key);
        updateBufferStatus();
        return null;
      }
      // setEditorContent re-baselines editorOriginalContent (app.js), which
      // would make the restored text look clean and wipe a stale buffer on
      // the counter recompute; keep the pre-restore baseline so
      // updateEditorWordCount() recomputes dirty=true for the restored text.
      const baseline = state.editorOriginalContent;
      setEditorContent(saved.content);
      state.editorOriginalContent = baseline;
      state.editorDirty = true;
      state.editorBufferSavedAt = saved.savedAt;
      state.editorBufferConflict = null;
      updateEditorWordCount();
      syncCandidateActions();
      updateBufferStatus();
      return saved;
    } finally {
      bufferRestoreInFlight = false;
    }
  }

  // Phase 8.5 Find & Replace (local buffer mode): replace the editor
  // buffer text while KEEPING the pre-restore baseline, so the replaced
  // text stays dirty exactly like a restored draft buffer and the author
  // saves it explicitly as a new Candidate. The server is never touched.
  function replaceBufferKeepingBaseline(newContent) {
    const baseline = state.editorOriginalContent;
    setEditorContent(newContent);
    state.editorOriginalContent = baseline;
    state.editorDirty = true;
    updateEditorWordCount();
    syncCandidateActions();
    updateBufferStatus();
    scheduleBufferSave();
    return true;
  }

  // Region-aware date caption; raw ISO stays in title for exact reference.
  // Epoch/NaN timestamps are unusable data (backend 0/default), never display them.
  function draftDateMarkup(value) {
    // formatDate is the single date authority: it parses SQLite space-
    // separated timestamps ("2026-12-09 07:06:00") and Unix epochs that a
    // `new Date(raw)` gate would drop (Invalid Date in older Safari for the
    // space form; NaN for bare epoch numbers). Empty result = no caption.
    const formatted = window.NF_I18N?.formatDate?.(value) || "";
    if (!formatted) return "";
    return '<span title="' + esc(String(value ?? "")) + '">' + esc(formatted) + "</span>";
  }

  // Provenance is a chain property, not just the local source_type: a
  // "revision" Candidate authored on top of an AI generation is mixed
  // origin, while the same revision on a human/import base stays author's.
  // The resolver walks parent_draft_uid within the loaded list (cycle- and
  // missing-parent-safe) and returns one contract for badges and selects:
  // kind drives the CSS class, tag is the short [ИИ]/[Автор] label and
  // description is the accessible tooltip text (raw source_type preserved
  // there for unknown values instead of inventing an origin).
  function provenanceForDraft(draft) {
    const byUid = new Map(drafts.map(x => [x.draft_uid, x]));
    const chain = [];
    const seen = new Set();
    let cur = draft || null;
    while (cur && !seen.has(cur.draft_uid)) {
      seen.add(cur.draft_uid);
      chain.push(cur);
      cur = cur.parent_draft_uid ? byUid.get(cur.parent_draft_uid) || null : null;
    }
    const hasGeneration = chain.some(x => x.source_type === "generation");
    const hasImport = chain.some(x => x.source_type === "import");
    const hasAuthorEdit = chain.some(x => x.source_type === "revision" || x.source_type === "manual");
    let kind;
    if (hasGeneration && hasAuthorEdit) kind = "mixed";
    else if (hasGeneration) kind = "ai";
    else if (draft?.source_type === "import") kind = "import";
    else if (draft?.source_type === "manual" || draft?.source_type === "revision") kind = "human";
    else if (hasImport && !hasAuthorEdit) kind = "import";
    else kind = "unknown";
    const tagKey = { ai: "editor.provenance.aiTag", human: "editor.provenance.humanTag", mixed: "editor.provenance.mixedTag", import: "editor.provenance.importTag", unknown: "editor.provenance.unknownTag" }[kind];
    const descKey = { ai: "editor.provenance.ai", human: "editor.provenance.human", mixed: "editor.provenance.mixed", import: "editor.provenance.import", unknown: "editor.provenance.unknown" }[kind];
    const fallbackTag = { ai: "[AI]", human: "[Author]", mixed: "[AI+Author]", import: "[Import]", unknown: "[?]" }[kind];
    const fallbackDesc = { ai: "AI Candidate", human: "Human", mixed: "AI basis + author revision", import: "Imported", unknown: "Unknown origin" }[kind];
    const tag = window.NF_I18N?.t(tagKey) || fallbackTag;
    const baseDesc = window.NF_I18N?.t(descKey) || fallbackDesc;
    const rawType = String(draft?.source_type || "");
    const title = kind === "unknown" && rawType ? baseDesc + " · source_type: " + rawType : baseDesc + " · source_type: " + (rawType || "—");
    return { kind, tag, description: baseDesc, title };
  }

  function provenanceBadgeLabel(draft) {
    return provenanceForDraft(draft).tag;
  }

  // Draft lifecycle labels go through locale keys; the raw status stays in
  // title attributes for diagnostics instead of leaking into visible text.
  function draftStatusLabel(status) {
    const key = "editor.draftStatus." + String(status || "");
    const label = window.NF_I18N?.t(key);
    return label && label !== key ? label : String(status || "");
  }

  function provenanceBadgeMarkup(draft) {
    const p = provenanceForDraft(draft);
    return '<span class="pill provenance prov-' + esc(p.kind) + '" title="' + esc(p.title) + '">' + esc(p.tag) + ' ' + esc(p.description) + '</span>';
  }

  // Candidate actions must never look armed without a selected Candidate
  // and editor text: extractCanon needs `selected`; saveRevision needs
  // non-empty content (it also guards branch/target at call time). Synced
  // here — the module owning `selected` — on every selection/load path,
  // and re-synced after `withLock` releases `disabled` in its finally.
  function syncCandidateActions() {
    const extractBtn = $("extractCanon");
    if (extractBtn) extractBtn.disabled = !(selected && state.branch && state.targetUid);
    const llmBtn = $("extractCanonLlm");
    if (llmBtn) llmBtn.disabled = !(selected && state.branch && state.targetUid);
    const saveBtn = $("saveRevision");
    if (saveBtn) saveBtn.disabled = !(state.branch && state.targetUid && getEditorContent().trim());
    syncEditParentLabel();
  }

  function syncEditParentLabel() {
    const el = $("editParentLabel");
    if (!el) return;
    const parent = selected ? drafts.find(x => x.draft_uid === selected) : null;
    const label = parent
      ? "v" + parent.version_no
      : (window.NF_I18N?.t("editor.newRoot") || "new root");
    el.textContent = window.NF_I18N?.t("editor.parentAsHelper", { label }) || ("Parent: " + label);
  }

  function revisionReason() {
    const value = $("editReason")?.value?.trim() || "";
    if (value) return value;
    return window.NF_I18N?.t("editor.revisionReasonPlaceholder") || "manual author revision";
  }

  function versionNoFor(uid) {
    const found = drafts.find(x => x.draft_uid === uid);
    return found ? found.version_no : "?";
  }

  function reasoningForDraft(x) {
    try {
      const meta = typeof x.metadata === "string" ? JSON.parse(x.metadata || "{}") : (x.metadata || {});
      return typeof meta.reasoning === "string" && meta.reasoning.trim() ? meta.reasoning : "";
    } catch {
      return "";
    }
  }

  // Phase 4 backlog: reasoning parser. A well-formed <think> block is stored
  // out-of-band in metadata.reasoning; render it as a collapsed <details>
  // spoiler with textContent only (never innerHTML) so model output cannot
  // inject markup. Unbalanced tags stay in the prose and are not shown here.
  function attachReasoningSpoilers() {
    $$("#drafts .draft").forEach((card) => {
      const draft = drafts.find(x => x.draft_uid === card.dataset.draft);
      const reasoning = draft ? reasoningForDraft(draft) : "";
      if (!reasoning) return;
      const details = document.createElement("details");
      details.className = "reasoning-spoiler";
      const summary = document.createElement("summary");
      summary.textContent = window.NF_I18N?.t("editor.draftCard.reasoning") || "Model reasoning";
      const body = document.createElement("div");
      body.className = "reasoning-body";
      body.textContent = reasoning;
      details.append(summary, body);
      const preview = card.querySelector(".preview-clamped");
      if (preview && preview.nextSibling) card.insertBefore(details, preview.nextSibling);
      else card.appendChild(details);
    });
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
      notify(e.message, true);
      syncCompareControls();
      syncCandidateActions();
      return;
    }
    if (!isNavigationContextCurrent(state, context)) return;
    drafts = d.drafts || [];
    if (selected && !drafts.some(x => x.draft_uid === selected)) selected = null;
    state.editorBufferVersion = drafts.find(x => x.status === "accepted")?.version_no ?? null;
    if (!state.editorDirty) {
      state.editorBufferConflict = null;
      state.editorFixedVersion = null;
      syncBufferStatusFromStorage();
    } else {
      updateBufferStatus();
    }
    $("draftCount").textContent = window.NF_I18N ? window.NF_I18N.t("inspector.candidates.count", {count: drafts.length}) : drafts.length + " versions";
    const draftOptionLabel = (x) => "v" + esc(x.version_no) + " · " + esc(draftStatusLabel(x.status)) + " · " + esc(provenanceBadgeLabel(x));
    const draftOptions = drafts.map(x => '<option value="' + esc(x.draft_uid) + '" title="' + esc(x.status) + '">' + draftOptionLabel(x) + "</option>").join("");
    $("agentSourceDraft").innerHTML = '<option value="">'+(window.NF_I18N?.t("inspector.agents.roles.run.selectSource")||"Select source Candidate…")+'</option>' + draftOptions;
    if (selected) $("agentSourceDraft").value = selected;
    $("revision").innerHTML = '<option value="">'+(window.NF_I18N?.t("editor.generate.newGeneration")||"New generation (no revision source)")+'</option>' + draftOptions;
    const prevA = $("compareA").value;
    const prevB = $("compareB").value;
    $("compareA").innerHTML = draftOptions;
    $("compareB").innerHTML = draftOptions;
    syncCompareControls();
    if (drafts.length < 2) {
      // <2 empty state already rendered by syncCompareControls() above.
    } else {
      if (prevA && drafts.some(x => x.draft_uid === prevA)) $("compareA").value = prevA;
      else if (drafts.length >= 2) $("compareA").value = drafts[0].draft_uid;
      if (prevB && drafts.some(x => x.draft_uid === prevB)) $("compareB").value = prevB;
      else if (drafts.length >= 2) $("compareB").value = drafts[drafts.length - 1].draft_uid;
      if (state.writingView === "diff") compareCandidates();
    }
    $("drafts").innerHTML = drafts.length
      ? drafts.slice().reverse().map(x => '<div class="draft ' + (selected === x.draft_uid ? "selected" : "") + '" data-draft="' + esc(x.draft_uid) + '"><div class="topline"><b>' + esc(window.NF_I18N?.t('editor.versionLabel', {version: x.version_no}) || ('Version ' + x.version_no)) + '</b><span class="pill" title="' + esc(x.status) + '">' + esc(draftStatusLabel(x.status)) + '</span>' + provenanceBadgeMarkup(x) + '</div><p class="muted"><span title="' + esc(x.draft_uid) + '">' + esc(window.NF_I18N?.t('editor.draftCard.candidateLabel', {version: x.version_no}) || ('Candidate v' + x.version_no)) + '</span> · ' + draftDateMarkup(x.created_at) + (x.parent_draft_uid ? ' · ' + esc(window.NF_I18N?.t('editor.draftCard.parentCandidate', {version: versionNoFor(x.parent_draft_uid)}) || ('parent: v' + versionNoFor(x.parent_draft_uid))) : ' · ' + (window.NF_I18N?.t('editor.draftCard.rootCandidate') || 'root Candidate')) + '</p><pre class="preview-clamped">' + esc(String(x.content || "").slice(0, 600)) + (String(x.content || "").length > 600 ? "\n…" : "") + '</pre><div class="toolbar"><button class="secondary" data-action="select" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.select") || "Edit / inspect") + '</button>' + (x.status === "candidate" ? '<button class="secondary" data-action="review" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.review") || "Review") + '</button>' : "") + (["candidate", "review"].includes(x.status) ? '<button class="secondary danger" data-action="reject" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.reject") || "Reject") + '</button><button class="primary" data-action="accept" data-id="' + esc(x.draft_uid) + '">' + (window.NF_I18N?.t("editor.draftCard.actions.accept") || "Accept") + '</button>' : "") + '</div></div>').join("")
      : '<div class="empty">' + (state.targetType === "freeform"
        ? (window.NF_I18N?.t('editor.noCandidatesYetFreeform') || 'Draft is empty — start writing or generate the first version.')
        : (window.NF_I18N?.t('editor.noCandidatesYet') || 'No Candidates yet. Write an instruction above and generate, or create a manual revision.')) + '</div>';
    $$("[data-action]", $("drafts")).forEach(b => b.onclick = () => draftAction(b.dataset.action, b.dataset.id, b));
    attachReasoningSpoilers();
    deps.onDraftsLoaded?.();
    syncCandidateActions();
    updateBufferStatus();
  }

    const lock = deps.withLock || (async (_id, fn) => fn());
    const runDraftAction = async (action, uid) => {
    try {
      if (action === "select") {
        if (state.editorDirty) {
          const ok = await deps.askConfirm({
            title: window.NF_I18N?.t("editor.unsavedChangesTitle"),
            message: window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?",
            confirmText: window.NF_I18N?.t("editor.discardChanges"),
          });
          if (!ok) return;
          discardBufferForTarget();
        }
        selected = uid;
        const d = drafts.find(x => x.draft_uid === uid);
        setEditorContent(d?.content || ""); // baseline = normalized editor content
        state.editorDirty = false;
        updateEditorWordCount();
        $("revision").value = uid;
        if (deps.showEditor) deps.showEditor();
        highlightSelectedDraft(uid);
        syncCandidateActions();
        return;
      }
      // Accept is effectively irreversible from this UI (the previously
      // accepted Candidate is archived; there is no rollback button), and
      // Reject discards the Candidate from the working set — both need an
      // explicit confirmation through the shared dialog.
      if (action === "accept" || action === "reject") {
        const confirmed = await deps.askConfirm({
          title: action === "accept"
            ? window.NF_I18N?.t("editor.acceptConfirmTitle")
            : window.NF_I18N?.t("editor.rejectConfirmTitle"),
          message: action === "accept"
            ? window.NF_I18N?.t("editor.acceptConfirmMessage")
            : window.NF_I18N?.t("editor.rejectConfirmMessage"),
          confirmText: action === "accept"
            ? (window.NF_I18N?.t("editor.draftCard.actions.accept") || "Accept")
            : (window.NF_I18N?.t("editor.draftCard.actions.reject") || "Reject"),
        });
        if (!confirmed) return;
      }
      const reason = action === "accept" ? (window.NF_I18N?.t("editor.authorAcceptedCandidate") || "Author accepted Candidate") : action === "reject" ? (window.NF_I18N?.t("editor.authorRejectedCandidate") || "Author rejected Candidate") : (window.NF_I18N?.t("editor.authorSentToReview") || "Author sent Candidate to review");
      const context = captureNavigationContext(state);
      const t = (k, fb, vars) => { const v = window.NF_I18N?.t(k, vars); return typeof v === "string" && v && v !== k ? v : fb; };
      let canonExtract = false;
      if (action === "accept" && typeof onCandidateAccepted === "function") {
        const meta = (() => {
          try {
            const raw = state.hierarchyCache?.project?.metadata;
            const parsed = typeof raw === "string" ? JSON.parse(raw || "{}") : (raw || {});
            return parsed && typeof parsed === "object" ? parsed : {};
          } catch { return {}; }
        })();
        if (meta.canon_extract_after_accept === true) {
          canonExtract = true;
        } else if (meta.canon_extract_ask_on_accept === true) {
          canonExtract = await deps.askConfirm({
            title: t("canon.extractAfterAccept.askTitle", "Create Canon Proposals after Accept?"),
            message: t("canon.extractAfterAccept.askMessage", "Deterministically parse this Candidate's proposed_state into pending Canon Proposals? Canon itself does not change; approve -> apply still applies."),
            confirmText: t("canon.extractAfterAccept.askConfirm", "Create proposals"),
          });
        }
      }
      const accepted = await api("/api/drafts/" + encodeURIComponent(uid) + "/" + action, { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, reason, canon_extract: canonExtract });
      if (!isNavigationContextCurrent(state, context)) return;
      const doneKey = action === "accept" ? "editor.candidateAccepted" : action === "reject" ? "editor.candidateRejected" : "editor.candidateReviewed";
      const doneText = window.NF_I18N?.t(doneKey);
      notify(doneText && doneText !== doneKey ? doneText : (window.NF_I18N?.t("editor.candidate") || "Candidate ") + " " + action);
      if (typeof onCandidateAccepted === "function") await onCandidateAccepted(action, accepted?.canon_extract || null);
      if (!isNavigationContextCurrent(state, context)) return;
      await loadDrafts();
      if (action === "accept" && deps.loadTimeline) await deps.loadTimeline();
    } catch (e) {
      notify(e.message, true);
    }
    };

    async function draftAction(action, uid, button) {
      if (action === "select") return runDraftAction(action, uid);
      if (draftActionInFlight) return;
      draftActionInFlight = true;
      try {
        return await lock(button || "drafts", () => runDraftAction(action, uid));
      } finally {
        draftActionInFlight = false;
      }
    }

  function renderCandidateDiff(a, b) {
    if (!window.NovelForgeDiff?.diffLines) { $("diffOutput").textContent = window.NF_I18N?.t("editor.diffUnavailable") || "Diff module unavailable"; return; }
    const diff = window.NovelForgeDiff;
    const edits = diff.diffLines(String(a.content ?? ""), String(b.content ?? ""));
    const onlyEqual = edits.every(e => e.type === "equal");
    if (onlyEqual) {
      $("diffOutput").innerHTML = '<div class="empty">' + (window.NF_I18N?.t("editor.diffIdentical") || "Versions are identical — no differences to show.") + '</div>';
      return;
    }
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
      const labelA = esc(window.NF_I18N?.t("editor.versionA") || "Version A");
      const labelB = esc(window.NF_I18N?.t("editor.versionB") || "Version B");
      $("diffOutput").innerHTML = "<table class=diff-table><thead><tr><th>" + labelA + "</th><th>" + labelB + "</th></tr></thead><tbody>" + rows.join("") + "</tbody></table>";
    } else {
      // Not color alone: every changed line carries a +/- marker (and the
      // .diff-line class preserves line breaks via white-space: pre-wrap).
      const marker = e => e.type === "insert" ? "+" : e.type === "delete" ? "−" : " ";
      $("diffOutput").innerHTML = edits.map(e => '<div class="diff-line diff-' + e.type + '"><span class="diff-marker" aria-hidden="true">' + marker(e) + '</span><span>' + esc(e.value) + '</span></div>').join("");
    }
  }

  function syncCompareControls() {
    const enough = drafts.length >= 2;
    ["compare", "compareA", "compareB"].forEach(id => { const el = $(id); if (el) el.disabled = !enough; });
    // Single owner of the <2-versions empty state: #diffOutput .empty.
    // #compareHint stays empty (kept only as a stable hook) so the same
    // message never renders twice above the dashed frame.
    const hint = $("compareHint");
    if (hint) hint.textContent = "";
    if (!enough) {
      const out = $("diffOutput");
      if (out) out.innerHTML = '<div class="empty">' + (window.NF_I18N?.t("editor.needTwoVersions", { count: drafts.length }) || ("Create a second version or edit to compare changes. Available: " + drafts.length + ".")) + '</div>';
    }
  }

  function compareCandidates() {
    const a = drafts.find(x => x.draft_uid === $("compareA").value);
    const b = drafts.find(x => x.draft_uid === $("compareB").value);
    const empty = (text) => { $("diffOutput").innerHTML = '<div class="empty">' + esc(text) + '</div>'; };
    if (drafts.length < 2) {
      empty(window.NF_I18N?.t("editor.needTwoVersions", { count: drafts.length }) || ("Create a second version or edit to compare changes. Available: " + drafts.length + "."));
      return;
    }
    if (!a || !b) {
      empty(window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions");
      return;
    }
    if (a.draft_uid === b.draft_uid) {
      empty(window.NF_I18N?.t("editor.diffIdentical") || "Versions are identical — no differences to show.");
      return;
    }
    renderCandidateDiff(a, b);
  }

  const runSaveRevision = async () => {
    try {
      if (!state.branch || !state.targetUid) throw new Error(window.NF_I18N?.t("editor.selectBranchAndTarget") || "Select a branch and writing target first");
      const content = getEditorContent();
      if (!content.trim()) throw new Error(window.NF_I18N?.t("editor.candidateTextEmpty") || "Candidate text is empty");
      const context = captureNavigationContext(state);
      const d = await api("/api/drafts/manual", { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, content, parent_draft_uid: selected, reason: revisionReason() });
      if (!isNavigationContextCurrent(state, context)) return;
      selected = d.draft.draft_uid;
      notify(window.NF_I18N?.t("editor.newCandidateSaved") || "New immutable Candidate saved");
      state.editorDirty = false; // baseline normalized by setEditorContent below
      $("editReason").value = "";
      if (bufferSaveTimer) { clearTimeout(bufferSaveTimer); bufferSaveTimer = null; }
      clearEditorBuffer();
      await loadDrafts();
      const created = drafts.find(x => x.draft_uid === selected);
      state.editorFixedVersion = created?.version_no ?? (d.draft?.version_no ?? null);
      setEditorContent(created?.content || content);
      updateEditorWordCount();
    } catch (e) {
      notify(e.message, true);
    }
    };

    async function saveRevision() {
      if (saveRevisionInFlight) return;
      saveRevisionInFlight = true;
      try {
        return await lock("saveRevision", () => runSaveRevision());
      } finally {
        saveRevisionInFlight = false;
        syncCandidateActions(); // withLock re-enabled the button; restore gating
      }
    }

  function bind() {
    $("compare").onclick = compareCandidates;
    $("diffMode").onchange = compareCandidates;
    $("compareA").onchange = compareCandidates;
    $("compareB").onchange = compareCandidates;
    $("saveRevision").onclick = saveRevision;
    syncCandidateActions();
    syncCompareControls();
  }

  function highlightSelectedDraft(uid) {
    $$("[data-draft]", $("drafts")).forEach(el => {
      el.classList.toggle("selected", el.dataset.draft === uid);
    });
  }

  async function openDraft(uid) {
    if (!uid) return null;
    if (state.editorDirty) {
      const ok = await deps.askConfirm({
        title: window.NF_I18N?.t("editor.unsavedChangesTitle"),
        message: window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?",
        confirmText: window.NF_I18N?.t("editor.discardChanges"),
      });
      if (!ok) return null;
      discardBufferForTarget();
    }
    const context = captureNavigationContext(state);
    if (!drafts.some(item => item.draft_uid === uid)) await loadDrafts();
    if (!isNavigationContextCurrent(state, context)) return null;
    const draft = drafts.find(item => item.draft_uid === uid);
    if (!draft) return null;
    selected = uid;
    setEditorContent(draft.content || ""); // baseline = normalized editor content
    state.editorDirty = false;
    updateEditorWordCount();
    $("revision").value = uid;
    highlightSelectedDraft(uid);
    syncCandidateActions();
    return draft;
  }

  function clearBufferTimer() { if (bufferSaveTimer) { clearTimeout(bufferSaveTimer); bufferSaveTimer = null; } }
  function clearSelection() { selected = null; syncCandidateActions(); }
  function refreshCompareHint() { syncCompareControls(); }
  function resetForBranch() {
    drafts = []; selected = null;
    clearBufferTimer();
    state.editorBufferSavedAt = null;
    state.editorBufferConflict = null;
    state.editorFixedVersion = null;
    state.editorBufferVersion = null;
    syncCompareControls(); syncCandidateActions(); updateBufferStatus();
  }
  function discardBufferForTarget() {
    clearBufferTimer();
    clearEditorBuffer();
    state.editorBufferConflict = null;
    state.editorFixedVersion = null;
    updateBufferStatus();
  }
  function getSelected() { return selected; }

  function getSelectedDraft() { return drafts.find(x => x.draft_uid === selected) || null; }

  // Word/sentence segmentation as progressive enhancement: Intl.Segmenter is
  // absent in the Firefox 115 ESR baseline (and older Safari), so every call
  // is feature-detected and falls back to plain selection text / whitespace
  // splits. Never throws, never sniffs the user agent, never touches vendor DOM.
  function segmentText(text, granularity) {
    const value = String(text || "");
    if (!value) return [];
    try {
      if (typeof Intl !== "undefined" && typeof Intl.Segmenter === "function") {
        const lang = document.documentElement.lang || "en";
        const segmenter = new Intl.Segmenter(lang, { granularity });
        return [...segmenter.segment(value)].map(part => String(part.segment)).filter(part => part.trim());
      }
    } catch { /* fall through to the regex/whitespace fallback */ }
    if (granularity === "sentence") {
      return value.split(/(?<=[.!?\u2026\u3002\uff01\uff1f])\s+/).map(part => part.trim()).filter(Boolean);
    }
    return value.split(/\s+/).map(part => part.trim()).filter(Boolean);
  }

  function getSelectionSegments(granularity) {
    const text = getSelectionText();
    return text ? segmentText(text, granularity || "word") : [];
  }

  // Selection anchor for the inline-rewrite patch flow (Phase 7 slice 4):
  // the selected fragment plus the 1-based occurrence index of the selection
  // start among all occurrences of that fragment in the current buffer,
  // and the buffer text itself (the splice base). Public DOM only.
  function getSelectionAnchor() {
    try {
      const text = getSelectionText();
      const content = getEditorContent();
      if (!text || !content) return null;
      const sel = window.getSelection?.();
      if (!sel || !sel.rangeCount) return null;
      const range = sel.getRangeAt(0);
      const root = document.querySelector("#editor + .an-container .an-editable");
      if (!root || !root.contains(range.startContainer)) return null;
      // Flat offset of the selection start: concatenate text nodes in
      // document order (block boundaries contribute one "\n", mirroring
      // the markdown buffer's paragraph breaks as closely as the DOM allows;
      // the client re-resolves the anchor against the buffer by fragment +
      // occurrence, so a boundary mismatch simply fails closed).
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
        acceptNode(node) {
          return node.nodeValue && node.nodeValue.length ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
        },
      });
      let offset = -1;
      let node;
      let flat = "";
      while ((node = walker.nextNode())) {
        const parent = node.parentElement;
        const atBlockStart = parent && parent !== root && parent.firstChild === node;
        if (atBlockStart && flat && !flat.endsWith("\n")) flat += "\n";
        const start = flat.length;
        flat += node.nodeValue || "";
        if (node === range.startContainer) { offset = start + (range.startOffset || 0); break; }
      }
      if (offset < 0) return null;
      let occurrence = 0;
      let at = -1;
      while ((at = content.indexOf(text, at + 1)) !== -1) {
        occurrence += 1;
        if (Math.abs(at - offset) <= 2 || at > offset + 2) break;
      }
      return { fragment: text, occurrenceIndex: Math.max(1, occurrence), content, offset };
    } catch { return null; }
  }

  // Caret anchor for the Split Scene flow (Phase 7 slice 5): the flat offset
  // of the caret (or selection start) inside the current buffer, computed the
  // same way as getSelectionAnchor but for collapsed selections too. The
  // split UI resolves this offset against the ACCEPTED draft text and refuses
  // to submit when the editor buffer is dirty, so the offset always lands on
  // the accepted manuscript. Public DOM only.
  function getCaretAnchor() {
    try {
      const content = getEditorContent();
      if (!content) return null;
      const sel = window.getSelection?.();
      if (!sel || !sel.rangeCount) return null;
      const range = sel.getRangeAt(0);
      const root = document.querySelector("#editor + .an-container .an-editable");
      if (!root || !root.contains(range.startContainer)) return null;
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
        acceptNode(node) {
          return node.nodeValue && node.nodeValue.length ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
        },
      });
      let offset = -1;
      let node;
      let flat = "";
      while ((node = walker.nextNode())) {
        const parent = node.parentElement;
        const atBlockStart = parent && parent !== root && parent.firstChild === node;
        if (atBlockStart && flat && !flat.endsWith("\n")) flat += "\n";
        const start = flat.length;
        flat += node.nodeValue || "";
        if (node === range.startContainer) { offset = start + (range.startOffset || 0); break; }
      }
      if (offset < 0) return null;
      return { content, offset };
    } catch { return null; }
  }

  // Phase 7 slice 4 (п. 329): Paragraph Focus — the paragraph holding the
  // caret stays full-strength, every other paragraph dims via a CSS Custom
  // Highlight with a translucent background (no text-color change, so prose
  // contrast is untouched). Ranges never mutate the AutumnNote DOM. Without
  // CSS.highlights/Highlight (Firefox 115 ESR baseline) the toggle is an
  // honest no-op with a status line — never class-toggling on vendor blocks.
  const PARAGRAPH_FOCUS_PREF_KEY = "nf_paragraph_focus";
  const PARAGRAPH_FOCUS_KEY = "nf-paragraph-focus";
  let paragraphFocusOn = false;
  let paragraphFocusBound = false;
  try { paragraphFocusOn = localStorage.getItem(PARAGRAPH_FOCUS_PREF_KEY) === "1"; } catch { /* defaults */ }
  function paragraphFocusSupported() {
    return typeof CSS !== "undefined" && typeof CSS.highlights !== "undefined" && typeof Highlight === "function";
  }
  function paragraphFocusStatus() {
    const el = $("paragraphFocusStatus");
    if (!el) return;
    if (!paragraphFocusOn) { el.textContent = ""; el.classList.remove("bad"); return; }
    if (!paragraphFocusSupported()) {
      el.textContent = window.NF_I18N?.t("editor.paragraphFocus.unsupported")
        || "Paragraph focus is not supported in this browser.";
      el.classList.add("bad");
      return;
    }
    el.classList.remove("bad");
    el.textContent = window.NF_I18N?.t("editor.paragraphFocus.on") || "Paragraph focus on";
  }
  function paragraphBlocks(root) {
    // Paragraph blocks under the editable root: element children that hold
    // text (div/p/li/blockquote/headings), plus the leading bare text node
    // when the first paragraph has no wrapper (AutumnNote renders the first
    // paragraph as a bare text node — same shape highlights.js relies on).
    const blocks = [];
    let bareText = "";
    let bareNode = null;
    for (const child of root.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        if (child.nodeValue && child.nodeValue.trim()) { bareText += child.nodeValue; bareNode = child; }
        continue;
      }
      if (child.nodeType !== Node.ELEMENT_NODE) continue;
      const text = child.textContent || "";
      if (!text.trim()) continue;
      if (bareText.trim()) { blocks.push({ node: bareNode, text: bareText }); bareText = ""; bareNode = null; }
      blocks.push({ element: child, text });
    }
    if (bareText.trim()) blocks.push({ node: bareNode, text: bareText });
    return blocks;
  }
  function refreshParagraphFocus() {
    if (!paragraphFocusSupported()) { paragraphFocusStatus(); return; }
    CSS.highlights.delete(PARAGRAPH_FOCUS_KEY);
    const toggle = $("toggleParagraphFocus");
    if (toggle) toggle.checked = paragraphFocusOn;
    if (!paragraphFocusOn) { paragraphFocusStatus(); return; }
    const root = document.querySelector("#editor + .an-container .an-editable");
    if (!root) { paragraphFocusStatus(); return; }
    const sel = window.getSelection?.();
    const active = sel && sel.rangeCount && root.contains(sel.getRangeAt(0).startContainer)
      ? sel.getRangeAt(0).startContainer : null;
    const blocks = paragraphBlocks(root);
    if (blocks.length < 2) { paragraphFocusStatus(); return; }
    const ranges = [];
    for (const block of blocks) {
      const holdsCaret = active && ((block.element && block.element.contains(active))
        || (!block.element && block.node && (active === block.node || (active.parentNode === root && block.node === active))));
      if (holdsCaret) continue;
      if (!block.element && !block.node) continue;
      const range = document.createRange();
      if (block.element) range.selectNodeContents(block.element);
      else range.selectNode(block.node);
      ranges.push(range);
    }
    if (ranges.length) CSS.highlights.set(PARAGRAPH_FOCUS_KEY, new Highlight(...ranges));
    paragraphFocusStatus();
  }
  function setParagraphFocus(on) {
    paragraphFocusOn = !!on;
    try { localStorage.setItem(PARAGRAPH_FOCUS_PREF_KEY, paragraphFocusOn ? "1" : "0"); } catch { /* storage unavailable */ }
    const toggle = $("toggleParagraphFocus");
    if (toggle) toggle.checked = paragraphFocusOn;
    if (!paragraphFocusOn && paragraphFocusSupported()) CSS.highlights.delete(PARAGRAPH_FOCUS_KEY);
    refreshParagraphFocus();
  }
  function bindParagraphFocus() {
    if (paragraphFocusBound) return;
    paragraphFocusBound = true;
    const toggle = $("toggleParagraphFocus");
    if (toggle) {
      toggle.checked = paragraphFocusOn;
      toggle.addEventListener("change", () => setParagraphFocus(toggle.checked));
    }
    document.addEventListener("selectionchange", () => {
      if (paragraphFocusOn) refreshParagraphFocus();
    });
    document.addEventListener("nf-editor-content-replaced", () => {
      if (paragraphFocusOn) refreshParagraphFocus();
      // A receipt paint belongs to the previous buffer; the new content has
      // fresh ranges, so drop the stale overlay instead of painting ghosts.
      clearReceiptHighlight();
    });
    paragraphFocusStatus();
  }

  // Phase 8.4 contradiction receipts: paint the paragraph that mentions the
  // finding's subject (character/location/fact id or its Lore label) through
  // the CSS Custom Highlight API over the live .an-editable text nodes. Same
  // contract as Paragraph Focus / highlights.js — a Range overlay only: the
  // AutumnNote DOM is never mutated, nothing serializes into the saved
  // buffer, and the undo stack is untouched. Fail-closed: an empty needle,
  // a missing editable root, unsupported CSS.highlights, or no matching
  // paragraph all return false instead of guessing a location.
  const RECEIPT_HIGHLIGHT_KEY = "nf-receipt-highlight";
  const RECEIPT_MAX_CANDIDATES = 8;

  function receiptHighlightSupported() {
    return typeof CSS !== "undefined" && typeof CSS.highlights !== "undefined" && typeof Highlight === "function";
  }

  function clearReceiptHighlight() {
    if (receiptHighlightSupported()) CSS.highlights.delete(RECEIPT_HIGHLIGHT_KEY);
  }

  function revealParagraphContaining(needle) {
    clearReceiptHighlight();
    const wanted = String(needle || "").trim().toLowerCase();
    if (!wanted || wanted.length < 2 || !receiptHighlightSupported()) return false;
    const root = document.querySelector("#editor + .an-container .an-editable");
    if (!root) return false;
    const isBlockNode = (node) => node.nodeType === Node.ELEMENT_NODE
      && ["div", "p", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"]
        .includes(node.tagName.toLowerCase());
    const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(escapeRe(wanted), "giu");
    const matches = [];
    const collectCandidates = (element) => {
      if (!element) return;
      const text = element.textContent || "";
      if (isBlockNode(element)) {
        const wordMatches = findWordMatches(text, pattern);
        if (wordMatches.length) matches.push({ element, index: wordMatches[0].index });
        return;
      }
      for (const child of element.childNodes) collectCandidates(child);
    };
    if (isBlockNode(root)) collectCandidates(root);
    else for (const child of root.childNodes) collectCandidates(child);
    // Leading bare text node (AutumnNote first-paragraph shape): match it too.
    const bareFirst = root.childNodes[0];
    if (bareFirst && bareFirst.nodeType === Node.TEXT_NODE) {
      const wordMatches = findWordMatches(bareFirst.nodeValue || "", pattern);
      if (wordMatches.length) matches.push({ element: bareFirst, index: wordMatches[0].index });
    }
    matches.sort((a, b) => a.index - b.index);
    const seen = new Set();
    const ranges = [];
    for (const hit of matches) {
      if (seen.has(hit.element)) continue;
      seen.add(hit.element);
      const range = document.createRange();
      if (hit.element.nodeType === Node.TEXT_NODE) range.selectNode(hit.element);
      else range.selectNodeContents(hit.element);
      ranges.push(range);
      if (ranges.length >= RECEIPT_MAX_CANDIDATES) break;
    }
    if (!ranges.length) return false;
    try {
      CSS.highlights.set(RECEIPT_HIGHLIGHT_KEY, new Highlight(...ranges));
      return true;
    } catch { return false; }
  }

  // Current editor selection text (public DOM API only, no vendor internals).
  // Returns "" when there is no usable selection inside the editable sheet.
  function getSelectionText() {
    try {
      const sel = window.getSelection?.();
      if (!sel || !sel.rangeCount || sel.isCollapsed) return "";
      const range = sel.getRangeAt(0);
      const host = $("editor");
      if (!host || (range.commonAncestorContainer !== host
        && !(range.commonAncestorContainer instanceof Node
          && host.contains(range.commonAncestorContainer)))) return "";
      return String(sel.toString() || "");
    } catch { return ""; }
  }

  let typingTimer = null;
  function markTypingActivity() {
    document.body.classList.add("typing");
    if (typingTimer) clearTimeout(typingTimer);
    typingTimer = setTimeout(() => document.body.classList.remove("typing"), 1500);
  }

  function bufferTimeString(savedAt) {
    if (!savedAt) return "";
    try {
      const d = new Date(savedAt);
      if (Number.isNaN(d.getTime())) return "";
      return d.toLocaleTimeString(window.NF_I18N?.getLang?.() || "en", { hour: "2-digit", minute: "2-digit" });
    } catch { return ""; }
  }

  function updateBufferStatus() {
    const el = $("editorBufferStatus");
    if (!el) return;
    el.classList.remove("bad");
    if (!state.branch || !state.targetUid) { el.textContent = ""; return; }
    const tr = (key, vars) => {
      const v = window.NF_I18N?.t(key, vars);
      return typeof v === "string" && v && v !== key ? v : null;
    };
    if (state.editorBufferConflict !== null && state.editorBufferConflict !== undefined) {
      el.textContent = tr("editor.draftBufferStatus.conflict", { version: state.editorBufferConflict })
        || ("Server advanced to v" + state.editorBufferConflict + "; buffer kept, not auto-applied");
      el.classList.add("bad");
      return;
    }
    if (state.editorDirty) {
      if (state.editorBufferSavedAt) {
        el.textContent = tr("editor.draftBufferStatus.saved", { time: bufferTimeString(state.editorBufferSavedAt) })
          || ("Draft buffer saved " + bufferTimeString(state.editorBufferSavedAt));
      } else {
        el.textContent = tr("editor.draftBufferStatus.dirty") || "Unsaved edits";
      }
      el.classList.add("bad");
      return;
    }
    if (state.editorFixedVersion !== null && state.editorFixedVersion !== undefined) {
      el.textContent = tr("editor.draftBufferStatus.fixed", { version: state.editorFixedVersion })
        || ("Fixed as v" + state.editorFixedVersion);
      return;
    }
    if (state.editorBufferSavedAt) {
      // Buffer exists but editor is clean (restored text == baseline, or
      // status sync after target switch): still report the saved time.
      el.textContent = tr("editor.draftBufferStatus.saved", { time: bufferTimeString(state.editorBufferSavedAt) })
        || ("Draft buffer saved " + bufferTimeString(state.editorBufferSavedAt));
      return;
    }
    el.textContent = "";
  }

  function scheduleBufferSave() {
    if (bufferSaveTimer) clearTimeout(bufferSaveTimer);
    bufferSaveTimer = null;
    const key = draftBufferKey();
    if (!key || !state.editorDirty) return;
    bufferSaveTimer = setTimeout(() => {
      bufferSaveTimer = null;
      // Fire-time snapshot: target/content may have changed since scheduling.
      const fireKey = draftBufferKey();
      if (!fireKey || fireKey !== key || !state.editorDirty) return;
      writeEditorBuffer(getEditorContent(), state.editorBufferVersion, fireKey);
      updateBufferStatus();
    }, 1000);
  }

  function updateEditorWordCount(fromInput = false) {
    const content = getEditorContent();
    const trimmed = content.trim();
    const words = trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
    const chars = content.length;
    const el = $("editorWordCount");
    const profile = window.NF_I18N?.getRegionProfile?.() || { wordDisplay: true, characterDisplay: false };
    if (el) {
      const i18n = window.NF_I18N;
      const parts = [];
      if (profile.wordDisplay !== false) {
        const wordText = i18n?.t("app.editorWordCount", { count: words });
        parts.push(wordText && wordText !== "app.editorWordCount" ? wordText : words + " words · editor buffer");
      }
      if (profile.characterDisplay) {
        const charText = i18n?.t("app.editorCharCount", { count: chars });
        // Same fallback pattern as words: a character-gated profile (ja/ko/zh)
        // whose locale lacks the key must not render an empty counter.
        parts.push(charText && charText !== "app.editorCharCount" ? charText : chars + " characters · editor buffer");
      }
      const rawLabel = parts.join(" · ") || (words + " words · editor buffer");
      const nodes = rawLabel.split(/(\b\d+\b)/g).filter(Boolean).map(chunk => {
        if (/^\d+$/.test(chunk)) {
          const span = document.createElement("span");
          span.className = "wc-num";
          span.textContent = chunk;
          return span;
        }
        return document.createTextNode(chunk);
      });
      el.replaceChildren(...nodes);
    }
    state.editorDirty = content !== state.editorOriginalContent;

    // Phase 7 slice 3: debounced local draft buffer save. Clean text (back
    // to baseline) clears a stale buffer; dirty text reschedules every
    // keystroke and the fire-time callback re-reads fresh content.
    if (state.editorDirty) {
      scheduleBufferSave();
    } else {
      if (bufferSaveTimer) { clearTimeout(bufferSaveTimer); bufferSaveTimer = null; }
      const key = draftBufferKey();
      if (key && fromInput && readEditorBuffer(key) && getEditorContent() === state.editorOriginalContent) {
        // Typed back to baseline: buffer no longer represents unsaved work.
        // fromInput guard: programmatic clears (navigator setEditorContent(""))
        // must NOT wipe the/new target's buffer before restore is offered.
        clearEditorBuffer(key);
      }
    }

    el?.classList.toggle("bad", state.editorDirty);
    syncCandidateActions(); // Save gates on non-empty text; keep it live while typing
    if (fromInput) markTypingActivity();
    // Optional target from writing_object_state metadata (no schema migration).
    // Compared with the current editor buffer, like the counter itself.
    let targets = {};
    try {
      const raw = state.details?.state?.metadata;
      const parsed = typeof raw === "string" ? JSON.parse(raw || "{}") : (raw || {});
      if (parsed && typeof parsed === "object") targets = parsed;
    } catch { targets = {}; }
    const useChars = !!profile.characterDisplay;
    const target = useChars ? targets.target_char_count : targets.target_word_count;
    const current = useChars ? chars : words;
    const progress = $("editorTargetProgress");
    const hint = $("editorTargetHint");
    const validTarget = Number.isInteger(target) && target > 0;
    if (progress) {
      progress.hidden = !validTarget;
      if (validTarget) {
        const pct = Math.min(100, Math.round(current * 100 / target));
        progress.setAttribute("aria-valuenow", String(pct));
        progress.setAttribute("aria-valuetext", current + " / " + target);
        progress.style.setProperty("--target-progress", pct + "%");
      }
    }
    if (hint) {
      hint.hidden = !validTarget;
      if (validTarget) {
        const i18n = window.NF_I18N;
        const text = i18n?.t(useChars ? "app.editorCharTarget" : "app.editorWordTarget", { count: current, target });
        hint.textContent = text && text !== (useChars ? "app.editorCharTarget" : "app.editorWordTarget")
          ? text : current + " / " + target + (useChars ? " characters" : " words");
      }
    }
    updateBufferStatus();
  }

  const EDITOR_PRESETS = {
    theme: { bg: "var(--panel)", fg: "var(--text)", bar: "var(--panel2)" },
    sepia: { bg: "#f8f1e5", fg: "#352c22", bar: "#eee4d4" },
    paper: { bg: "#fcfbf8", fg: "#202634", bar: "#f0f2f6" },
    slate: { bg: "#1b1e26", fg: "#edf0f6", bar: "#222631" },
    oled: { bg: "#0d0f12", fg: "#e2e6ee", bar: "#161920" },
  };

  let editorStyleCustomizerStarted = false;

  function initEditorStyleCustomizer() {
    if (editorStyleCustomizerStarted) return () => {};
    editorStyleCustomizerStarted = true;
    // AutumnNote toolbars exist only for the languages offered by
    // #cfgEditorLang (en/ru/uk/de/fr/es/id/ja/ko/vi/zh). Regional UI codes
    // (en-GB, ...) normalize to their base; ja/ko/zh UI-region codes also
    // resolve here now that the select offers them, so stored cfg never
    // holds an unselectable value.
    // Single resolver lives in app.js and arrives via deps.toolbarLangFor;
    // the DOM-only fallback here avoids a second hardcoded language list.
    const toolbarLangFor = deps.toolbarLangFor || ((code) => {
      const el = $("cfgEditorLang");
      const offered = el ? [...el.options].map(o => o.value) : [];
      if (offered.includes(code)) return code;
      const base = (code || "").split("-")[0].toLowerCase();
      return offered.includes(base) ? base : "en";
    });
    const t = (key, fb, vars) => {
      const v = window.NF_I18N?.t?.(key, vars);
      return typeof v === "string" && v && v !== key ? v : (fb ?? key);
    };
    const defaults = { bg: "theme", font: "Literata, ui-serif, Georgia, serif", size: 16, line: "1.75", width: "100%", paraIndent: "0em", paraSpacing: "0em", lang: toolbarLangFor(window.NF_I18N?.getLang?.() || "en") };
    let cfg = { ...defaults };
    try { cfg = { ...defaults, ...JSON.parse(localStorage.getItem("nf_editor_style") || "{}") } } catch { }
    cfg.lang = toolbarLangFor(cfg.lang);
    // Paragraph metrics (Phase 7 slice 1): closed allowlists keep a stale or
    // hand-edited nf_editor_style from injecting arbitrary CSS. Old saved
    // configs simply fall back to the defaults above.
    if (!["0em", "1.5em"].includes(cfg.paraIndent)) cfg.paraIndent = defaults.paraIndent;
    if (!["0em", "0.5em", "1em"].includes(cfg.paraSpacing)) cfg.paraSpacing = defaults.paraSpacing;
    // Named sheet presets are combinations of the existing fields only
    // (Phase 7 slice 1): picking one writes bg/font/size/line/width/
    // paraIndent/paraSpacing into cfg and reapplies; touching any control
    // manually clears the preset selection back to "custom".
    const SHEET_PRESETS = {
      manuscript: { bg: "paper", font: "\"Courier Prime\", \"Courier New\", ui-monospace, monospace", size: 16, line: "2.0", width: "680px", paraIndent: "0em", paraSpacing: "0em" },
      bookPage: { bg: "paper", font: "Literata, ui-serif, Georgia, serif", size: 17, line: "1.75", width: "680px", paraIndent: "1.5em", paraSpacing: "0em" },
      webNovel: { bg: "theme", font: "system-ui, -apple-system, sans-serif", size: 19, line: "1.75", width: "860px", paraIndent: "0em", paraSpacing: "1em" },
    };
    const apply = () => {
      const p = EDITOR_PRESETS[cfg.bg] || EDITOR_PRESETS.theme;
      const safeSize = Math.max(12, Math.min(32, Number(cfg.size) || 16));
      const root = document.documentElement.style;
      root.setProperty("--ed-bg", p.bg);
      root.setProperty("--ed-fg", p.fg);
      root.setProperty("--ed-bar", p.bar);
      root.setProperty("--ed-font", cfg.font);
      root.setProperty("--ed-size", safeSize + "px");
      root.setProperty("--ed-line", cfg.line);
      root.setProperty("--ed-max-w", cfg.width);
      root.setProperty("--nf-paragraph-indent", cfg.paraIndent);
      root.setProperty("--nf-paragraph-spacing", cfg.paraSpacing);
      try {
        const inst = deps.getEditorInstance?.();
        // Vendor theme class affects dialogs/menus/bubble (not the sheet, which
        // is painted by --ed-* vars + themeVars below). Derive it from the
        // effective sheet darkness: dark presets always dark; the "theme"
        // preset follows data-theme="obsidian", the only dark app theme.
        const vendorTheme = (cfg.bg === "slate" || cfg.bg === "oled" || (cfg.bg === "theme" && document.documentElement.dataset.theme === "obsidian")) ? "dark" : "light";
        if (inst?.updateOptions) inst.updateOptions({ theme: vendorTheme, themeVars: {
          bg: p.bg,
          text: p.fg,
          "bg-toolbar": p.bar,
          "statusbar-bg": p.bar,
          "font-family": cfg.font,
          "font-size": safeSize + "px",
          "line-height": cfg.line
        } });
      } catch { /* CSS variables above remain the fallback */ }
      try { localStorage.setItem("nf_editor_style", JSON.stringify(cfg)) } catch { }
    };
    const STYLE_CONTROLS = [
      ["cfgEditorBg", "bg"], ["cfgEditorFont", "font"], ["cfgEditorSize", "size"],
      ["cfgEditorLine", "line"], ["cfgEditorWidth", "width"],
      ["cfgEditorParaIndent", "paraIndent"], ["cfgEditorParaSpacing", "paraSpacing"],
    ];
    const syncStyleControls = () => {
      for (const [id, key] of STYLE_CONTROLS) {
        const el = $(id);
        if (el) el.value = cfg[key];
      }
    };
    const bind = (id, key) => {
      const el = $(id);
      if (!el) return;
      el.value = cfg[key];
      const onEdit = () => {
        cfg[key] = el.value;
        const presetEl = $("cfgEditorPreset");
        if (presetEl) presetEl.value = "";
        apply();
        syncActiveProfileToCfg();
      };
      el.addEventListener("input", onEdit);
      el.addEventListener("change", onEdit);
    };
    bind("cfgEditorBg", "bg");
    bind("cfgEditorFont", "font");
    bind("cfgEditorSize", "size");
    bind("cfgEditorLine", "line");
    bind("cfgEditorWidth", "width");
    bind("cfgEditorParaIndent", "paraIndent");
    bind("cfgEditorParaSpacing", "paraSpacing");
    const presetEl = $("cfgEditorPreset");
    if (presetEl) presetEl.addEventListener("change", () => {
      const preset = SHEET_PRESETS[presetEl.value];
      if (!preset) {
        // "Custom": detach the active profile linkage, keep current cfg.
        styleProfiles.activeId = null;
        persistStyleProfiles();
        renderProfileSelect();
        return;
      }
      Object.assign(cfg, preset);
      syncStyleControls();
      apply();
      styleProfiles.activeId = null;
      persistStyleProfiles();
      renderProfileSelect();
    });
    // Named sheet-style profiles (Deckle "save your configuration as a custom
    // preset" / Scrivener theme save-load): built-in sheet presets stay on
    // #cfgEditorPreset; saved named profiles live in localStorage and mirror
    // the current cfg. All cfg values are sanitized through closed allowlists
    // so an imported profile cannot inject arbitrary CSS.
    const STYLE_PROFILES_KEY = "nf_editor_style_profiles";
    const STYLE_CFG_KEYS = ["bg", "font", "size", "line", "width", "paraIndent", "paraSpacing", "lang"];
    let styleProfiles = { activeId: null, profiles: [] };

    function sanitizeStyleCfg(src) {
      const out = {};
      const put = (key, value) => { if (value !== undefined && value !== null) out[key] = value; };
      for (const key of STYLE_CFG_KEYS) {
        const v = src ? src[key] : undefined;
        if (v === undefined || v === null) continue;
        if (key === "size") put("size", String(Math.max(12, Math.min(32, Number(v) || 16))));
        else if (key === "paraIndent") { if (["0em", "1.5em"].includes(v)) put("paraIndent", v); }
        else if (key === "paraSpacing") { if (["0em", "0.5em", "1em"].includes(v)) put("paraSpacing", v); }
        else if (key === "bg") { if (["theme", "sepia", "paper", "slate", "oled"].includes(v)) put("bg", v); }
        else if (key === "line") { if (["1.5", "1.75", "2.0"].includes(v)) put("line", v); }
        else if (key === "width") { if (["680px", "860px", "100%", "375px"].includes(v)) put("width", v); }
        else if (key === "font" || key === "lang") put(key, String(v));
      }
      out.bg = out.bg || defaults.bg;
      out.font = out.font || defaults.font;
      out.size = out.size || String(defaults.size);
      out.line = out.line || defaults.line;
      out.width = out.width || defaults.width;
      out.paraIndent = out.paraIndent || defaults.paraIndent;
      out.paraSpacing = out.paraSpacing || defaults.paraSpacing;
      out.lang = out.lang || defaults.lang;
      return out;
    }

    function loadStyleProfiles() {
      try {
        const raw = JSON.parse(localStorage.getItem(STYLE_PROFILES_KEY) || "null");
        if (raw && Array.isArray(raw.profiles)) {
          styleProfiles = {
            activeId: typeof raw.activeId === "string" ? raw.activeId : null,
            profiles: raw.profiles
              .filter(p => p && typeof p.id === "string" && typeof p.name === "string" && p.cfg && typeof p.cfg === "object")
              .map(p => ({ id: p.id, name: p.name, cfg: sanitizeStyleCfg(p.cfg) })),
          };
          return;
        }
      } catch { /* fall through to defaults */ }
      styleProfiles = { activeId: null, profiles: [] };
    }

    function persistStyleProfiles() {
      try { localStorage.setItem(STYLE_PROFILES_KEY, JSON.stringify(styleProfiles)); } catch { }
    }

    function styleProfileSelect() { return $("cfgEditorProfile"); }
    function styleProfileNameInput() { return $("styleProfileName"); }
    function styleProfileStatus() { return $("styleProfileStatus"); }
    function styleProfileCount() { return $("styleProfileCount"); }

    function renderProfileSelect() {
      const sel = styleProfileSelect();
      if (!sel) return;
      const current = sel.value || styleProfiles.activeId || "";
      sel.replaceChildren();
      const none = document.createElement("option");
      none.value = "";
      none.textContent = t("editor.sheetStyle.profile.none", "Custom / unsaved");
      sel.appendChild(none);
      for (const p of styleProfiles.profiles) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.name;
        sel.appendChild(opt);
      }
      sel.value = styleProfiles.profiles.some(p => p.id === current) ? current : "";
      if (styleProfileCount()) styleProfileCount().textContent = String(styleProfiles.profiles.length);
    }

    function applyProfileById(id) {
      const p = styleProfiles.profiles.find(x => x.id === id);
      if (!p) return false;
      cfg = { ...defaults, ...p.cfg };
      cfg.lang = toolbarLangFor(cfg.lang);
      syncStyleControls();
      const presetEl = $("cfgEditorPreset");
      if (presetEl) presetEl.value = "";
      if (styleProfileSelect()) styleProfileSelect().value = id;
      styleProfiles.activeId = id;
      persistStyleProfiles();
      apply();
      return true;
    }

    function syncActiveProfileToCfg() {
      if (!styleProfiles.activeId) return;
      const p = styleProfiles.profiles.find(x => x.id === styleProfiles.activeId);
      if (!p) return;
      p.cfg = sanitizeStyleCfg(cfg);
      persistStyleProfiles();
    }

    function flashStyleProfileStatus(msg) {
      const el = styleProfileStatus();
      if (el) el.textContent = msg;
    }

    function selectedProfileId() {
      const sel = styleProfileSelect();
      return (sel && sel.value) || styleProfiles.activeId || "";
    }

    const profileSelectEl = $("cfgEditorProfile");
    if (profileSelectEl) profileSelectEl.addEventListener("change", () => {
      const id = profileSelectEl.value;
      if (id && applyProfileById(id)) {
        const p = styleProfiles.profiles.find(x => x.id === id);
        flashStyleProfileStatus(t("editor.sheetStyle.profile.applied", "Applied profile {name}", { name: p ? p.name : id }));
      } else if (!id) {
        styleProfiles.activeId = null;
        persistStyleProfiles();
      }
    });

    const saveProfileBtn = $("btnStyleProfileSave");
    if (saveProfileBtn) saveProfileBtn.addEventListener("click", () => {
      const input = styleProfileNameInput();
      let name = ((input && input.value) || "").trim();
      if (!name) name = (styleProfiles.profiles.find(p => p.id === styleProfiles.activeId) || {}).name
        || t("editor.sheetStyle.profile.defaultName", "Profile");
      let prof = styleProfiles.profiles.find(p => p.name === name);
      if (!prof) {
        prof = { id: "sp_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), name, cfg: {} };
        styleProfiles.profiles.push(prof);
      }
      prof.cfg = sanitizeStyleCfg(cfg);
      styleProfiles.activeId = prof.id;
      persistStyleProfiles();
      renderProfileSelect();
      if (input) input.value = prof.name;
      flashStyleProfileStatus(t("editor.sheetStyle.profile.saved", "Saved profile {name}", { name: prof.name }));
    });

    const renameProfileBtn = $("btnStyleProfileRename");
    if (renameProfileBtn) renameProfileBtn.addEventListener("click", () => {
      const id = selectedProfileId();
      const p = styleProfiles.profiles.find(x => x.id === id);
      if (!p) { flashStyleProfileStatus(t("editor.sheetStyle.profile.none", "Select a profile first")); return; }
      const input = styleProfileNameInput();
      const name = ((input && input.value) || "").trim();
      if (!name) { flashStyleProfileStatus(t("editor.sheetStyle.profile.nameRequired", "Enter a new name")); return; }
      p.name = name;
      persistStyleProfiles();
      renderProfileSelect();
      if (input) input.value = name;
      flashStyleProfileStatus(t("editor.sheetStyle.profile.renamed", "Renamed to {name}", { name }));
    });

    const deleteProfileBtn = $("btnStyleProfileDelete");
    if (deleteProfileBtn) deleteProfileBtn.addEventListener("click", () => {
      const id = selectedProfileId();
      const p = styleProfiles.profiles.find(x => x.id === id);
      if (!p) { flashStyleProfileStatus(t("editor.sheetStyle.profile.none", "Select a profile first")); return; }
      styleProfiles.profiles = styleProfiles.profiles.filter(x => x.id !== id);
      if (styleProfiles.activeId === id) styleProfiles.activeId = null;
      persistStyleProfiles();
      renderProfileSelect();
      flashStyleProfileStatus(t("editor.sheetStyle.profile.deleted", "Deleted profile {name}", { name: p.name }));
    });

    const exportProfileBtn = $("btnStyleProfileExport");
    if (exportProfileBtn) exportProfileBtn.addEventListener("click", () => {
      const payload = { app: "novelforge-editor-style-profiles", version: 1, profiles: styleProfiles.profiles };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "novelforge-style-profiles.json";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      flashStyleProfileStatus(t("editor.sheetStyle.profile.exported", "Exported profiles"));
    });

    const importInput = $("styleProfileImportFile");
    if (importInput) importInput.addEventListener("change", async () => {
      const file = importInput.files && importInput.files[0];
      if (!file) return;
      try {
        const data = JSON.parse(await file.text());
        const list = Array.isArray(data) ? data : (Array.isArray(data.profiles) ? data.profiles : [data]);
        let added = 0;
        let firstId = "";
        for (const raw of list) {
          if (!raw || typeof raw !== "object" || !raw.cfg || typeof raw.cfg !== "object") continue;
          const cfgSan = sanitizeStyleCfg(raw.cfg);
          const id = typeof raw.id === "string" && raw.id ? raw.id : "sp_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
          const name = typeof raw.name === "string" && raw.name.trim() ? raw.name.trim() : "Imported profile";
          const existing = styleProfiles.profiles.find(p => p.id === id);
          if (existing) { existing.name = name; existing.cfg = cfgSan; }
          else { styleProfiles.profiles.push({ id, name, cfg: cfgSan }); if (!firstId) firstId = id; }
          added++;
        }
        persistStyleProfiles();
        renderProfileSelect();
        if (added && firstId && applyProfileById(firstId)) {
          flashStyleProfileStatus(t("editor.sheetStyle.profile.imported", "Imported {n} profiles", { n: added }));
        }
      } catch (e) {
        flashStyleProfileStatus((e && e.message) || t("editor.sheetStyle.profile.importFailed", "Import failed"));
      } finally {
        importInput.value = "";
      }
    });

    const importBtn = $("btnStyleProfileImport");
    if (importBtn && importInput) importBtn.addEventListener("click", () => importInput.click());

    loadStyleProfiles();
    renderProfileSelect();

    // Accessibility: Escape inside the Aa popover returns focus to its trigger.
    const stylePopover = $("editorStylePopover");
    const styleBtn = $("btnEditorStyle");
    if (stylePopover && styleBtn) {
      stylePopover.addEventListener("keydown", (event) => {
        if (event.key === "Escape") { stylePopover.hidePopover?.(); styleBtn.focus(); }
      });
    }
    // Single owner of #cfgEditorLang: no bind("cfgEditorLang") — a second generic
    // listener would re-apply the reverted value after a deferred switch.
    // cfgEditorLang drives the AutumnNote instance (no live setLang: app.js
    // recreates the editor, preserving clean content). A manual pick sets
    // cfg.langManual so setLang() never overwrites the user's own choice.
    const langEl = $("cfgEditorLang");
    if (langEl) langEl.value = cfg.lang;
    if (langEl) langEl.addEventListener("change", () => {
      const requested = langEl.value;
      const applied = deps.onEditorLangChange?.(requested);
      if (applied === false) {
        // Deferred (dirty editor): roll the select + stored cfg back to the
        // language the live editor actually uses, and tell the user why.
        langEl.value = cfg.lang;
        notify(window.NF_I18N?.t("editor.sheetStyle.langDeferred") || "Editor language applies after the unsaved changes are saved or discarded.");
      } else {
        cfg.lang = requested;
        cfg.langManual = true;
        apply();
      }
    });
    const reset = $("btnResetEditorStyle");
    if (reset) reset.onclick = () => {
      const prevLang = cfg.lang;
      const prevLangManual = cfg.langManual;
      // Lang is resolved against the CURRENT UI language, not the app-start
      // defaults snapshot, and a manual pick must not survive a reset
      // (otherwise setLang() would never sync the editor language again).
      cfg = { ...defaults, lang: toolbarLangFor(window.NF_I18N?.getLang?.() || defaults.lang), langManual: false };
      ["cfgEditorBg", "cfgEditorFont", "cfgEditorSize", "cfgEditorLine", "cfgEditorWidth", "cfgEditorParaIndent", "cfgEditorParaSpacing", "cfgEditorLang"].forEach((id, i) => {
        const el = $(id);
        if (el) el.value = cfg[["bg", "font", "size", "line", "width", "paraIndent", "paraSpacing", "lang"][i]];
      });
      const resetPresetEl = $("cfgEditorPreset");
      if (resetPresetEl) resetPresetEl.value = "";
      apply();
      styleProfiles.activeId = null;
      persistStyleProfiles();
      renderProfileSelect();
      // Reset also resets the toolbar language: recreate AutumnNote in defaults.lang
      // (deferred with the same select rollback when the editor is dirty).
      // When the language is unchanged there is nothing to recreate, so a dirty
      // editor must not report a spurious "language deferred" status.
      const applied = cfg.lang !== prevLang ? deps.onEditorLangChange?.(cfg.lang) : true;
      if (applied === false) {
        cfg.lang = prevLang;
        cfg.langManual = prevLangManual;
        if (langEl) langEl.value = prevLang;
        apply();
        notify(window.NF_I18N?.t("editor.sheetStyle.langDeferred") || "Editor language applies after the unsaved changes are saved or discarded.");
      }
    };
    apply();
    return apply;
  }

  return { loadDrafts, draftAction, renderCandidateDiff, bind, clearSelection, resetForBranch, getSelected, getSelectedDraft, getDrafts: () => drafts.slice(), getEditorContent, replaceBufferKeepingBaseline, getSelectionText, getSelectionSegments, getSelectionAnchor, getCaretAnchor, bindParagraphFocus, refreshParagraphFocus, setParagraphFocus, revealParagraphContaining, clearReceiptHighlight, segmentText, openDraft, saveRevision, updateEditorWordCount, initEditorStyleCustomizer, refreshCompareHint, attemptRestoreEditorBuffer, clearEditorBuffer, readEditorBuffer, writeEditorBuffer, updateBufferStatus, syncBufferStatusFromStorage, discardBufferForTarget };
}
