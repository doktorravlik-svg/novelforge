"""Phase 6 slice 9: local token-usage telemetry (Plan.md p. 301).

Contract: provider ``usage`` is recorded only when the provider actually
returns it (``prompt_tokens``/``completion_tokens``/``cached_tokens`` are
optional fields; absent -> honest ``null``, never invented numbers). The
journal is a local append-only JSONL next to the database with no network
calls; the cache hit-rate is computed only over rows that really reported
``cached_tokens`` and is ``null`` otherwise.
"""

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_runtime.koboldcpp_client import KoboldCPPClient
from novelforge_runtime.token_usage import (
    empty_usage, load_usage_summary, normalize_usage, record_usage,
    summarize_usage, usage_path)


class NormalizeUsageTests(unittest.TestCase):
    def test_standard_openai_shape(self):
        usage = normalize_usage({
            "prompt_tokens": 100, "completion_tokens": 40,
            "total_tokens": 140,
            "prompt_tokens_details": {"cached_tokens": 25}})
        self.assertEqual(usage, {"prompt_tokens": 100,
                                 "completion_tokens": 40,
                                 "total_tokens": 140, "cached_tokens": 25})

    def test_aliases_and_derived_total(self):
        usage = normalize_usage({"input_tokens": 10, "output_tokens": 5})
        self.assertEqual(usage["prompt_tokens"], 10)
        self.assertEqual(usage["completion_tokens"], 5)
        self.assertEqual(usage["total_tokens"], 15)
        self.assertIsNone(usage["cached_tokens"])

    def test_rejects_non_usage_shapes(self):
        self.assertIsNone(normalize_usage(None))
        self.assertIsNone(normalize_usage("usage"))
        self.assertIsNone(normalize_usage({}))
        self.assertIsNone(normalize_usage({"prompt_tokens": -1}))
        self.assertIsNone(normalize_usage({"prompt_tokens": True}))
        self.assertIsNone(normalize_usage({"prompt_tokens": "100"}))

    def test_empty_usage_is_honest_nulls(self):
        self.assertEqual(empty_usage(), {"prompt_tokens": None,
                                         "completion_tokens": None,
                                         "total_tokens": None,
                                         "cached_tokens": None})


class JournalAggregateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.journal = Path(self.tmp.name) / "token_usage.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_and_summarize_with_hit_rate(self):
        record_usage(self.journal, "prov-a", "stable", "m1",
                     {"prompt_tokens": 200, "completion_tokens": 50,
                      "total_tokens": 250, "cached_tokens": 100})
        record_usage(self.journal, "prov-a", "stable", "m1", None)
        record_usage(self.journal, "prov-b", "fast", "m2",
                     {"prompt_tokens": 10, "completion_tokens": 2,
                      "total_tokens": 12, "cached_tokens": None})
        summary = load_usage_summary(self.journal)
        self.assertEqual(summary["entries"], 3)
        by_key = {(p["provider"], p["profile"]): p
                  for p in summary["providers"]}
        a = by_key[("prov-a", "stable")]
        self.assertEqual(a["calls"], 2)
        self.assertEqual(a["prompt_tokens"], 200)
        # Hit-rate only over rows that reported cached_tokens: 100/200.
        self.assertEqual(a["cache_hit_rate"], 0.5)
        b = by_key[("prov-b", "fast")]
        self.assertIsNone(b["cache_hit_rate"])
        self.assertIsNone(b["cached_tokens"])

    def test_no_content_fields_stored(self):
        record_usage(self.journal, "p", "stable", "m",
                     normalize_usage({"prompt_tokens": 1}))
        text = self.journal.read_text(encoding="utf-8")
        self.assertNotIn("content", text)
        self.assertNotIn("prompt\"", text.splitlines()[0].split(":")[0])

    def test_summarize_empty(self):
        self.assertEqual(summarize_usage([]), [])
        self.assertEqual(load_usage_summary(self.journal)["entries"], 0)

    def test_usage_path_beside_database(self):
        db = Path(self.tmp.name) / "data" / "novelforge.db"
        self.assertEqual(usage_path(db),
                         Path(self.tmp.name) / "data" / "token_usage.jsonl")


class _Response:
    def __init__(self, payload):
        self._data = payload.encode("utf-8") if isinstance(payload, str) else payload

    def read(self, *args, **kwargs):
        return self._data

    def readline(self):
        return b""

    def close(self):
        pass


USAGE_PAYLOAD = json.dumps({
    "choices": [{"message": {"content": "hello"}}],
    "usage": {"prompt_tokens": 42, "completion_tokens": 7,
              "total_tokens": 49,
              "prompt_tokens_details": {"cached_tokens": 21}},
})


class ClientLastUsageTests(unittest.TestCase):
    def test_non_streaming_captures_usage(self):
        client = KoboldCPPClient()
        with patch("urllib.request.urlopen",
                   return_value=_Response(USAGE_PAYLOAD)):
            self.assertEqual(
                client.chat([{"role": "user", "content": "hi"}],
                            "local-model"), "hello")
        self.assertEqual(client.last_usage["prompt_tokens"], 42)
        self.assertEqual(
            normalize_usage(client.last_usage)["cached_tokens"], 21)

    def test_missing_usage_resets_to_none(self):
        client = KoboldCPPClient()
        payload = json.dumps({"choices": [{"message": {"content": "x"}}]})
        with patch("urllib.request.urlopen", return_value=_Response(payload)):
            client.chat([{"role": "user", "content": "hi"}], "local-model")
        self.assertIsNone(client.last_usage)
        self.assertIsNone(normalize_usage(client.last_usage))


class _StreamResponse:
    def __init__(self, lines):
        self._lines = list(lines)
        self.fp = type("FP", (), {"raw": type("Raw", (), {
            "_sock": type("Sock", (), {"settimeout": staticmethod(lambda s: None)})})()})()

    def readline(self):
        return self._lines.pop(0) if self._lines else b""

    def close(self):
        pass


class ClientStreamUsageTests(unittest.TestCase):
    def test_streaming_final_chunk_usage_captured(self):
        chunk1 = json.dumps({"choices": [{"delta": {"content": "He"}}]})
        chunk2 = json.dumps({
            "choices": [{"delta": {"content": "llo"}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3,
                      "total_tokens": 12}})
        lines = [("data: " + chunk1 + "\n").encode(),
                 ("data: " + chunk2 + "\n").encode(),
                 b"data: [DONE]\n"]
        client = KoboldCPPClient()
        with patch("urllib.request.urlopen",
                   return_value=_StreamResponse(lines)):
            text = client.chat([], "local-model", stream=True)
        self.assertEqual(text, "Hello")
        self.assertEqual(client.last_usage["total_tokens"], 12)


class _Client:
    provider_name = "mock-provider"

    def health(self):
        return {"model": "mock"}

    def chat(self, messages, model=None, profile=None, **kwargs):
        return "Mock prose."


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class TokenUsageHttpTests(unittest.TestCase):
    def setUp(self):
        from novelforge_adapter import Adapter
        from novelforge_runtime.web import create_server
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "novelforge.db")
        registry = {
            "default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"character.name": "mutable",
                       "location.name": "mutable"},
        }
        self.adapter = Adapter(self.db_path, registry)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        self.server = create_server(self.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.adapter.close()
        self.tmp.cleanup()

    def test_aggregate_endpoint(self):
        journal = usage_path(self.db_path)
        record_usage(journal, "prov-a", "stable", "m1",
                     {"prompt_tokens": 100, "completion_tokens": 20,
                      "total_tokens": 120, "cached_tokens": 50})
        with urlopen(self.base + "/api/token-usage", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["usage"]["entries"], 1)
        provider = data["usage"]["providers"][0]
        self.assertEqual(provider["cache_hit_rate"], 0.5)
        self.assertEqual(provider["total_tokens"], 120)


if __name__ == "__main__":
    unittest.main()
