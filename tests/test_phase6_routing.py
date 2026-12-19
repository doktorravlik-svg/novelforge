"""Phase 6 slice: role_routing, system_prompt_lang, native_parameters gate."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novelforge_runtime.agent_roles import AgentRoleRunner
from novelforge_runtime.koboldcpp_client import OpenAICompatibleClient
from novelforge_runtime.profiles import BUILTIN_PROFILES
from novelforge_runtime.providers import (
    ProviderConfigError, load_provider_config, load_role_provider_config,
    resolve_role_provider_id)
from novelforge_runtime.runtime import NovelForgeRuntime


def _providers_file(tmp, routing=None, system_prompt_lang=None):
    providers = {
        "koboldcpp": {"type": "koboldcpp", "base_url": "http://127.0.0.1:5001/v1",
                      "model": "local-model"},
        "precise": {"type": "openai_compatible", "base_url": "https://api.example.test/v1",
                    "model": "precise-model", "api_key_env": "PRECISE_KEY"},
    }
    if system_prompt_lang is not None:
        providers["precise"]["system_prompt_lang"] = system_prompt_lang
    data = {"version": 1, "active": "koboldcpp", "providers": providers}
    if routing is not None:
        data["role_routing"] = routing
    path = Path(tmp) / "providers.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class _Adapter:
    version = 1

    def get_state_version(self, branch_uid):
        return self.version

    def list_freeform_drafts(self, branch_uid, target_uid):
        return [{"draft_uid": "d1", "version_no": 1, "status": "candidate",
                 "content": "Text.",
                 "content_hash": hashlib.sha256(b"Text.").hexdigest()}]

    def build_writing_context(self, *args, **kwargs):
        return {"blocks": [], "dropped": [], "est_tokens": 0}


class _Client:
    def __init__(self, name="mock"):
        self.provider_name = name
        self.calls = []

    def chat(self, messages, model, profile=None, stream=False, on_update=None,
             cancel_event=None, request_uid=None):
        self.calls.append((messages, model, profile))
        return "routed report"


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload

    def close(self):
        pass



class RoleRoutingConfigTests(unittest.TestCase):
    def test_routed_role_uses_mapped_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _providers_file(tmp, routing={"continuity_editor": "precise"})
            cfg = load_role_provider_config(path, "continuity_editor",
                                            environ={"PRECISE_KEY": "k"})
            self.assertEqual(cfg["id"], "precise")
            self.assertEqual(cfg["model"], "precise-model")
            self.assertEqual(cfg["api_key"], "k")

    def test_unrouted_role_falls_back_to_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _providers_file(tmp, routing={"writer": "precise"})
            cfg = load_role_provider_config(path, "planner", environ={})
            self.assertEqual(cfg["id"], "koboldcpp")

    def test_unknown_routed_provider_falls_back_to_active(self):
        data = {"providers": {"koboldcpp": {}}, "role_routing": {"writer": "ghost"}}
        self.assertEqual(resolve_role_provider_id(data, "writer", "koboldcpp"),
                         "koboldcpp")

    def test_malformed_role_routing_raises(self):
        data = {"providers": {"koboldcpp": {}}, "role_routing": ["writer"]}
        with self.assertRaises(ProviderConfigError):
            resolve_role_provider_id(data, "writer", "koboldcpp")
        data = {"providers": {"koboldcpp": {}}, "role_routing": {"writer": 42}}
        with self.assertRaises(ProviderConfigError):
            resolve_role_provider_id(data, "writer", "koboldcpp")

    def test_no_routing_ignores_and_api_key_only_via_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _providers_file(tmp)
            self.assertEqual(load_role_provider_config(path, "writer", environ={})["id"],
                             "koboldcpp")
            path = _providers_file(tmp, routing={"writer": "precise"})
            self.assertEqual(load_role_provider_config(path, "writer", environ={})["api_key"],
                             "")


class SystemPromptLangTests(unittest.TestCase):
    def test_default_en_and_explicit_zh(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _providers_file(tmp)
            self.assertEqual(load_provider_config(path, environ={})["system_prompt_lang"], "en")
            path = _providers_file(tmp, system_prompt_lang="zh")
            self.assertEqual(load_provider_config(path, "precise", environ={})["system_prompt_lang"],
                             "zh")

    def test_invalid_system_prompt_lang_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _providers_file(tmp, system_prompt_lang="fr")
            with self.assertRaises(ProviderConfigError):
                load_provider_config(path, "precise", environ={})

    def test_runtime_validates_and_carries(self):
        runtime = NovelForgeRuntime(_Adapter(), _Client(), {"prompts": []}, "m",
                                    system_prompt_lang="zh")
        self.assertEqual(runtime.system_prompt_lang, "zh")
        with self.assertRaises(ValueError):
            NovelForgeRuntime(_Adapter(), _Client(), {"prompts": []}, "m",
                              system_prompt_lang="de")


class RunnerRoutingTests(unittest.TestCase):
    def _runtime(self, routing=None):
        class FakeRuntime:
            def __init__(self):
                self.adapter = _Adapter()
                self.client = _Client("primary")
                self.model = "primary-model"
                self.profile = {"temperature": 0.2}
                self.context_budget = 1000
                self.system_prompt_lang = "en"
                self.role_provider_factory = routing

            @staticmethod
            def _context_text(context):
                return ""

            def generate(self, *args, **kwargs):
                raise AssertionError("report roles must not call runtime.generate")

        return FakeRuntime()

    def test_report_role_uses_routed_client_and_model(self):
        routed_client = _Client("precise")

        def factory(role_id):
            if role_id == "continuity_editor":
                return routed_client, "precise-model", "precise", "en"
            return None

        runtime = self._runtime(routing=factory)
        runner = AgentRoleRunner(runtime)
        result = runner.run("continuity_editor", "b1", "Check.",
                            target_type="freeform", target_uid="doc1",
                            source_draft_uid="d1")
        self.assertEqual(result["provider"], "precise")
        self.assertEqual(result["model"], "precise-model")
        self.assertEqual(result["routed_provider"], "precise")
        self.assertEqual(routed_client.calls[-1][1], "precise-model")
        self.assertEqual(runtime.client.calls, [])

    def test_unrouted_role_keeps_primary_client(self):
        runtime = self._runtime()
        runner = AgentRoleRunner(runtime)
        result = runner.run("reader", "b1", "Read.",
                            target_type="freeform", target_uid="doc1",
                            source_draft_uid="d1")
        self.assertEqual(result["provider"], "primary")
        self.assertIsNone(result["routed_provider"])
        self.assertEqual(len(runtime.client.calls), 1)


class NativeParametersGateTests(unittest.TestCase):
    FORBIDDEN = {"top_k", "min_p", "rep_pen", "rep_pen_range", "dry_multiplier",
                 "dry_base", "dry_allowed_length", "dry_penalty_last_n",
                 "reasoning_effort", "xtc_threshold", "xtc_probability",
                 "dynatemp_range", "dynatemp_exponent", "ignore_eos", "genkey"}

    def test_no_builtin_preset_leaks_native_fields(self):
        payload = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
        client = OpenAICompatibleClient("https://api.example.test/v1",
                                        provider_name="example", api_key="secret",
                                        native_parameters=False)
        for name, profile in BUILTIN_PROFILES.items():
            with patch("urllib.request.urlopen", return_value=_Response(payload)) as opened:
                client.chat([{"role": "user", "content": "write"}], "model-x",
                            dict(profile), request_uid="req-" + name)
                sent = json.loads(opened.call_args[0][0].data.decode("utf-8"))
            leaked = self.FORBIDDEN & set(sent)
            self.assertEqual(leaked, set(), f"{name} leaked native fields: {leaked}")
            self.assertIn("temperature", sent)


if __name__ == "__main__":
    unittest.main()
