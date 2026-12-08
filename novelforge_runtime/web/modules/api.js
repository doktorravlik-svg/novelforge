function sendUiDiagnostic(payload) {
  try {
    fetch("/api/diagnostics/ui", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      keepalive: true
    }).catch(() => {});
  } catch {
    // Diagnostics must never interfere with authoring.
  }
}

function sourceName(value) {
  return String(value || "").split(/[\\/]/).pop().slice(0, 80);
}

if (typeof window !== "undefined") {
  window.addEventListener("error", event => {
    if (!event || typeof event.message !== "string") return;
    sendUiDiagnostic({
      event_type: "window_error",
      error_type: event.error?.name || "Error",
      source: sourceName(event.filename),
      line: Number(event.lineno) || 0,
      column: Number(event.colno) || 0
    });
  });

  window.addEventListener("unhandledrejection", event => {
    const reason = event?.reason;
    sendUiDiagnostic({
      event_type: "unhandled_rejection",
      error_type: reason && typeof reason.name === "string" ? reason.name : "UnknownError"
    });
  });
}

export async function api(path, body) {
  let response;
  try {
    response = await fetch(path, body !== undefined ? {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body)
    } : { headers: { "Accept": "application/json" } });
  } catch (error) {
    sendUiDiagnostic({
      event_type: "api_network_error",
      error_type: error?.name || "NetworkError",
      source: sourceName(path.split("?")[0])
    });
    throw error;
  }
  let data;
  try {
    const text = await response.text();
    data = text ? JSON.parse(text) : {};
  } catch {
    throw new Error("Invalid server response");
  }
  if (!response.ok || data.ok === false) {
    sendUiDiagnostic({
      event_type: "api_error",
      error_type: "HttpError",
      http_status: response.status,
      source: sourceName(path.split("?")[0])
    });
    throw new Error(data.error?.message || data.error || response.statusText);
  }
  return data;
}
