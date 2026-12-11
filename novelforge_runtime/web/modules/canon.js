// modules/canon.js — Canon Proposal lifecycle (extract → review → apply).
import { captureNavigationContext, isNavigationContextCurrent } from "./state.js";

export function createCanonFeature({ $, $$, api, state, esc, status, notify, i18n, editor, loadBranches, canonRecordMarkup, askText, askConfirm, withButtonBusy }) {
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
    const reason = await askText({
      title: i18n.t("canon.reviewReasonTitle"),
      message: i18n.t("canon.reviewReason"),
      label: i18n.t("canon.reviewReason"),
      confirmText: i18n.t(actionConfirmKey),
    });
    if (reason === null) return;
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
  }

  return { bind, loadCanonProposals, canonAction, refresh: loadCanonProposals };
}
