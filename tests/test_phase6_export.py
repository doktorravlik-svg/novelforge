"""Phase 6 slice 3: Compile/Export (/api/export, exporter, presets)."""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from novelforge_runtime.exporter import (
    EXPORT_FORMATS, build_markdown, list_export_presets, markdown_to_plain_text,
    render_export, resolve_export_preset, safe_export_filename)
from novelforge_runtime.web import create_server

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}


class _Fixture:
    """One branch/story with accepted + latest drafts and one @mention."""

    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        c = self.adapter.db.conn
        c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                  ("p1", "story-1", "Project", "", "{}", 1, 1))
        c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                  ("bk1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
        c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ch1", "bk1", None, 1, 0, "Chapter", "planned", None, None, None,
                   "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc1", "ch1", 1, 0, "Scene One", "planned", None, None, None,
                   "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc2", "ch1", 2, 1, "Scene Two", "planned", None, None, None,
                   "{}", 1, 1))
        c.commit()
        a = self.adapter
        # sc1: generation v1 (accepted) + manual revision child v2 candidate.
        d1 = a.create_draft("b1", "scene", "sc1", "Accepted body mentions @chr_a.",
                            a.get_state_version("b1"), source_type="generation")
        a.accept_draft("b1", "scene", "sc1", d1["draft_uid"],
                       a.get_state_version("b1"))
        d2 = a.create_draft("b1", "scene", "sc1", "Latest body mentions @chr_a.",
                            a.get_state_version("b1"), source_type="revision",
                            parent_draft_uid=d1["draft_uid"])
        self.generation_draft_uid = d1["draft_uid"]
        self.latest_draft_uid = d2["draft_uid"]
        # Ledger name for @chr_a expansion (id in idempotency key like
        # story_aliases()): rec_type character, field_path name.
        c.execute(
            "INSERT INTO ledger (record_uid,branch_uid,rec_type,entity_uid,"
            "field_path,now_value,known_by,idempotency_key,record_version,"
            "lifecycle_state,assertion_status,scope,cause,certainty,"
            "content_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("rec-name-1", "b1", "character", None, "name", "Артём", "[]",
             "b1|character:chr_a|name:1", 1, "active", "active", "mutable",
             "intro", "confirmed", "test-hash"))
        c.commit()

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


def _model(**overrides):
    model = {
        "title": "Book", "mode": "accepted", "branch_uid": "b1",
        "story_uid": "story-1", "include_titles": True, "mark_missing": False,
        "expand_mentions": False, "scene_separator": "\n\n***\n\n",
        "books": [{"book_uid": "bk1", "title": "Book", "chapters": [
            {"chapter_uid": "ch1", "title": "Chapter", "number": 1,
             "content": None, "scenes": [
                 {"scene_uid": "sc1", "title": "Scene One", "number": 1,
                  "content": "First body."},
                 {"scene_uid": "sc2", "title": "Scene Two", "number": 2,
                  "content": "Second body."},
             ]}]}],
        "documents": [],
        "missing": [],
        "provenance": {"scene": {"sc1": {
            "kind": "ai", "tag": "[AI]", "description": "AI Candidate",
            "source_type": "generation", "draft_uid": "d1", "version_no": 1,
            "parent_draft_uid": None, "status": "accepted",
            "chain_draft_uids": ["d1"], "title": "Scene One"}},
            "chapter": {}, "freeform": {}},
    }
    model.update(overrides)
    return model


class CompileBranchTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_accepted_mode_uses_accepted_pointer_and_scopes_story(self):
        a = self.fx.adapter
        a.ensure_branch("b2", "story-2", "chat-2")
        c = a.db.conn
        c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                  ("p2", "story-2", "Other Project", "", "{}", 1, 1))
        c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                  ("bk2", "p2", None, "OtherBook", 0, "planned", "{}", 1, 1))
        c.commit()
        model = a.compile_branch("b1", mode="accepted")
        self.assertEqual(model["story_uid"], "story-1")
        self.assertEqual([b["title"] for b in model["books"]], ["Book"])
        scene = model["books"][0]["chapters"][0]["scenes"][0]
        self.assertEqual(scene["content"], "Accepted body mentions @chr_a.")
        self.assertNotIn("OtherBook", json.dumps(model, ensure_ascii=False))
        prov = model["provenance"]["scene"]["sc1"]
        self.assertEqual(prov["tag"], "[AI]")
        self.assertEqual(prov["draft_uid"], self.fx.generation_draft_uid)
        self.assertEqual(prov["title"], "Scene One")
        self.assertEqual({m["uid"] for m in model["missing"]}, {"sc2"})

    def test_latest_mode_uses_newest_candidate_and_mixed_provenance(self):
        model = self.fx.adapter.compile_branch("b1", mode="latest")
        scene = model["books"][0]["chapters"][0]["scenes"][0]
        self.assertEqual(scene["content"], "Latest body mentions @chr_a.")
        prov = model["provenance"]["scene"]["sc1"]
        self.assertEqual(prov["tag"], "[AI+Author]")
        self.assertEqual(prov["draft_uid"], self.fx.latest_draft_uid)
        self.assertEqual(prov["chain_draft_uids"][0], self.fx.latest_draft_uid)
        self.assertIn(self.fx.generation_draft_uid, prov["chain_draft_uids"])

    def test_expand_mentions_uses_ledger_name(self):
        model = self.fx.adapter.compile_branch(
            "b1", mode="accepted", expand_mentions=True)
        scene = model["books"][0]["chapters"][0]["scenes"][0]
        self.assertEqual(scene["content"], "Accepted body mentions @Артём.")
        plain = self.fx.adapter.compile_branch("b1", mode="accepted")
        first = plain["books"][0]["chapters"][0]["scenes"][0]["content"]
        self.assertIn("@chr_a.", first)

    def test_chapter_scope_and_chapter_level_fallback(self):
        a = self.fx.adapter
        d = a.create_draft("b1", "chapter", "ch1", "Chapter-level body.",
                           a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "chapter", "ch1", d["draft_uid"],
                       a.get_state_version("b1"))
        model = a.compile_branch("b1", mode="accepted", chapter_uid="ch1")
        chapters = model["books"][0]["chapters"]
        self.assertEqual(len(chapters), 1)
        self.assertIsNone(chapters[0]["content"])
        c = a.db.conn
        c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ch2", "bk1", None, 2, 1, "Chapter Two", "planned", None, None,
                   None, "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc3", "ch2", 1, 0, "Scene Three", "planned", None, None, None,
                   "{}", 1, 1))
        c.commit()
        d2 = a.create_draft("b1", "chapter", "ch2", "Second chapter body.",
                            a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "chapter", "ch2", d2["draft_uid"],
                       a.get_state_version("b1"))
        model2 = a.compile_branch("b1", mode="accepted")
        ch2 = [ch for b in model2["books"] for ch in b["chapters"]
               if ch["chapter_uid"] == "ch2"][0]
        self.assertEqual(ch2["content"], "Second chapter body.")
        self.assertNotIn("sc3", {m["uid"] for m in model2["missing"]})
        self.assertEqual(model2["provenance"]["chapter"]["ch2"]["tag"], "[Author]")

    def test_freeform_mode_isolation_and_scope(self):
        a = self.fx.adapter
        doc = a.create_freeform_document("b1", title="Notes")
        draft = a.create_freeform_draft(
            "b1", doc["document_uid"], "Freeform body.",
            a.get_state_version("b1"), source_type="manual")
        a.accept_freeform_draft("b1", doc["document_uid"], draft["draft_uid"],
                                a.get_state_version("b1"))
        model = a.compile_branch("b1", mode="freeform")
        self.assertEqual(model["books"], [])
        self.assertEqual(len(model["documents"]), 1)
        self.assertEqual(model["documents"][0]["content"], "Freeform body.")
        scoped = a.compile_branch("b1", mode="freeform",
                                  document_uid=doc["document_uid"])
        self.assertEqual(len(scoped["documents"]), 1)
        manuscript = a.compile_branch("b1", mode="accepted")
        self.assertEqual(manuscript["documents"], [])
        self.assertNotIn("Freeform body.",
                         json.dumps(manuscript, ensure_ascii=False))

    def test_validation_rejects_bad_inputs(self):
        a = self.fx.adapter
        for kwargs in ({"mode": "bogus"},
                       {"chapter_uid": "ch1", "document_uid": "doc-1"},
                       {"document_uid": "doc-1"},
                       {"mode": "freeform", "chapter_uid": "ch1"},
                       {"include_titles": "yes"},
                       {"expand_mentions": 1},
                       {"scene_separator": "x" * 65}):
            with self.assertRaises(Exception, msg=str(kwargs)):
                a.compile_branch("b1", **kwargs)
        with self.assertRaises(Exception):
            a.compile_branch("no-such-branch")
        with self.assertRaises(Exception):
            a.compile_branch("b1", chapter_uid="no-such-chapter")
        with self.assertRaises(Exception):
            a.compile_branch("b1", mode="freeform",
                             document_uid="no-such-document")


class ExporterRenderTests(unittest.TestCase):
    def test_markdown_titles_separator_and_missing_marker(self):
        model = _model()
        model["books"][0]["chapters"][0]["scenes"][1]["content"] = None
        model["missing"] = [{"target_type": "scene", "uid": "sc2",
                             "title": "Scene Two", "chapter_uid": "ch1"}]
        model["mark_missing"] = True
        md = build_markdown(model)
        self.assertIn("# Book", md)
        self.assertIn("## Book", md)
        self.assertIn("### Chapter", md)
        self.assertIn("#### Scene One", md)
        self.assertIn("First body.", md)
        self.assertIn("no accepted text yet", md)
        self.assertNotIn("Second body.", md)
        full = build_markdown(_model())
        self.assertIn("***", full)
        bare = build_markdown(_model(include_titles=False))
        self.assertNotIn("# Book", bare)
        self.assertIn("First body.", bare)

    def test_plain_text_strips_markdown(self):
        text = markdown_to_plain_text(
            "# Title\n\nSome **bold** and [link](https://example.com) text.\n\n- item\n")
        self.assertIn("Title", text)
        self.assertIn("Some bold and link text.", text)
        self.assertIn("item", text)
        self.assertNotIn("**", text)
        self.assertNotIn("https://example.com", text)

    def test_render_formats_and_filenames(self):
        model = _model(title="My Book: \"Quotes\" & <Tags>")
        for fmt in EXPORT_FORMATS:
            payload, filename, _ct, meta = render_export(model, fmt)
            self.assertTrue(payload, fmt)
            self.assertTrue(filename.endswith("." + fmt), filename)
            self.assertNotIn('"', filename)
            self.assertEqual(meta["format"], fmt)
        self.assertEqual(safe_export_filename("", "md"), "manuscript.md")
        self.assertEqual(safe_export_filename("../../etc", "md"), "etc.md")

    def test_html_escapes_raw_script(self):
        model = _model()
        model["books"][0]["chapters"][0]["scenes"][0]["content"] = \
            "Text <script>alert(1)</script> and **bold**."
        payload, _name, _ct, _meta = render_export(model, "html")
        html = payload.decode("utf-8")
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)

    def test_epub_package_is_well_formed(self):
        payload, filename, content_type, _meta = render_export(_model(), "epub")
        self.assertTrue(filename.endswith(".epub"))
        self.assertEqual(content_type, "application/epub+zip")
        archive = zipfile.ZipFile(io.BytesIO(payload))
        infos = archive.infolist()
        self.assertEqual(infos[0].filename, "mimetype")
        self.assertEqual(infos[0].compress_type, zipfile.ZIP_STORED)
        self.assertEqual(archive.read("mimetype"), b"application/epub+zip")
        for name in archive.namelist():
            if name.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                ET.fromstring(archive.read(name))
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        self.assertIn("<dc:title>Book</dc:title>", opf)
        nav = archive.read("OEBPS/nav.xhtml").decode("utf-8")
        self.assertIn("Chapter", nav)
        chapter = archive.read("OEBPS/ch1.xhtml").decode("utf-8")
        self.assertIn("First body.", chapter)
        self.assertIn("<hr />", chapter)

    def test_epub_escapes_raw_html_and_normalizes_void_tags(self):
        model = _model()
        model["books"][0]["chapters"][0]["scenes"][0]["content"] = \
            "A <script>alert(1)</script> B </br> C & D"
        payload, _n, _c, _m = render_export(model, "epub")
        archive = zipfile.ZipFile(io.BytesIO(payload))
        chapter = archive.read("OEBPS/ch1.xhtml").decode("utf-8")
        self.assertNotIn("<script>alert(1)</script>", chapter)
        self.assertIn("&lt;script&gt;", chapter)
        self.assertNotIn("</br>", chapter)
        ET.fromstring(chapter)

    def test_provenance_zip_companion_and_no_text_leak(self):
        payload, filename, content_type, meta = render_export(
            _model(), "md", include_provenance=True)
        self.assertTrue(filename.endswith(".zip"))
        self.assertEqual(content_type, "application/zip")
        archive = zipfile.ZipFile(io.BytesIO(payload))
        self.assertIn("provenance-summary.md", archive.namelist())
        summary = archive.read("provenance-summary.md").decode("utf-8")
        self.assertIn("[AI]", summary)
        self.assertIn("Scene One", summary)
        manuscript = archive.read(archive.namelist()[0]).decode("utf-8")
        self.assertNotIn("Provenance summary", manuscript)
        self.assertEqual(meta["provenance"], {"ai": 1})

    def test_epub_provenance_folds_into_creator(self):
        payload, _n, _c, meta = render_export(
            _model(), "epub", include_provenance=True)
        archive = zipfile.ZipFile(io.BytesIO(payload))
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        self.assertIn("NovelForge authorship: ai", opf)
        self.assertEqual(meta["provenance"], {"ai": 1})

    def test_presets_catalog_and_alias(self):
        keys = {p["key"] for p in list_export_presets()}
        self.assertEqual(keys, {"beta_readers", "manuscript", "epub_reader",
                                "full_story_bible"})
        key, preset = resolve_export_preset("clean_manuscript")
        self.assertEqual(key, "manuscript")
        self.assertEqual(preset["format"], "html")
        self.assertFalse(preset["include_provenance"])
        key, preset = resolve_export_preset("full_story_bible")
        self.assertEqual(preset["mode"], "latest")
        self.assertTrue(preset["include_provenance"])
        with self.assertRaises(ValueError):
            resolve_export_preset("no-such-preset")
        with self.assertRaises(ValueError):
            render_export(_model(), "docx")


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class _Client:
    provider_name = "mock-provider"

    def health(self):
        return {"model": "mock"}


class ExportHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        self.server = create_server(self.fx.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.fx.close()

    def _post(self, payload, expect_error=False):
        req = Request(self.base + "/api/export",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        try:
            return urlopen(req, timeout=5)
        except HTTPError as exc:
            if expect_error:
                raise
            body = exc.read().decode("utf-8", errors="replace")
            raise AssertionError(
                "POST /api/export failed %s: %s" % (exc.code, body)) from exc

    def test_presets_endpoint(self):
        with urlopen(self.base + "/api/export/presets", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual({p["key"] for p in data["presets"]},
                         {"beta_readers", "manuscript", "epub_reader",
                          "full_story_bible"})
        self.assertEqual(data["formats"], ["md", "txt", "html", "epub"])

    def test_preview_returns_markdown_and_model_without_mutation(self):
        before = self.fx.adapter.get_state_version("b1")
        with self._post({"branch_uid": "b1", "action": "preview",
                         "format": "md", "mode": "accepted",
                         "mark_missing": True}) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertIn("Accepted body mentions", data["preview"]["text"])
        self.assertIn("no accepted text yet", data["preview"]["text"])
        self.assertEqual(data["export"]["missing_count"], 1)
        self.assertEqual(data["model"]["provenance"]["scene"]["sc1"]["tag"],
                         "[AI]")
        self.assertEqual(self.fx.adapter.get_state_version("b1"), before)

    def test_download_disposition_and_epub_bytes(self):
        with self._post({"branch_uid": "b1", "action": "download",
                         "preset": "epub_reader"}) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("attachment", resp.headers.get("Content-Disposition", ""))
            self.assertIn("epub", resp.headers.get("Content-Type", ""))
            body = resp.read()
        archive = zipfile.ZipFile(io.BytesIO(body))
        self.assertEqual(archive.infolist()[0].filename, "mimetype")
        version = self.fx.adapter.get_state_version("b1")
        self.assertIsInstance(version, int)

    def test_preset_alias_and_latest_preview(self):
        with self._post({"branch_uid": "b1", "action": "preview",
                         "preset": "clean_manuscript"}) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["export"]["preset"], "manuscript")
        self.assertEqual(data["export"]["format"], "html")
        self.assertIn("Accepted body mentions", data["preview"]["markdown"])
        with self._post({"branch_uid": "b1", "action": "preview",
                         "preset": "full_story_bible"}) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertIn("Latest body mentions", data["preview"]["markdown"])
        self.assertTrue(data["export"]["include_provenance"])

    def test_validation_errors_are_400_before_adapter(self):
        bad_payloads = [
            {"action": "preview"},
            {"branch_uid": "b1", "format": "docx"},
            {"branch_uid": "b1", "mode": "bogus"},
            {"branch_uid": "b1", "action": "delete"},
            {"branch_uid": "b1", "preset": "nope"},
            {"branch_uid": "b1", "include_titles": "yes"},
            {"branch_uid": "b1", "document_uid": "doc-1"},
            {"branch_uid": "b1", "mode": "freeform", "chapter_uid": "ch1"},
            {"branch_uid": "b1", "chapter_uid": "ch1", "document_uid": "doc-1"},
            {"branch_uid": "b1", "scene_separator": "x" * 65},
        ]
        for payload in bad_payloads:
            with self.assertRaises(HTTPError, msg=str(payload)) as caught:
                self._post(payload, expect_error=True)
            self.assertEqual(caught.exception.code, 400, payload)

    def test_unknown_branch_is_not_success(self):
        with self.assertRaises(HTTPError) as caught:
            self._post({"branch_uid": "no-such-branch", "action": "preview"},
                       expect_error=True)
        self.assertEqual(caught.exception.code, 422)


if __name__ == "__main__":
    unittest.main()

