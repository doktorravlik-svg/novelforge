// modules/exportreadiness.js — Phase 5 pre-export readiness checklist.
// Read-only: compiles a checklist of export prerequisites (branch, target,
// accepted text present, compile gaps, pending canon proposals) without
// changing any state. Results are shown as pass/fail items with an overall
// readiness verdict. No model calls, no writes.
export function createExportReadinessFeature(deps) {
  const { $, api, state, status } = deps;

  function t(key, fallback, params) {
    const text = window.NF_I18N?.t?.(key, params);
    return typeof text === "string" && text && text !== key ? text : fallback;
  }

  let container = null;
  let listEl = null;
  let verdictEl = null;
  let runBtn = null;
  let statusEl = null;
  let branchUid = null;

  function itemEl(icon, label, detail, ok) {
    const li = document.createElement("li");
    li.className = "readiness-item " + (ok ? "ok" : "bad");
    const ic = document.createElement("span");
    ic.className = "readiness-icon";
    ic.textContent = ok ? "✓" : "✗";
    ic.setAttribute("aria-hidden", "true");
    const body = document.createElement("span");
    body.className = "readiness-body";
    const strong = document.createElement("strong");
    strong.textContent = label;
    body.appendChild(strong);
    if (detail) {
      const d = document.createElement("span");
      d.className = "readiness-detail muted";
      d.textContent = " — " + detail;
      body.appendChild(d);
    }
    li.appendChild(ic);
    li.appendChild(body);
    return li;
  }

  async function run() {
    if (!listEl) return;
    listEl.replaceChildren();
    verdictEl && (verdictEl.textContent = "");
    setStatus(t("exportReadiness.checking", "Checking export readiness…"), false);
    branchUid = (state && state.branch) || null;
    if (!branchUid) {
      listEl.appendChild(itemEl("✗", t("exportReadiness.noBranch", "No branch selected"), t("exportReadiness.noBranchDetail", "Open a branch before exporting."), false));
      verdict(t("exportReadiness.notReady", "Not ready"), false);
      setStatus(t("exportReadiness.noBranch", "No branch selected."), true);
      return;
    }
    const checks = [];
    try {
      // 1. Target selected
      const targetType = (state && state.targetType) || null;
      const targetUid = (state && state.targetUid) || null;
      if (!targetType || !targetUid) {
        checks.push({ ok: false, label: t("exportReadiness.target", "Export target selected"), detail: t("exportReadiness.noTarget", "Select a Chapter, Scene or Freeform document.") });
      } else {
        checks.push({ ok: true, label: t("exportReadiness.target", "Export target selected"), detail: targetType + ": " + targetUid });
        // 2. Accepted text present for the target
        try {
          let accepted = false;
          if (targetType === "freeform") {
            const drafts = await api("/api/drafts?branch_uid=" + encodeURIComponent(branchUid) + "&target_type=freeform&target_uid=" + encodeURIComponent(targetUid));
            accepted = Array.isArray(drafts.drafts) && drafts.drafts.some(function (d) { return d && d.status === "accepted"; });
          } else {
            const details = await api("/api/writing/details?branch_uid=" + encodeURIComponent(branchUid) + "&target_type=" + encodeURIComponent(targetType) + "&target_uid=" + encodeURIComponent(targetUid));
            accepted = details && details.state && details.state.accepted_draft_uid ? true : false;
          }
          checks.push({
            ok: accepted,
            label: t("exportReadiness.accepted", "Accepted text exists"),
            detail: accepted ? t("exportReadiness.acceptedYes", "An accepted draft is present.") : t("exportReadiness.acceptedNo", "No accepted draft — generate and accept one first."),
          });
        } catch (e) {
          checks.push({ ok: false, label: t("exportReadiness.accepted", "Accepted text exists"), detail: e.message || t("exportReadiness.checkFailed", "check failed") });
        }
      }
      // 3. Compile gaps (scenes without accepted text)
      try {
        const stats = await api("/api/stats/manuscript?branch_uid=" + encodeURIComponent(branchUid));
        const gaps = (stats && stats.stats && stats.stats.compile_gaps) != null ? Number(stats.stats.compile_gaps) : 0;
        checks.push({
          ok: gaps === 0,
          label: t("exportReadiness.gaps", "No compile gaps"),
          detail: gaps === 0 ? t("exportReadiness.gapsNone", "All scenes have accepted text.") : t("exportReadiness.gapsSome", "{n} scene(s) lack accepted text.", { n: gaps }),
        });
      } catch (e) {
        checks.push({ ok: false, label: t("exportReadiness.gaps", "No compile gaps"), detail: e.message || t("exportReadiness.checkFailed", "check failed") });
      }
      // 4. Pending canon proposals
      try {
        const props = await api("/api/canon-proposals?branch_uid=" + encodeURIComponent(branchUid) + "&status=pending");
        const pending = (props && props.proposals) ? props.proposals.length : 0;
        checks.push({
          ok: pending === 0,
          label: t("exportReadiness.proposals", "No pending canon proposals"),
          detail: pending === 0 ? t("exportReadiness.proposalsNone", "All canon proposals resolved.") : t("exportReadiness.proposalsSome", "{n} proposal(s) awaiting review.", { n: pending }),
        });
      } catch (e) {
        // canon-proposals may not exist on older builds; treat as non-blocking info
        checks.push({ ok: true, label: t("exportReadiness.proposals", "No pending canon proposals"), detail: t("exportReadiness.proposalsSkip", "not checked"), info: true });
      }
    } catch (e) {
      setStatus(e.message || t("exportReadiness.error", "Readiness check failed."), true);
      return;
    }
    let allOk = true;
    let anyBad = false;
    for (const c of checks) {
      listEl.appendChild(itemEl(c.ok ? "✓" : "✗", c.label, c.detail, c.ok));
      if (!c.ok) { allOk = false; if (!c.info) anyBad = true; }
    }
    verdict(allOk ? t("exportReadiness.ready", "Ready to export") : anyBad ? t("exportReadiness.notReady", "Not ready — fix the items above") : t("exportReadiness.ready", "Ready to export"), !allOk && anyBad);
    setStatus(allOk ? t("exportReadiness.readyStatus", "Ready to export.") : t("exportReadiness.notReadyStatus", "Not ready — resolve the flagged items."), !allOk && anyBad);
  }

  function verdict(text, bad) {
    if (!verdictEl) return;
    verdictEl.textContent = text;
    verdictEl.className = "readiness-verdict " + (bad ? "bad" : "ok");
  }

  function bind() {
    container = $("exportReadinessPanel");
    if (!container) return;
    listEl = $("exportReadinessList");
    verdictEl = $("exportReadinessVerdict");
    runBtn = $("exportReadinessRun");
    statusEl = $("exportReadinessStatus");
    if (runBtn) runBtn.addEventListener("click", run);
    run();
  }

  return { bind, run };
}
