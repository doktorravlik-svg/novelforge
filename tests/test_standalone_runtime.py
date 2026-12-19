import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novelforge_runtime.cli import _create_manual_revision

from novelforge_runtime.core_prompt import build_core_prompt
from novelforge_runtime.koboldcpp_client import KoboldCPPClient, OpenAICompatibleClient, GenerationCancelled
from novelforge_runtime.providers import create_provider, load_provider_config
from novelforge_runtime.runtime import NovelForgeRuntime
from novelforge_runtime.diagnostics import RuntimeDiagnostics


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
        self.writing_context_calls = []
        self.manual_revisions = []
    def get_state_version(self, branch_uid):
        return 7
    def create_freeform_document(self, branch_uid, title=""):
        return {"document_uid": "doc-1", "title": title}
    def build_context(self, branch_uid, pov_char=None, participants=None, budget=0):
        return {"blocks": [{"_layer": "L1", "rec_type": "scene", "field_path": "scene",
                            "now_value": "in the library"}], "est_tokens": 12, "dropped": []}
    def build_writing_context(self, *args, **kwargs):
        self.writing_context_calls.append((args, kwargs))
        return self.build_context("b")
    def create_candidate_from_raw(self, *args, **kwargs):
        self.created.append((args, kwargs))
        return {"status": "candidate_created"}
    def create_freeform_draft(self, *args, **kwargs):
        self.manual_revisions.append(("freeform", args, kwargs))
        return {"status": "candidate_created"}
    def create_draft(self, *args, **kwargs):
        self.manual_revisions.append(("manuscript", args, kwargs))
        return {"status": "candidate_created"}
    def orchestrate_strict(self, *args, **kwargs):
        self.strict.append((args, kwargs))
        return {"commit": "committed", "validation": {"valid": True}}


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []
    def chat(self, messages, model, profile=None, stream=False, on_update=None, request_uid=None, cancel_event=None):
        self.calls.append((messages, model, profile, stream, request_uid))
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
                {"identifier": "mode_novel_pure", "enabled": False, "content": "NOVEL"},
                {"identifier": "mode_cowriter", "enabled": False, "content": "COWRITER"},
            ],
            "prompt_order": [
                {"identifier": "base", "enabled": True},
                {"identifier": "mode_universal_hybrid", "enabled": True},
                {"identifier": "mode_roleplay_strict", "enabled": False},
                {"identifier": "mode_novel_pure", "enabled": False},
                {"identifier": "mode_cowriter", "enabled": False},
            ],
        }

    def test_runtime_passes_request_uid_and_exposes_cancel(self):
        adapter = _FakeAdapter()
        client = _FakeClient("A scene.")
        client.cancel = lambda uid: uid == "req-123"
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model")
        runtime.generate("branch-1", "Write.", request_uid="req-123")
        self.assertEqual(client.calls[0][4], "req-123")
        self.assertTrue(runtime.cancel_generation("req-123"))
        self.assertFalse(runtime.cancel_generation("unknown"))

    def test_runtime_profile_override_is_per_request_and_keeps_base_profile(self):
        adapter = _FakeAdapter()
        client = _FakeClient("A scene.")
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model")
        original = dict(runtime.profile)
        runtime.generate("branch-1", "Write.", profile_override={"temperature": 1.25, "top_p": 0.9})
        effective = client.calls[0][2]
        self.assertEqual(effective["temperature"], 1.25)
        self.assertEqual(effective["top_p"], 0.9)
        self.assertEqual(runtime.profile, original)
        with self.assertRaises(ValueError):
            runtime.generate("branch-1", "Write.", profile_override={"unknown_sampler": 1})
        self.assertEqual(len(client.calls), 1)

    def _run_reasoning(self, override):
        client = _FakeClient("ok")
        runtime = NovelForgeRuntime(_FakeAdapter(), client, self.core, "test-model")
        runtime.is_reasoning = True
        runtime.generate("branch-1", "Write.", profile_override=override)
        messages, _model, profile, _stream, _uid = client.calls[-1]
        return messages, profile

    def test_reasoning_trigger_translation_and_sampling_lock(self):
        # Local dialect: sampling is KEPT, reasoning_effort replaced by the dialect mechanism.
        messages, profile = self._run_reasoning({
            "reasoning_trigger": "slash_think", "reasoning_effort": "high",
            "temperature": 0.9, "top_p": 0.9, "top_nsigma": 1.5,
        })
        self.assertTrue(messages[-1]["content"].endswith(" /think"))
        self.assertNotIn("reasoning_effort", profile)
        self.assertEqual(profile["top_nsigma"], 1.5)
        self.assertEqual(profile["temperature"], 0.9)

        messages, profile = self._run_reasoning({
            "reasoning_trigger": "template_kwargs", "reasoning_effort": "high",
            "temperature": 0.9, "top_nsigma": 2.0,
        })
        self.assertEqual(profile["chat_template_kwargs"], {"enable_thinking": True})
        self.assertNotIn("reasoning_effort", profile)
        self.assertEqual(profile["top_nsigma"], 2.0)

        messages, profile = self._run_reasoning({
            "reasoning_trigger": "budget", "reasoning_effort": "medium",
            "temperature": 0.9,
        })
        self.assertEqual(profile["thinking_budget"], 4096)
        self.assertNotIn("reasoning_effort", profile)
        self.assertEqual(profile["temperature"], 0.9)

        messages, profile = self._run_reasoning({
            "reasoning_trigger": "tag_think", "reasoning_effort": "none",
        })
        self.assertIn({"role": "assistant", "content": "<think>\n</think>\n"}, messages)

        # Strict API (api_effort, reasoning on): sampling stripped.
        messages, profile = self._run_reasoning({
            "reasoning_trigger": "api_effort", "reasoning_effort": "high",
            "temperature": 0.9, "top_p": 0.9, "top_nsigma": 1.0, "max_tokens": 512,
        })
        for key in ("temperature", "top_p", "top_nsigma"):
            self.assertNotIn(key, profile)
        self.assertEqual(profile["reasoning_effort"], "high")
        self.assertEqual(profile["max_tokens"], 512)

        # Reasoning disabled (none): sampling NOT stripped.
        messages, profile = self._run_reasoning({
            "reasoning_trigger": "api_effort", "reasoning_effort": "none",
            "temperature": 0.9, "top_nsigma": 1.0,
        })
        self.assertEqual(profile["temperature"], 0.9)
        self.assertEqual(profile["top_nsigma"], 1.0)
        self.assertEqual(profile["reasoning_effort"], "none")

    def test_openai_compatible_provider_sends_bearer_auth_and_standard_fields(self):
        class Response(_Response):
            pass
        payload=json.dumps({"choices":[{"message":{"content":"provider-neutral"}}]}).encode()
        client=OpenAICompatibleClient("https://api.example.test/v1",provider_name="example",
            api_key="secret-token",native_parameters=False)
        with patch("urllib.request.urlopen",return_value=Response(payload)) as opened:
            result=client.chat([{"role":"user","content":"write"}],"model-x",
                profile={"temperature":0.7,"top_k":40,"min_p":0.1,"max_tokens":500})
        request=opened.call_args.args[0]
        sent=json.loads(request.data.decode())
        self.assertEqual(result,"provider-neutral")
        self.assertEqual(request.get_header("Authorization"),"Bearer secret-token")
        self.assertEqual(sent["temperature"],0.7)
        self.assertEqual(sent["max_tokens"],500)
        self.assertNotIn("top_k",sent)
        self.assertNotIn("min_p",sent)

    def test_provider_factory_reads_api_key_from_environment(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"providers.json"
            path.write_text(json.dumps({"version":1,"active":"openrouter","providers":{
                "openrouter":{"type":"openai_compatible","base_url":"https://openrouter.ai/api/v1",
                    "model":"vendor/model","api_key_env":"OPENROUTER_API_KEY"}}}),encoding="utf-8")
            cfg=load_provider_config(path,environ={"OPENROUTER_API_KEY":"secret"})
            self.assertEqual(cfg["id"],"openrouter")
            self.assertEqual(cfg["api_key"],"secret")
            self.assertNotIn("secret",path.read_text(encoding="utf-8"))
            provider=create_provider(cfg)
            self.assertIsInstance(provider,OpenAICompatibleClient)
            self.assertEqual(provider.provider_name,"openrouter")

    def test_koboldcpp_factory_remains_backwards_compatible(self):
        cfg=load_provider_config(environ={})
        provider=create_provider(cfg)
        self.assertIsInstance(provider,KoboldCPPClient)
        self.assertTrue(provider.native_parameters)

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

    def test_streaming_cancellation_is_propagated(self):
        import threading
        event = threading.Event()
        event.set()
        client = KoboldCPPClient()
        with self.assertRaises(GenerationCancelled):
            client.chat([], "local-model", stream=True, cancel_event=event)

    def test_active_stream_can_be_cancelled_by_request_uid(self):
        import threading
        import time
        started = threading.Event()
        released = threading.Event()
        class BlockingResponse(_Response):
            def __iter__(self):
                started.set()
                released.wait(2)
                yield b'data: [DONE]\\n'
            def close(self):
                released.set()
        client = KoboldCPPClient()
        errors = []
        def run():
            try:
                client.chat([], "local-model", stream=True, request_uid="req-cancel")
            except Exception as exc:
                errors.append(exc)
        with patch("urllib.request.urlopen", return_value=BlockingResponse(b"")):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(started.wait(1))
            self.assertTrue(client.cancel("req-cancel"))
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(errors)
        self.assertIsInstance(errors[0], GenerationCancelled)

    def test_cancel_unknown_request_returns_false(self):
        self.assertFalse(KoboldCPPClient().cancel("not-active"))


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

    def test_runtime_stage_diagnostics_are_content_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.jsonl"
            diagnostics = RuntimeDiagnostics(path)
            client = _FakeClient("PRIVATE GENERATED STORY")
            client.diagnostics = diagnostics
            runtime = NovelForgeRuntime(_FakeAdapter(), client, self.core, "local-model",
                                        profile={"max_tokens": 8192})
            runtime.generate("branch-1", "PRIVATE USER PROMPT")
            rows = diagnostics.snapshot(20)["events"]
            names = [row["event"] for row in rows]
            self.assertIn("runtime_generation_started", names)
            self.assertIn("runtime_context_built", names)
            self.assertIn("runtime_candidate_persisted", names)
            context = next(row for row in rows if row["event"] == "runtime_context_built")
            self.assertEqual(context["context_tokens"], 12)
            self.assertEqual(context["context_blocks"], 1)
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE USER PROMPT", raw)
            self.assertNotIn("PRIVATE GENERATED STORY", raw)

    def test_scene_revision_uses_selected_draft_as_context_and_parent(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("A revised scene."),
                                    self.core, "local-model")
        result = runtime.generate("branch-1", "Revise the scene for pacing.", mode="Novel",
            task="revision", target_type="scene", target_uid="scene-1",
            selected_draft_uid="draft-previous")
        self.assertEqual(result["result"]["status"], "candidate_created")
        _, context_kwargs = adapter.writing_context_calls[0]
        self.assertEqual(context_kwargs["selected_draft_uid"], "draft-previous")
        self.assertEqual(context_kwargs["task"], "revision")
        _, candidate_kwargs = adapter.created[0]
        self.assertEqual(candidate_kwargs["parent_draft_uid"], "draft-previous")
        self.assertEqual(result["context"]["selected_draft_uid"], "draft-previous")

    def test_freeform_revision_injects_selected_candidate_and_parent_link(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("A revised manuscript."),
                                    self.core, "local-model")
        runtime.generate("branch-1", "Revise the current manuscript.", mode="Universal",
            task="revision", target_type="freeform", target_uid="doc-1",
            selected_draft_uid="freeform-draft-1")
        _, context_kwargs = adapter.writing_context_calls[0]
        self.assertEqual(context_kwargs["object_type"], "freeform")
        self.assertEqual(context_kwargs["selected_draft_uid"], "freeform-draft-1")
        _, candidate_kwargs = adapter.created[0]
        self.assertEqual(candidate_kwargs["parent_draft_uid"], "freeform-draft-1")

    def test_cowriter_maps_to_adapter_context_mode(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("A co-written scene."),
                                    self.core, "local-model")
        runtime.generate("branch-1", "Write collaboratively.", mode="Co-writer",
            target_type="scene", target_uid="scene-1")
        _, context_kwargs = adapter.writing_context_calls[0]
        self.assertEqual(context_kwargs["mode"], "co_writer")

    def test_scene_pov_reaches_writing_context_and_is_trimmed(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("A scene."), self.core, "local-model")
        result = runtime.generate("branch-1", "Write.", mode="Novel",
            target_type="scene", target_uid="scene-1", pov_char=" chr_watson ")
        _, context_kwargs = adapter.writing_context_calls[0]
        self.assertEqual(context_kwargs["pov_char"], "chr_watson")
        self.assertEqual(result["pov_char"], "chr_watson")
        _, candidate_kwargs = adapter.created[0]
        self.assertEqual(candidate_kwargs["generation_metadata"]["pov_char"], "chr_watson")

    def test_freeform_forces_pov_none_even_with_stale_scene_value(self):
        # Phase 4 regression: a POV selected for a scene must never leak into
        # a following Freeform generation (no structural POV there).
        adapter = _FakeAdapter()
        client = _FakeClient("Freeform prose.")
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model")
        result = runtime.generate("branch-1", "Write freeform.", mode="Novel",
            target_type="freeform", pov_char="chr_watson")
        _, context_kwargs = adapter.writing_context_calls[0]
        self.assertIsNone(context_kwargs["pov_char"])
        self.assertIsNone(result["pov_char"])
        _, candidate_kwargs = adapter.created[0]
        self.assertIsNone(candidate_kwargs["generation_metadata"]["pov_char"])

    def test_explicit_output_lang_appends_english_directive(self):
        adapter = _FakeAdapter()
        client = _FakeClient("A scene.")
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model")
        result = runtime.generate("branch-1", "Write.", mode="Novel",
            target_type="scene", target_uid="scene-1", output_lang="Russian")
        system = client.calls[0][0][0]["content"]
        self.assertIn("Write the prose strictly in Russian, while keeping all structural tags, "
                      "JSON keys and [TRACKER_UPDATE] fields strictly in English.", system)
        self.assertEqual(result["output_lang"], "Russian")
        _, candidate_kwargs = adapter.created[0]
        self.assertEqual(candidate_kwargs["generation_metadata"]["output_lang"], "Russian")

    def test_project_metadata_output_lang_is_default_and_explicit_wins(self):
        from novelforge_runtime.runtime import resolve_output_lang
        adapter = _FakeAdapter()
        adapter.get_writing_hierarchy = lambda branch_uid: {
            "project": {"metadata": {"output_lang": "Ukrainian"}}}
        self.assertEqual(resolve_output_lang(adapter, "branch-1"), "Ukrainian")
        self.assertEqual(resolve_output_lang(adapter, "branch-1", "German"), "German")
        # JSON-string metadata (as stored) resolves the same way.
        adapter.get_writing_hierarchy = lambda branch_uid: {
            "project": {"metadata": json.dumps({"output_lang": "French"})}}
        self.assertEqual(resolve_output_lang(adapter, "branch-1"), "French")
        # No project metadata at all -> None -> no directive sent.
        bare = _FakeAdapter()
        self.assertIsNone(resolve_output_lang(bare, "branch-1"))

        client = _FakeClient("A scene.")
        runtime = NovelForgeRuntime(adapter, client, self.core, "local-model")
        result = runtime.generate("branch-1", "Write.", mode="Novel",
            target_type="scene", target_uid="scene-1")
        self.assertEqual(result["output_lang"], "French")
        self.assertIn("strictly in French", client.calls[0][0][0]["content"])

    def test_invalid_output_lang_is_rejected_before_provider_call(self):
        client = _FakeClient("A scene.")
        runtime = NovelForgeRuntime(_FakeAdapter(), client, self.core, "local-model")
        for bad in ("", "   ", "x" * 101, 42):
            with self.assertRaises(ValueError):
                runtime.generate("branch-1", "Write.", mode="Novel",
                    target_type="scene", target_uid="scene-1", output_lang=bad)
        self.assertEqual(client.calls, [])

    def test_selected_draft_requires_revision_task_and_manuscript_target(self):
        runtime = NovelForgeRuntime(_FakeAdapter(), _FakeClient("A revised scene."),
                                    self.core, "local-model")
        with self.assertRaisesRegex(ValueError, "task='revision'"):
            runtime.generate("branch-1", "Revise.", target_type="scene",
                target_uid="scene-1", selected_draft_uid="draft-1")
        with self.assertRaisesRegex(ValueError, "existing manuscript target UID"):
            runtime.generate("branch-1", "Revise.", selected_draft_uid="draft-1",
                task="revision")

    def test_manual_edit_creates_immutable_child_candidate(self):
        adapter = _FakeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            content_file = Path(temp_dir) / "revision.txt"
            content_file.write_text("Manually revised manuscript text.", encoding="utf-8")
            args = type("Args", (), {
                "content_file": str(content_file), "branch": "branch-1",
                "target_type": "freeform", "target_uid": "doc-1",
                "draft": "draft-parent", "reason": "author edit",
            })()
            result = _create_manual_revision(adapter, args)
        self.assertEqual(result["status"], "candidate_created")
        kind, call_args, call_kwargs = adapter.manual_revisions[0]
        self.assertEqual(kind, "freeform")
        self.assertEqual(call_args[0:4], ("branch-1", "doc-1", "Manually revised manuscript text.", 7))
        self.assertEqual(call_kwargs["source_type"], "revision")
        self.assertEqual(call_kwargs["parent_draft_uid"], "draft-parent")

    def test_rp_uses_state_flow_not_manuscript_candidate(self):
        adapter = _FakeAdapter()
        runtime = NovelForgeRuntime(adapter, _FakeClient("An RP reply."), self.core, "local-model")
        result = runtime.generate("branch-1", "Continue the roleplay.", mode="RP")
        self.assertEqual(result["result"]["commit"], "committed")
        self.assertEqual(len(adapter.created), 0)
        self.assertEqual(adapter.strict[0][1]["persist_state"], True)
        self.assertEqual(adapter.strict[0][1]["task"], "rp_turn")



    def test_runtime_diagnostics_record_metadata_without_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.jsonl"
            diagnostics = RuntimeDiagnostics(path)
            diagnostics.record("generation_completed", request_uid="req-1",
                endpoint="http://user:secret@127.0.0.1:5001/v1?token=SECRET",
                model="local-model", elapsed_ms=123,
                prompt="SECRET PROMPT", output="SECRET MANUSCRIPT")
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("SECRET", raw)
            self.assertNotIn("prompt", raw)
            self.assertNotIn("secret", raw)
            self.assertNotIn("token", raw)
            snapshot = diagnostics.snapshot()
            self.assertEqual(len(snapshot["events"]), 1)
            self.assertEqual(snapshot["events"][0]["request_uid"], "req-1")
            self.assertEqual(snapshot["events"][0]["elapsed_ms"], 123)
            self.assertEqual(snapshot["events"][0]["endpoint"], "http://127.0.0.1:5001")

    def test_diagnostics_io_failure_never_breaks_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "not-a-directory"
            blocker.write_text("x", encoding="utf-8")
            diagnostics = RuntimeDiagnostics(blocker / "runtime.jsonl")
            diagnostics.record("generation_started", request_uid="req-io")
            self.assertEqual(diagnostics.snapshot()["events"], [])

    def test_koboldcpp_client_emits_content_free_diagnostics(self):
        payload = json.dumps({"choices": [{"message": {"content": "PRIVATE STORY TEXT"}}]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = RuntimeDiagnostics(Path(tmp) / "runtime.jsonl")
            client = KoboldCPPClient(diagnostics=diagnostics)
            with patch("urllib.request.urlopen", return_value=_Response(payload)):
                self.assertEqual(client.chat([], "local-model", request_uid="diag-req"), "PRIVATE STORY TEXT")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertIn("generation_started", raw)
            self.assertIn("generation_completed", raw)
            self.assertNotIn("PRIVATE STORY TEXT", raw)

    def test_provider_health_outcomes_are_logged_without_response_bodies(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = RuntimeDiagnostics(Path(tmp) / "runtime.jsonl")
            client = KoboldCPPClient(diagnostics=diagnostics)
            payload = json.dumps({"data": [{"id": "local-model"}]}).encode()
            with patch("urllib.request.urlopen", return_value=_Response(payload)):
                self.assertTrue(client.health()["ok"])
            rows = diagnostics.snapshot(10)["events"]
            self.assertEqual(rows[-1]["event"], "provider_health_passed")
            self.assertEqual(rows[-1]["result_kind"], "models_available")

    def test_diagnostics_rotation_keeps_current_and_previous_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.jsonl"
            diagnostics = RuntimeDiagnostics(path, max_bytes=100)
            diagnostics.record("event_before_rotation", request_uid="req-before")
            diagnostics.record("event_after_rotation", request_uid="req-after")
            rotated = path.with_suffix(path.suffix + ".1")
            self.assertTrue(rotated.is_file())
            self.assertIn("event_before_rotation", rotated.read_text(encoding="utf-8"))
            self.assertIn("event_after_rotation", path.read_text(encoding="utf-8"))

    def test_stream_error_chunk_raises_provider_error(self):
        from novelforge_runtime.koboldcpp_client import ProviderError
        lines = [b'data: {"error": {"message": "Rate limit exceeded"}}\n']

        class ErrorResponse(_Response):
            def __iter__(self):
                return iter(lines)

        client = KoboldCPPClient()
        with patch("urllib.request.urlopen", return_value=ErrorResponse(b"")):
            with self.assertRaises(ProviderError):
                client.chat([], "local-model", stream=True)

    def test_finish_reason_content_filter_raises_provider_error(self):
        from novelforge_runtime.koboldcpp_client import ProviderError
        lines = [
            b'data: {"choices":[{"delta":{"content":"partial"},"finish_reason":"content_filter"}]}\n',
        ]

        class FilteredResponse(_Response):
            def __iter__(self):
                return iter(lines)

        client = KoboldCPPClient()
        with patch("urllib.request.urlopen", return_value=FilteredResponse(b"")):
            with self.assertRaises(ProviderError):
                client.chat([], "local-model", stream=True)

    def test_version_info_negative_cache_is_brief_and_v1_is_case_insensitive(self):
        import time as _time
        import urllib.error
        client = KoboldCPPClient(base_url="http://127.0.0.1:5001/V1")
        calls = []

        def boom(*args, **kwargs):
            calls.append(args)
            raise urllib.error.URLError("down")

        with patch("urllib.request.urlopen", side_effect=boom):
            first = client.version_info()
        self.assertFalse(first["available"])
        # A transient failure must not be cached for the full 30s TTL.
        self.assertLessEqual(client._version_cache_expiry - _time.monotonic(), 2.0)
        # /V1 is stripped case-insensitively before building the version URL.
        called_url = calls[0][0].full_url
        self.assertTrue(called_url.endswith("/api/extra/version"))
        self.assertNotIn("/V1/", called_url)

    def test_response_size_is_capped(self):
        from novelforge_runtime.koboldcpp_client import ProviderError
        client = KoboldCPPClient()
        client.MAX_RESPONSE_BYTES = 8
        with patch("urllib.request.urlopen",
                   return_value=_Response(b'{"choices":[]}')):
            with self.assertRaises(ProviderError):
                client.chat([], "local-model")


if __name__ == "__main__":
    unittest.main()
