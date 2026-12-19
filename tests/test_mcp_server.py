"""Tests for the thin MCP stdio adapter (no network, injected fetch)."""
import json
import unittest

from novelforge_runtime import mcp_server


class _Fetch:
    def __init__(self, payload=None):
        self.calls = []
        self.payload = payload if payload is not None else {"ok": True}

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.payload


class HandleRequestTests(unittest.TestCase):
    def test_initialize_reports_protocol_and_server_info(self):
        response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, _Fetch())
        self.assertEqual(response["id"], 1)
        self.assertEqual(response["result"]["protocolVersion"], mcp_server.PROTOCOL_VERSION)
        self.assertEqual(response["result"]["serverInfo"]["name"], "novelforge")
        self.assertIn("tools", response["result"]["capabilities"])

    def test_notifications_initialized_returns_no_response(self):
        self.assertIsNone(mcp_server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, _Fetch()))

    def test_tools_list_exposes_search_and_others(self):
        response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, _Fetch())
        names = [t["name"] for t in response["result"]["tools"]]
        self.assertIn("search", names)
        self.assertIn("get_continuity_index", names)
        search = next(t for t in response["result"]["tools"] if t["name"] == "search")
        self.assertEqual(search["inputSchema"]["required"], ["branch_uid", "q"])

    def test_tools_call_search_proxies_to_rest_api(self):
        fetch = _Fetch({"ok": True, "results": [{"source_uid": "d1"}]})
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "search", "arguments": {"branch_uid": "b1", "q": "lantern", "limit": 5}}}, fetch)
        self.assertFalse(response["result"]["isError"])
        payload = json.loads(response["result"]["content"][0]["text"])
        self.assertEqual(payload["results"][0]["source_uid"], "d1")
        method, path, body = fetch.calls[0]
        self.assertEqual(method, "GET")
        self.assertIn("/api/search?", path)
        self.assertIn("branch_uid=b1", path)
        self.assertIn("q=lantern", path)
        self.assertIsNone(body)

    def test_tools_call_missing_required_argument_is_reported_as_error(self):
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "search", "arguments": {"branch_uid": "b1"}}}, _Fetch())
        self.assertTrue(response["result"]["isError"])
        self.assertIn("q is required", response["result"]["content"][0]["text"])

    def test_unknown_tool_is_reported_as_error(self):
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "nope", "arguments": {}}}, _Fetch())
        self.assertTrue(response["result"]["isError"])
        self.assertIn("unknown tool", response["result"]["content"][0]["text"])

    def test_unknown_method_returns_jsonrpc_error(self):
        response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 6, "method": "bogus"}, _Fetch())
        self.assertEqual(response["error"]["code"], -32601)

    def test_tools_list_exposes_proposal_tools(self):
        response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 8, "method": "tools/list"}, _Fetch())
        names = [t["name"] for t in response["result"]["tools"]]
        self.assertIn("propose_canon_records", names)
        self.assertIn("list_canon_proposals", names)

    def test_propose_canon_records_posts_extract_records_only(self):
        fetch = _Fetch({"ok": True})
        record = {"type": "character", "id": "chr_a", "field": "name", "scope": "mutable",
                  "ref": "E1", "was": "Artem", "now": "Артём", "cause": "alias",
                  "when": "Day 1, 00:00", "certainty": "inferred", "status": "active"}
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "propose_canon_records", "arguments": {
                "branch_uid": "b1", "target_type": "freeform", "target_uid": "doc-1",
                "draft_uid": "draft-1", "records": [record],
                "expected_version": 3, "reason": "author confirmed"}}}, fetch)
        self.assertFalse(response["result"]["isError"], response)
        method, path, body = fetch.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/api/canon-proposals")
        self.assertEqual(body["action"], "extract_records")
        self.assertEqual(body["expected_version"], 3)
        self.assertNotIn("apply", body.get("action", ""))

    def test_propose_canon_records_missing_reason_is_error(self):
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "propose_canon_records", "arguments": {
                "branch_uid": "b1", "target_type": "freeform", "target_uid": "doc-1",
                "draft_uid": "draft-1", "records": [{}],
                "expected_version": 3}}}, _Fetch())
        self.assertTrue(response["result"]["isError"])

    def test_list_canon_proposals_proxies_get(self):
        fetch = _Fetch({"ok": True, "proposals": []})
        response = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 11, "method": "tools/call",
            "params": {"name": "list_canon_proposals", "arguments": {
                "branch_uid": "b1", "status": "pending"}}}, fetch)
        self.assertFalse(response["result"]["isError"])
        method, path, body = fetch.calls[0]
        self.assertEqual(method, "GET")
        self.assertIn("/api/canon-proposals?", path)
        self.assertIn("status=pending", path)

    def test_ping_returns_empty_result(self):
        response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 7, "method": "ping"}, _Fetch())
        self.assertEqual(response["result"], {})


class ServeTests(unittest.TestCase):
    def test_serve_reads_lines_and_writes_responses(self):
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            "not json",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        ]

        class _Stdout:
            def __init__(self):
                self.data = []

            def write(self, text):
                self.data.append(text)

            def flush(self):
                pass

        out = _Stdout()
        mcp_server.serve(iter(lines), out, _Fetch())
        responses = [json.loads(x) for x in out.data]
        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[1]["error"]["code"], -32700)
        self.assertEqual(responses[2]["id"], 2)
        self.assertEqual(len(responses), 3)


if __name__ == "__main__":
    unittest.main()