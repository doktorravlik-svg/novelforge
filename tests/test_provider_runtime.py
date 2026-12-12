"""Provider factory and provider-neutral transport tests."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novelforge_runtime.providers import load_provider_config, create_provider, ProviderConfigError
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


if __name__ == "__main__":
    unittest.main()
