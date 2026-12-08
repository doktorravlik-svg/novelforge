// modules/continuity.js — Continuity declarations, validation, timelines, impact.
export function createContinuityFeature({ $, api, state, esc, status, i18n, getDefinitions, setDefinitions, withLock }) {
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

  function continuityRowMarkup(category, item = {}) {
    const def = getDefinitions()[category];
    if (!def) return "";
    return '<div class="continuity-row split" data-continuity-row="' + category + '">' + def.fields.map(([field, label]) =>
      '<div><label>' + esc(label) + '</label><input data-field="' + esc(field) + '" value="' + esc(item[field] || "") + '"></div>'
    ).join("") + '<button type="button" class="secondary danger" data-remove-row>Remove</button></div>';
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

  function updateContinuityCounts() {
    const defs = getDefinitions();
    for (const cat of Object.keys(defs)) {
      const el = $("continuity" + cat.charAt(0).toUpperCase() + cat.slice(1) + "Count");
      if (el) {
        const rows = document.querySelectorAll('[data-continuity-row="' + cat + '"]').length;
        el.textContent = rows;
      }
    }
  }

  function collectContinuityForm() {
    const result = {};
    const defs = getDefinitions();
    for (const [category, def] of Object.entries(defs)) {
      const rows = document.querySelectorAll('[data-continuity-row="' + category + '"]');
      const items = [];
      rows.forEach(row => {
        const item = {};
        row.querySelectorAll("[data-field]").forEach(input => {
          item[input.dataset.field] = input.value;
        });
        items.push(item);
      });
      if (items.length) result[category] = items;
    }
    return result;
  }

  function bind() {
    // Event delegation for continuity rows is handled by app.js
  }

  return { bind, buildContinuityDefinitions, continuityRowMarkup, addContinuityRow, validateContinuityValue, renderContinuityForm, updateContinuityCounts, collectContinuityForm };
}
