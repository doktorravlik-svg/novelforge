// modules/sceneblueprint.js — Phase 7 scene blueprints with pace tracking
// and read-only critique checklists. Templates only ADD beats through the
// existing beat save action; pace is a deterministic suggestion; checklists
// run reader/line_editor report roles (reports only, never rewrites).
export function createSceneBlueprintFeature(deps) {
  const { $, api, state, status, saveWriting, captureNavigationContext, isNavigationContextCurrent, withLock } = deps;

  const TEMPLATES = [
    { key: "goalSetup", beatType: "goal_setup", pace: "build" },
    { key: "risingTension", beatType: "rising_tension", pace: "build" },
    { key: "turn", beatType: "turn", pace: "climax" },
    { key: "climax", beatType: "climax", pace: "climax" },
    { key: "aftermath", beatType: "aftermath", pace: "wind_down" },
  ];

  function t(key, vars) {
    const value = window.NF_I18N?.t(key, vars);
    return typeof value === "string" && value && value !== key ? value : "";
  }

  function beats() { return (state.details?.beats || []).filter(Boolean); }
  function presentBeatTypes() {
    return new Set(beats().map(b => String(b.beat_type || "").trim().toLowerCase()));
  }
  function suggestedPace() {
    const present = presentBeatTypes();
    if (present.has("climax") || present.has("turn")) return "climax";
    if (present.has("aftermath")) return "wind_down";
    if (present.has("goal_setup") || present.has("rising_tension")) return "build";
    return null;
  }
  function paceLabel(pace) {
    if (pace === "build") return t("sceneBlueprint.paceBuild") || "Build";
    if (pace === "climax") return t("sceneBlueprint.paceClimax") || "Climax";
    if (pace === "wind_down") return t("sceneBlueprint.paceWindDown") || "Wind down";
    return t("sceneBlueprint.paceEmpty") || "Not set";
  }
  function templateLabel(key) {
    // Explicit literals: the i18n coverage test extracts t("…") literals by
    // regex — a concatenated prefix would register as a bogus missing key.
    switch (key) {
      case "goalSetup": return t("sceneBlueprint.types.goalSetup") || key;
      case "risingTension": return t("sceneBlueprint.types.risingTension") || key;
      case "turn": return t("sceneBlueprint.types.turn") || key;
      case "climax": return t("sceneBlueprint.types.climax") || key;
      case "aftermath": return t("sceneBlueprint.types.aftermath") || key;
      default: return key;
    }
  }

  function render() {
    const panel = $("sceneBlueprintPanel");
    const list = $("sceneBlueprintTemplates");
    if (!panel || !list) return;
    const isScene = state.targetType === "scene" && !!state.targetUid && !!state.branch;
    panel.hidden = !isScene;
    const paceEl = $("sceneBlueprintPace");
    if (paceEl) paceEl.textContent = paceLabel(suggestedPace());
    list.replaceChildren();
    if (!isScene) return;
    const present = presentBeatTypes();
    for (const template of TEMPLATES) {
      const row = document.createElement("div");
      row.className = "scene-blueprint-template";
      const label = document.createElement("span");
      label.className = "scene-blueprint-template-label";
      label.textContent = templateLabel(template.key);
      row.append(label);
      if (present.has(template.beatType)) {
        const pill = document.createElement("span");
        pill.className = "pill";
        pill.textContent = "✓";
        row.append(pill);
      } else {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.dataset.blueprintTemplate = template.beatType;
        button.textContent = t("sceneBlueprint.apply") || "Add template beat";
        button.addEventListener("click", () => applyTemplate(template));
        row.append(button);
      }
      list.append(row);
    }
  }

  async function applyTemplate(template) {
    if (presentBeatTypes().has(template.beatType)) return;
    const context = captureNavigationContext(state);
    try {
      await saveWriting("beat", {
        beat_type: template.beatType,
        content: templateLabel(template.key),
        is_optional: true,
      });
      if (!isNavigationContextCurrent(state, context)) return;
      render();
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) status("sceneBlueprintStatus", e.message, true);
    }
  }
  async function acceptedDraft(context) {
    const d = await api("/api/drafts?branch_uid=" + encodeURIComponent(context.branch)
      + "&target_type=scene&target_uid=" + encodeURIComponent(context.targetUid));
    if (!isNavigationContextCurrent(state, context)) return null;
    return (d.drafts || []).find(x => x.status === "accepted") || null;
  }

  async function runChecklist() {
    const role = $("sceneBlueprintChecklist")?.value === "line_editor" ? "line_editor" : "reader";
    const context = captureNavigationContext(state);
    try {
      if (!context.branch || context.targetType !== "scene" || !context.targetUid) {
        throw new Error(t("sceneBlueprint.selectScene") || "Select a scene first to open the checklist.");
      }
      const accepted = await acceptedDraft(context);
      if (!accepted) throw new Error(t("inspector.scene.details.summary.noAccepted") || "No accepted draft for this target; accept a Candidate first");
      const checklist = role === "reader"
        ? "READ-ONLY CRITIQUE CHECKLIST (do not rewrite prose): walk hook, orientation, desire, friction, sensory anchors, payoff; then list confusion points, pacing drags and unanswered questions with short exact quotes. Never propose replacement prose."
        : "READ-ONLY CRITIQUE CHECKLIST (do not rewrite prose): check show-don't-tell balance, dialogue rhythm and voice distinction, sensory anchors, sentence cadence/repetition and awkward phrasing. Cite short exact quotes; never supply replacement prose.";
      const paragraphs = String(accepted.content || "").split(/\n{2,}/).map(p => p.trim()).filter(Boolean);
      const mapHint = paragraphs.length
        ? "\nParagraph map (1-based, deterministic): " + paragraphs.map((p, i) => (i + 1) + ": " + p.slice(0, 60)).join(" | ")
        : "";
      const prompt = checklist + mapHint + "\nCite findings by paragraph number when the map supports it; otherwise give a general report without invented offsets. Do not rewrite any text.";
      if (prompt.length > 19000) throw new Error(t("inspector.scene.details.summary.tooLong") || "Accepted text is too long to summarize in one request");
      const requestUid = "role-" + Date.now() + "-" + Math.random().toString(16).slice(2);
      status("sceneBlueprintStatus", t("inspector.scene.details.summary.generating") || "Generating…");
      await api("/api/agent-roles/run", {
        role_id: role, branch_uid: context.branch, prompt,
        target_type: "scene", target_uid: context.targetUid,
        source_draft_uid: accepted.draft_uid, mode: $("mode")?.value || "novel",
        request_uid: requestUid, stream: true,
      });
      if (!isNavigationContextCurrent(state, context)) {
        await api("/api/agent-roles/cancel", { request_uid: requestUid }).catch(() => {});
        return;
      }
      let job = null;
      while (true) {
        const d = await api("/api/agent-roles/status?request_uid=" + encodeURIComponent(requestUid));
        job = d.job;
        if (!isNavigationContextCurrent(state, context)) {
          await api("/api/agent-roles/cancel", { request_uid: requestUid }).catch(() => {});
          return;
        }
        if (job.state === "completed") break;
        if (job.state === "failed" || job.state === "cancelled") {
          throw new Error(job.error?.message || job.error || "Checklist failed");
        }
        await new Promise(resolve => setTimeout(resolve, 700));
      }
      const report = typeof job?.agent_role?.report === "string" ? job.agent_role.report.trim() : "";
      if (!report) throw new Error(t("inspector.scene.details.summary.empty") || "The role returned no summary text");
      status("sceneBlueprintStatus", report.slice(0, 12000));
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) status("sceneBlueprintStatus", e.message, true);
    }
  }

  function bind() {
    const button = $("runSceneBlueprintChecklist");
    if (button) button.addEventListener("click", () => {
      if (withLock) withLock("runSceneBlueprintChecklist", runChecklist);
      else void runChecklist();
    });
    render();
  }

  return { bind, render, suggestedPace, presentBeatTypes, _test: { TEMPLATES } };
}
