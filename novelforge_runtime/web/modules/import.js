// Manuscript Import feature module (Phase 6 slice 4). The browser reads a
// .md/.txt file locally, asks the server for a read-only structure preview,
// and only writes after an explicit author confirmation with a reason.
// Every imported part becomes a new Freeform document (Candidate, [Import]);
// the Book/Chapter/Scene hierarchy is never touched.
const MAX_IMPORT_FILE_BYTES = 2 * 1024 * 1024;

export function createImportFeature(deps) {
  const { $, api, state, status, notify, withButtonBusy,
    captureNavigationContext, isNavigationContextCurrent,
    askConfirm, loadDocuments } = deps;

  const t = (key, fb, vars) => {
    const v = window.NF_I18N?.t(key, vars);
    return typeof v === "string" && v && v !== key ? v : fb;
  };

  let pending = null; // { text, sourceName, mode, stateVersion }

  function collectMode() {
    return $("importMode")?.value || "headings";
  }

  async function readSelectedFile() {
    const input = $("importFile");
    const file = input?.files?.[0] || null;
    if (!file) throw new Error(t("navigator.import.selectFileFirst", "Select a .md or .txt file first"));
    if (file.size > MAX_IMPORT_FILE_BYTES) {
      throw new Error(t("navigator.import.fileTooLarge", "File exceeds the 2 MiB import limit"));
    }
    const text = await file.text();
    if (!text.trim()) throw new Error(t("navigator.import.fileEmpty", "The selected file is empty"));
    return { text, sourceName: file.name || "" };
  }

  function renderPreview(preview) {
    const out = $("importPreviewOutput");
    if (!out) return;
    out.replaceChildren();
    const parts = Array.isArray(preview?.parts) ? preview.parts : [];
    const heading = document.createElement("div");
    heading.className = "muted";
    heading.textContent = t("navigator.import.previewSummary",
      "{count} part(s) · {chars} characters", {
        count: Number(preview?.part_count || parts.length),
        chars: Number(preview?.total_chars || 0),
      });
    out.appendChild(heading);
    for (const part of parts) {
      const row = document.createElement("div");
      row.className = "import-part";
      const title = document.createElement("b");
      title.textContent = part.title
        || t("navigator.import.untitledPart", "Untitled part");
      const meta = document.createElement("span");
      meta.className = "muted";
      meta.textContent = " · " + Number(part.chars || 0);
      row.appendChild(title);
      row.appendChild(meta);
      if (part.first_line) {
        const first = document.createElement("div");
        first.className = "muted import-part-first";
        first.textContent = part.first_line;
        row.appendChild(first);
      }
      out.appendChild(row);
    }
  }

  async function previewImport() {
    if (!state.branch) {
      notify(t("navigator.import.selectBranchFirst", "Select a branch first"), true);
      return;
    }
    const context = captureNavigationContext(state);
    const { text, sourceName } = await readSelectedFile();
    const mode = collectMode();
    const result = await api("/api/import", {
      branch_uid: state.branch, action: "preview", mode,
      text, source_name: sourceName,
    });
    if (!isNavigationContextCurrent(state, context)) return;
    pending = { text, sourceName, mode, stateVersion: result.state_version };
    renderPreview(result.preview);
    const confirmBtn = $("importConfirm");
    if (confirmBtn) confirmBtn.disabled = false;
    status("importStatus", t("navigator.import.previewReady", "Preview ready — nothing written yet"));
  }

  async function confirmImport() {
    if (!state.branch) {
      notify(t("navigator.import.selectBranchFirst", "Select a branch first"), true);
      return;
    }
    if (!pending) {
      notify(t("navigator.import.previewFirst", "Run a preview before confirming"), true);
      return;
    }
    const context = captureNavigationContext(state);
    const reasonInput = $("importReason");
    const reason = (reasonInput?.value || "").trim()
      || t("navigator.import.defaultReason", "Manuscript import");
    const preview = $("importPreviewOutput");
    const confirmed = await askConfirm({
      title: t("navigator.import.confirmTitle", "Import manuscript?"),
      message: t("navigator.import.confirmMessage",
        "Create new Freeform documents from the previewed file? Nothing is accepted automatically."),
      confirmText: t("navigator.import.confirm", "Import"),
    });
    if (!confirmed) return;
    if (!isNavigationContextCurrent(state, context)) return;
    const result = await api("/api/import", {
      branch_uid: state.branch, action: "confirm", mode: pending.mode,
      text: pending.text, source_name: pending.sourceName,
      expected_version: pending.stateVersion, reason,
    });
    if (!isNavigationContextCurrent(state, context)) return;
    pending = null;
    const confirmBtn = $("importConfirm");
    if (confirmBtn) confirmBtn.disabled = true;
    if (preview) preview.replaceChildren();
    if (typeof loadDocuments === "function") await loadDocuments();
    const count = Number(result.import?.drafts?.length || 0);
    const done = t("navigator.import.done", "Imported {count} part(s)", { count });
    status("importStatus", done);
    notify(done);
  }

  async function runPreview() {
    try { await previewImport(); } catch (e) { status("importStatus", e.message, true); notify(e.message, true); }
  }

  async function runConfirm() {
    try { await confirmImport(); } catch (e) { status("importStatus", e.message, true); notify(e.message, true); }
  }

  function bind() {
    const previewBtn = $("importPreview");
    const confirmBtn = $("importConfirm");
    if (previewBtn) {
      previewBtn.addEventListener("click", () => {
        if (typeof withButtonBusy === "function") withButtonBusy("importPreview", runPreview);
        else runPreview();
      });
    }
    if (confirmBtn) {
      confirmBtn.addEventListener("click", () => {
        if (typeof withButtonBusy === "function") withButtonBusy("importConfirm", runConfirm);
        else runConfirm();
      });
    }
    const fileInput = $("importFile");
    if (fileInput) {
      fileInput.addEventListener("change", () => {
        pending = null;
        const btn = $("importConfirm");
        if (btn) btn.disabled = true;
      });
    }
  }

  function refresh() {
    // Options are read live from the form at click time; nothing is cached.
    // Kept for the standardized feature-module alias contract.
  }

  return { bind, refresh, previewImport, confirmImport };
}

