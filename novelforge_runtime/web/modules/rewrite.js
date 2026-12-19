// modules/rewrite.js — Phase 7 slice 4 (п. 331 + 335): local inline rewrite.
// A selected fragment (or the caret paragraph when nothing is selected) is
// sent to /api/rewrite with an explicit AI Dial level; the model returns a
// replacement, and the full spliced text is saved as a NEW child Candidate
// via /api/drafts/manual (parent = selected Candidate). The editor buffer
// and the accepted manuscript are never touched by the job itself. Polling
// mirrors agents.js / canon.js: no streaming, navigation-context guards.
export function createRewriteFeature({ $, api, state, status, notify, esc, editor, loadDrafts, captureNavigationContext, isNavigationContextCurrent, withLock }) {
  const POLL_MS = 1200;
  const POLL_LIMIT = 150;
  let inFlight = false;

  function t(key, vars) {
    return window.NF_I18N?.t(key, vars) || "";
  }

  function dialInstruction(level) {
    return {
      proofread: "Proofread only: fix spelling, punctuation and obvious grammar; keep wording, rhythm and length essentially unchanged.",
      polish: "Light polish: improve clarity and flow with minimal wording changes; keep voice and structure.",
      coauthor: "Co-author rewrite: rephrase freely for better prose while preserving meaning, facts and narrative function; comparable length.",
      expand: "Expand: develop the fragment with richer detail and texture in the same voice; preserve meaning and narrative function.",
      describe: "Describe: make the fragment more sensory and vivid (sight, sound, smell, texture, mood); preserve meaning, facts and narrative function; comparable or slightly longer length.",
    }[level] || "";
  }

  function caretParagraph() {
    try {
      const sel = window.getSelection?.();
      const root = document.querySelector("#editor + .an-container .an-editable");
      if (!sel || !sel.rangeCount || !root || !root.contains(sel.getRangeAt(0).startContainer)) return null;
      const node = sel.getRangeAt(0).startContainer;
      if (node.nodeType === Node.TEXT_NODE && node.parentNode === root) {
        return node.nodeValue && node.nodeValue.trim() ? String(node.nodeValue) : null;
      }
      let el = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
      if (!el || !root.contains(el)) return null;
      while (el.parentElement && el.parentElement !== root) el = el.parentElement;
      const text = el.textContent || "";
      return text.trim() ? text : null;
    } catch { return null; }
  }

  function resolveAnchor(fullContent, anchor) {
    if (!anchor || typeof anchor.fragment !== "string") return null;
    const { fragment, occurrenceIndex } = anchor;
    if (!fragment || !Number.isInteger(occurrenceIndex) || occurrenceIndex < 1) return null;
    let seen = 0;
    let at = -1;
    while ((at = fullContent.indexOf(fragment, at + 1)) !== -1) {
      seen += 1;
      if (seen === occurrenceIndex) return { start: at, end: at + fragment.length };
    }
    return null;
  }

  function syncButton() {
    const btn = $("rewriteSelectionBtn");
    if (!btn) return;
    const hasText = !!(editor.getSelectionText?.().trim() || caretParagraph());
    btn.disabled = inFlight || !hasText;
  }

  async function pollJob(requestUid, context, dial) {
    for (let attempt = 0; attempt < POLL_LIMIT; attempt += 1) {
      const snap = await api("/api/rewrite/status?request_uid=" + encodeURIComponent(requestUid));
      if (!isNavigationContextCurrent(state, context)) return null;
      const job = snap?.job || {};
      if (job.state === "completed") return job;
      if (job.state === "failed" || job.state === "cancelled") {
        throw new Error(job.error?.message || t("editor.rewrite.failed") || "Rewrite failed");
      }
      status("rewriteStatus", (t("editor.rewrite.running") || "Rewriting…") + " · " + dial, false);
      await new Promise(resolve => setTimeout(resolve, POLL_MS));
    }
    throw new Error(t("editor.rewrite.timeout") || "Rewrite timed out");
  }

  async function runRewrite() {
    if (inFlight) return;
    const anchor = editor.getSelectionAnchor ? editor.getSelectionAnchor() : null;
    let fragment = anchor?.fragment || "";
    let caretSpan = null;
    if (!fragment.trim()) {
      const paragraph = caretParagraph();
      if (!paragraph || !paragraph.trim()) {
        notify(t("editor.rewrite.noSelection") || "Select text (or place the caret in a paragraph) first.", true);
        return;
      }
      fragment = paragraph;
      const full = editor.getEditorContent ? editor.getEditorContent() : "";
      const at = full.indexOf(fragment);
      caretSpan = at >= 0 ? { start: at, end: at + fragment.length } : null;
      if (!caretSpan) {
        notify(t("editor.rewrite.noSelection") || "Select text (or place the caret in a paragraph) first.", true);
        return;
      }
    }
    const dial = $("rewriteDial")?.value || "polish";
    const parentUid = editor.getSelected ? editor.getSelected() : null;
    const bufferContent = anchor?.content || (editor.getEditorContent ? editor.getEditorContent() : "");
    if (!bufferContent.trim()) {
      notify(t("editor.rewrite.noSelection") || "Select text (or place the caret in a paragraph) first.", true);
      return;
    }
    const context = captureNavigationContext(state);
    const requestUid = "nfrewrite-" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    inFlight = true;
    syncButton();
    status("rewriteStatus", (t("editor.rewrite.running") || "Rewriting…") + " · " + dial, false);
    try {
      const started = await api("/api/rewrite", {
        branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid,
        fragment, instruction: dialInstruction(dial), dial,
        parent_draft_uid: parentUid, request_uid: requestUid,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      const job = await pollJob(started.request_uid || requestUid, context, dial);
      if (!job) return;
      const replacement = String(job.result?.replacement || "");
      if (!replacement.trim()) throw new Error(t("editor.rewrite.empty") || "The model returned an empty rewrite.");
      // Splice against a FRESH buffer read: the user may have typed while the
      // job ran; the anchor (fragment + occurrence) re-resolves or fails closed.
      const fresh = editor.getEditorContent ? editor.getEditorContent() : bufferContent;
      const span = anchor ? resolveAnchor(fresh, anchor) : caretSpan;
      if (!span) throw new Error(t("editor.rewrite.anchorLost") || "The selected text changed while rewriting; nothing was saved.");
      const spliced = fresh.slice(0, span.start) + replacement + fresh.slice(span.end);
      const created = await api("/api/drafts/manual", {
        branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid,
        content: spliced, parent_draft_uid: parentUid,
        reason: (t("editor.rewrite.candidateReason") || "inline rewrite") + " (" + dial + ")",
      });
      if (!isNavigationContextCurrent(state, context)) return;
      status("rewriteStatus", (t("editor.rewrite.done") || "Patch Candidate created") + " · v" + (created?.draft?.version_no ?? "?"), false);
      if (loadDrafts) await loadDrafts();
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) status("rewriteStatus", e.message, true);
    } finally {
      inFlight = false;
      syncButton();
    }
  }

  function bind() {
    const btn = $("rewriteSelectionBtn");
    if (btn) btn.addEventListener("click", () => { withLock ? withLock("rewriteSelectionBtn", runRewrite) : runRewrite(); });
    document.addEventListener("selectionchange", () => syncButton());
    syncButton();
  }

  return { bind, runRewrite, _test: { resolveAnchor, caretParagraph, dialInstruction } };
}
