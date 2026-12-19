// modules/canon.js — Canon Proposal lifecycle (extract → review → apply).
import { captureNavigationContext, isNavigationContextCurrent } from "./state.js";

export function createCanonFeature({ $, $$, api, state, esc, status, notify, i18n, editor, loadBranches, canonRecordMarkup, askText, askConfirm, withButtonBusy, loadDrafts, onApply }) {
  const t = (/** @type {string} */ k, /** @type {string} */ fb, /** @type {any} */ vars) => {
    const v = window.NF_I18N?.t(k, vars);
    return typeof v === "string" && v && v !== k ? v : fb;
  };
  let llmExtractInFlight = false;
let onApplyCb = typeof onApply === "function" ? onApply : null;
  async function loadCanonProposals() {
    if (!state.branch) {
      $("canonProposals").innerHTML = i18n.t('app.selectBranch') || "Select a branch.";
      return;
    }
    const context = captureNavigationContext(state);
    try {
      const d = await api("/api/canon-proposals?branch_uid=" + encodeURIComponent(context.branch));
      if (!isNavigationContextCurrent(state, context)) return;
      const items = d.proposals || [];
    $("canonProposals").innerHTML = items.length
      ? items.map(p => '<article class="draft"><div class="topline"><b>' + esc(p.proposed_record?.id || p.proposal_uid) + '</b><span class="pill">' + esc(p.status) + '</span></div><p class="muted">' + i18n.t('common.fromCandidate') + ': ' + esc(p.source_draft_uid) + ' · ' + esc(p.target_type) + ' · ' + esc(p.target_uid) + '</p>' + canonRecordMarkup(p.proposed_record) + (p.status === "pending" ? '<div class="toolbar"><button data-canon="approved" data-id="' + esc(p.proposal_uid) + '">' + i18n.t('common.approveProposal') + '</button><button class="danger" data-canon="rejected" data-id="' + esc(p.proposal_uid) + '">' + i18n.t('common.reject') + '</button></div>' : '') + (p.status === "approved" ? '<button data-canon="apply" data-id="' + esc(p.proposal_uid) + '">' + i18n.t('common.applyInCanon') + '</button>' : '') + '</article>').join("")
      : '<div class="empty">' + i18n.t('common.noCanonProposals') + '</div>';
    $$("[data-canon]").forEach(b => b.onclick = () => canonAction(b.dataset.canon, b.dataset.id, b));
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        $("canonProposals").innerHTML = '<div class="empty">' + ((i18n.t('common.error') || "Error").replace(/:?\s*$/, "") + ": ") + esc(e.message) + '</div>';
      }
    }
  }

  async function canonAction(action, id, button) {
    const context = captureNavigationContext(state);
    const branchUid = state.branch;
    const actionTitleKey = action === "apply" ? "canon.applyTitle" : action === "approved" ? "canon.approveTitle" : "canon.rejectTitle";
    const actionMessageKey = action === "apply" ? "canon.applyMessage" : "canon.reviewReason";
    const actionConfirmKey = action === "apply" ? "common.applyInCanon" : action === "approved" ? "common.approveProposal" : "common.reject";
    const confirmed = await askConfirm({
      title: i18n.t(actionTitleKey),
      message: i18n.t(actionMessageKey),
      confirmText: i18n.t(actionConfirmKey),
    });
    if (!confirmed) return;
    // Apply needs no second prompt: the user already confirmed above, and
    // the backend keeps the stored review_reason when reason is empty
    // (canon_proposals.py:179). Ask for a reason only on review actions.
    let reason = "";
    if (action !== "apply") {
      reason = await askText({
        title: i18n.t("canon.reviewReasonTitle"),
        message: i18n.t("canon.reviewReason"),
        label: i18n.t("canon.reviewReason"),
        confirmText: i18n.t(actionConfirmKey),
      });
      if (reason === null) return;
    }
    const run = async () => {
      try {
        const b = await api("/api/branches");
        if (!isNavigationContextCurrent(state, context)) return;
        const branch = b.branches.find(x => x.branch_uid === branchUid);
        if (!branch) throw new Error(window.NF_I18N?.t("forms.branchNoLongerExists") || "Branch no longer exists");
        const v = branch.state_version;
        /** @type {Record<string, any>} */
        const body = { branch_uid: branchUid, proposal_uid: id, expected_version: v, reason };
        if (action === "apply") body.action = "apply";
        else { body.action = "review"; body.decision = action; }
        await api("/api/canon-proposals", body);
        if (!isNavigationContextCurrent(state, context)) return;
        await loadCanonProposals();
        await loadBranches();
        if (action === "apply" && typeof editor?.loadContinuityIndex === "function") {
          await editor.loadContinuityIndex();
        }
        if (action === "apply" && typeof onApplyCb === "function") {
          await onApplyCb();
        }
        const doneKey = action === "apply" ? "canon.applied" : "canon.reviewed";
        const doneText = i18n.t(doneKey);
        notify(doneText && doneText !== doneKey ? doneText : body.action);
        status("canonStatus", doneText && doneText !== doneKey ? doneText : body.action);
      } catch (e) {
        if (!isNavigationContextCurrent(state, context)) return;
        notify(e.message, true);
        status("canonStatus", e.message, true);
        if (e.code === "VersionConflict") await loadCanonProposals();
      }
    };
    if (button && typeof withButtonBusy === "function") return withButtonBusy(button, run);
    return run();
  }

  // Post-Accept hook (editor.js): refresh Canon Review whenever proposals may
  // have appeared. Accepts both the accept response status and a bare flag.
  async function onCandidateAccepted(action, canonExtract) {
    if (action !== "accept") return;
    try {
      if (canonExtract && canonExtract.ok === false) {
        notify(t("canon.extractAfterAccept.failed", "Canon Extract after Accept failed (Accept kept): ") + String(canonExtract.error || ""), true);
        status("canonStatus", t("canon.extractAfterAccept.failedShort", "Post-Accept Canon Extract failed; Accept kept."), true);
      }
      await loadCanonProposals();
      if (canonExtract?.count) {
        notify(t("canon.extractAfterAccept.created", "Canon Proposals created after Accept: {count}", { count: canonExtract.count }));
      }
    } catch (e) {
      notify(e.message, true);
    }
  }

  // Selection -> new Candidate (via /api/drafts/manual) -> LLM Extractor job.
  // The proposal source is always that immutable Candidate; no direct
  // selection -> proposal path exists.
  async function createCardFromSelection() {
    if (llmExtractInFlight) return;
    const context = captureNavigationContext(state);
    const branchUid = state.branch;
    try {
      const text = editor.getSelectionText ? String(editor.getSelectionText() || "") : "";
      if (!text.trim()) throw new Error(t("canon.selectionCard.noSelection", "Select a fragment in the editor first."));
      if (!branchUid || !state.targetUid) throw new Error(t("canon.selectionCard.noTarget", "Select a branch and writing target first."));
      const b = await api("/api/branches");
      if (!isNavigationContextCurrent(state, context)) return;
      const branch = b.branches.find(x => x.branch_uid === branchUid);
      if (!branch) throw new Error(window.NF_I18N?.t("forms.branchNoLongerExists") || "Branch no longer exists");
      const fields = ["character.current_location", "item.owner", "item.condition",
        "character.allegiance", "relationship.trust", "character.identity.birth_place"];
      const instruction = [
        t("canon.selectionCard.instruction", "Describe this NPC/location as one or more Canon records (JSON array, English keys)."),
        t("canon.selectionCard.fieldsHint", "Allowed fields: {fields}", { fields: fields.join(", ") }),
      ].join("\n");
      const created = await api("/api/drafts/manual", {
        branch_uid: branchUid, target_type: state.targetType, target_uid: state.targetUid,
        content: text, parent_draft_uid: editor.getSelected ? editor.getSelected() : null,
        reason: t("canon.selectionCard.reason", "Selection excerpt for Canon card extraction"),
      });
      if (!isNavigationContextCurrent(state, context)) return;
      const draftUid = created?.draft?.draft_uid;
      if (!draftUid) throw new Error(t("canon.selectionCard.noCandidate", "Selection Candidate was not created."));
      if (typeof loadDrafts === "function") await loadDrafts();
      if (!isNavigationContextCurrent(state, context)) return;
      await runLlmExtract({ draftUid, prompt: instruction, context });
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        notify(e.message, true);
        status("canonStatus", e.message, true);
      }
    }
  }

  async function runLlmExtract(opts) {
    const context = opts.context || captureNavigationContext(state);
    const branchUid = state.branch;
    const draftUid = opts.draftUid || (editor.getSelected ? editor.getSelected() : null);
    if (!branchUid || !state.targetUid || !draftUid) {
      throw new Error(t("canon.llmExtract.noCandidate", "Select a Candidate first."));
    }
    if (llmExtractInFlight) throw new Error(t("canon.llmExtract.alreadyRunning", "Canon Extract is already running; wait or cancel first."));
    llmExtractInFlight = true;
    const btn = $("extractCanonLlm");
    if (btn) btn.disabled = true;
    const requestUid = "nfcanon-" + Date.now() + "-" + Math.random().toString(16).slice(2);
    try {
      status("canonStatus", t("canon.llmExtract.started", "Canon Extract started…"));
      await api("/api/canon-extract", {
        branch_uid: branchUid, target_type: state.targetType, target_uid: state.targetUid,
        draft_uid: draftUid, prompt: opts.prompt || "", request_uid: requestUid,
        target_lang: opts.targetLang || null,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      let job = null;
      while (true) {
        const d = await api("/api/canon-extract/status?request_uid=" + encodeURIComponent(requestUid));
        if (!isNavigationContextCurrent(state, context)) return;
        job = d.job;
        if (job.state === "completed") break;
        if (job.state === "failed" || job.state === "cancelled") {
          throw new Error(job.error?.message || t("canon.llmExtract.failed", "Canon Extract failed"));
        }
        status("canonStatus", t("canon.llmExtract.running", "Extracting facts…"));
        await new Promise(resolve => setTimeout(resolve, 800));
      }
      const result = job.result || {};
      await loadCanonProposals();
      if (!isNavigationContextCurrent(state, context)) return;
      const rejectedCount = (result.rejected || []).length;
      const parts = [t("canon.llmExtract.done", "Canon Extract done: {count} new proposal(s), {existing} existing.", { count: result.count || 0, existing: result.existing || 0 })];
      if (result.parse_error) parts.push(t("canon.llmExtract.parseError", "Provider reply had no JSON array.") + " " + result.parse_error);
      if (result.lang_mismatch) parts.push(t("canon.llmExtract.langMismatch", "Language mismatch (proposals kept for review):") + " " + result.lang_mismatch);
      if (rejectedCount) parts.push(t("canon.llmExtract.rejected", "{count} record(s) rejected by validation.", { count: rejectedCount }));
      notify(parts.join(" "));
      status("canonStatus", parts.join(" "));
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        notify(e.message, true);
        status("canonStatus", e.message, true);
      }
    } finally {
      llmExtractInFlight = false;
      if (btn && isNavigationContextCurrent(state, context)) btn.disabled = false;
    }
  }

  function bind() {
    $("extractCanon").onclick = async () => {
      const context = captureNavigationContext(state);
      const branchUid = state.branch;
      try {
        if (!branchUid || !state.targetUid || !editor.getSelected()) throw new Error(i18n.t("app.selectBranchAndTarget"));
        const b = await api("/api/branches");
        if (!isNavigationContextCurrent(state, context)) return;
        const branch = b.branches.find(x => x.branch_uid === branchUid);
        if (!branch) throw new Error(window.NF_I18N?.t("forms.branchNoLongerExists") || "Branch no longer exists");
        const v = branch.state_version;
        await api("/api/canon-proposals", { branch_uid: branchUid, action: "extract", target_type: state.targetType, target_uid: state.targetUid, draft_uid: editor.getSelected(), expected_version: v });
        if (!isNavigationContextCurrent(state, context)) return;
        await loadCanonProposals();
        await loadBranches();
      } catch (e) {
        if (isNavigationContextCurrent(state, context)) status("canonStatus", e.message, true);
      }
    };
    $("refreshCanon").onclick = () => loadCanonProposals();
    const llmBtn = $("extractCanonLlm");
    if (llmBtn) llmBtn.onclick = () => runLlmExtract({}).catch(e => {
      notify(e.message, true);
      status("canonStatus", e.message, true);
    });
    const cardBtn = $("createCardFromSelection");
    if (cardBtn) cardBtn.onclick = () => createCardFromSelection();
  }

  return { bind, loadCanonProposals, canonAction, refresh: loadCanonProposals, onCandidateAccepted, runLlmExtract, createCardFromSelection, setOnApply: (cb) => { onApplyCb = typeof cb === "function" ? cb : null; } };
}
