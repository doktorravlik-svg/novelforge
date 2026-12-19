// modules/regexpost.js — Phase 7 user regex post-processing rules.
// Rules live ONLY in localStorage; the server applies them linearly
// before Candidate persistence. Invalid patterns are a visible error and
// disabled (never silently skipped); no eval / new Function.
const PREF_KEY = "nf_generation_regex_rules";
const MAX_RULES = 50;
const MAX_PATTERN_CHARS = 2000;
const ALLOWED_FLAGS = new Set(["g", "i", "m", "s", "u"]);

export function validateRegexRule(rule) {
  const pattern = String(rule?.pattern ?? "");
  const flags = String(rule?.flags ?? "");
  if (!pattern) return "empty pattern";
  if (pattern.length > MAX_PATTERN_CHARS) return "pattern too long";
  for (const ch of flags) {
    if (!ALLOWED_FLAGS.has(ch)) return "unsupported flag: " + ch;
  }
  try {
    new RegExp(pattern, flags.includes("g") ? flags : flags + "g");
  } catch (e) {
    return e.message;
  }
  return null;
}

export function loadRegexRules(storage = null) {
  try {
    const raw = (storage || localStorage).getItem(PREF_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) return [];
    return parsed.slice(0, MAX_RULES).map(rule => ({
      pattern: typeof rule?.pattern === "string" ? rule.pattern : "",
      replacement: typeof rule?.replacement === "string" ? rule.replacement : "",
      flags: typeof rule?.flags === "string" ? rule.flags : "g",
      enabled: rule?.enabled !== false,
    }));
  } catch {
    return [];
  }
}

export function saveRegexRules(rules, storage = null) {
  try {
    (storage || localStorage).setItem(PREF_KEY, JSON.stringify((rules || []).slice(0, MAX_RULES)));
  } catch { /* storage unavailable */ }
}

export function enabledValidRules(rules) {
  const valid = [];
  const errors = [];
  (rules || []).forEach((rule, index) => {
    if (!rule || rule.enabled === false) return;
    const error = validateRegexRule(rule);
    if (error) errors.push({ index, error, rule });
    else valid.push({ ...rule, enabled: true });
  });
  return { valid, errors };
}

export function createRegexPostFeature(deps) {
  const { $, status } = deps;
  let rules = loadRegexRules();

  function t(key, vars) {
    const value = window.NF_I18N?.t(key, vars);
    return typeof value === "string" && value && value !== key ? value : "";
  }
  function persist() { saveRegexRules(rules); }

  function renderErrors() {
    const box = $("regexPostErrors");
    if (!box) return;
    box.replaceChildren();
    const { errors } = enabledValidRules(rules);
    for (const entry of errors) {
      const item = document.createElement("div");
      item.className = "regex-rule-error";
      const heading = document.createElement("b");
      heading.textContent = t("editor.regexPost.errorsTitle") || "Invalid regex rule (disabled)";
      const detail = document.createElement("span");
      detail.className = "muted";
      detail.textContent = " #" + (entry.index + 1) + " · " + entry.error;
      item.append(heading, detail);
      box.append(item);
    }
  }

  function field(index, labelKey, fallback, value, keyName) {
    const wrap = document.createElement("div");
    wrap.className = "grow";
    const label = document.createElement("label");
    label.textContent = t(labelKey) || fallback;
    const input = document.createElement("input");
    input.type = "text";
    input.value = value;
    input.spellcheck = false;
    input.autocomplete = "off";
    input.addEventListener("input", () => {
      rules[index] = { ...rules[index], [keyName]: input.value };
      persist(); renderErrors();
    });
    wrap.append(label, input);
    return wrap;
  }

  function render() {
    const list = $("regexPostRules");
    if (!list) return;
    list.replaceChildren();
    if (!rules.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = t("editor.regexPost.noRules") || "No generation regex rules configured.";
      list.append(empty);
    }
    rules.forEach((rule, index) => {
      const row = document.createElement("div");
      row.className = "regex-rule-row";
      const enabled = document.createElement("label");
      enabled.className = "check-row";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = rule.enabled !== false;
      checkbox.addEventListener("change", () => {
        rules[index] = { ...rules[index], enabled: checkbox.checked };
        persist(); render();
      });
      const enabledText = document.createElement("span");
      enabledText.textContent = t("editor.regexPost.enabled") || "Enabled";
      enabled.append(checkbox, enabledText);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary danger";
      remove.textContent = t("editor.regexPost.remove") || "Remove rule";
      remove.addEventListener("click", () => {
        rules.splice(index, 1);
        persist(); render();
      });
      row.append(
        enabled,
        field(index, "editor.regexPost.pattern", "Pattern", rule.pattern, "pattern"),
        field(index, "editor.regexPost.replacement", "Replacement", rule.replacement, "replacement"),
        field(index, "editor.regexPost.flags", "Flags", rule.flags, "flags"),
        remove,
      );
      list.append(row);
    });
    renderErrors();
  }

  function addRule() {
    if (rules.length >= MAX_RULES) return;
    rules.push({ pattern: "", replacement: "", flags: "g", enabled: true });
    persist(); render();
  }

  function getRulesForGenerate() {
    const { valid, errors } = enabledValidRules(rules);
    if (errors.length) {
      status?.("genStatus", (t("editor.regexPost.errorsTitle") || "Invalid regex rule (disabled)") + ": #" + (errors[0].index + 1) + " " + errors[0].error, true);
      return null;
    }
    return valid;
  }

  function bind() {
    $("regexPostAdd")?.addEventListener("click", addRule);
    render();
  }

  return { bind, render, addRule, getRulesForGenerate, _test: { loadRegexRules, validateRegexRule } };
}

export const REGEX_POST_PREF_KEY = PREF_KEY;

