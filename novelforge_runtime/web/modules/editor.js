// Editor/Candidate feature module. Candidate state is private to this domain.
export function createEditor(deps) {
  const { api, $, $$, esc, status, notify, state, captureNavigationContext, isNavigationContextCurrent, diff, getEditorContent, setEditorContent, withLock, toolbarLangFor } = deps;
  let drafts = [];
  let selected = null;
  // Mutation guards: withLock disables the clicked button only, so programmatic
  // re-entry (keyboard shortcut, double-click racing a re-render) still needs
  // these in-flight flags. Without them a fast double-click could POST twice:
  // saveRevision would create two identical child Candidates and a second
  // accept would fail on the already-accepted draft.
  let saveRevisionInFlight = false;
  let draftActionInFlight = false;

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
    syncCandidateActions();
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
      await api("/api/drafts/" + encodeURIComponent(uid) + "/" + action, { branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid, reason });
      if (!isNavigationContextCurrent(state, context)) return;
      const doneKey = action === "accept" ? "editor.candidateAccepted" : action === "reject" ? "editor.candidateRejected" : "editor.candidateReviewed";
      const doneText = window.NF_I18N?.t(doneKey);
      notify(doneText && doneText !== doneKey ? doneText : (window.NF_I18N?.t("editor.candidate") || "Candidate ") + " " + action);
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
      await loadDrafts();
      const created = drafts.find(x => x.draft_uid === selected);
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

  function clearSelection() { selected = null; syncCandidateActions(); }
  function refreshCompareHint() { syncCompareControls(); }
  function resetForBranch() { drafts = []; selected = null; syncCompareControls(); syncCandidateActions(); }
  function getSelected() { return selected; }

  let typingTimer = null;
  function markTypingActivity() {
    document.body.classList.add("typing");
    if (typingTimer) clearTimeout(typingTimer);
    typingTimer = setTimeout(() => document.body.classList.remove("typing"), 1500);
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
    const defaults = { bg: "theme", font: "ui-serif, Georgia, serif", size: 16, line: "1.75", width: "100%", lang: toolbarLangFor(window.NF_I18N?.getLang?.() || "en") };
    let cfg = { ...defaults };
    try { cfg = { ...defaults, ...JSON.parse(localStorage.getItem("nf_editor_style") || "{}") } } catch { }
    cfg.lang = toolbarLangFor(cfg.lang);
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
    const bind = (id, key) => {
      const el = $(id);
      if (!el) return;
      el.value = cfg[key];
      el.addEventListener("input", () => { cfg[key] = el.value; apply(); });
      el.addEventListener("change", () => { cfg[key] = el.value; apply(); });
    };
    bind("cfgEditorBg", "bg");
    bind("cfgEditorFont", "font");
    bind("cfgEditorSize", "size");
    bind("cfgEditorLine", "line");
    bind("cfgEditorWidth", "width");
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
      ["cfgEditorBg", "cfgEditorFont", "cfgEditorSize", "cfgEditorLine", "cfgEditorWidth", "cfgEditorLang"].forEach((id, i) => {
        const el = $(id);
        if (el) el.value = cfg[["bg", "font", "size", "line", "width", "lang"][i]];
      });
      apply();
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

  return { loadDrafts, draftAction, renderCandidateDiff, bind, clearSelection, resetForBranch, getSelected, openDraft, saveRevision, updateEditorWordCount, initEditorStyleCustomizer, refreshCompareHint };
}
