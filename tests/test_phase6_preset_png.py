"""Phase 6 slice 8: preset PNG cards (tEXt/iTXt transport for PresetStore).

Contract (Plan.md p. 302): JSON preset metadata travels inside PNG
iTXt/tEXt chunks written with stdlib zlib+struct (no Pillow); reading
verifies the PNG signature, the CRC of every chunk, a 2 MB input limit and
the preset structure before anything is written. Read-only baselines
(``NovelForge_v2.2.4.json``, ``presets_catalog.json``) are never exported
or written; the ``.json`` file stays the source of truth.
"""

import base64
import copy
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_runtime.preset_png import (
    MAX_PAYLOAD_BYTES, PNG_SIGNATURE, build_png_card, export_preset_png,
    import_preset_png, parse_png_card, preview_preset_png)
from novelforge_runtime.presets import (
    PRESET_PNG_KEY, PresetError, PresetNotFoundError, PresetReadOnlyError,
    PresetStore)

BASE_PRESET = {
    "name": "Base",
    "version": "2.2.4",
    "prompts": [
        {"identifier": "base", "name": "Base", "role": "system",
         "content": "BASE-CONTENT-SECRET"},
        {"identifier": "post_history", "name": "Post", "role": "system",
         "content": "POST"},
    ],
    "prompt_order": [{"identifier": "base", "enabled": True},
                     {"identifier": "post_history", "enabled": True}],
    "settings_reference": {"temperature": 0.9},
}


def _chunk(chunk_type, data):
    body = chunk_type + data
    return (struct.pack(">I", len(data)) + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))


def _png_with_text_chunk(keyword, text, compressed=False):
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = text.encode("utf-8")
    if compressed:
        data = (keyword.encode("latin-1") + b"\x00" + bytes([1, 0]) + b"\x00"
                + zlib.compress(raw))
        chunk = _chunk(b"iTXt", data)
    else:
        data = keyword.encode("latin-1") + b"\x00" + raw
        chunk = _chunk(b"tEXt", data)
    return (PNG_SIGNATURE + _chunk(b"IHDR", ihdr) + chunk
            + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
            + _chunk(b"IEND", b""))


class PngCardTests(unittest.TestCase):
    def test_roundtrip_preserves_payload(self):
        payload = {"name": "Юникод ✓", "prompts": [{"identifier": "a"}],
                   "novelforge_meta": {"storage_format": "full"}}
        raw = build_png_card(payload)
        self.assertTrue(raw.startswith(PNG_SIGNATURE))
        self.assertEqual(parse_png_card(raw), payload)

    def test_text_chunk_variant_accepted(self):
        payload = {"name": "T", "prompts": []}
        raw = _png_with_text_chunk(
            PRESET_PNG_KEY, json.dumps(payload, ensure_ascii=False))
        self.assertEqual(parse_png_card(raw), payload)

    def test_bad_signature_rejected(self):
        raw = build_png_card({"name": "T"})
        with self.assertRaises(PresetError):
            parse_png_card(b"\x89PNG\r\n\x1a\x00" + raw[8:])

    def test_crc_mismatch_rejected(self):
        raw = bytearray(build_png_card({"name": "T"}))
        raw[-5] ^= 0xFF
        with self.assertRaises(PresetError):
            parse_png_card(bytes(raw))

    def test_missing_chunk_rejected(self):
        raw = _png_with_text_chunk("comment", "hello")
        with self.assertRaises(PresetError):
            parse_png_card(raw)

    def test_truncated_rejected(self):
        raw = build_png_card({"name": "T"})
        with self.assertRaises(PresetError):
            parse_png_card(raw[:20])

    def test_oversized_payload_rejected(self):
        with self.assertRaises(PresetError):
            build_png_card({"name": "x" * (MAX_PAYLOAD_BYTES + 1)})

    def test_preview_is_structure_only(self):
        payload = copy.deepcopy(BASE_PRESET)
        payload["novelforge_meta"] = {"storage_format": "full", "builtin": False}
        preview = preview_preset_png(build_png_card(payload))
        self.assertEqual(preview["prompt_count"], 2)
        self.assertEqual(preview["storage_format"], "full")
        self.assertNotIn("BASE-CONTENT-SECRET", json.dumps(preview))


class _StoreFixture:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.base_path = root / "NovelForge_v2.2.4.json"
        self.base_path.write_text(json.dumps(BASE_PRESET), encoding="utf-8")
        self.catalog_path = root / "presets_catalog.json"
        self.catalog_path.write_text(
            json.dumps({"presets": [{"uid": "catalog_one", "name": "Cat"}]}),
            encoding="utf-8")
        self.user_dir = root / "data" / "presets"
        self.store = PresetStore(self.base_path, self.catalog_path,
                                 self.user_dir)

    def close(self):
        self.tmp.cleanup()


class StorePngTests(unittest.TestCase):
    def setUp(self):
        self.fx = _StoreFixture()

    def tearDown(self):
        self.fx.close()

    def test_export_import_roundtrip_new_uid(self):
        store = self.fx.store
        saved = store.save_user_preset(
            name="My Preset", preset_data=copy.deepcopy(BASE_PRESET),
            storage_format="full")
        png = export_preset_png(store, saved["uid"])
        payload = parse_png_card(png)
        self.assertEqual(payload["novelforge_meta"]["uid"], saved["uid"])
        imported = import_preset_png(store, png)
        self.assertNotEqual(imported["uid"], saved["uid"])
        self.assertEqual(imported["format"], "full")
        resolved = store.get_resolved_preset(imported["uid"])
        self.assertEqual(len(resolved["prompts"]), 2)

    def test_export_rejects_builtin_and_catalog(self):
        for uid in ("builtin_default", "NovelForge_v2.2.4", "catalog_one"):
            with self.assertRaises(PresetReadOnlyError, msg=uid):
                export_preset_png(self.fx.store, uid)

    def test_export_unknown_uid(self):
        with self.assertRaises(PresetNotFoundError):
            export_preset_png(self.fx.store, "user_missing")

    def test_import_drops_payload_uid_and_builtin_marks(self):
        payload = {
            "name": "Forged", "prompts": copy.deepcopy(BASE_PRESET["prompts"]),
            "prompt_order": copy.deepcopy(BASE_PRESET["prompt_order"]),
            "novelforge_meta": {"uid": "builtin_default", "builtin": True,
                                "storage_format": "unknown"},
        }
        imported = import_preset_png(
            self.fx.store, build_png_card(payload))
        self.assertNotEqual(imported["uid"], "builtin_default")
        stored = json.loads((self.fx.user_dir / ("%s.json" % imported["uid"]))
                            .read_text(encoding="utf-8"))
        meta = stored["novelforge_meta"]
        self.assertFalse(meta["builtin"])
        self.assertEqual(meta["storage_format"], "delta")

    def test_import_rejects_payload_without_prompts(self):
        with self.assertRaises(PresetError):
            import_preset_png(self.fx.store, build_png_card({"name": "x"}))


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


class PresetPngHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _StoreFixture()
        import os
        import threading
        from novelforge_adapter import Adapter
        from novelforge_runtime.web import create_server
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db_path = db_path
        registry = {
            "default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"character.name": "mutable",
                       "location.name": "mutable"},
        }
        self.adapter = Adapter(db_path, registry)
        self.server = create_server(self.adapter, _Runtime(), port=0)
        self.server._preset_store = self.fx.store
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.adapter.close()
        import os
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.db_path + suffix)
            except OSError:
                pass
        self.fx.close()

    def _post(self, payload, expect_error=False):
        req = Request(self.base + "/api/presets/png",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, resp.headers, resp.read()
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if expect_error:
                return exc.code, exc.headers, body.encode("utf-8")
            raise

    def test_export_preview_import_over_http(self):
        store = self.fx.store
        saved = store.save_user_preset(
            name="Http Preset", preset_data=copy.deepcopy(BASE_PRESET),
            storage_format="full")
        status, headers, body = self._post(
            {"action": "export", "uid": saved["uid"]})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        encoded = base64.b64encode(body).decode("ascii")
        status, _h, body = self._post(
            {"action": "preview", "png_base64": encoded})
        self.assertEqual(status, 200)
        preview = json.loads(body.decode("utf-8"))["preview"]
        self.assertEqual(preview["prompt_count"], 2)
        self.assertNotIn("BASE-CONTENT-SECRET", body.decode("utf-8"))
        status, _h, body = self._post(
            {"action": "import", "png_base64": encoded})
        self.assertEqual(status, 200)
        result = json.loads(body.decode("utf-8"))["result"]
        self.assertNotEqual(result["uid"], saved["uid"])

    def test_export_builtin_is_forbidden(self):
        status, _h, _body = self._post(
            {"action": "export", "uid": "builtin_default"}, expect_error=True)
        self.assertEqual(status, 403)

    def test_bad_base64_and_bad_crc_rejected(self):
        status, _h, _body = self._post(
            {"action": "preview", "png_base64": "!!!"}, expect_error=True)
        self.assertEqual(status, 400)
        raw = bytearray(build_png_card({"name": "T", "prompts": []}))
        raw[-5] ^= 0xFF
        status, _h, _body = self._post(
            {"action": "preview",
             "png_base64": base64.b64encode(bytes(raw)).decode("ascii")},
            expect_error=True)
        # PresetError is a ValueError -> 400 by the web error mapping.
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
