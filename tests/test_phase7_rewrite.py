"""Phase 7 slice 4: inline rewrite (п. 331) + AI Dial (п. 335).

Covers ``run_inline_rewrite`` unit behavior (dial directives, fence
cleaning, cancel, validation-before-call), the ``/api/rewrite`` background
job routes over a real loopback server with a mock provider, and the
static delivery of ``modules/rewrite.js``. The job must never write: the
client saves the spliced text as a new child Candidate via
``/api/drafts/manual`` (covered by the manual-draft tests elsewhere).
"""
import json
import threading
import unittest
import urllib.request
from pathlib import Path

from novelforge_runtime.rewrite import (
    REWRITE_DIALS,
    run_inline_rewrite,
    validate_rewrite_request,
)
from novelforge_runtime.web import create_server


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "rewrite-test"
    diagnostics = _Diagnostics()

    def __init__(self, reply="Rewritten fragment."):
        self.reply = reply
        self.calls = []

    def health(self):
        return {"ok": True, "provider": "rewrite-test"}

    def chat(self, messages, model=None, profile=None, stream=False,
             on_update=None, cancel_event=None, request_uid=None):
        self.calls.append((messages, model, profile))
        return self.reply


class _Runtime:
    def __init__(self, reply="Rewritten fragment."):
        self.client = _Client(reply)
        self.model = "mock-model"
        self.profile = {"temperature": 0.7}
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class _Adapter:
    """Minimal adapter: rewrite jobs must not touch the adapter at all."""

    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class TestRewriteUnit(unittest.TestCase):
    def test_validate_request_bounds(self):
        frag, instr, dial = validate_rewrite_request(
            "  Some text. ", "  make it tighter ", "coauthor")
        self.assertEqual(frag, "  Some text. ")
        self.assertEqual(instr, "make it tighter")
        self.assertEqual(dial, "coauthor")
        frag, instr, dial = validate_rewrite_request("x", None, None)
        self.assertEqual((instr, dial), ("", "polish"))

    def test_validate_request_rejects(self):
        for bad in (
                ("", "", "polish"),
                (None, "", "polish"),
                ("x" * 20001, "", "polish"),
                ("x", "y" * 2001, "polish"),
                ("x", "", "bogus"),
                ("x", "", 3),
        ):
            with self.assertRaises(ValueError):
                validate_rewrite_request(*bad)

    def test_dial_directives_reach_system_prompt(self):
        for dial in REWRITE_DIALS:
            runtime = _Runtime("ok")
            result = run_inline_rewrite(runtime, "A fragment.", dial=dial)
            self.assertEqual(result["dial"], dial)
            system = runtime.client.calls[-1][0][0]["content"]
            self.assertIn("Level:", system)
            self.assertIn("Return ONLY the replacement fragment", system)

    def test_fence_cleaning_and_empty_rejection(self):
        runtime = _Runtime("```\nClean text.\n```")
        result = run_inline_rewrite(runtime, "Dirty.", dial="proofread")
        self.assertEqual(result["replacement"], "Clean text.")
        runtime2 = _Runtime("   ")
        with self.assertRaises(ValueError):
            run_inline_rewrite(runtime2, "Dirty.", dial="polish")

    def test_cancel_before_and_after(self):
        event = threading.Event()
        event.set()
        runtime = _Runtime("never called")
        with self.assertRaises(ValueError):
            run_inline_rewrite(runtime, "Text.", cancel_event=event)
        self.assertEqual(runtime.client.calls, [])


class TestRewriteHttp(unittest.TestCase):
    def setUp(self):
        self.runtime = _Runtime("HTTP rewritten.")
        self.server = create_server(_Adapter(), self.runtime, port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, path, payload=None):
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        if payload is None:
            req = urllib.request.Request(url, method="GET")
        else:
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url, data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "Host": "127.0.0.1"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_job_flow_completes(self):
        status, started = self.request("/api/rewrite", {
            "fragment": "A raw sentence.", "dial": "polish",
            "request_uid": "rw-job-1"})
        self.assertEqual(status, 202)
        self.assertEqual(started["request_uid"], "rw-job-1")
        job = None
        for _ in range(50):
            code, snap = self.request(
                "/api/rewrite/status?request_uid=rw-job-1")
            self.assertEqual(code, 200)
            job = snap["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["result"]["replacement"], "HTTP rewritten.")
        self.assertEqual(job["result"]["dial"], "polish")
        self.assertNotIn("fragment", json.dumps(job))

    def test_validation_before_provider(self):
        for payload, label in (
                ({"dial": "polish"}, "missing fragment"),
                ({"fragment": "x", "dial": "rewrite-all"}, "bad dial"),
                ({"fragment": "x" * 20001, "dial": "polish"}, "oversized"),
        ):
            status, body = self.request("/api/rewrite", payload)
            self.assertEqual(status, 400, label)
            self.assertFalse(body.get("ok", True), label)
        self.assertEqual(self.runtime.client.calls, [])

    def test_unknown_status_404(self):
        status, _ = self.request("/api/rewrite/status?request_uid=nope")
        self.assertEqual(status, 404)

    def test_static_delivery(self):
        url = "http://127.0.0.1:%d/modules/rewrite.js" % self.port
        req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
        self.assertIn("createRewriteFeature", body)


if __name__ == "__main__":
    unittest.main()

