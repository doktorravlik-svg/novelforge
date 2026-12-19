// modules/continuity.js — Continuity declarations, validation, timelines, impact.
export function createContinuityFeature({ $, $$, api, state, esc, status, i18n, getDefinitions, setDefinitions, withLock, withButtonBusy, findingCards, captureNavigationContext, isNavigationContextCurrent }) {
  // getDefinitions() returns current continuityDefinitions object
  // setDefinitions(defs) updates it (called on language change)

  function buildContinuityDefinitions() {
    return {
      requires: { label: window.NF_I18N?.t("forms.requiresKnowledge") || "Requires knowledge", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["fact_id", window.NF_I18N?.t("forms.factKnowledgeId") || "Fact / knowledge ID"]] },
      establishes: { label: window.NF_I18N?.t("forms.establishesKnowledge") || "Establishes knowledge", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["fact_id", window.NF_I18N?.t("forms.factKnowledgeId") || "Fact / knowledge ID"]] },
      requires_presence: { label: window.NF_I18N?.t("forms.requiresCharacterAtLocation") || "Requires character at location", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["location_uid", window.NF_I18N?.t("forms.locationUid") || "Location UID"]] },
      establishes_presence: { label: window.NF_I18N?.t("forms.establishesCharacterAtLocation") || "Establishes character at location", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["location_uid", window.NF_I18N?.t("forms.locationUid") || "Location UID"]] },
      arrivals: { label: window.NF_I18N?.t("forms.arrival") || "Arrival", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["location_uid", window.NF_I18N?.t("forms.locationUid") || "Location UID"]] },
      departures: { label: window.NF_I18N?.t("forms.departure") || "Departure", fields: [["character_uid", window.NF_I18N?.t("forms.characterUid") || "Character UID"], ["location_uid", window.NF_I18N?.t("forms.locationUid") || "Location UID"]] },
      requires_events: { label: window.NF_I18N?.t("forms.requiresEvent") || "Requires event", fields: [["event_id", window.NF_I18N?.t("forms.eventUid") || "Event UID"]] },
      establishes_events: { label: window.NF_I18N?.t("forms.establishesEvent") || "Establishes event", fields: [["event_id", window.NF_I18N?.t("forms.eventUid") || "Event UID"]] },
      event_links: { label: window.NF_I18N?.t("forms.eventLink") || "Event link", fields: [["event_id", window.NF_I18N?.t("forms.eventUid") || "Event UID"], ["character_uid", window.NF_I18N?.t("forms.characterUidOptional") || "Character UID (optional)"], ["location_uid", window.NF_I18N?.t("forms.locationUidOptional") || "Location UID (optional)"], ["story_time", window.NF_I18N?.t("forms.storyTimeOptional") || "Story-time (optional)"], ["relationship", window.NF_I18N?.t("forms.relationshipOptional") || "Relationship (optional)"]] },
    };
  }

  // UID fields get a name-based picker (datalist fed by the continuity
  // index in mentions.js); other fields stay free text.
  const UID_LISTS = { character_uid: "uidCharacters", location_uid: "uidLocations", event_id: "uidEvents" };

  let continuityRowSeq = 0;

  function continuityRowMarkup(category, item = {}) {
    const def = getDefinitions()[category];
    if (!def) return "";
    continuityRowSeq += 1;
    const rowNo = continuityRowSeq;
    const removeLabel = window.NF_I18N?.t("forms.removeContinuityRow", { row: rowNo, category: def.label });
    return '<div class="continuity-row split" data-continuity-row="' + category + '">' + def.fields.map(([field, label]) => {
      const list = UID_LISTS[field] ? ' list="' + UID_LISTS[field] + '" autocomplete="off"' : "";
      const inputId = "continuity-" + category + "-" + rowNo + "-" + field;
      return '<div><label for="' + esc(inputId) + '">' + esc(label) + '</label><input id="' + esc(inputId) + '" data-field="' + esc(field) + '"' + list + ' value="' + esc(item[field] || "") + '"></div>';
    }
    ).join("") + '<button type="button" class="secondary danger" data-continuity-remove aria-label="' + esc(removeLabel) + '">' + esc(window.NF_I18N?.t("forms.remove")) + '</button></div>';
  }

  function addContinuityRow(category, item = {}) {
    if (!getDefinitions()[category]) return;
    const list = $("continuity-" + category);
    if (list) list.insertAdjacentHTML("beforeend", continuityRowMarkup(category, item));
  }

  function validateContinuityValue(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(window.NF_I18N?.t("forms.continuityJsonMustBeObject") || "Continuity JSON must be an object");
    return value;
  }

  function renderContinuityForm(value = {}) {
    const defs = getDefinitions();
    for (const [category, def] of Object.entries(defs)) {
      const list = $("continuity-" + category);
      if (list) {
        list.innerHTML = "";
        const items = Array.isArray(value[category]) ? value[category] : [];
        for (const item of items) addContinuityRow(category, item);
      }
    }
    updateContinuityCounts();
  }

  // The three pills in index.html (#continuityKnowledgeCount,
  // #continuityPresenceCount, #continuityEventsCount) group the nine
  // declaration categories; counting must sum ROWS per group, not look up
  // per-category ids that do not exist in the markup.
  const COUNT_GROUPS = {
    continuityKnowledgeCount: ["requires", "establishes"],
    continuityPresenceCount: ["requires_presence", "establishes_presence", "arrivals", "departures"],
    continuityEventsCount: ["requires_events", "establishes_events", "event_links"],
  };

  function updateContinuityCounts() {
    for (const [id, categories] of Object.entries(COUNT_GROUPS)) {
      const el = $(id);
      if (!el) continue;
      const total = categories.reduce((n, c) => n + $$('[data-continuity-row="' + c + '"]').length, 0);
      el.textContent = String(total);
    }
  }

  function collectContinuityForm() {
    const result = {};
    const defs = getDefinitions();
    for (const [category, def] of Object.entries(defs)) {
      const rows = $$('[data-continuity-row="' + category + '"]');
      const items = [];
      rows.forEach(row => {
        const item = {};
        $$("[data-field]", row).forEach(input => {
          item[input.dataset.field] = input.value;
        });
        // Skip fully-empty rows (user clicked "+ Add rule" but left it blank).
        if (Object.values(item).some(v => String(v ?? "").trim())) items.push(item);
      });
      if (items.length) result[category] = items;
    }
    return result;
  }

  function bind() {
    // Continuity row add/remove delegation lives in details.bind()
    // ("#continuityEditor" click handler); this bind wires the Checks buttons.
    $("loadLocationTimeline").onclick = async () => {
      await withButtonBusy("loadLocationTimeline", async () => {
        try { await loadLocationTimeline(); }
        catch (e) { $("locationTimelineOutput").textContent = e.message; }
      });
    };
    $("loadEventLinks").onclick = async () => {
      await withButtonBusy("loadEventLinks", async () => {
        try { await loadEventLinks(); }
        catch (e) { $("eventLinksOutput").textContent = e.message; }
      });
    };
    $("runImpactAnalysis").onclick = async () => {
      await withButtonBusy("runImpactAnalysis", async () => {
        try { await runImpactAnalysis(); }
        catch (e) { $("impactOutput").textContent = e.message; }
      });
    };
  }

  async function loadLocationTimeline() {
    if (!state.branch) throw new Error(window.NF_I18N?.t("app.selectBranchFirst") || "Select a branch first");
    const character = $("locationTimelineCharacter").value.trim();
    if (!character) throw new Error(window.NF_I18N?.t("app.enterCharacterUid") || "Enter a character UID first");
    const context = captureNavigationContext(state);
    const q = "/api/continuity/locations?branch_uid=" + encodeURIComponent(context.branch) + "&character_uid=" + encodeURIComponent(character) + "&book_uid=" + encodeURIComponent($("locationTimelineBook").value.trim());
    const d = await api(q);
    if (!isNavigationContextCurrent(state, context)) return;
    const t = d.timeline;
    const yesNo = (value) => i18n.t(value ? "common.yes" : "common.no");
    const issuesMarkup = (t.metadata_issues || []).map(x =>
      '<article class="item finding-warning"><b>⚠ ' + i18n.t("common.incompleteMetadata") + "</b><p>" + esc(x.message) + '</p><p class="muted">Scene: ' + esc(x.scene_uid) + "</p></article>"
    ).join("");
    const transitionsMarkup = t.timeline.map(x =>
      '<article class="timeline-item"><span class="timeline-dot"></span><b>' + esc(x.scene_title) + '</b><p class="muted">' + esc(x.book_title) + " · " + esc(x.chapter_title) + "</p><p>" + esc(x.story_time_anchor || i18n.t("common.timeNotSet")) + "</p><p>" + esc(x.evidence.map(e => e.action + " · " + e.location_uid).join("; ")) + '</p><p class="muted">' + i18n.t("common.afterScene") + ": " + esc(x.locations_after_scene.join(", ") || i18n.t("common.none")) + " · " + esc(x.scene_uid) + "</p></article>"
    ).join("");
    $("locationTimelineOutput").innerHTML =
      '<div class="item"><b>' + esc(t.timeline.length) + " " + i18n.t("common.transitions") + '</b><p class="muted">'
      + i18n.t("common.currentLocations") + ": " + esc(t.current_locations.join(", ") || i18n.t("common.none"))
      + " · " + i18n.t("common.stateKnown") + ": " + esc(yesNo(t.location_state_known))
      + " · " + i18n.t("common.declarationsComplete") + ": " + esc(yesNo(t.location_state_complete))
      + "</p></div>" + issuesMarkup
      + '<div class="timeline">' + transitionsMarkup + "</div>";
  }

  async function loadEventLinks() {
    if (!state.branch) throw new Error(window.NF_I18N?.t("app.selectBranchFirst") || "Select a branch first");
    const context = captureNavigationContext(state);
    const q = "/api/continuity/events?branch_uid=" + encodeURIComponent(context.branch) + "&event_id=" + encodeURIComponent($("eventLinkFilter").value.trim());
    const d = await api(q);
    if (!isNavigationContextCurrent(state, context)) return;
    const t = d.timeline;
    const issuesMarkup = (t.metadata_issues || []).map(x =>
      '<article class="item finding-warning"><b>⚠ ' + i18n.t("common.incompleteMetadata") + "</b><p>" + esc(x.message) + '</p><p class="muted">Scene: ' + esc(x.scene_uid) + "</p></article>"
    ).join("");
    const linksMarkup = t.links.map(x => {
      const parts = [
        x.character_uid && i18n.t("common.character") + " " + x.character_uid,
        x.location_uid && i18n.t("common.location") + " " + x.location_uid,
        x.story_time && i18n.t("common.time") + " " + x.story_time,
        x.relationship,
      ].filter(Boolean).join(" · ") || i18n.t("common.onlyEventLink");
      return '<article class="timeline-item"><span class="timeline-dot"></span><b>' + esc(x.event_id) + " · " + esc(x.link_type) + "</b><p>" + esc(parts) + '</p><p class="muted">' + esc(x.book_title) + " · " + esc(x.chapter_title) + " · " + esc(x.scene_title) + " · " + esc(x.scene_uid) + "</p></article>";
    }).join("");
    $("eventLinksOutput").innerHTML =
      '<div class="item"><b>' + esc(t.link_count) + " " + i18n.t("common.eventLinks") + '</b><p class="muted">'
      + esc(i18n.t("common.authorDeclarationsOnly"))
      + "</p></div>" + issuesMarkup
      + '<div class="timeline">' + linksMarkup + "</div>";
  }

  async function runImpactAnalysis() {
    if (!state.branch || !state.targetUid || !["scene", "chapter"].includes(state.targetType)) throw new Error(window.NF_I18N?.t("app.selectTargetFirst") || "Select a target first");
    const context = captureNavigationContext(state);
    const q = "/api/impact?branch_uid=" + encodeURIComponent(context.branch) + "&target_type=" + encodeURIComponent(context.targetType) + "&target_uid=" + encodeURIComponent(context.targetUid);
    const d = await api(q);
    if (!isNavigationContextCurrent(state, context)) return;
    const a = d.impact;
    const labels = {
      direct_source: i18n.t("common.directDependency"),
      context_reference: i18n.t("common.contextReference"),
      downstream_source: i18n.t("common.dependentMaterial"),
      branch_scope_unknown: i18n.t("common.branchScopeUnknown"),
      not_stale: i18n.t("common.notStale"),
    };
    const counts = Object.entries(a.report_counts || {}).map(([k, v]) => k + ": " + v).join(" · ");
    const continuityMarkup = a.continuity.map(x =>
      '<article class="item"><b>' + esc(x.scene_title) + '</b><p class="muted">'
      + esc(x.chapter_title) + " · " + esc(x.story_time_anchor || i18n.t("common.timeNotSet"))
      + " · " + esc(x.finding_count) + " " + i18n.t("common.findings")
      + "</p>" + findingCards(x.findings, i18n.t("common.noDeclarationViolations")) + "</article>"
    ).join("");
    const reportsMarkup = a.reports.map(x =>
      '<article class="item"><b>' + esc(x.role_id) + " · " + esc(labels[x.impact] || x.impact)
      + '</b><p class="muted">' + esc(x.report_uid)
      + " · " + esc((x.stale_reasons || []).join(", ") || i18n.t("common.none")) + "</p></article>"
    ).join("");
    $("impactOutput").innerHTML =
      '<div class="item"><b>' + esc(a.affected_scene_count) + " " + i18n.t("common.affectedScenes") + '</b><p class="muted">'
      + i18n.t("common.reports") + ": " + esc(counts)
      + " · " + i18n.t("common.modelNotCalled") + "</p></div>"
      + "<h3>" + i18n.t("common.continuityCheck") + "</h3>" + continuityMarkup
      + "<h3>" + i18n.t("common.savedAgentReports") + "</h3>" + reportsMarkup;
  }

  return { bind, buildContinuityDefinitions, continuityRowMarkup, addContinuityRow, validateContinuityValue, renderContinuityForm, updateContinuityCounts, collectContinuityForm, loadLocationTimeline, loadEventLinks, runImpactAnalysis, refresh: loadLocationTimeline };
}
