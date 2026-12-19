"""Regression tests for the Direct-connection profile fixes.

1. A Direct (OpenAI-compatible) client must forward the full sampling/reasoning
   profile to the server. Previously ``native_parameters`` was False for the
   direct transport, which stripped ``min_p``/``top_k``/``reasoning_effort``/
   ``chat_template_kwargs``/``thinking_budget``/``cache_prompt`` (and the rest
   of the native set) before sending. Direct now uses ``direct_mode``: the full
   native allow-list is forwarded, but the KoboldCpp-only ``genkey`` abort tag
   is still omitted. The strict default (``native_parameters=False``) must keep
   omitting native params so generic hosted APIs are not broken.
2. Saving a profile in Direct mode must promote it to the runtime's active
   profile; otherwise Generate kept using the previous builtin.
"""
import json
import unittest
from unittest.mock import patch

from novelforge_runtime.koboldcpp_client import OpenAICompatibleClient
from novelforge_runtime.web import _sync_runtime_profile_after_save


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload

    def close(self):
        pass


def _capture_sent(client, profile, request_uid="req-1"):
    payload = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
    with patch("urllib.request.urlopen", return_value=_Response(payload)) as opened:
        client.chat([{"role": "user", "content": "write"}], "model-x",
                    dict(profile), request_uid=request_uid)
        return json.loads(opened.call_args[0][0].data.decode("utf-8"))


NATIVE_PARAMS = ("min_p", "top_k", "rep_pen", "dry_multiplier", "reasoning_effort",
                 "chat_template_kwargs", "thinking_budget", "cache_prompt")


class DirectModeClientTests(unittest.TestCase):
    PROFILE = {
        "temperature": 0.8, "top_p": 0.9, "min_p": 0.05, "top_k": 40,
        "rep_pen": 1.05, "dry_multiplier": 0.9,
        "reasoning_effort": "high",
        "chat_template_kwargs": {"enable_thinking": True},
        "thinking_budget": 4096, "cache_prompt": True,
    }

    def test_direct_mode_forwards_profile_params_without_genkey(self):
        client = OpenAICompatibleClient(
            "https://api.example.test/v1", provider_name="direct",
            api_key="secret", native_parameters=False, direct_mode=True)
        sent = _capture_sent(client, self.PROFILE)
        for key in NATIVE_PARAMS:
            self.assertIn(key, sent)
        self.assertEqual(sent["reasoning_effort"], "high")
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": True})
        self.assertEqual(sent["thinking_budget"], 4096)
        self.assertIs(sent["cache_prompt"], True)
        # KoboldCpp-only abort tag must not leak to a direct/OpenAI endpoint.
        self.assertNotIn("genkey", sent)

    def test_default_strict_client_still_omits_native_params(self):
        client = OpenAICompatibleClient(
            "https://api.example.test/v1", provider_name="example",
            api_key="secret", native_parameters=False)
        sent = _capture_sent(client, self.PROFILE)
        for key in NATIVE_PARAMS:
            self.assertNotIn(key, sent)
        self.assertEqual(sent["temperature"], 0.8)


class _FakeClient:
    def __init__(self, provider_name):
        self.provider_name = provider_name


class _FakeRuntime:
    def __init__(self, profile_name, provider_name):
        self.profile_name = profile_name
        self.profile = {"temperature": 0.1}
        self.client = _FakeClient(provider_name)


class SyncRuntimeProfileAfterSaveTests(unittest.TestCase):
    def test_direct_adopts_just_saved_profile(self):
        runtime = _FakeRuntime("stable", "direct")
        saved = {"temperature": 0.9, "min_p": 0.05}
        _sync_runtime_profile_after_save(runtime, "direct_custom", saved)
        self.assertEqual(runtime.profile_name, "direct_custom")
        self.assertEqual(runtime.profile, saved)

    def test_non_direct_does_not_switch_away_from_active(self):
        runtime = _FakeRuntime("stable", "openai_compatible")
        saved = {"temperature": 0.9}
        _sync_runtime_profile_after_save(runtime, "other", saved)
        self.assertEqual(runtime.profile_name, "stable")
        self.assertEqual(runtime.profile, {"temperature": 0.1})

    def test_non_direct_refreshes_active_profile(self):
        runtime = _FakeRuntime("stable", "openai_compatible")
        saved = {"temperature": 0.9}
        _sync_runtime_profile_after_save(runtime, "stable", saved)
        self.assertEqual(runtime.profile_name, "stable")
        self.assertEqual(runtime.profile, saved)


if __name__ == "__main__":
    unittest.main()