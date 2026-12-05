// Early resource-load diagnostics. This classic script runs before ES modules.
(function () {
  "use strict";
  function reportAssetFailure(event) {
    const target = event && event.target;
    if (!target || target === window) return;
    const source = String(target.src || target.href || "");
    if (!source) return;
    const filename = source.split(/[?#]/, 1)[0].split("/").pop().slice(0, 80);
    try {
      fetch("/api/diagnostics/ui", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_type: "asset_load_error",
          error_type: "AssetLoadError",
          source: filename
        }),
        keepalive: true
      }).catch(function () {});
    } catch (_error) {
      // Diagnostics must never block the UI.
    }
  }
  window.addEventListener("error", reportAssetFailure, true);
})();
