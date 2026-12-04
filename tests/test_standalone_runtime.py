import io
import json
import unittest
from unittest.mock import patch

from novelforge_runtime.core_prompt import build_core_prompt
from novelforge_runtime.koboldcpp_client import KoboldCPPClient
from novelforge_runtime.runtime import NovelForgeRuntime


class _Response:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return self.payload


class _FakeAdapter:
    def __init__(self):
        self.created = []
        self.strict = []
    def get_state_version(self, branch_uid):
        return 7
    def create_freeform_document(self, branch_uid, title=""):
        return {"document_uid": "doc-1", "title": title}
    def build_context(self, branch_uid, pov_char=None, participants=None, budget=0):
        return {"blocks": [{"_layer": "L1", "rec_type": "scene", "field_path": "scene",
                            "now_value": "in the library"}], "est_tokens": 12, "dropped": []}
    def build_writing_context(self, *args, **kwargs):
        return self.build_context("b")
    def create_candidate_from_raw(self, *args, **kwargs):
        self.created.append((args, kwargs))
        return {"status": "candidate_created"}
    def orchestrate_strict(self, *args, **kwargs):
        self.strict.append((args, kwargs))
        return {"commit": "committed", "validation": {"valid": True}}


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []
    def chat(self, messages, model, profile=None, stream=False, on_update=None):
        self.calls.append((messages, model, profile, stream))
        if on_update:
            on_update(self.response)
        return self.response


class StandaloneRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.core = {
            "prompts": [
                {"identifier": "base", "enabled": True, "content": "BASE"},
                {"identifier": "mode_universal_hybrid", "enabled": True, "content": "UNIVERSAL"},
                {"identifier": "mode_roleplay_strict", "enabled": False, "content": "RP"},
            ],
            "prompt_order": [
                {"identifier": "base", "enabled": True},
                {"identifier": "mode_universal_hybrid", "enabled": True},
                {"identifier": "mode_roleplay_strict", "enabled": False},
            ],
        }

    def test_core_prompt_selects_one_mode(self):
        self.assertEqual(build_core_prompt(self.core, "Universal"), "BASE\n\nUNIVERSAL")
        self.assertEqual(build_core_prompt(self.core, "RP"), "BASE\n\nRP")

    def test_non_streaming_koboldcpp_response(self):
        payload = json.dumps({"choices": [{"message": {"content": "raw model text"}}]}).encode()
        client = KoboldCPPClient()
        with patch("urllib.request.urlopen", return_value=_Response(payload)) as opened:
            value = client.chat([{"role": "user", "content": "write"}], "local-model",
                                profile={"max_tokens": 8000})
        self.assertEqual(value, "raw model text")
        sent = json.loads(opened.call_args.args[0].data.decode())
        self.assertEqual(sent["max_tokens"], 8000)
        self.assertFalse(sent["stream"])

    def test_streaming_sse_accumulates_raw_text(self):
        lines = [
            b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n',
            b'data: {"choices":[{"delta":{"content":"world"}}]}\n',
            b'data: [DONE]\n',
        ]
        class StreamResponse(_Response):
            def __iter__(self):
                return iter(lines)
        client = KoboldCPPClient()
        updates = []
        with patch("urllib.request.urlopen", return_value=StreamResponse(b"")):
            value = client.chat([], "local-model", stream=True, on_update=updates.append)
        self.assertEqual(value, "Hello world")
        self.assertEqual(updates, ["Hello ", "Hello world"])

    def test_novel_generation_creates_candidate_without_state_commit(self):
        adapter = _FakeAdapter()
        client = _FakeClient("A complete prose scene.")
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model",
                                    profile={"max_tokens": 8192})
        result = runtime.generate("branch-1", "Write the opening scene.")
        self.assertEqual(result["result"]["status"], "candidate_created")
        self.assertEqual(len(adapter.created), 1)
        args, kwargs = adapter.created[0]
        self.assertEqual(args[0:4], ("branch-1", "freeform", "doc-1", "A complete prose scene."))
        self.assertEqual(kwargs["source_revision"], 1)
        self.assertEqual(kwargs["mode"], "Universal")
        self.assertEqual(len(client.calls), 1)

    def test_rp_uses_state_flow_not_manuscript_candidate(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("An RP reply."), self.core, "local-model")
        result = runtime.generate("branch-1", "Continue the roleplay.", mode="RP")
        self.assertEqual(result["result"]["commit"], "committed")
        self.assertEqual(len(adapter.created), 0)
        self.assertEqual(adapter.strict[0][1]["persist_state"], True)
        self.assertEqual(adapter.strict[0][1]["task"], "rp_turn")


if __name__ == "__main__":
    unittest.main()
