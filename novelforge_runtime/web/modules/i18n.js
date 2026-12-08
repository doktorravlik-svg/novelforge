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
      const start = template.indexOf("{count,");
      if (start < 0) return template.replace("{count}", count.toLocaleString());
      let depth = 0, end = -1;
      for (let i = start; i < template.length; i++) {
        const ch = template[i];
        if (ch === "{") depth++;
        else if (ch === "}") { depth--; if (depth === 0) { end = i; break; } }
      }
      if (end < 0) return template.replace("{count}", count.toLocaleString());
      const inner = template.slice(start + 1, end);
      const pidx = inner.indexOf("plural");
      const body = inner.slice(inner.indexOf(",", pidx) + 1);
      const forms = {};
      const clauseRegex = /(\w+)\s*\{([^{}]*)\}/g;
      let m;
      while ((m = clauseRegex.exec(body)) !== null) forms[m[1]] = m[2];
      const category = new Intl.PluralRules(currentLang, { type: "cardinal" }).select(count);
      const text = forms[category] !== undefined ? forms[category] : (forms.other !== undefined ? forms.other : "");
      return template.slice(0, start) + text.replace(/#/g, count.toLocaleString()) + template.slice(end + 1);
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

  function formatLocaleLabel(code, rawLabel) {
    if (rawLabel && rawLabel.toLowerCase() !== code.toLowerCase()) return rawLabel;
    try {
      const dn = new Intl.DisplayNames([code], { type: "language" });
      const name = dn.of(code);
      return name ? name.charAt(0).toUpperCase() + name.slice(1) : code.toUpperCase();
    } catch {
      return code.toUpperCase();
    }
  }

  async function discoverLocales() {
    const map = new Map();

    const select = $("langSelect");
    if (select) {
      [...select.options].forEach(opt => {
        if (opt.value) map.set(opt.value, { code: opt.value, label: opt.textContent.trim() || formatLocaleLabel(opt.value) });
      });
    }

    try {
      const resp = await fetch("/api/locales", { headers: { Accept: "application/json" } });
      const data = await resp.json();
      if (data.ok && Array.isArray(data.locales)) {
        for (const l of data.locales) {
          const code = typeof l === "string" ? l : l.code;
          const label = typeof l === "string" ? formatLocaleLabel(code) : formatLocaleLabel(code, l.label);
          if (code) map.set(code, { code, label });
        }
      }
    } catch (e) {
      console.warn("[i18n] /api/locales unavailable, using HTML/fallback:", e.message);
    }

    if (!map.size) {
      map.set("ru", { code: "ru", label: "Русский" });
      map.set("uk", { code: "uk", label: "Українська" });
      map.set("en", { code: "en", label: "English" });
    }

    availableLocales = [...map.values()];
    return availableLocales;
  }

  function getAvailableCodes() {
    return new Set(availableLocales.map(l => l.code));
  }

  async function init() {
    await discoverLocales();
    const codes = getAvailableCodes();
    const saved = localStorage.getItem("nf_lang");
    const browserLang = (navigator.language || "").split("-")[0].toLowerCase();
    if (saved && codes.has(saved)) currentLang = saved;
    else if (codes.has(browserLang)) currentLang = browserLang;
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