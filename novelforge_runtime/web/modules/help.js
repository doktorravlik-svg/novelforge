// modules/help.js — built-in user help («?» button in the header).
//
// A single native <dialog> (#helpDialog in index.html) with grouped
// <details name="helpSections"> accordions. All copy lives in the UI
// dictionaries under `help.*` (EN/RU authored; other dictionaries carry
// EN stubs by the established pattern) and is rendered exclusively via
// textContent — no markup from dictionaries is ever parsed as HTML.
// Opening/closing follows the shared dialog rules: showModal(),
// closedby="any" for light-dismiss where supported, Escape, backdrop
// click, and focus return to the opener. The shortcuts section links to
// the modern-layer hotkeys dialog (#nfShortcutsBtn) instead of
// duplicating its table.

const SECTION_IDS = [
  "overview",
  "manuscript",
  "editor",
  "views",
  "checks",
  "lore",
  "generation",
  "project",
  "shortcuts",
  "remaining",
];

export function createHelpFeature(deps) {
  const { $ } = deps;

  const t = (key, fallback, params) => {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  let returnFocus = null;
  let rendered = false;

  // Explicit literal keys (not prefix concatenation): the i18n coverage
  // test extracts t("…") literals from every module, so each section
  // key must appear verbatim to be verified against the dictionaries.
  function sectionCopy(id) {
    switch (id) {
      case "overview":
        return { title: t("help.sections.overview.title", "Overview"), body: t("help.sections.overview.body", "") };
      case "manuscript":
        return { title: t("help.sections.manuscript.title", "Manuscript"), body: t("help.sections.manuscript.body", "") };
      case "editor":
        return { title: t("help.sections.editor.title", "Editor"), body: t("help.sections.editor.body", "") };
      case "views":
        return { title: t("help.sections.views.title", "Views"), body: t("help.sections.views.body", "") };
      case "checks":
        return { title: t("help.sections.checks.title", "Checks"), body: t("help.sections.checks.body", "") };
      case "lore":
        return { title: t("help.sections.lore.title", "Lore"), body: t("help.sections.lore.body", "") };
      case "generation":
        return { title: t("help.sections.generation.title", "Generation"), body: t("help.sections.generation.body", "") };
      case "project":
        return { title: t("help.sections.project.title", "Project"), body: t("help.sections.project.body", "") };
      case "shortcuts":
        return { title: t("help.sections.shortcuts.title", "Keyboard shortcuts"), body: t("help.sections.shortcuts.body", "") };
      case "remaining":
        return { title: t("help.sections.remaining.title", "What is not there yet"), body: t("help.sections.remaining.body", "") };
      default:
        return { title: id, body: "" };
    }
  }

  function renderHelp() {
    const dialog = $("helpDialog");
    if (!dialog) return;
    const body = $("helpBody");
    if (!body) return;
    body.replaceChildren();
    body.append(el("p", "muted help-intro",
      t("help.intro",
        "NovelForge is a candidate-first writing desk: the model drafts, you accept. Nothing reaches the accepted manuscript or Canon without your explicit action.")));
    for (const id of SECTION_IDS) {
      const details = el("details", "advanced-details help-section");
      details.name = "helpSections";
      details.addEventListener("toggle", () => {
        if (!details.open) return;
        body.querySelectorAll("details.help-section[open]").forEach(el => {
          if (el !== details) el.open = false;
        });
      });
      const copy = sectionCopy(id);
      const summary = el("summary", null, copy.title);
      details.append(summary);
      const text = copy.body;
      for (const para of text.split("\n").map((s) => s.trim()).filter(Boolean)) {
        details.append(el("p", null, para));
      }
      if (id === "shortcuts") {
        const openBtn = el("button", "secondary help-shortcuts-btn",
          t("help.openShortcuts", "Open the hotkeys reference"));
        openBtn.type = "button";
        openBtn.addEventListener("click", () => {
          dialog.close();
          const shortcutsBtn = $("nfShortcutsBtn");
          if (shortcutsBtn) shortcutsBtn.click();
        });
        details.append(openBtn);
      }
      body.append(details);
    }
    rendered = true;
  }

  function openHelp() {
    const dialog = $("helpDialog");
    if (!dialog) return;
    returnFocus = document.activeElement;
    if (!rendered) renderHelp();
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    const first = dialog.querySelector("summary");
    if (first && typeof first.focus === "function") first.focus();
  }

  function bind() {
    const dialog = $("helpDialog");
    const btn = $("helpBtn");
    if (btn) {
      btn.addEventListener("click", () => openHelp());
    }
    if (!dialog) return;
    if (!dialog.hasAttribute("closedby")) {
      try { dialog.setAttribute("closedby", "any"); } catch { /* legacy engine */ }
    }
    dialog.addEventListener("click", (event) => {
      // Backdrop click: the dialog itself is the click target.
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", () => {
      const back = returnFocus && returnFocus.isConnected
        && !returnFocus.closest?.("[hidden]")
        ? returnFocus
        : btn;
      if (back && typeof back.focus === "function") back.focus();
    });
    const closeBtn = $("helpClose");
    if (closeBtn) closeBtn.addEventListener("click", () => dialog.close());
  }

  return { bind, openHelp, renderHelp };
}
