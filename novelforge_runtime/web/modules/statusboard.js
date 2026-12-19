// modules/statusboard.js — connection health, provider probe, runtime profiles, workspace status bar.
export function createStatusBoardFeature({ $, api, state, esc, status, saveUIPrefs }) {

  function getRuntimeProfileOverride() {
    return state.runtimeProfiles?.[state.runtimeProfile] || null;
  }

  function renderRuntimeProfileStatus() {
    const profile = getRuntimeProfileOverride();
    const label = state.runtimeProfile || "unknown";
    if (!profile) {
      $("runtimeProfileStatus").textContent = window.NF_I18N?.t("app.noProfileLoaded") || "No profile loaded; using the Runtime default.";
      return;
    }
    const fields = ["temperature", "top_p", "top_k", "min_p", "max_tokens", "rep_pen"]
      .filter(key => profile[key] !== undefined)
      .map(key => key + " " + profile[key]);
    $("runtimeProfileStatus").textContent = label + " · " + fields.join(" · ");
  }

  function renderProviderBadge(ok, label, chipLabel) {
    const badge = $("providerBadge");
    if (!badge) return;
    badge.className = "provider-badge " + (ok === null ? "provider-unchecked" : ok ? "provider-online" : "provider-offline");
    const el = $("providerBadgeLabel");
    if (el) el.textContent = chipLabel;
    const full = window.NF_I18N?.t("app.status.providerBadgeTitle", { label });
    if (full && full !== "app.status.providerBadgeTitle") badge.title = full;
  }

  function renderConnectionStatus(h) {
    const p = h.provider || h.koboldcpp || { id: "unknown", ok: false };
    const version = p.version_info?.available && p.version_info.version
      ? (window.NF_I18N?.t("app.koboldCppVersion") || " · KoboldCpp v") + p.version_info.version
      : "";
    $("connection").textContent = (window.NF_I18N?.t("status.adapterReady") || "Adapter ready") + " · " + p.id + " " + (p.ok ? (window.NF_I18N?.t("status.connected") || "connected") : (window.NF_I18N?.t("status.offline") || "offline")) + version;
    // #connection is sr-only by design (visible state lives in the badge);
    // toggle tone classes instead of replacing className, which would unhide it.
    $("connection").classList.remove("good", "bad");
    $("connection").classList.add("status", p.ok ? "good" : "bad");
    renderProviderBadge(!!p.ok, p.id, p.ok ? (window.NF_I18N?.t("app.status.providerOnline") || "Provider online") : (window.NF_I18N?.t("app.status.providerOffline") || "Provider offline"));
    $("diagnosticsOutput").textContent = (h.diagnostics?.events || []).slice(-100).map(x => JSON.stringify(x)).join("\n") || (window.NF_I18N?.t("status.noRuntimeRequests") || "No Runtime requests recorded yet.");
  }

  function renderWorkspaceStatus() {
    // Footer reports storage only; inference/provider state lives in the
    // header badge (#providerBadge) + #providerTestStatus, not duplicated here.
    $("workspaceStatus").textContent = window.NF_I18N?.t("app.databaseStatus") || "Database: local SQLite";
  }

  // After a provider/model change: re-validate with /api/health and surface
  // "● <provider> · <model>" in the header badge so the header never shows a
  // stale target after Apply / direct connect.
  async function refreshProviderStatus(info) {
    try {
      const h = await api("/api/health");
      renderConnectionStatus(h);
      const p = h.provider || {};
      const providerId = p.id || info?.provider || "unknown";
      const model = info?.model || p.model || "";
      renderProviderBadge(true, providerId,
        providerId + (model ? " · " + model : ""));
      return true;
    } catch (e) {
      renderProviderBadge(false, "unknown",
        window.NF_I18N?.t("app.status.providerOffline") || "Provider offline");
      return false;
    }
  }

  // Both indicators read the same /api/health payload — fetch it once.
  async function health() {
    try {
      const h = await api("/api/health");
      renderConnectionStatus(h);
      renderWorkspaceStatus(h);
    } catch (e) {
      $("connection").textContent = e.message;
      $("connection").classList.remove("good");
      $("connection").classList.add("status", "bad");
      renderProviderBadge(false, "unknown", window.NF_I18N?.t("app.status.providerOffline") || "Provider offline");
      $("workspaceStatus").textContent = "Database: local SQLite · Runtime status unavailable";
    }
  }

  async function refreshWorkspaceStatus() {
    try {
      const h = await api("/api/health");
      renderWorkspaceStatus(h);
    } catch (e) {
      $("workspaceStatus").textContent = "Database: local SQLite · Runtime status unavailable";
    }
  }

  let profilesRequestSeq = 0;

  async function loadRuntimeProfiles() {
    const select = $("runtimeProfile");
    const requestedProfile = state.runtimeProfile;
    const seq = ++profilesRequestSeq;
    try {
      const result = await api("/api/profiles");
      // A newer load or a manual profile pick wins over this stale response.
      if (seq !== profilesRequestSeq || state.runtimeProfile !== requestedProfile) return;
      const profiles = result.profiles || {};
      state.runtimeProfiles = profiles;
      const names = Object.keys(profiles).sort();
      if (!names.length) {
        select.innerHTML = '<option value="">Runtime default</option>';
        state.runtimeProfile = "";
        renderRuntimeProfileStatus();
        return;
      }
      const preferred = names.includes(state.runtimeProfile) ? state.runtimeProfile : names.includes(result.active) ? result.active : names[0];
      select.innerHTML = names.map(name => '<option value="' + esc(name) + '">' + esc(name) + "</option>").join("");
      state.runtimeProfile = preferred;
      select.value = preferred;
      renderRuntimeProfileStatus();
      saveUIPrefs();
    } catch (error) {
      // A stale failure must not wipe profiles loaded by a newer request.
      if (seq !== profilesRequestSeq) return;
      select.innerHTML = '<option value="">Runtime default</option>';
      state.runtimeProfiles = {};
      state.runtimeProfile = "";
      $("runtimeProfileStatus").textContent = (window.NF_I18N?.t("app.profilesUnavailable") || "Profiles unavailable: ") + error.message;
    }
  }

  let providerTestSeq = 0;

  // Phase 6 slice 11: download a verified project backup (.db) via the
  // thin server endpoint over create_backup. The browser triggers the
  // download; restore stays CLI-only on a closed application (the header
  // carries the restore instruction — no live restore from the UI).
  async function downloadBackup() {
    const button = $("downloadBackup");
    if (button) button.disabled = true;
    try {
      const response = await fetch("/api/backup/download");
      if (!response.ok) throw new Error("HTTP " + response.status);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "novelforge-backup.db";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      status("backupStatus", window.NF_I18N?.t("app.backup.downloaded") || "Backup downloaded");
    } catch (error) {
      status("backupStatus", (window.NF_I18N?.t("app.backup.failed") || "Backup failed") + " · " + error.message, true);
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function testProvider() {
    const button = $("testProvider");
    if (button) button.disabled = true;
    const seq = ++providerTestSeq;
    const requestedProfile = state.runtimeProfile;
    status("providerTestStatus", window.NF_I18N?.t("app.sendingTestRequest") || "Sending a minimal test request…");
    try {
      const result = await api("/api/provider/test", {});
      // A newer test or a manual profile change wins over this stale response.
      if (seq !== providerTestSeq || state.runtimeProfile !== requestedProfile) return;
      const probe = result.provider_test || {};
      const summary = probe.ok
        ? probe.provider + " · " + probe.elapsed_ms + " ms"
        : (probe.error_type || "offline");
      const fullTitle = probe.ok
        ? probe.provider + " · " + probe.elapsed_ms + " ms"
        : ((probe.error_type || "Provider test failed") + " · " + (probe.provider || "unknown"));
      status(
        "providerTestStatus",
        probe.ok
          ? (window.NF_I18N?.t("status.modelResponded") || "Model responded") + " · " + fullTitle
          : (window.NF_I18N?.t("status.modelDidNotReturn") || "Model did not return text") + " · " + fullTitle,
        !probe.ok,
      );
      renderProviderBadge(
        !!probe.ok,
        probe.provider || "unknown",
        probe.ok ? summary : "○ " + summary,
      );
      const badge = $("providerBadge");
      if (badge) badge.title = fullTitle;
    } catch (error) {
      if (seq !== providerTestSeq || state.runtimeProfile !== requestedProfile) return;
      status("providerTestStatus", (window.NF_I18N?.t("status.providerTestFailed") || "Provider test failed") + " · " + error.message, true);
      renderProviderBadge(false, "unknown", window.NF_I18N?.t("app.status.providerOffline") || "Provider offline");
    } finally {
      if (button) button.disabled = false;
    }
  }

  // Phase 6 slice 12: Project menu — compact header menu over the panels
  // that already exist (Compile/Export, Import in the Navigator
  // Manuscript tab; Backup download in header diagnostics). Items only
  // navigate to those surfaces; Find & Replace stays disabled until its
  // phase lands (menu items never lead nowhere).
  function bindProjectMenu() {
    const menu = $("projectMenu");
    if (!menu) return;
    const closeMenu = () => { menu.removeAttribute("open"); };
    const revealPanel = (panelId) => {
      const workspace = $("workspace");
      if (workspace && !workspace.classList.contains("zen-mode")
          && workspace.classList.contains("nav-collapsed")) {
        workspace.classList.remove("nav-collapsed");
      }
      const panel = $(panelId);
      if (panel) {
        panel.scrollIntoView({ block: "nearest" });
        const target = panel.querySelector("button:not([disabled]), input, select, textarea");
        target?.focus?.();
      }
    };
    $("projectMenuExport")?.addEventListener("click", () => { closeMenu(); revealPanel("exportPanel"); });
    $("projectMenuImport")?.addEventListener("click", () => { closeMenu(); revealPanel("importPanel"); });
    $("projectMenuBackup")?.addEventListener("click", () => { void downloadBackup(); closeMenu(); });
  }

  function bind() {
    const testButton = $("testProvider");
    if (testButton) testButton.onclick = () => { testProvider(); };
    const backupButton = $("downloadBackup");
    if (backupButton) backupButton.onclick = () => { void downloadBackup(); };
    bindProjectMenu();
    const profileSelect = $("runtimeProfile");
    if (profileSelect) profileSelect.onchange = () => {
      state.runtimeProfile = profileSelect.value;
      renderRuntimeProfileStatus();
      saveUIPrefs();
    };
  }

  return { bind, health, refreshWorkspaceStatus, loadRuntimeProfiles, testProvider, getRuntimeProfileOverride, renderRuntimeProfileStatus, refreshProviderStatus, refresh: refreshWorkspaceStatus };
}
