"""Loopback-only HTTP API and static authoring UI for NovelForge."""
import json
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, urlsplit

from .agent_roles import AgentRoleRunner
from novelforge_adapter.common import NotFoundError

_MAX_BODY = 2 * 1024 * 1024
_WEB_DIR = Path(__file__).resolve().parent / "web"
_UI_FILE = _WEB_DIR / "index.html"
_LOCALES_DIR = _WEB_DIR / "locales"
_LOCALE_CODE_RE = re.compile(r"^[a-z]{2}(?:-[a-zA-Z]{2,4})?$")
_STATIC_FILES = {"/locales/regions.json": ("locales/regions.json", "application/json; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/modules/api.js": ("modules/api.js", "text/javascript; charset=utf-8"), "/modules/dom.js": ("modules/dom.js", "text/javascript; charset=utf-8"), "/modules/state.js": ("modules/state.js", "text/javascript; charset=utf-8"), "/modules/navigator.js": ("modules/navigator.js", "text/javascript; charset=utf-8"), "/modules/editor.js": ("modules/editor.js", "text/javascript; charset=utf-8"), "/modules/agents.js": ("modules/agents.js", "text/javascript; charset=utf-8"), "/modules/entities.js": ("modules/entities.js", "text/javascript; charset=utf-8"), "/modules/mentions.js": ("modules/mentions.js", "text/javascript; charset=utf-8"), "/modules/lore.js": ("modules/lore.js", "text/javascript; charset=utf-8"), "/modules/canon.js": ("modules/canon.js", "text/javascript; charset=utf-8"), "/modules/workspace.js": ("modules/workspace.js", "text/javascript; charset=utf-8"), "/modules/palette.js": ("modules/palette.js", "text/javascript; charset=utf-8"), "/modules/continuity.js": ("modules/continuity.js", "text/javascript; charset=utf-8"), "/modules/details.js": ("modules/details.js", "text/javascript; charset=utf-8"), "/modules/statusboard.js": ("modules/statusboard.js", "text/javascript; charset=utf-8"), "/modules/i18n.js": ("modules/i18n.js", "text/javascript; charset=utf-8"), "/modules/markdown.js": ("modules/markdown.js", "text/javascript; charset=utf-8"), "/modules/diagnostics-bootstrap.js": ("modules/diagnostics-bootstrap.js", "text/javascript; charset=utf-8"), "/modules/shortcuts.js": ("modules/shortcuts.js", "text/javascript; charset=utf-8"), "/vendor/marked-18.4.0.umd.js": ("vendor/marked-18.4.0.umd.js", "text/javascript; charset=utf-8"), "/vendor/purify-3.5.1.min.js": ("vendor/purify-3.5.1.min.js", "text/javascript; charset=utf-8"), "/vendor/autumnnote.umd.js": ("vendor/autumnnote.umd.js", "text/javascript; charset=utf-8"), "/vendor/autumnnote.css": ("vendor/autumnnote.css", "text/css; charset=utf-8"), "/vendor/i18n/uk.umd.js": ("vendor/i18n/uk.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/ru.umd.js": ("vendor/i18n/ru.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/de.umd.js": ("vendor/i18n/de.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/fr.umd.js": ("vendor/i18n/fr.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/es.umd.js": ("vendor/i18n/es.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/id.umd.js": ("vendor/i18n/id.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/ja.umd.js": ("vendor/i18n/ja.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/ko.umd.js": ("vendor/i18n/ko.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/vi.umd.js": ("vendor/i18n/vi.umd.js", "text/javascript; charset=utf-8"), "/vendor/i18n/zh.umd.js": ("vendor/i18n/zh.umd.js", "text/javascript; charset=utf-8"), "/diff.js": ("diff.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}

def _discover_locales():
    items = []
    if not _LOCALES_DIR.is_dir():
        return items
    # "complete" marks a fully translated dictionary; stub locales are
    # byte-wise en copies and must not pose as translated (the UI renders
    # an "(EN)" suffix from this flag instead of a client-side list).
    en_path = _LOCALES_DIR / "en.json"
    en_bytes = en_path.read_bytes() if en_path.is_file() else b""
    for path in sorted(_LOCALES_DIR.glob("*.json")):
        code = path.stem
        if not _LOCALE_CODE_RE.match(code):
            continue
        label = code.upper()
        complete = True
        try:
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("_meta"), dict):
                label = str(data["_meta"].get("label") or label)[:40]
                if isinstance(data["_meta"].get("complete"), bool):
                    complete = data["_meta"]["complete"]
                elif raw == en_bytes and code != "en":
                    complete = False
        except Exception:
            pass
        items.append({"code": code, "label": label, "complete": complete})
    return items

MAX_AGENT_ROLE_JOBS = 100
MAX_CONCURRENT_AGENT_ROLE_JOBS = 8
# Bounded FIFO for generated-but-unsaved Agent Role reports (30 min TTL on use).
MAX_AGENT_REPORT_CACHE = 100


def _json_default(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


class AgentRoleCapacityError(RuntimeError):
    """Raised when the bounded background Agent Role executor is saturated."""


def create_server(adapter, runtime, host="127.0.0.1", port=8765):
    """Create a loopback-only authoring server around existing Adapter/Runtime instances."""
    if host != "127.0.0.1":
        raise ValueError("NovelForge UI may only bind to 127.0.0.1")

    agent_report_cache = {}
    agent_report_cache_lock = threading.Lock()
    agent_role_jobs = {}
    agent_role_threads = {}
    agent_role_jobs_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "NovelForgeAuthoring/0.1"
        # Per-connection read timeout (Slowloris / hung-client protection).
        timeout = 30

        def log_message(self, _format, *_args):
            # Avoid logging prompts or manuscript text.
            return

        def _send(self, status, payload, content_type="application/json; charset=utf-8"):
            if isinstance(payload, (dict, list)):
                body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
            else:
                body = payload if isinstance(payload, bytes) else str(payload).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data: blob:")
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                # Client closed the connection (e.g. tab closed mid-generation); not an error.
                pass

        def _read_json(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise ValueError("invalid Content-Length")
            if length < 0 or length > _MAX_BODY:
                raise OverflowError("request body exceeds 2 MiB limit")
            raw = self.rfile.read(length)
            try:
                value = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("request body must be valid UTF-8 JSON") from exc
            if not isinstance(value, dict):
                raise ValueError("request body must be a JSON object")
            return value

        def _check_local_host(self):
            host_header = self.headers.get("Host", "")
            try:
                parsed_host = urlsplit("//" + host_header)
                host_ok = (parsed_host.hostname in ("127.0.0.1", "localhost", "::1")
                           and parsed_host.username is None and parsed_host.password is None)
            except ValueError:
                host_ok = False
            if not host_ok:
                self._send(403, {"ok": False, "error": "local Host header required"})
                return False
            origin = self.headers.get("Origin")
            if origin:
                parsed = urlparse(origin)
                if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
                    self._send(403, {"ok": False, "error": "cross-origin requests are not allowed"})
                    return False
            return True

        def _error(self, exc):
            name = type(exc).__name__
            status = (404 if isinstance(exc, NotFoundError) else
                      409 if name == "VersionConflict" else
                      422 if name in ("StorageError", "ValidationError") else
                      429 if isinstance(exc, AgentRoleCapacityError) else
                      413 if isinstance(exc, OverflowError) else
                      400 if isinstance(exc, (ValueError, KeyError)) else 500)
            diagnostics = getattr(runtime.client, "diagnostics", None)
            if diagnostics is not None:
                diagnostics.record("api_request_failed", stage="web_api", route=urlparse(self.path).path,
                                   error_type=name, http_status=status)
            # 500s are unexpected server faults: never leak internal paths,
            # SQL or trace details to the client. The exception type and
            # route still go to diagnostics. Client-correctable errors
            # (4xx) keep their specific messages.
            message = "internal server error" if status == 500 else str(exc)
            self._send(status, {"ok": False, "error": {"type": name, "message": message}})

        @staticmethod
        def _query_int(query, name, default, minimum, maximum):
            """Parse a bounded integer query parameter with a stable 400 message."""
            raw = (query.get(name) or [str(default)])[0]
            try:
                value = int(raw)
            except (TypeError, ValueError):
                raise ValueError(name + " must be an integer") from None
            return max(minimum, min(value, maximum))

        def do_GET(self):
            if not self._check_local_host():
                return
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                try:
                    self._send(200, _UI_FILE.read_bytes(), "text/html; charset=utf-8")
                except OSError as exc:
                    self._error(exc)
                return
            static_asset = _STATIC_FILES.get(parsed.path)
            if static_asset is not None:
                filename, content_type = static_asset
                try:
                    self._send(200, (_WEB_DIR / filename).read_bytes(), content_type)
                except OSError as exc:
                    self._error(exc)
                return

            # Dynamic locale serving: /locales/<code>.json
            if parsed.path.startswith("/locales/") and parsed.path.endswith(".json"):
                code = parsed.path[len("/locales/"):-len(".json")]
                if _LOCALE_CODE_RE.match(code):
                    target = _LOCALES_DIR / f"{code}.json"
                    if target.is_file():
                        self._send(200, target.read_bytes(), "application/json; charset=utf-8")
                        return
                self._send(404, {"ok": False, "error": "locale not found"})
                return

            # Locale list endpoint
            if parsed.path == "/api/locales":
                self._send(200, {"ok": True, "locales": _discover_locales()})
                return

            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/health":
                    try:
                        provider_health = runtime.client.health()
                        provider_status = {"ok": bool(provider_health.get("ok")), "details": provider_health}
                    except Exception as exc:
                        provider_status = {"ok": False, "error": str(exc)}
                    provider_name = getattr(runtime.client, "provider_name", "custom")
                    if provider_name == "koboldcpp" and hasattr(runtime.client, "version_info"):
                        try:
                            version_info = runtime.client.version_info()
                        except Exception as exc:
                            version_info = {"available": False, "error_type": type(exc).__name__}
                        provider_status["version_info"] = version_info
                    else:
                        version_info = {}
                    diagnostics = getattr(runtime.client, "diagnostics", None)
                    if diagnostics is not None and version_info.get("available"):
                        capabilities = version_info.get("capabilities") or {}
                        enabled = sorted(key for key, value in capabilities.items() if value is True)
                        diagnostics.record("provider_version_detected", provider=provider_name,
                                            provider_version=version_info.get("version"),
                                            provider_capabilities=",".join(enabled))
                    diagnostic_state = diagnostics.snapshot(12) if diagnostics else {"events": []}
                    payload = {"ok": True, "adapter": "ready", "branches": len(adapter.list_branches()),
                        "provider": {"id": provider_name, **provider_status}, "model": runtime.model,
                        "profile": getattr(runtime, "profile_name", "custom"), "diagnostics": diagnostic_state}
                    if provider_name == "koboldcpp": payload["koboldcpp"] = provider_status
                    self._send(200, payload)
                elif parsed.path == "/api/profiles":
                    profiles = getattr(runtime, "profiles", {})
                    self._send(200, {"ok": True, "active": getattr(runtime, "profile_name", "custom"),
                                     "profiles": profiles})
                elif parsed.path == "/api/agent-roles":
                    self._send(200, {"ok": True, "roles": AgentRoleRunner.list_roles()})
                elif parsed.path == "/api/agent-reports":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    role_id = (query.get("role_id") or [None])[0]
                    limit = self._query_int(query, "limit", 50, 1, 500)
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "reports": adapter.list_agent_reports(
                        branch_uid, role_id=role_id, limit=limit)})
                elif parsed.path.startswith("/api/agent-reports/"):
                    report_uid = parsed.path.rsplit("/", 1)[-1]
                    if not report_uid:
                        raise ValueError("report_uid is required")
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "report": adapter.get_agent_report(branch_uid, report_uid)})
                elif parsed.path == "/api/branches":
                    self._send(200, {"ok": True, "branches": adapter.list_branches()})
                elif parsed.path == "/api/hierarchy":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "hierarchy": adapter.get_writing_hierarchy(branch_uid)})
                elif parsed.path == "/api/documents":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "documents": adapter.list_freeform_documents(branch_uid)})
                elif parsed.path == "/api/drafts":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    target_type = (query.get("target_type") or ["freeform"])[0]
                    target_uid = (query.get("target_uid") or query.get("document_uid") or [""])[0]
                    # Strict: UI always sends freeform/scene/chapter; anything else
                    # must not fall through to list_drafts (adapter raises StorageError,
                    # which _error maps to 422) — fail fast with 400 at the boundary.
                    if target_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    if not branch_uid or not target_uid:
                        raise ValueError("branch_uid and target_uid are required")
                    drafts = (adapter.list_freeform_drafts(branch_uid, target_uid) if target_type == "freeform"
                              else adapter.list_drafts(branch_uid, target_type, target_uid))
                    self._send(200, {"ok": True, "drafts": drafts})
                elif parsed.path == "/api/agent-roles/status":
                    request_uid = (query.get("request_uid") or [""])[0]
                    if not request_uid:
                        raise ValueError("request_uid is required")
                    with agent_role_jobs_lock:
                        job = agent_role_jobs.get(request_uid)
                        if job is None:
                            self._send(404, {"ok": False, "error": "unknown Agent Role request"})
                            return
                        snapshot = {key: value for key, value in job.items()
                                    if key not in ("cancel_event", "result")}
                        if job.get("state") == "completed":
                            snapshot["agent_role"] = job.get("result")
                    self._send(200, {"ok": True, "job": snapshot})
                elif parsed.path == "/api/continuity/index":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "index": adapter.get_continuity_index(branch_uid)})
                elif parsed.path == "/api/continuity/locations":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    character_uid = (query.get("character_uid") or [""])[0]
                    book_uid = (query.get("book_uid") or [""])[0] or None
                    if not branch_uid or not character_uid:
                        raise ValueError("branch_uid and character_uid are required")
                    self._send(200, {"ok": True, "timeline": adapter.get_character_location_timeline(
                        branch_uid, character_uid, book_uid=book_uid)})
                elif parsed.path == "/api/continuity/events":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    event_id = (query.get("event_id") or [""])[0] or None
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "timeline": adapter.get_event_link_timeline(
                        branch_uid, event_id=event_id)})
                elif parsed.path == "/api/impact":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    target_type = (query.get("target_type") or [""])[0]
                    target_uid = (query.get("target_uid") or [""])[0]
                    if not branch_uid or not target_uid or target_type not in ("scene", "chapter"):
                        raise ValueError("branch_uid, target_type (scene/chapter) and target_uid are required")
                    self._send(200, {"ok": True, "impact": adapter.analyze_writing_impact(
                        branch_uid, target_type, target_uid)})
                elif parsed.path == "/api/writing/timeline":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    chapter_uid = (query.get("chapter_uid") or [""])[0]
                    if not branch_uid or not chapter_uid:
                        raise ValueError("branch_uid and chapter_uid are required")
                    self._send(200, {"ok": True, "timeline": adapter.get_scene_timeline(branch_uid, chapter_uid)})
                elif parsed.path == "/api/writing/details":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    object_type = (query.get("target_type") or [""])[0]
                    target_uid = (query.get("target_uid") or [""])[0]
                    # Mirror /api/impact and /api/editorial-review: fail fast with
                    # 400 here instead of letting the adapter raise StorageError
                    # (which _error maps to 422).
                    if not branch_uid or not target_uid or object_type not in ("scene", "chapter"):
                        raise ValueError("branch_uid, target_type (scene/chapter) and target_uid are required")
                    self._send(200, {"ok": True, "details": adapter.get_writing_target(
                        branch_uid, object_type, target_uid)})
                elif parsed.path == "/api/canon-proposals":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    status = (query.get("status") or [None])[0]
                    target_type = (query.get("target_type") or [None])[0]
                    target_uid = (query.get("target_uid") or [None])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    self._send(200, {"ok": True, "proposals": adapter.list_canon_proposals(
                        branch_uid, status=status, target_type=target_type, target_uid=target_uid)})
                elif parsed.path == "/api/editorial-review":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    object_type = (query.get("target_type") or [""])[0]
                    target_uid = (query.get("target_uid") or [""])[0]
                    if not branch_uid or not target_uid or object_type not in ("scene", "chapter"):
                        raise ValueError("branch_uid, target_type (scene/chapter) and target_uid are required")
                    self._send(200, {"ok": True, "review": adapter.review_writing_target(
                        branch_uid, object_type, target_uid)})
                elif parsed.path == "/api/audit":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    object_type = (query.get("target_type") or [""])[0]
                    target_uid = (query.get("target_uid") or [""])[0]
                    if not branch_uid or not target_uid or object_type not in ("scene", "chapter"):
                        raise ValueError("branch_uid, target_type (scene/chapter) and target_uid are required")
                    self._send(200, {"ok": True, "audit": adapter.audit_writing_target(
                        branch_uid, object_type, target_uid)})
                elif parsed.path == "/api/context":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    object_type = (query.get("target_type") or [""])[0]
                    target_uid = (query.get("target_uid") or [""])[0]
                    # Empty/unknown target_type must not silently fall through to the
                    # RP (L1-L5) context inside _build_context; "" alone is the
                    # documented RP preview (no target selected).
                    if object_type and object_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    mode = (query.get("mode") or ["Universal"])[0]
                    budget = self._query_int(query, "budget", 6000, 1, 100000)
                    include_notes = (query.get("include_notes") or ["1"])[0] == "1"
                    include_beats = (query.get("include_beats") or ["0"])[0] == "1"
                    context = runtime._build_context(branch_uid, mode, "context_preview",
                        object_type, target_uid, None, [], budget, None, include_notes,
                        include_beats, 1)
                    if context.get("fail_closed"):
                        raise ValueError(context.get("reason", "context preview failed"))
                    safe_blocks = [{k: v for k, v in block.items() if not k.startswith("_")}
                                   for block in context.get("blocks", [])]
                    self._send(200, {"ok": True, "context": {
                        "mode": mode, "budget": budget, "estimated_tokens": context.get("est_tokens", 0),
                        "blocks": safe_blocks, "sources": context.get("source_map", context.get("sources", [])),
                        "dropped": context.get("dropped", []), "layers": context.get("layers", {})}})
                elif parsed.path == "/api/search":
                    branch_uid = (query.get("branch_uid") or [""])[0]
                    needle = (query.get("q") or [""])[0].strip()
                    if not branch_uid:
                        raise ValueError("branch_uid is required")
                    if not needle:
                        self._send(200, {"ok": True, "results": []})
                        return
                    limit = self._query_int(query, "limit", 20, 1, 100)
                    kinds = [k.strip() for k in (query.get("kinds") or [""])[0].split(",") if k.strip()]
                    # Whitelist the FTS source_kind values the triggers in
                    # schema.py (_mig_0114/_mig_0115) can produce; the adapter
                    # itself does not validate kinds, so an unknown value must
                    # fail fast with 400 instead of a silent empty result set.
                    _allowed_kinds = ("scene_draft", "chapter_draft", "freeform_draft", "scene_note", "ledger")
                    if any(k not in _allowed_kinds for k in kinds):
                        raise ValueError("kinds must be a comma-separated subset of: " + ", ".join(_allowed_kinds))
                    pov_char = (query.get("pov_char") or [""])[0] or None
                    results = adapter.search_narrative(
                        branch_uid, needle, pov_char=pov_char, kinds=kinds or None, limit=limit)
                    self._send(200, {"ok": True, "results": results})

                else:
                    self._send(404, {"ok": False, "error": "not found"})
            except ConnectionError:
                return
            except Exception as exc:
                self._error(exc)

        def do_POST(self):
            if not self._check_local_host():
                return
            # Defense in depth on top of Host/Origin checks: every POST is a
            # JSON API call, so reject form-encoded/plain-text probes early.
            content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send(415, {"ok": False, "error": "Content-Type application/json required"})
                return
            try:
                data = self._read_json()
                if self.path == "/api/diagnostics/ui":
                    event_type = data.get("event_type")
                    if event_type not in ("window_error", "unhandled_rejection", "api_error", "api_network_error", "asset_load_error"):
                        raise ValueError("unsupported UI diagnostic event")
                    allowed_errors = {"Error", "TypeError", "ReferenceError", "SyntaxError",
                                      "RangeError", "URIError", "EvalError", "NetworkError",
                                      "HttpError", "AssetLoadError", "UnknownError"}
                    error_type = data.get("error_type", "UnknownError")
                    if error_type not in allowed_errors:
                        error_type = "UnknownError"
                    source = data.get("source", "")
                    if not isinstance(source, str):
                        source = ""
                    source = source.replace(chr(92), "/").rsplit("/", 1)[-1][:80]
                    diagnostics = getattr(runtime.client, "diagnostics", None)
                    if diagnostics is not None:
                        diagnostics.record("ui_error", stage="browser", route=source,
                            error_type=error_type, http_status=data.get("http_status"),
                            line=data.get("line"), column=data.get("column"))
                    self._send(202, {"ok": True, "recorded": diagnostics is not None})
                elif self.path == "/api/branches":
                    for key in ("branch_uid", "story_uid", "chat_uid"):
                        if not isinstance(data.get(key), str) or not data[key].strip():
                            raise ValueError(key + " is required")
                    adapter.ensure_branch(data["branch_uid"], data["story_uid"], data["chat_uid"])
                    self._send(201, {"ok": True, "branch_uid": data["branch_uid"]})
                elif self.path == "/api/canon-proposals":
                    branch_uid = data.get("branch_uid")
                    action = data.get("action")
                    expected = data.get("expected_version")
                    if not isinstance(branch_uid, str) or not branch_uid:
                        raise ValueError("branch_uid is required")
                    if isinstance(expected, bool) or not isinstance(expected, int):
                        raise ValueError("expected_version must be an integer")
                    proposal_uid = data.get("proposal_uid")
                    reason = data.get("reason", "")
                    if not isinstance(reason, str):
                        raise ValueError("reason must be text")
                    if action == "extract":
                        for key in ("target_type", "target_uid", "draft_uid"):
                            if not isinstance(data.get(key), str) or not data[key].strip():
                                raise ValueError(key + " is required")
                        result = adapter.create_canon_proposals_from_candidate(
                            branch_uid, data["target_type"], data["target_uid"],
                            data["draft_uid"], expected, actor="standalone_ui")
                    elif action == "review":
                        if not isinstance(proposal_uid, str) or not proposal_uid.strip():
                            raise ValueError("proposal_uid is required")
                        decision = data.get("decision")
                        if decision not in ("approved", "rejected"):
                            raise ValueError("decision must be approved or rejected")
                        result = adapter.review_canon_proposal(
                            branch_uid, proposal_uid, decision, expected,
                            reason=reason, actor="standalone_ui")
                    elif action == "apply":
                        if not isinstance(proposal_uid, str) or not proposal_uid.strip():
                            raise ValueError("proposal_uid is required")
                        result = adapter.apply_canon_proposal(
                            branch_uid, proposal_uid, expected,
                            reason=reason, actor="standalone_ui")
                    else:
                        raise ValueError("action must be extract, review or apply")
                    self._send(200, {"ok": True, "result": result})
                elif self.path == "/api/hierarchy":
                    branch_uid = data.get("branch_uid")
                    object_type = data.get("object_type")
                    title = data.get("title")
                    if not all(isinstance(x, str) and x.strip() for x in (branch_uid, object_type, title)):
                        raise ValueError("branch_uid, object_type and title are required")
                    result = adapter.create_writing_object(branch_uid, object_type, title,
                        parent_uid=data.get("parent_uid") or None)
                    self._send(201, {"ok": True, "object": result})
                elif self.path == "/api/documents":
                    branch_uid = data.get("branch_uid")
                    title = data.get("title") or ""
                    if not isinstance(branch_uid, str) or not branch_uid.strip():
                        raise ValueError("branch_uid is required")
                    if not isinstance(title, str):
                        raise ValueError("title must be text")
                    result = adapter.create_freeform_document(
                        branch_uid, title=title, actor="standalone_ui")
                    self._send(201, {"ok": True, "document": result})
                elif self.path == "/api/writing/save":
                    branch_uid = data.get("branch_uid")
                    target_type = data.get("target_type")
                    target_uid = data.get("target_uid")
                    expected = data.get("expected_version")
                    action = data.get("action")
                    if not all(isinstance(x, str) and x for x in (branch_uid, target_type, target_uid, action)):
                        raise ValueError("branch_uid, target_type, target_uid and action are required")
                    if isinstance(expected, bool) or not isinstance(expected, int):
                        raise ValueError("expected_version must be an integer")
                    if action == "outline":
                        result = adapter.save_writing_outline(branch_uid, target_type, target_uid,
                            data.get("outline_text", ""), expected)
                    elif action == "metadata":
                        result = adapter.update_writing_metadata(branch_uid, target_type, target_uid,
                            data.get("fields", {}), expected)
                    elif action == "target_count" and target_type in ("chapter", "scene"):
                        target_counts = data.get("target_counts")
                        if not isinstance(target_counts, dict):
                            raise ValueError("target_counts must be an object")
                        result = adapter.save_writing_target_count(branch_uid, target_type, target_uid,
                            target_counts, expected)
                    elif action == "continuity" and target_type == "scene":
                        result = adapter.save_continuity_metadata(branch_uid, target_uid,
                            data.get("continuity", {}), expected)
                    elif action == "note" and target_type == "scene":
                        note_type, content = data.get("note_type", "general"), data.get("content", "")
                        if not isinstance(note_type, str):
                            raise ValueError("note_type must be text")
                        if not isinstance(content, str) or not content.strip():
                            raise ValueError("content is required")
                        result = adapter.add_scene_note(branch_uid, target_uid, note_type,
                            content, expected)
                    elif action == "beat" and target_type == "scene":
                        beat_type, content = data.get("beat_type", "custom"), data.get("content", "")
                        is_optional = data.get("is_optional", True)
                        if not isinstance(beat_type, str):
                            raise ValueError("beat_type must be text")
                        if not isinstance(content, str) or not content.strip():
                            raise ValueError("content is required")
                        if not isinstance(is_optional, bool):
                            raise ValueError("is_optional must be a boolean")
                        result = adapter.add_scene_beat(branch_uid, target_uid, beat_type,
                            content, expected, is_optional)
                    elif action in ("archive_note", "archive_beat") and target_type == "scene":
                        item_uid = data.get("item_uid", "")
                        if not isinstance(item_uid, str) or not item_uid.strip():
                            raise ValueError("item_uid is required")
                        result = adapter.archive_scene_item(branch_uid, target_uid,
                            "note" if action == "archive_note" else "beat", item_uid, expected)
                    else:
                        raise ValueError("unsupported writing save action")
                    self._send(200, {"ok": True, "result": result, "state_version": adapter.get_state_version(branch_uid)})

                elif self.path == "/api/agent-reports/save":
                    request_uid = data.get("request_uid")
                    if not isinstance(request_uid, str) or not request_uid.strip():
                        raise ValueError("request_uid is required")
                    with agent_report_cache_lock:
                        cached = agent_report_cache.get(request_uid)
                        if cached is not None and time.monotonic() - cached[0] > 1800:
                            agent_report_cache.pop(request_uid, None)
                            cached = None
                        if cached is None:
                            raise ValueError("no unexpired server-generated report for request_uid")
                        if cached[1].get("persisted"):
                            raise ValueError("report already saved")
                        if len(cached) > 2 and cached[2]:
                            raise ValueError("report save already in progress")
                        # Claim the save under the lock so a double-click or a
                        # concurrent retry cannot persist twice. The entry is
                        # only evicted after a successful adapter save below:
                        # a transient DB failure keeps the generated report
                        # cached and retryable instead of losing it.
                        agent_report_cache[request_uid] = (cached[0], cached[1], True)
                        report_to_save = cached[1]
                    try:
                        saved = adapter.save_agent_report(report_to_save)
                    except Exception:
                        with agent_report_cache_lock:
                            current = agent_report_cache.get(request_uid)
                            if current is not None and len(current) > 2 and current[2]:
                                agent_report_cache[request_uid] = (current[0], current[1], False)
                        raise
                    with agent_report_cache_lock:
                        agent_report_cache.pop(request_uid, None)
                    self._send(201, {"ok": True, "report": saved})
                elif self.path == "/api/agent-roles/cancel":
                    request_uid = data.get("request_uid")
                    if not isinstance(request_uid, str) or not request_uid.strip():
                        raise ValueError("request_uid is required")
                    requested = False
                    with agent_role_jobs_lock:
                        job = agent_role_jobs.get(request_uid)
                        if job is not None and job.get("state") not in ("completed", "failed", "cancelled"):
                            job["cancel_event"].set()
                            job["cancel_requested"] = True
                            requested = True
                    cancelled = runtime.cancel_generation(request_uid)
                    self._send(200, {"ok": True, "request_uid": request_uid,
                                     "cancelled": bool(cancelled or requested)})
                elif self.path == "/api/agent-roles/run":
                    role_id = data.get("role_id")
                    branch_uid = data.get("branch_uid")
                    prompt = data.get("prompt")
                    if not isinstance(role_id, str) or not role_id:
                        raise ValueError("role_id is required")
                    if role_id not in {item["role_id"] for item in AgentRoleRunner.list_roles()}:
                        raise ValueError("unknown role_id")
                    if not isinstance(branch_uid, str) or not branch_uid.strip():
                        raise ValueError("branch_uid is required")
                    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20000:
                        raise ValueError("prompt must contain 1-20000 characters")
                    target_type = data.get("target_type", "freeform")
                    if target_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    request_uid = data.get("request_uid") or ("nfrole-" + uuid.uuid4().hex)
                    if not isinstance(request_uid, str) or not request_uid.strip() or len(request_uid) > 128:
                        raise ValueError("request_uid must be 1-128 characters")
                    participants = data.get("participants", [])
                    if not isinstance(participants, list) or any(
                        not isinstance(item, str) or not item.strip() for item in participants
                    ):
                        raise ValueError("participants must be an array of non-empty strings")
                    target_uid = data.get("target_uid")
                    source_draft_uid = data.get("source_draft_uid")
                    if target_uid is not None and (not isinstance(target_uid, str) or not target_uid.strip()):
                        raise ValueError("target_uid must be non-empty text when supplied")
                    if source_draft_uid is not None and (
                        not isinstance(source_draft_uid, str) or not source_draft_uid.strip()
                    ):
                        raise ValueError("source_draft_uid must be non-empty text when supplied")
                    if source_draft_uid and not target_uid:
                        raise ValueError("source_draft_uid requires target_uid")
                    mode = data.get("mode", "Novel")
                    if mode not in ("Novel", "Co-writer", "Universal"):
                        raise ValueError("mode must be Novel, Co-writer or Universal")
                    context_budget = data.get("context_budget")
                    if context_budget is not None and (
                        isinstance(context_budget, bool) or not isinstance(context_budget, int)
                        or not 1 <= context_budget <= 100000
                    ):
                        raise ValueError("context_budget must be an integer between 1 and 100000")
                    scene_window = data.get("scene_window", 1)
                    if isinstance(scene_window, bool) or not isinstance(scene_window, int) or not 1 <= scene_window <= 8:
                        raise ValueError("scene_window must be an integer between 1 and 8")
                    for flag in ("stream", "include_notes", "include_beats"):
                        if flag in data and not isinstance(data[flag], bool):
                            raise ValueError(flag + " must be a boolean")
                    for field in ("title", "task", "pov_char"):
                        value = data.get(field)
                        if value is not None and not isinstance(value, str):
                            raise ValueError(field + " must be text")
                    profile_override = data.get("profile_override")
                    if profile_override is not None and not isinstance(profile_override, dict):
                        raise ValueError("profile_override must be an object")
                    allowed_profile_keys = {
                        "temperature", "top_p", "top_k", "min_p", "max_tokens", "rep_pen",
                        "rep_pen_range", "dry_multiplier", "dry_base", "dry_allowed_length",
                        "dry_penalty_last_n", "reasoning_effort", "presence_penalty", "frequency_penalty", "stop", "seed",
                    }
                    if profile_override is not None and set(profile_override) - allowed_profile_keys:
                        raise ValueError("profile_override contains unsupported keys")
                    runner = AgentRoleRunner(runtime)
                    job = {
                        "request_uid": request_uid, "role_id": role_id, "branch_uid": branch_uid,
                        "state": "queued", "phase": "queued", "progress_chars": 0,
                        "preview": "", "created_at": time.time(), "cancel_requested": False,
                        "cancel_event": threading.Event(), "result": None, "error": None,
                    }
                    with agent_role_jobs_lock:
                        # Prune terminal jobs (oldest first) until there is room
                        # for the new one. The previous loop removed at most one
                        # entry per run, so up to MAX-1 finished jobs — each
                        # holding a full generated result — lingered in memory.
                        for old_uid in list(agent_role_jobs):
                            if len(agent_role_jobs) < MAX_AGENT_ROLE_JOBS:
                                break
                            old_job = agent_role_jobs[old_uid]
                            if old_job.get("state") in ("completed", "failed", "cancelled"):
                                agent_role_jobs.pop(old_uid, None)
                        active_count = sum(1 for item in agent_role_jobs.values()
                                           if item.get("state") not in ("completed", "failed", "cancelled"))
                        if active_count >= MAX_CONCURRENT_AGENT_ROLE_JOBS:
                            raise AgentRoleCapacityError("maximum concurrent Agent Role jobs reached")
                        if request_uid in agent_role_jobs:
                            raise ValueError("request_uid is already in use")
                        with agent_report_cache_lock:
                            cached = agent_report_cache.get(request_uid)
                            if cached is not None and time.monotonic() - cached[0] > 1800:
                                agent_report_cache.pop(request_uid, None)
                                cached = None
                            if cached is not None:
                                raise ValueError("request_uid is already in use")
                        if len(agent_role_jobs) >= MAX_AGENT_ROLE_JOBS:
                            raise AgentRoleCapacityError("Agent Role job history is full; retry after terminal jobs are pruned")
                        agent_role_jobs[request_uid] = job

                    def run_role_job():
                        def progress_update(accumulated):
                            value = accumulated if isinstance(accumulated, str) else str(accumulated)
                            with agent_role_jobs_lock:
                                current = agent_role_jobs.get(request_uid)
                                if current is not None:
                                    current["state"] = "running"
                                    current["phase"] = "generating"
                                    current["progress_chars"] = len(value)
                                    current["preview"] = value[-1600:]
                        try:
                            with agent_role_jobs_lock:
                                agent_role_jobs[request_uid]["state"] = "running"
                                agent_role_jobs[request_uid]["phase"] = "preparing_context"
                            result = runner.run(
                                role_id, branch_uid, prompt, target_type=target_type,
                                target_uid=target_uid or None,
                                source_draft_uid=source_draft_uid or None,
                                mode=mode, pov_char=data.get("pov_char") or None,
                                participants=participants, context_budget=context_budget,
                                profile_override=profile_override, request_uid=request_uid,
                                stream=bool(data.get("stream", True)), on_update=progress_update,
                                cancel_event=job["cancel_event"],
                                title=data.get("title", "Untitled NovelForge Draft"),
                                task=data.get("task", "scene_generation"),
                                include_notes=bool(data.get("include_notes", True)),
                                include_beats=bool(data.get("include_beats", False)),
                                scene_window=scene_window)
                            # Finalize under the same lock used by the cancel endpoint.
                            # This makes completion vs. cancellation a single atomic decision:
                            # either cancellation wins and no report is cached, or completion
                            # wins and later cancel requests see a terminal job.
                            with agent_role_jobs_lock:
                                current = agent_role_jobs.get(request_uid)
                                if current is None:
                                    return
                                if job["cancel_event"].is_set():
                                    current["state"] = "cancelled"
                                    current["phase"] = "cancelled"
                                    current["preview"] = ""
                                    return
                                if result.get("kind") == "report":
                                    with agent_report_cache_lock:
                                        agent_report_cache[request_uid] = (time.monotonic(), result)
                                        # FIFO eviction, but never evict an entry whose
                                        # save is currently claimed (in-flight): its
                                        # handler must still be able to finish the save
                                        # or reset the claim for a retry.
                                        while len(agent_report_cache) > MAX_AGENT_REPORT_CACHE:
                                            oldest = next(iter(agent_report_cache))
                                            if len(agent_report_cache[oldest]) > 2 and agent_report_cache[oldest][2]:
                                                break
                                            agent_report_cache.pop(oldest)
                                current["state"] = "completed"
                                current["phase"] = "completed"
                                current["result"] = result
                                current["progress_chars"] = max(current["progress_chars"], len(
                                    result.get("report", "") if result.get("kind") == "report" else ""))
                                current["preview"] = ""
                        except Exception as exc:
                            with agent_role_jobs_lock:
                                current = agent_role_jobs.get(request_uid)
                                if current is not None:
                                    current["state"] = "cancelled" if job["cancel_event"].is_set() else "failed"
                                    current["phase"] = current["state"]
                                    current["error"] = {"type": type(exc).__name__, "message": str(exc)}
                                    current["preview"] = ""
                        finally:
                            with agent_role_jobs_lock:
                                agent_role_threads.pop(request_uid, None)

                    worker = threading.Thread(target=run_role_job, name="NovelForgeRole-" + request_uid[:24],
                                               daemon=True)
                    with agent_role_jobs_lock:
                        agent_role_threads[request_uid] = worker
                    worker.start()
                    self._send(202, {"ok": True, "request_uid": request_uid,
                                     "job": {"state": "queued", "phase": "queued"}})
                elif self.path == "/api/provider/test":
                    started = time.monotonic()
                    request_uid = "provider-probe-" + uuid.uuid4().hex
                    provider_name = getattr(runtime.client, "provider_name", "custom")
                    diagnostics = getattr(runtime.client, "diagnostics", None)
                    try:
                        profile = dict(getattr(runtime, "profile", {}) or {})
                        profile["max_tokens"] = 1
                        response = runtime.client.chat(
                            [{"role": "user", "content": "Reply with exactly OK."}],
                            model=runtime.model, profile=profile, stream=False,
                            request_uid=request_uid)
                        responded = isinstance(response, str) and bool(response.strip())
                        elapsed_ms = int((time.monotonic() - started) * 1000)
                        if diagnostics is not None:
                            diagnostics.record("provider_probe_completed", request_uid=request_uid, provider=provider_name,
                                model=runtime.model, elapsed_ms=elapsed_ms,
                                result_kind="non_empty" if responded else "empty")
                        self._send(200, {"ok": True, "provider_test": {
                            "ok": responded, "provider": provider_name, "model": runtime.model,
                            "elapsed_ms": elapsed_ms, "response_received": responded,
                            "candidate_created": False, "manuscript_changed": False}})
                    except Exception as exc:
                        elapsed_ms = int((time.monotonic() - started) * 1000)
                        if diagnostics is not None:
                            diagnostics.record("provider_probe_failed", request_uid=request_uid, provider=provider_name,
                                model=runtime.model, elapsed_ms=elapsed_ms,
                                error_type=type(exc).__name__)
                        self._send(200, {"ok": True, "provider_test": {
                            "ok": False, "provider": provider_name, "model": runtime.model,
                            "elapsed_ms": elapsed_ms, "error_type": type(exc).__name__,
                            "candidate_created": False, "manuscript_changed": False}})
                elif self.path == "/api/generate/cancel":
                    request_uid = data.get("request_uid")
                    if not isinstance(request_uid, str) or not request_uid.strip():
                        raise ValueError("request_uid is required")
                    cancelled = runtime.cancel_generation(request_uid)
                    self._send(200, {"ok": True, "request_uid": request_uid, "cancelled": cancelled})
                elif self.path == "/api/generate":
                    branch_uid = data.get("branch_uid")
                    target_uid = data.get("target_uid") or data.get("document_uid")
                    target_type = data.get("target_type", "freeform")
                    prompt = data.get("prompt")
                    if not all(isinstance(x, str) and x.strip() for x in (branch_uid, target_uid, prompt)):
                        raise ValueError("branch_uid, target_uid and prompt are required")
                    if target_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    mode = data.get("mode", "Novel")
                    selected = data.get("selected_draft_uid") or None
                    task = "revision" if selected else data.get("task", "scene_generation")
                    request_uid = data.get("request_uid")
                    if request_uid is not None and (not isinstance(request_uid, str) or not request_uid.strip() or len(request_uid) > 128):
                        raise ValueError("request_uid must be 1-128 characters")
                    profile_override = data.get("profile_override")
                    if profile_override is not None and not isinstance(profile_override, dict):
                        raise ValueError("profile_override must be an object")
                    allowed_profile_keys = {
                        "temperature", "top_p", "top_k", "min_p", "max_tokens", "rep_pen",
                        "rep_pen_range", "dry_multiplier", "dry_base", "dry_allowed_length",
                        "dry_penalty_last_n", "reasoning_effort", "presence_penalty", "frequency_penalty", "stop", "seed",
                    }
                    if profile_override is not None and set(profile_override) - allowed_profile_keys:
                        raise ValueError("profile_override contains unsupported keys")
                    result = runtime.generate(branch_uid, prompt, mode=mode, task=task,
                        target_type=target_type, target_uid=target_uid,
                        title=data.get("title", "Untitled NovelForge Draft"),
                        selected_draft_uid=selected, parent_draft_uid=selected,
                        include_notes=bool(data.get("include_notes", True)),
                        include_beats=bool(data.get("include_beats", False)),
                        request_uid=request_uid, profile_override=profile_override)
                    self._send(200, {"ok": True, "generation": result})
                elif self.path == "/api/drafts/manual":
                    branch_uid = data.get("branch_uid")
                    target_uid = data.get("target_uid") or data.get("document_uid")
                    target_type = data.get("target_type", "freeform")
                    content = data.get("content")
                    # Strict: UI always sends freeform/scene/chapter; anything else
                    # must not fall through to create_draft (adapter raises
                    # StorageError -> 422) — fail fast with 400 at the boundary.
                    if target_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    if not all(isinstance(x, str) and x.strip() for x in (branch_uid, target_uid, content)):
                        raise ValueError("branch_uid, target_uid and non-empty content are required")
                    version = adapter.get_state_version(branch_uid)
                    kwargs = {"source_type": "revision" if data.get("parent_draft_uid") else "manual",
                        "parent_draft_uid": data.get("parent_draft_uid") or None,
                        "reason": data.get("reason", "manual author edit"), "actor": "standalone_ui"}
                    result = (adapter.create_freeform_draft(branch_uid, target_uid, content, version, **kwargs)
                              if target_type == "freeform" else
                              adapter.create_draft(branch_uid, target_type, target_uid, content, version, **kwargs))
                    self._send(201, {"ok": True, "draft": result})
                elif self.path.startswith("/api/drafts/"):
                    parts = self.path.strip("/").split("/")
                    if len(parts) != 4 or parts[0] != "api" or parts[1] != "drafts":
                        self._send(404, {"ok": False, "error": "not found"})
                        return
                    draft_uid, action = parts[2], parts[3]
                    if action not in ("review", "reject", "accept"):
                        self._send(404, {"ok": False, "error": "not found"})
                        return
                    branch_uid = data.get("branch_uid")
                    target_uid = data.get("target_uid") or data.get("document_uid")
                    target_type = data.get("target_type", "freeform")
                    # Strict: UI always sends freeform/scene/chapter; anything else
                    # must not fall through to getattr(adapter, "..._draft") below
                    # (adapter raises StorageError -> 422) — fail fast with 400.
                    if target_type not in ("freeform", "scene", "chapter"):
                        raise ValueError("target_type must be freeform, scene or chapter")
                    if not branch_uid or not target_uid:
                        raise ValueError("branch_uid and target_uid are required")
                    method = (getattr(adapter, action + "_freeform_draft") if target_type == "freeform"
                              else getattr(adapter, action + "_draft"))
                    args = ((branch_uid, target_uid, draft_uid, adapter.get_state_version(branch_uid))
                            if target_type == "freeform" else
                            (branch_uid, target_type, target_uid, draft_uid, adapter.get_state_version(branch_uid)))
                    result = method(*args, reason=data.get("reason", ""), actor="standalone_ui")
                    self._send(200, {"ok": True, "draft": result})
                else:
                    self._send(404, {"ok": False, "error": "not found"})
            except OverflowError as exc:
                self._send(413, {"ok": False, "error": str(exc)})
            except ConnectionError:
                return
            except Exception as exc:
                self._error(exc)

    class NovelForgeHTTPServer(ThreadingHTTPServer):
        def shutdown(self):
            with agent_role_jobs_lock:
                active = [(uid, job) for uid, job in agent_role_jobs.items()
                          if job.get("state") not in ("completed", "failed", "cancelled")]
                for _uid, job in active:
                    job["cancel_requested"] = True
                    job["cancel_event"].set()
            for uid, _job in active:
                try:
                    runtime.cancel_generation(uid)
                except Exception:
                    pass
            super().shutdown()
            with agent_role_jobs_lock:
                workers = list(agent_role_threads.values())
            for worker in workers:
                if worker is not threading.current_thread():
                    worker.join(timeout=2.0)

    server = NovelForgeHTTPServer((host, int(port)), Handler)
    server.daemon_threads = True
    return server
