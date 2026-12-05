"""Privacy-preserving local Runtime diagnostics.

Only bounded operational metadata is recorded. Prompts, messages, manuscript text,
model output, API keys and response bodies are never accepted by this interface.
"""
import json
import threading
import time
import re
from pathlib import Path
from urllib.parse import urlsplit


class RuntimeDiagnostics:
    ALLOWED = {"event", "request_uid", "endpoint", "model", "elapsed_ms",
               "http_status", "error_type", "cancelled", "provider", "profile",
               "stream", "context_tokens", "context_blocks", "context_dropped",
               "target_type", "task", "stage", "result_kind", "route", "line", "column",\n               "provider_version", "provider_capabilities"}

    def __init__(self, path, max_bytes=512 * 1024):
        self.path = Path(path).expanduser()
        self.max_bytes = int(max_bytes)
        self._lock = threading.Lock()

    def record(self, event, **fields):
        row = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "event": str(event)[:40]}
        for key in self.ALLOWED - {"event"}:
            value = fields.get(key)
            if value is None:
                continue
            if key in ("elapsed_ms", "http_status", "context_tokens", "context_blocks", "context_dropped", "line", "column"):
                try:
                    value = max(0, int(value)) if key.startswith("context_") else int(value)
                except (TypeError, ValueError):
                    continue
            elif key in ("cancelled", "stream"):
                value = bool(value)
            else:
                value = str(value)[:160]
                if key == "request_uid":
                    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", value):
                        continue
                elif key == "endpoint":
                    try:
                        parsed = urlsplit(value)
                        host = parsed.hostname or ""
                        if parsed.port:
                            host += ":" + str(parsed.port)
                        # Keep only scheme + authority. Paths may contain deployment-specific secrets.
                        value = parsed.scheme + "://" + host
                    except ValueError:
                        value = "invalid-endpoint"
            row[key] = value
        encoded = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size + len(encoded) > self.max_bytes:
                    rotated = self.path.with_suffix(self.path.suffix + ".1")
                    try:
                        rotated.unlink()
                    except FileNotFoundError:
                        pass
                    self.path.replace(rotated)
                with self.path.open("ab") as stream:
                    stream.write(encoded)
            except OSError:
                # Diagnostics are best-effort and must never interrupt authoring.
                return

    def snapshot(self, limit=20):
        limit = max(1, min(int(limit), 100))
        with self._lock:
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
            except OSError:
                lines = []
        events = []
        for line in lines:
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    events.append(item)
            except json.JSONDecodeError:
                continue
        return {"path": str(self.path), "events": events}
