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

const API_TIMEOUT_MS = 120000;

function localizedApiError(type, fallbackMessage) {
  const key = "api.error." + type;
  const text = window.NF_I18N?.t?.(key);
  if (text && text !== key) return text;
  const generic = window.NF_I18N?.t?.("api.requestFailed");
  return generic && generic !== "api.requestFailed" ? generic : fallbackMessage;
}

export async function api(path, body, opts = {}) {
  const silent = !!opts.silent;
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), API_TIMEOUT_MS) : null;
  let response;
  try {
    response = await fetch(path, {
      ...(body !== undefined ? {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify(body)
      } : { headers: { "Accept": "application/json" } }),
      ...(controller ? { signal: controller.signal } : {})
    });
  } catch (error) {
    if (timer) clearTimeout(timer);
    const timedOut = error?.name === "AbortError";
    if (!silent) {
      sendUiDiagnostic({
        event_type: "api_network_error",
        error_type: timedOut ? "TimeoutError" : (error?.name || "NetworkError"),
        source: sourceName(path.split("?")[0])
      });
    }
    const errType = timedOut ? "TimeoutError" : (error?.name || "NetworkError");
    const err = new Error(localizedApiError(errType, timedOut ? "The server took too long to respond. Check the connection and try again." : "Network error: check your connection and try again."));
    err.code = errType;
    err.serverMessage = error?.message || "";
    throw err;
  }
  if (timer) clearTimeout(timer);
  let data;
  try {
    const text = await response.text();
    data = text ? JSON.parse(text) : {};
  } catch {
    console.warn("[api] invalid JSON response", path.split("?")[0]);
    throw new Error(localizedApiError("InvalidResponse", "The server returned an invalid response."));
  }
  if (!response.ok || data.ok === false) {
    if (!silent) {
      sendUiDiagnostic({
        event_type: "api_error",
        error_type: "HttpError",
        http_status: response.status,
        source: sourceName(path.split("?")[0])
      });
    }
    const serverType = typeof data.error === "object" && data.error ? (data.error.type || "HttpError") : "HttpError";
    const serverMessage = typeof data.error === "object" && data.error ? data.error.message : data.error;
    // Server text is English diagnostics, not UI copy: log it, localize by type.
    if (serverMessage) console.warn("[api] server error", serverType, serverMessage);
    const err = new Error(localizedApiError(serverType, serverMessage || response.statusText || "Request failed"));
    err.code = serverType;
    err.serverMessage = serverMessage || "";
    throw err;
  }
  return data;
}
