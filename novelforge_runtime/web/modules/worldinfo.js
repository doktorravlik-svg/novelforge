// SillyTavern World Info (Lorebook) feature module (Phase 6 slice 5). The
// browser reads a lorebook .json locally, asks the server for a read-only
// structure preview, and only writes after an explicit author confirmation
// with a reason. Export downloads the stored lorebook back in ST shape.
// World Info is an exchange layer below Canon: importing never touches Canon,
// and unknown ST fields are preserved server-side and reported in the preview.
const MAX_LOREBOOK_FILE_BYTES = 2 * 1024 * 1024;

export function createWorldInfoFeature(deps) {
  const { $, api, state, status, notify, withButtonBusy,
    captureNavigationContext, isNavigationContextCurrent,
    askConfirm } = deps;

  const t = (key, fb, vars) => {
    const v = window.NF_I18N?.t(key, vars);
    return typeof v === "string" && v && v !== key ? v : fb;
  };

  let pending = null; // { lorebookText, sourceName, stateVersion }

  async function readSelectedFile() {
    const input = $("worldInfoFile");
    const file = input?.files?.[0] || null;
    if (!file) throw new Error(t("navigator.worldinfo.selectFileFirst", "Select a lorebook .json file first"));
    if (file.size > MAX_LOREBOOK_FILE_BYTES) {
      throw new Error(t("navigator.worldinfo.fileTooLarge", "File exceeds the 2 MiB lorebook limit"));
    }
    const text = await file.text();
    if (!text.trim()) throw new Error(t("navigator.worldinfo.fileEmpty", "The selected file is empty"));
    try {
      JSON.parse(text);
    } catch {
      throw new Error(t("navigator.worldinfo.fileNotJson", "The selected file is not valid JSON"));
    }
    return { lorebookText: text, sourceName: file.name || "" };
  }

  function renderPreview(preview) {
    const out = $("worldInfoPreviewOutput");
    if (!out) return;
    out.replaceChildren();
    const entries = Array.isArray(preview?.entries) ? preview.entries : [];
    const heading = document.createElement("div");
    heading.className = "muted";
    heading.textContent = t("navigator.worldinfo.previewSummary",
      "{name} · {count} entries · {chars} characters", {
        name: preview?.name || "",
        count: Number(preview?.entry_count || entries.length),
        chars: Number(preview?.total_content_chars || 0),
      });
    out.appendChild(heading);
    for (const entry of entries) {
      const row = document.createElement("div");
      row.className = "import-part";
      const title = document.createElement("b");
      title.textContent = entry.comment || ("uid " + entry.uid);
      row.appendChild(title);
      const meta = document.createElement("span");
      meta.className = "muted";
      const keys = Array.isArray(entry.keys) ? entry.keys.join(", ") : "";
      meta.textContent = " · " + Number(entry.content_chars || 0)
        + (keys ? " · " + keys : "")
        + (entry.constant ? " · " + t("navigator.worldinfo.entryConstant", "constant") : "")
        + (entry.disable ? " · " + t("navigator.worldinfo.entryDisabled", "disabled") : "");
      row.appendChild(meta);
      const notes = [];
      if (Array.isArray(entry.unknown_fields) && entry.unknown_fields.length) {
        notes.push(t("navigator.worldinfo.entryUnknownFields",
          "preserved unknown fields: {fields}", { fields: entry.unknown_fields.join(", ") }));
      }
      if (Array.isArray(entry.ignored_fields) && entry.ignored_fields.length) {
        notes.push(t("navigator.worldinfo.entryIgnoredFields",
          "not interpreted here: {fields}", { fields: entry.ignored_fields.join(", ") }));
      }
      for (const note of notes) {
        const line = document.createElement("div");
        line.className = "muted import-part-first";
        line.textContent = note;
        row.appendChild(line);
      }
      out.appendChild(row);
    }
    const warnings = Array.isArray(preview?.warnings) ? preview.warnings : [];
    for (const warning of warnings) {
      const line = document.createElement("div");
      line.className = "muted import-part-first";
      line.textContent = warning;
      out.appendChild(line);
    }
    if (Array.isArray(preview?.unknown_top_level_fields) && preview.unknown_top_level_fields.length) {
      const line = document.createElement("div");
      line.className = "muted import-part-first";
      line.textContent = t("navigator.worldinfo.topLevelUnknownFields",
        "preserved top-level fields: {fields}",
        { fields: preview.unknown_top_level_fields.join(", ") });
      out.appendChild(line);
    }
  }

  async function previewWorldInfo() {
    if (!state.branch) {
      notify(t("navigator.worldinfo.selectBranchFirst", "Select a branch first"), true);
      return;
    }
    const context = captureNavigationContext(state);
    const { lorebookText, sourceName } = await readSelectedFile();
    let lorebook;
    try {
      lorebook = JSON.parse(lorebookText);
    } catch {
      throw new Error(t("navigator.worldinfo.fileNotJson", "The selected file is not valid JSON"));
    }
    const result = await api("/api/world-info", {
      branch_uid: state.branch, action: "preview",
      lorebook, source_name: sourceName,
    });
    if (!isNavigationContextCurrent(state, context)) return;
    pending = { lorebookText, sourceName, stateVersion: result.state_version };
    renderPreview(result.preview);
    const confirmBtn = $("worldInfoConfirm");
    if (confirmBtn) confirmBtn.disabled = false;
    status("worldInfoStatus", t("navigator.worldinfo.previewReady", "Preview ready — nothing written yet"));
  }

  async function confirmWorldInfo() {
    if (!state.branch) {
      notify(t("navigator.worldinfo.selectBranchFirst", "Select a branch first"), true);
      return;
    }
    if (!pending) {
      notify(t("navigator.worldinfo.previewFirst", "Run a preview before confirming"), true);
      return;
    }
    const context = captureNavigationContext(state);
    const reasonInput = $("worldInfoReason");
    const reason = (reasonInput?.value || "").trim()
      || t("navigator.worldinfo.defaultReason", "World Info import");
    const preview = $("worldInfoPreviewOutput");
    const confirmed = await askConfirm({
      title: t("navigator.worldinfo.confirmTitle", "Import lorebook?"),
      message: t("navigator.worldinfo.confirmMessage",
        "Store the previewed lorebook in project metadata? It sits below Canon and never overrides it."),
      confirmText: t("navigator.worldinfo.confirm", "Import lorebook"),
    });
    if (!confirmed) return;
    if (!isNavigationContextCurrent(state, context)) return;
    let lorebook;
    try {
      lorebook = JSON.parse(pending.lorebookText);
    } catch {
      throw new Error(t("navigator.worldinfo.fileNotJson", "The selected file is not valid JSON"));
    }
    const result = await api("/api/world-info", {
      branch_uid: state.branch, action: "confirm",
      lorebook, source_name: pending.sourceName,
      expected_version: pending.stateVersion, reason,
    });
    if (!isNavigationContextCurrent(state, context)) return;
    pending = null;
    const confirmBtn = $("worldInfoConfirm");
    if (confirmBtn) confirmBtn.disabled = true;
    if (preview) preview.replaceChildren();
    const count = Number(result.world_info?.entries?.length || 0);
    const done = t("navigator.worldinfo.done", "Stored lorebook with {count} entries", { count });
    status("worldInfoStatus", done);
    notify(done);
  }

  async function exportWorldInfo() {
    if (!state.branch) {
      notify(t("navigator.worldinfo.selectBranchFirst", "Select a branch first"), true);
      return;
    }
    const context = captureNavigationContext(state);
    const payload = await api("/api/world-info", {
      branch_uid: state.branch, action: "export",
    });
    if (!isNavigationContextCurrent(state, context)) return;
    const blob = new Blob([JSON.stringify(payload.entries ? payload : (payload.world_info || payload), null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "novelforge-lorebook.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status("worldInfoStatus", t("navigator.worldinfo.exportDone", "Lorebook exported"));
  }

  async function runPreview() {
    try { await previewWorldInfo(); } catch (e) { status("worldInfoStatus", e.message, true); notify(e.message, true); }
  }
  async function runConfirm() {
    try { await confirmWorldInfo(); } catch (e) { status("worldInfoStatus", e.message, true); notify(e.message, true); }
  }
  async function runExport() {
    try { await exportWorldInfo(); } catch (e) { status("worldInfoStatus", e.message, true); notify(e.message, true); }
  }

  function bind() {
    const previewBtn = $("worldInfoPreview");
    const confirmBtn = $("worldInfoConfirm");
    const exportBtn = $("worldInfoExport");
    if (previewBtn) {
      previewBtn.addEventListener("click", () => {
        if (typeof withButtonBusy === "function") withButtonBusy("worldInfoPreview", runPreview);
        else runPreview();
      });
    }
    if (confirmBtn) {
      confirmBtn.addEventListener("click", () => {
        if (typeof withButtonBusy === "function") withButtonBusy("worldInfoConfirm", runConfirm);
        else runConfirm();
      });
    }
    if (exportBtn) {
      exportBtn.addEventListener("click", () => {
        if (typeof withButtonBusy === "function") withButtonBusy("worldInfoExport", runExport);
        else runExport();
      });
    }
    const fileInput = $("worldInfoFile");
    if (fileInput) {
      fileInput.addEventListener("change", () => {
        pending = null;
        const btn = $("worldInfoConfirm");
        if (btn) btn.disabled = true;
      });
    }
  }

  function refresh() {
    // Options are read live from the form at click time; nothing is cached.
    // Kept for the standardized feature-module alias contract.
  }

  return { bind, refresh, previewWorldInfo, confirmWorldInfo, exportWorldInfo };
}
