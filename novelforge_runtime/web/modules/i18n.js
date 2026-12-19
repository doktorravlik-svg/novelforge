// i18n module: loads locale JSON and provides t(key, params) + pluralization.
// Auto-discovers available locales from /api/locales; no hard-coded list.
// Regional display profiles (regions.json) gate word/character counters and
// provide number formatting per locale; loaded lazily and cached.
export function createI18n(deps) {
  const { $, state } = deps;
  const locales = new Map();
  let regions = null; // regions.json payload, once loaded
  let regionsPromise = null;
  let currentLang = "ru";
  let availableLocales = [];
  let langSeq = 0;

  async function loadRegions() {
    if (regions) return regions;
    if (!regionsPromise) {
      regionsPromise = (async () => {
        try {
          const resp = await fetch("/locales/regions.json", { headers: { Accept: "application/json" } });
          if (!resp.ok) throw new Error("HTTP " + resp.status);
          regions = await resp.json();
        } catch (e) {
          console.warn("[i18n] failed to load regions.json: " + e.message);
          regions = {};
        }
        return regions;
      })();
    }
    return regionsPromise;
  }

  // Region profile for a locale code: exact key ("en-GB"), then the bare
  // language ("ru"), then "en-US" for any "en*" code. Defaults: words shown,
  // characters hidden, system default number format.
  function getRegionProfile(code) {
    const fallback = { wordDisplay: true, characterDisplay: false };
    if (!regions) return fallback;
    const raw = String(code || "").trim();
    const lower = raw.toLowerCase();
    let profile = regions[raw] || regions[lower];
    if (!profile) {
      for (const k of Object.keys(regions)) {
        if (k.toLowerCase() === lower) { profile = regions[k]; break; }
      }
    }
    if (!profile && lower.startsWith("en")) profile = regions["en-US"];
    return profile || fallback;
  }

  function formatNumber(value, code) {
    const profile = getRegionProfile(code);
    try {
      return Number(value).toLocaleString(profile.numberFormat || code || currentLang);
    } catch (e) {
      return Number(value).toLocaleString(code || currentLang);
    }
  }

  // Format a date/timestamp per the region profile's dateFormat template
  // (e.g. "DD.MM.YYYY", "MM/DD/YYYY", "YYYY/MM/DD"). Accepts ISO strings,
  // epoch numbers and Date objects. Empty input yields ""; unparseable input
  // is returned unchanged so raw identifiers/timestamps never look broken.
  //
  // Date-only strings ("2026-12-09", "2026/12/09") are parsed from their
  // components directly: `new Date("2026-12-09")` is UTC midnight, so local
  // getters would shift west-of-Greenwich users to the previous day.
  // Full timestamps keep the standard Date parse (their zone is explicit).
  // Naive space-separated timestamps ("2026-12-09 07:06:00", the SQLite
  // CURRENT_TIMESTAMP shape) are NOT portable: Chrome reads them as local
  // time, older Safari returns Invalid Date. Normalize the space to "T" and
  // parse from components as local time; an absent zone stays local, which
  // matches how such strings are produced (no zone information to honor).
  function formatDate(value, code) {
    if (value === null || value === undefined || value === "") return "";
    // Adapter timestamps (now_ts / SQLite audit columns) are Unix seconds;
    // JavaScript Date expects milliseconds. Also accept millisecond epochs and
    // numeric strings from older API serializers. Zero is an unset sentinel.
    let date = value instanceof Date ? value : null;
    if (!date && typeof value === "number") {
      if (!Number.isFinite(value) || value <= 0) return "";
      date = new Date(value < 1e11 ? value * 1000 : value);
    }
    if (!date && typeof value === "string" && /^\d{10,13}$/.test(value.trim())) {
      const epoch = Number(value.trim());
      if (epoch <= 0) return "";
      date = new Date(epoch < 1e11 ? epoch * 1000 : epoch);
    }
    if (!date && typeof value === "string") {
      const text = value.trim();
      const m = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
      if (m) {
        date = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
      } else {
        const t = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?\s*$/);
        if (t) {
          date = new Date(Number(t[1]), Number(t[2]) - 1, Number(t[3]),
            Number(t[4]), Number(t[5]), Number(t[6] || 0), Number(((t[7] || "") + "00").slice(0, 3)));
        }
      }
    }
    if (!date) date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    const profile = getRegionProfile(code);
    const template = profile.dateFormat;
    if (!template) {
      try {
        return date.toLocaleDateString(profile.numberFormat || code || currentLang);
      } catch (e) {
        return date.toLocaleDateString(code || currentLang);
      }
    }
    const pad = n => String(n).padStart(2, "0");
    return template
      .replace(/YYYY/g, String(date.getFullYear()))
      .replace(/MM/g, pad(date.getMonth() + 1))
      .replace(/DD/g, pad(date.getDate()));
  }

  async function loadLocale(lang) {
    if (!/^[a-z]{2,3}(-[a-z0-9]{2,8})?$/i.test(lang)) return null;
    const code = dictCodeFor(lang);
    if (locales.has(code)) return locales.get(code);
    try {
      const resp = await fetch("/locales/" + encodeURIComponent(code) + ".json", { headers: { Accept: "application/json" } });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      locales.set(code, data);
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
      if (start < 0) return template.replace(/\{count\}/g, formatNumber(count));
      let depth = 0, end = -1;
      for (let i = start; i < template.length; i++) {
        const ch = template[i];
        if (ch === "{") depth++;
        else if (ch === "}") { depth--; if (depth === 0) { end = i; break; } }
      }
      if (end < 0) return template.replace(/\{count\}/g, formatNumber(count));
      const inner = template.slice(start + 1, end);
      const pidx = inner.indexOf("plural");
      const body = inner.slice(inner.indexOf(",", pidx) + 1);
      const forms = {};
      const clauseRegex = /(\w+)\s*\{((?:[^{}]*)|(?:\{[^{}]*\}[^{}]*)*)\}/g;
      let m;
      while ((m = clauseRegex.exec(body)) !== null) forms[m[1]] = m[2];
      const category = new Intl.PluralRules(currentLang, { type: "cardinal" }).select(count);
      // ru/uk templates ship one/few/many without `other`; fractional counts
      // (e.g. 1.5) select `other`, so fall back other -> many before empty.
      const text = forms[category] !== undefined ? forms[category]
        : (forms.other !== undefined ? forms.other
        : (forms.many !== undefined ? forms.many : ""));
      return template.slice(0, start) + text.replace(/#/g, formatNumber(count)) + template.slice(end + 1);
    } catch (e) {
      return template.replace(/\{count\}/g, formatNumber(count));
    }
  }

  // Regional English variants (en-US/en-AU/en-GB/en-CA) share the single
  // "en" dictionary; the full code is kept for region profile + Intl.
  function dictCodeFor(code) {
    const lang = (code || "").toLowerCase();
    return lang.startsWith("en") ? "en" : lang;
  }

  function t(key, params) {
    const dict = locales.get(dictCodeFor(currentLang)) || locales.get("en");
    if (!dict) return key;
    let val = getNested(dict, key);
    if (val === undefined && locales.has("en")) val = getNested(locales.get("en"), key);
    if (val === undefined) return key;
    if (typeof val !== "string") return key;
    // handle plural templates first (before param substitution)
    if (/\{count,\s*plural\b/.test(val)) {
      const count = params?.count ?? 0;
      val = formatPlural(val, count);
    }
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        const escaped = k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        val = val.replace(new RegExp("\\{" + escaped + "\\}", "g"), () => String(v));
      }
    }
    return val;
  }

  async function setLang(lang) {
    if (!/^[a-z]{2,3}(-[a-z0-9]{2,8})?$/i.test(lang)) return false;
    const seq = ++langSeq;
    if (!locales.has(dictCodeFor(lang))) {
      const loaded = await loadLocale(dictCodeFor(lang));
      if (!loaded) return false;
    }
    await loadRegions();
    if (seq !== langSeq) return false;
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
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      if (data.ok && Array.isArray(data.locales)) {
        for (const l of data.locales) {
          const code = typeof l === "string" ? l : l.code;
          const label = typeof l === "string" ? formatLocaleLabel(code) : formatLocaleLabel(code, l.label);
          if (code) map.set(code, { code, label, complete: typeof l === "object" && l !== null ? (l.complete !== false) : true });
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
    let saved = null;
    try { saved = localStorage.getItem("nf_lang"); } catch (e) {}
    const browserLangFull = (navigator.language || "").trim();
    const browserLang = browserLangFull.split("-")[0].toLowerCase();
    if (saved && codes.has(saved)) currentLang = saved;
    else if (browserLangFull && codes.has(browserLangFull)) currentLang = browserLangFull;
    else if (codes.has(browserLang)) currentLang = browserLang;
    else if (codes.has("en")) currentLang = "en";
    else currentLang = availableLocales[0]?.code || "ru";

    await loadLocale(dictCodeFor(currentLang));
    await loadLocale("en");
    await loadRegions();
    document.documentElement.lang = currentLang;

    // Populate #langSelect — stub suffix comes from the server "complete"
    // flag (no client-side locale list to keep in sync).
    const select = $("langSelect");
    if (select) {
      select.innerHTML = availableLocales.map(l => {
        const opt = document.createElement("option");
        opt.value = l.code;
        opt.textContent = l.complete === false ? l.label + " (EN)" : l.label;
        if (l.code === currentLang) opt.selected = true;
        return opt.outerHTML;
      }).join("");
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
        } else if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
          el.setAttribute("placeholder", val);
        } else if (el.tagName !== "SELECT") {
          el.textContent = val;
        }
      }
    });
    // Update title attributes with data-i18n-title
    document.querySelectorAll("[data-i18n-title]").forEach(el => {
      const key = el.getAttribute("data-i18n-title");
      const val = t(key);
      if (val !== key) /** @type {HTMLElement} */ (el).title = val;
    });
  }

  // Update dynamic content (e.g., after lang switch)
  function refresh() {
    applyStatic();
    // Document title follows the UI language (static <title> is English).
    const docTitle = t("app.title");
    document.title = "NovelForge" + (docTitle && docTitle !== "app.title" ? " " + docTitle : " — Authoring Desk");
    // Option labels of #langSelect are language names (not translated from
    // the active dictionary), but stub suffixes must stay accurate.
    const select = $("langSelect");
    if (select) {
      [...select.options].forEach(opt => {
        const entry = availableLocales.find(l => l.code === opt.value);
        if (entry) opt.textContent = entry.label + (entry.complete === false ? " (EN)" : "");
      });
    }
  }

  return { init, t, setLang, getLang, loadLocale, loadRegions, getRegionProfile, formatNumber, formatDate, refresh, applyStatic, getAvailableCodes };
}