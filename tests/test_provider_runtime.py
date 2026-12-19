"""Provider factory and provider-neutral transport tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novelforge_runtime.providers import (fetch_provider_models,
                                          load_provider_catalog,
                                          load_provider_config, create_provider,
                                          ProviderConfigError)
from novelforge_runtime.koboldcpp_client import OpenAICompatibleClient, KoboldCPPClient


class _Response:
    def __init__(self, payload): self.payload=payload
    def read(self): return self.payload
    def close(self): pass


class ProviderRuntimeTests(unittest.TestCase):
    def test_openai_compatible_request_auth_and_standard_payload(self):
        payload=json.dumps({"choices":[{"message":{"content":"ok"}}]}).encode()
        client=OpenAICompatibleClient("https://api.example/v1",provider_name="example",api_key="secret")
        with patch("urllib.request.urlopen",return_value=_Response(payload)) as opened:
            self.assertEqual(client.chat([], "model", {"temperature":0.7,"top_k":40,"max_tokens":200}),"ok")
        request=opened.call_args.args[0]
        sent=json.loads(request.data.decode())
        self.assertEqual(request.get_header("Authorization"),"Bearer secret")
        self.assertEqual(sent["temperature"],0.7)
        self.assertEqual(sent["max_tokens"],200)
        self.assertNotIn("top_k",sent)

    def test_environment_secret_is_not_saved_to_provider_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"providers.json"
            path.write_text(json.dumps({"version":1,"active":"openrouter","providers":{
                "openrouter":{"type":"openai_compatible","base_url":"https://openrouter.ai/api/v1",
                    "model":"vendor/model","api_key_env":"OPENROUTER_API_KEY"}}}),encoding="utf-8")
            cfg=load_provider_config(path,environ={"OPENROUTER_API_KEY":"secret"})
            self.assertEqual(cfg["api_key"],"secret")
            self.assertNotIn("secret",path.read_text(encoding="utf-8"))
            self.assertIsInstance(create_provider(cfg),OpenAICompatibleClient)

    def test_legacy_koboldcpp_is_default_and_preserves_native_options(self):
        cfg=load_provider_config(environ={})
        provider=create_provider(cfg)
        self.assertIsInstance(provider,KoboldCPPClient)
        self.assertTrue(provider.native_parameters)

    def test_koboldcpp_version_endpoint_reports_version_and_capabilities(self):
        payload=json.dumps({"version":"1.126","llm":True,"vision":False,"jinja":True,
                            "mcp":False,"parallelrequests":2,"ignored_secret":"never expose"}).encode()
        client=KoboldCPPClient("http://127.0.0.1:5001/v1")
        with patch("urllib.request.urlopen",return_value=_Response(payload)) as opened:
            info=client.version_info()
            cached=client.version_info()
        self.assertEqual(info["version"],"1.126")
        self.assertEqual(info["capabilities"],{"llm":True,"vision":False,"jinja":True,"mcp":False})
        self.assertEqual(info["parallelrequests"],2)
        self.assertNotIn("ignored_secret",info)
        self.assertEqual(cached,info)
        self.assertEqual(opened.call_count,2)
        self.assertEqual(opened.call_args_list[0].args[0].full_url,"http://127.0.0.1:5001/api/extra/version")
        self.assertEqual(opened.call_args_list[1].args[0].full_url,"http://127.0.0.1:5001/api/extra/true_max_context_length")

    def test_koboldcpp_version_failure_is_nonfatal_and_sanitized(self):
        client=KoboldCPPClient("http://127.0.0.1:5001/v1")
        with patch("urllib.request.urlopen",side_effect=OSError("sensitive endpoint detail")):
            info=client.version_info()
        self.assertEqual(info,{"available":False,"error_type":"OSError"})

    def test_koboldcpp_cancel_posts_server_abort_with_genkey(self):
        client=KoboldCPPClient("http://127.0.0.1:5001/v1")
        with patch("urllib.request.urlopen") as opened:
            client.cancel("req-1")
        self.assertTrue(opened.called)
        req=opened.call_args.args[0]
        self.assertEqual(req.full_url,"http://127.0.0.1:5001/api/extra/abort")
        self.assertEqual(json.loads(req.data.decode()),{"genkey":"req-1"})

    def test_unknown_provider_fails_closed(self):
        with self.assertRaises(ProviderConfigError):
            load_provider_config(selected="missing",environ={})

    def _catalog_fixture(self, tmp, extra=None):
        path=Path(tmp)/"providers.json"
        providers={
            "openrouter":{"type":"openai_compatible",
                "base_url":"https://user:pass@openrouter.ai/api/v1?token=zzz",
                "model":"vendor/model","api_key_env":"OPENROUTER_API_KEY",
                "api_key":"SHOULD-NEVER-APPEAR",
                "headers":{"Authorization":"Bearer SHOULD-NEVER-APPEAR"},
                "limit":{"context_tokens":128000,"max_output_tokens":16384,
                         "evil":"SHOULD-NEVER-APPEAR"},
                "reasoning":True},
            "koboldcpp":{"type":"koboldcpp",
                "base_url":"http://127.0.0.1:5001/v1","model":"local-7b"}}
        if extra:
            providers.update(extra)
        path.write_text(json.dumps({"version":1,"active":"openrouter",
            "providers":providers}),encoding="utf-8")
        return path

    def test_catalog_projection_never_leaks_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=self._catalog_fixture(tmp)
            entries, active, source, present = load_provider_catalog(
                path, environ={})
            self.assertTrue(present)
            self.assertEqual(source,"providers.json")
            self.assertEqual(active,"openrouter")
            blob=json.dumps(entries)
            self.assertNotIn("SHOULD-NEVER-APPEAR",blob)
            self.assertNotIn("user:pass",blob)
            self.assertNotIn("token=zzz",blob)
            self.assertNotIn('"api_key":',blob)
            by_id={entry["id"]:entry for entry in entries}
            self.assertTrue(by_id["openrouter"]["active"])
            self.assertTrue(by_id["openrouter"]["api_key_env_set"])
            self.assertEqual(by_id["openrouter"]["base_url"],
                             "https://openrouter.ai")
            self.assertEqual(by_id["openrouter"]["limit"],
                             {"context_tokens":128000,
                              "max_output_tokens":16384})
            self.assertTrue(by_id["openrouter"]["reasoning"])

    def test_catalog_falls_back_to_shipped_templates(self):
        entries, active, source, present = load_provider_catalog(
            Path("data/providers.example.json"), environ={})
        self.assertTrue(present)
        self.assertEqual(source,"providers.example.json")
        ids={entry["id"] for entry in entries}
        self.assertIn("koboldcpp",ids)
        self.assertIn("openrouter",ids)
        self.assertEqual(active,"koboldcpp")
        blob=json.dumps(entries)
        self.assertNotIn("OPENROUTER_API_KEY",blob)

    def test_catalog_builtin_when_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing=Path(tmp)/"absent.json"
            entries, active, source, present = load_provider_catalog(
                missing, environ={})
            self.assertFalse(present)
            self.assertEqual(source,"builtin")
            self.assertEqual(active,"koboldcpp")
            self.assertEqual(len(entries),1)
            self.assertEqual(entries[0]["id"],"koboldcpp")
            self.assertFalse(entries[0]["configured"])
            self.assertTrue(entries[0]["native_parameters"])

    def test_fetch_provider_models_returns_sanitized_ids(self):
        class _CmResponse(_Response):
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            @property
            def status(self):
                return 200
        with tempfile.TemporaryDirectory() as tmp:
            path=self._catalog_fixture(tmp)
            payload=json.dumps({"data":[
                {"id":"vendor/model"},{"id":"vendor/model"},
                {"id":"  other-model  "},{"id":""},{"nope":1},
                {"id":123}]}).encode()
            with patch("urllib.request.urlopen",
                       return_value=_CmResponse(payload)) as opened:
                fetched=fetch_provider_models(
                    "openrouter",path=path,
                    environ={"OPENROUTER_API_KEY":"secret"})
            self.assertEqual(fetched["provider_id"],"openrouter")
            self.assertEqual(fetched["configured_model"],"vendor/model")
            self.assertEqual(fetched["models_path"],"/models")
            self.assertEqual(fetched["models"],["vendor/model","other-model"])
            self.assertFalse(fetched["truncated"])
            request=opened.call_args.args[0]
            self.assertEqual(request.full_url,
                             "https://user:pass@openrouter.ai/api/v1?token=zzz/models")
            self.assertEqual(request.get_header("Authorization"),
                             "Bearer secret")


if __name__ == "__main__":
    unittest.main()
