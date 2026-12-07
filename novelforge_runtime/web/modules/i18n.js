// i18n module: loads locale JSON and provides t(key, params) + pluralization.
// Auto-discovers available locales from /api/locales; no hard-coded list.
export function createI18n(deps) {
  const { $, state } = deps;
  const locales = new Map();
  let currentLang = "ru";
  let availableLocales = [];

  async function loadLocale(lang) {
    if (locales.has(lang)) return locales.get(lang);
    try {
      const resp = await fetch("/locales/" + lang + ".json", { headers: { Accept: "application/json" } });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      locales.set(lang, data);
      return data;
    } catch (e) {
      console.warn("[i18n] failed to load " + lang + ": " + e.message);
      return null;
    }
  }

  function getNested(obj, path) {
    return path.split(".").reduce((o, k) => (o && o[k] !== undefined ? o[k] : undefined), obj);
  }

  function formatPlural(template, count) {
    if (!template) return String(count);
    try {
      const pr = new Intl.PluralRules(currentLang, { type: "cardinal" });
      const category = pr.select(count);
      // ICU template: {count, plural, one {# version} few {# versions} many {# versions} other {# versions}}
      const outerMatch = template.match(/\{count,\s*plural\s*,\s*([\s\S]*?)\s*\}/);
      if (!outerMatch) return template.replace("{count}", count.toLocaleString());
      const inner = outerMatch[1];
      // Parse category {text} pairs
      const clauseRegex = /(\w+)\s*\{([^{}]*)\}/g;
      const forms = {};
      let clauseMatch;
      while ((clauseMatch = clauseRegex.exec(inner)) !== null) {
        forms[clauseMatch[1]] = clauseMatch[2];
      }
      const text = forms[category] !== undefined ? forms[category] : (forms.other !== undefined ? forms.other : "");
      let result = template;
      result = result.replace(outerMatch[0], text.replace("#", count.toLocaleString()));
      return result;
    } catch (e) {
      return template.replace("{count}", count.toLocaleString());
    }
  }

  function t(key, params) {
    const dict = locales.get(currentLang) || locales.get("en");
    if (!dict) return key;
    let val = getNested(dict, key);
    if (val === undefined && locales.has("en")) val = getNested(locales.get("en"), key);
    if (val === undefined) return key;
    if (typeof val !== "string") return key;
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        val = val.replace(new RegExp("\\{" + k + "\\}", "g"), String(v));
      }
    }
    // handle plural templates
    if (/\{count,\s*plural\b/.test(val)) {
      const count = params?.count ?? 0;
      return formatPlural(val, count);
    }
    return val;
  }

  async function setLang(lang) {
    if (!locales.has(lang)) {
      const loaded = await loadLocale(lang);
      if (!loaded) return false;
    }
    currentLang = lang;
    document.documentElement.lang = lang;
    try { localStorage.setItem("nf_lang", lang); } catch (e) {}
    return true;
  }

  function getLang() { return currentLang; }

  async function discoverLocales() {
    try {
      const resp = await fetch("/api/locales", { headers: { Accept: "application/json" } });
      const data = await resp.json();
      if (data.ok && Array.isArray(data.locales) && data.locales.length) {
        availableLocales = data.locales;
      }
    } catch (e) {
      console.warn("[i18n] fallback locales:", e.message);
    }
    if (!availableLocales.length) {
      availableLocales = [{ code: "ru", label: "Русский" }, { code: "en", label: "English" }];
    }
    return availableLocales;
  }

  function getAvailableCodes() {
    return new Set(availableLocales.map(l => l.code));
  }

  async function init() {
    await discoverLocales();
    const codes = getAvailableCodes();
    const saved = localStorage.getItem("nf_lang");
    if (saved && codes.has(saved)) currentLang = saved;
    else if (navigator.language.startsWith("ru") && codes.has("ru")) currentLang = "ru";
    else if (codes.has("en")) currentLang = "en";
    else currentLang = availableLocales[0]?.code || "ru";

    await loadLocale(currentLang);
    await loadLocale("en");
    document.documentElement.lang = currentLang;

    // Populate #langSelect
    const select = $("langSelect");
    if (select) {
      select.innerHTML = availableLocales.map(l =>
        '<option value="' + l.code + '"' + (l.code === currentLang ? ' selected' : '') + '>' + l.label + '</option>'
      ).join("");
      select.value = currentLang;
    }
    applyStatic();
    return true;
  }

  // Apply translations to static DOM nodes with data-i18n attribute
  function applyStatic() {
    document.querySelectorAll("[data-i18n]").forEach(el => {
      const key = el.getAttribute("data-i18n");
      const val = t(key);
      if (val !== key) {
        const attr = el.getAttribute("data-i18n-attr");
        if (attr) {
          el.setAttribute(attr, val);
        } else if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") {
          el.setAttribute("placeholder", val);
        } else {
          el.textContent = val;
        }
      }
    });
    // Update title attributes with data-i18n-title
    document.querySelectorAll("[data-i18n-title]").forEach(el => {
      const key = el.getAttribute("data-i18n-title");
      const val = t(key);
      if (val !== key) el.title = val;
    });
  }

  // Update dynamic content (e.g., after lang switch)
  function refresh() {
    applyStatic();
  }

  return { init, t, setLang, getLang, loadLocale, refresh, applyStatic, getAvailableCodes };
}