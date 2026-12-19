"""Thin Model Context Protocol (MCP) stdio adapter over the NovelForge REST API.

Zero-dependency: reads JSON-RPC 2.0 messages from stdin and writes responses to
stdout, proxying each tool call to the loopback authoring server created by
``novelforge_runtime.web.create_server``. It stores no state of its own, so the
Adapter/SQLite remains the single source of truth.

Run it as a subprocess of an MCP client (Claude Code, local agents, ...):

    python -m novelforge_runtime.mcp_server --api-base http://127.0.0.1:8765
"""
import json
import os
import sys
import urllib.request
from urllib.parse import urlencode

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "novelforge"
try:  # Keep the server importable even when the Adapter package is unavailable.
    from novelforge_adapter.common import ADAPTER_RELEASE as _RELEASE
except Exception:  # pragma: no cover - fallback only
    _RELEASE = "0.1.17"
SERVER_VERSION = _RELEASE


def _tool(name, description, properties, required):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
        },
    }


_BRANCH = {"type": "string", "description": "Branch UID (required)."}
_TARGET_TYPE = {"type": "string", "enum": ["freeform", "scene", "chapter"],
                "description": "Writing target type."}
_TARGET_UID = {"type": "string", "description": "Writing target UID."}

TOOLS = [
    _tool("health", "Report Adapter/provider health and Runtime diagnostics.",
          {}, []),
    _tool("list_branches", "List all story branches.", {}, []),
    _tool("search", "Full-text search across accepted drafts, notes and Canon "
          "(FTS5 + bm25, POV ACL filtered).",
          {"branch_uid": _BRANCH, "q": {"type": "string", "description": "Query text."},
           "limit": {"type": "integer", "description": "Max results (1-100)."},
           "kinds": {"type": "string", "description": "Comma-separated source kinds."},
           "pov_char": {"type": "string", "description": "POV character UID for ACL."}},
          ["branch_uid", "q"]),
    _tool("get_continuity_index", "List declared characters, locations, events and facts.",
          {"branch_uid": _BRANCH}, ["branch_uid"]),
    _tool("list_documents", "List Freeform documents in a branch.",
          {"branch_uid": _BRANCH}, ["branch_uid"]),
    _tool("list_drafts", "List Candidate versions for a writing target.",
          {"branch_uid": _BRANCH, "target_type": _TARGET_TYPE, "target_uid": _TARGET_UID},
          ["branch_uid", "target_type", "target_uid"]),
    _tool("get_scene_timeline", "Ordered scene list for a chapter.",
          {"branch_uid": _BRANCH,
           "chapter_uid": {"type": "string", "description": "Chapter UID."}},
          ["branch_uid", "chapter_uid"]),
    _tool("get_context", "Preview the bounded Context Pack (no model call).",
          {"branch_uid": _BRANCH, "target_type": _TARGET_TYPE, "target_uid": _TARGET_UID,
           "mode": {"type": "string"}, "budget": {"type": "integer"}},
          ["branch_uid", "target_type", "target_uid"]),
    _tool("editorial_review", "Deterministic editorial review (read-only).",
          {"branch_uid": _BRANCH, "target_type": _TARGET_TYPE, "target_uid": _TARGET_UID},
          ["branch_uid", "target_type", "target_uid"]),
    _tool("audit", "Deterministic continuity/integrity check (read-only).",
          {"branch_uid": _BRANCH, "target_type": _TARGET_TYPE, "target_uid": _TARGET_UID},
          ["branch_uid", "target_type", "target_uid"]),
    _tool("list_canon_proposals", "List pending/approved/rejected Canon Proposals for a branch (read-only).",
          {"branch_uid": _BRANCH,
           "status": {"type": "string", "enum": ["pending", "approved", "rejected", "applied"]}},
          ["branch_uid"]),
    _tool("propose_canon_records", "Create pending Canon Proposals from validated records "
          "(never Canon itself; approve -> apply stays mandatory in the UI).",
          {"branch_uid": _BRANCH, "target_type": _TARGET_TYPE, "target_uid": _TARGET_UID,
           "draft_uid": {"type": "string", "description": "Immutable source Candidate UID."},
           "records": {"type": "array", "items": {"type": "object"},
                       "description": "Canon records (English keys type/id/field/scope/ref/was/now/cause/when/certainty/status)."},
           "expected_version": {"type": "integer", "description": "Current branch state_version."},
           "reason": {"type": "string", "description": "Audit reason (required)."}},
          ["branch_uid", "target_type", "target_uid", "draft_uid", "records",
           "expected_version", "reason"]),
]


def _query(args, keys):
    present = {k: args[k] for k in keys if args.get(k) not in (None, "")}
    return urlencode(present)


def _require(args, *names):
    for name in names:
        if args.get(name) in (None, ""):
            raise ValueError(name + " is required")


def call_tool(name, arguments, fetch):
    """Dispatch one tool call to the REST API via ``fetch(method, path, body)``."""
    args = arguments or {}
    if name == "health":
        return fetch("GET", "/api/health")
    if name == "list_branches":
        return fetch("GET", "/api/branches")
    if name == "search":
        _require(args, "branch_uid", "q")
        return fetch("GET", "/api/search?" + _query(args, ["branch_uid", "q", "limit", "kinds", "pov_char"]))
    if name == "get_continuity_index":
        _require(args, "branch_uid")
        return fetch("GET", "/api/continuity/index?" + _query(args, ["branch_uid"]))
    if name == "list_documents":
        _require(args, "branch_uid")
        return fetch("GET", "/api/documents?" + _query(args, ["branch_uid"]))
    if name == "list_drafts":
        _require(args, "branch_uid", "target_type", "target_uid")
        return fetch("GET", "/api/drafts?" + _query(args, ["branch_uid", "target_type", "target_uid"]))
    if name == "get_scene_timeline":
        _require(args, "branch_uid", "chapter_uid")
        return fetch("GET", "/api/writing/timeline?" + _query(args, ["branch_uid", "chapter_uid"]))
    if name == "get_context":
        _require(args, "branch_uid", "target_type", "target_uid")
        return fetch("GET", "/api/context?" + _query(
            args, ["branch_uid", "target_type", "target_uid", "mode", "budget"]))
    if name == "editorial_review":
        _require(args, "branch_uid", "target_type", "target_uid")
        return fetch("GET", "/api/editorial-review?" + _query(
            args, ["branch_uid", "target_type", "target_uid"]))
    if name == "audit":
        _require(args, "branch_uid", "target_type", "target_uid")
        return fetch("GET", "/api/audit?" + _query(
            args, ["branch_uid", "target_type", "target_uid"]))
    if name == "list_canon_proposals":
        _require(args, "branch_uid")
        return fetch("GET", "/api/canon-proposals?" + _query(
            args, ["branch_uid", "status"]))
    if name == "propose_canon_records":
        _require(args, "branch_uid", "target_type", "target_uid", "draft_uid",
                 "records", "expected_version", "reason")
        if not isinstance(args["records"], list) or not args["records"]:
            raise ValueError("records must be a non-empty array")
        if isinstance(args["expected_version"], bool) or not isinstance(args["expected_version"], int):
            raise ValueError("expected_version must be an integer")
        if not isinstance(args["reason"], str) or not args["reason"].strip():
            raise ValueError("reason is required")
        return fetch("POST", "/api/canon-proposals", {
            "branch_uid": args["branch_uid"], "action": "extract_records",
            "target_type": args["target_type"], "target_uid": args["target_uid"],
            "draft_uid": args["draft_uid"], "records": args["records"],
            "expected_version": args["expected_version"], "reason": args["reason"],
        })
    raise ValueError("unknown tool: " + str(name))


def _result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_request(request, fetch):
    """Handle one parsed JSON-RPC request; return a response dict or None."""
    method = request.get("method")
    request_id = request.get("id")
    if method == "initialize":
        return _result(request_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        params = request.get("params") or {}
        try:
            data = call_tool(params.get("name"), params.get("arguments") or {}, fetch)
            text = json.dumps(data, ensure_ascii=False)
            return _result(request_id, {"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as exc:  # Surface tool errors as MCP error content.
            return _result(request_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
    if request_id is None:
        return None
    return _error(request_id, -32601, "Method not found: " + str(method))


def make_fetch(base_url, timeout=10):
    """Return a ``fetch(method, path, body)`` that talks to the loopback server."""
    base = base_url.rstrip("/")

    def fetch(method, path, body=None):
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    return fetch


def serve(stdin, stdout, fetch):
    """Read JSON-RPC lines from stdin, write responses to stdout."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            response = _error(None, -32700, "Parse error: " + str(exc))
        else:
            response = handle_request(request, fetch)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        prog="novelforge-mcp",
        description="Thin MCP stdio adapter over the NovelForge loopback REST API.")
    parser.add_argument("--api-base",
                        default=os.environ.get("NOVELFORGE_API", "http://127.0.0.1:8765"),
                        help="Base URL of the running NovelForge authoring server.")
    args = parser.parse_args(argv)
    serve(sys.stdin, sys.stdout, make_fetch(args.api_base))


if __name__ == "__main__":
    main()