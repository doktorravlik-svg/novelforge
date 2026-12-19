"""§6.2 prompt presets over HTTP: catalog CRUD routes, Genre Mixer,
SillyTavern export/import, preset-bound generation, and project metadata
binding. Real baseline + real catalog; user presets go to a temp dir."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class _FakeClient:
    provider_name = "mock"

    def chat(self, messages, model=None, profile=None, **kwargs):
        return "[SCENE]\nMock prose."

    def health(self):
        return {"ok": True}


class _FakeRuntime:
    def __init__(self, adapter):
        self.adapter = adapter
        self.client = _FakeClient()
        self.model = "mock-model"
        self.profile = {"temperature": 0.75}
        self.profile_name = "stable"
        self.system_prompt_lang = "en"
        self.role_provider_factory = None
        self.calls = []

    def generate(self, branch_uid, prompt, **kwargs):
        self.calls.append((branch_uid, prompt, dict(kwargs)))
        return {"provider": "mock", "model": "mock-model",
                "system_prompt_lang": "en",
                "preset_uid": kwargs.get("preset_uid"),
                "result": {"draft_uid": "draft-1"}, "raw_response": "Mock prose."}

    def cancel_generation(self, request_uid):
        return False


class _Adapter:
    def __init__(self, db_path, registry_path):
        from novelforge_adapter import Adapter
        registry = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        self._adapter = Adapter(db_path, registry)
        self.metadata = {"output_lang": "English"}
        self.version = 3

    def __getattr__(self, name):
        return getattr(self._adapter, name)

    def get_state_version(self, branch_uid):
        return self.version

    def get_writing_hierarchy(self, branch_uid):
        return {"story_uid": "s1", "project": {"metadata": dict(self.metadata)},
                "series": [], "books": [], "arcs": [], "chapters": [], "scenes": []}

    def list_branches(self):
        return [{"branch_uid": "b1"}]

    def update_project_metadata(self, branch_uid, fields, expected):
        if expected != self.version:
            raise ValueError("version conflict")
        self.metadata.update(fields)
        self.version += 1
        return {"project": {"metadata": dict(self.metadata)}}


class PresetsHttpTests(unittest.TestCase):
    def setUp(self):
        from novelforge_runtime.presets import PresetStore
        from novelforge_runtime.web import create_server
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.user_dir = root / "data" / "presets"
        self.store = PresetStore(
            ROOT / "NovelForge_v2.2.4.json",
            ROOT / "novelforge_runtime" / "presets_catalog.json",
            self.user_dir)
        registry = ROOT / "novelforge_fields.registry.json"
        self.adapter = _Adapter(root / "test.db", registry)
        self.runtime = _FakeRuntime(self.adapter)
        self.server = create_server(self.adapter, self.runtime, port=0)
        self.server._preset_store = self.store
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        try:
            self.adapter._adapter.db.conn.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def _get(self, path):
        with urlopen(self.base + path, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post(self, path, payload):
        req = Request(self.base + path, data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_catalog_get_preview_and_binding(self):
        status, body = self._get("/api/presets?branch_uid=b1")
        self.assertEqual(status, 200, body)
        self.assertGreaterEqual(len(body["presets"]), 27)
        self.assertIn("genre_mixer", body)
        self.assertIsNone(body["bound_preset_uid"])
        status, body = self._get("/api/presets/get?uid=builtin_novel_literary")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["preset"]["name"], "Novel Writing — Literary")
        status, body = self._post("/api/presets/preview", {"uid": "builtin_default"})
        self.assertEqual(status, 200, body)
        self.assertIn("[TRACKER_UPDATE]", body["preview"]["compiled_prompt"])
        status, body = self._post("/api/project/metadata", {
            "branch_uid": "b1", "expected_version": 3,
            "fields": {"preset_uid": "builtin_genre_mystery"},
        })
        self.assertEqual(status, 200, body)
        status, body = self._get("/api/presets?branch_uid=b1")
        self.assertEqual(body["bound_preset_uid"], "builtin_genre_mystery")

    def test_save_delete_and_readonly_guards(self):
        resolved = self.store.get_resolved_preset("builtin_default")
        status, body = self._post("/api/presets/save", {
            "name": "HTTP User Preset", "preset": resolved, "storage_format": "delta"})
        self.assertEqual(status, 201, body)
        uid = body["result"]["uid"]
        self.assertTrue((self.user_dir / (uid + ".json")).is_file())
        status, body = self._post("/api/presets/delete", {"uid": "builtin_default"})
        self.assertEqual(status, 403, body)
        status, body = self._post("/api/presets/delete", {"uid": uid})
        self.assertEqual(status, 200, body)
        self.assertFalse((self.user_dir / (uid + ".json")).exists())
        status, body = self._post("/api/presets/delete", {"uid": "user_missing_1"})
        self.assertEqual(status, 404, body)

    def test_mix_and_sillytavern_roundtrip(self):
        status, body = self._post("/api/presets/mix", {
            "name": "HTTP Mix",
            "primary_style": "style_atmospheric_magic_realism",
            "secondary_flavors": ["flavor_noir_investigation"],
            "weirdness": "high",
            "model_profile": "local_12b_32b",
            "output_lang_module": "lang_ru",
            "storage_format": "delta",
            "save": True,
        })
        self.assertEqual(status, 201, body)
        uid = body["result"]["uid"]
        with urlopen(self.base + "/api/presets/export?uid=" + uid, timeout=10) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(len(st["prompt_order"]), 2)
        self.assertEqual(st["prompt_order"][0]["character_id"], 100000)
        status, body = self._post("/api/presets/import", {
            "preset": st, "name": "HTTP Reimport", "storage_format": "delta"})
        self.assertEqual(status, 201, body)
        reloaded = self.store.get_resolved_preset(body["result"]["uid"])
        order = {x["identifier"]: x["enabled"] for x in reloaded["prompt_order"]}
        self.assertTrue(order["lang_ru"])
        self.assertFalse(order["lang_en"])

    def test_generate_binds_preset_and_override_wins(self):
        status, body = self._post("/api/generate", {
            "branch_uid": "b1", "target_uid": "doc-1", "target_type": "freeform",
            "prompt": "Write a scene", "mode": "Novel",
            "preset_uid": "builtin_genre_mystery",
            "profile_override": {"temperature": 1.1},
        })
        self.assertEqual(status, 200, body)
        kwargs = self.runtime.calls[-1][2]
        self.assertEqual(kwargs.get("preset_uid"), "builtin_genre_mystery")
        self.assertIsNotNone(kwargs.get("core_source"))
        self.assertEqual(kwargs.get("profile_override"), {"temperature": 1.1})
        self.assertIn("temperature", kwargs.get("preset_profile") or {})

    def test_providers_catalog_and_models_routes(self):
        status, body = self._get("/api/providers")
        self.assertEqual(status, 200, body)
        self.assertTrue(body["providers"])
        self.assertIn("active_provider", body)
        blob = json.dumps(body)
        self.assertNotIn("OPENROUTER_API_KEY", blob)
        self.assertNotIn('"api_key":', blob)
        with self.assertRaises(HTTPError) as caught:
            self._get("/api/providers/models?provider_id=nope")
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(HTTPError) as caught:
            self._get("/api/providers/models")
        self.assertEqual(caught.exception.code, 400)

    def test_static_module_delivery(self):
        with urlopen(self.base + "/modules/presets.js", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
        self.assertIn("createPresetsFeature", body)
        self.assertIn("/api/presets/save", body)
        self.assertNotIn(".innerHTML", body)


if __name__ == "__main__":
    unittest.main()

