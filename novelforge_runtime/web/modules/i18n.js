// i18n module: loads locale JSON and provides t(key, params) + pluralization.
export async function createI18n(deps) {
  const { $, state } = deps;
  const locales = { en: null, ru: null };
  let currentLang = "ru"; // default for Russian prose project

  async function loadLocale(lang) {
    if (locales[lang]) return locales[lang];
    try {
      const resp = await fetch("/locales/" + lang + ".json", { headers: { Accept: "application/json" } });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      locales[lang] = await resp.json();
      return locales[lang];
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
      // ICU-like template: {count, plural, one {# word} few {# words} other {# words}}
      const match = template.match(/\{count,\s*plural\s*,\s*([^}]+)\}/);
      if (match) {
        const clauses = match[1].trim().split(/\s+/);
        let result = template;
        for (const clause of clauses) {
          const [cat, ...rest] = clause.split(/\s+/, 2);
          if (cat === category || cat === "other") {
            const text = rest.join(" ").replace(/[{}]/g, "").replace("#", count.toLocaleString());
            result = result.replace(match[0], text);
            break;
          }
        }
        return result;
      }
      return template.replace("{count}", count.toLocaleString());
    } catch (e) {
      return template.replace("{count}", count.toLocaleString());
    }
  }

  function t(key, params) {
    const dict = locales[currentLang] || locales.en || {};
    let val = getNested(dict, key);
    if (val === undefined && locales.en) val = getNested(locales.en, key);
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
    if (!locales[lang]) {
      const loaded = await loadLocale(lang);
      if (!loaded) return false;
    }
    currentLang = lang;
    document.documentElement.lang = lang;
    try { localStorage.setItem("nf_lang", lang); } catch (e) {}
    return true;
  }

  function getLang() { return currentLang; }

  async function init() {
    const saved = localStorage.getItem("nf_lang");
    if (saved && locales[saved]) currentLang = saved;
    else if (navigator.language.startsWith("ru")) currentLang = "ru";
    else currentLang = "en";
    await loadLocale(currentLang);
    await loadLocale("en"); // fallback
    document.documentElement.lang = currentLang;
    return true;
  }

  // Apply translations to static DOM nodes with data-i18n attribute
  function applyStatic() {
    document.querySelectorAll("[data-i18n]").forEach(el => {
      const key = el.getAttribute("data-i18n");
      const val = t(key);
      if (val !== key) {
        if (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT") {
          const attr = el.getAttribute("data-i18n-attr") || "placeholder";
          el.setAttribute(attr, val);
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

  return { init, t, setLang, getLang, loadLocale, refresh, applyStatic };
}