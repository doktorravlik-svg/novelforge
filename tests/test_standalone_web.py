import hashlib
import json
import threading
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from novelforge_runtime.web import create_server
from novelforge_runtime.diagnostics import RuntimeDiagnostics
from novelforge_adapter.common import SQLiteStore, NotFoundError


class _Adapter:
    def __init__(self):
        self.branches = []
        self.documents = []
        self.drafts = []
        self.version = 1
        self.agent_reports = []
        self.search_calls = []
        self.project_metadata = {"canon_extract_after_accept": False}
        self.canon_extract_calls = []
        self.canon_record_calls = []
        self.repeated_calls = []
        self.scene_split_calls = []
        self.scene_merge_calls = []
        self.project_metadata_calls = []

    def list_branches(self):
        return list(self.branches)

    def get_writing_hierarchy(self, branch_uid):
        return {"story_uid": "s1", "project": None, "series": [], "books": [],
                "arcs": [], "chapters": [], "scenes": []}

    def create_writing_object(self, branch_uid, object_type, title, parent_uid=None):
        return {"object_type": object_type, "title": title, "parent_uid": parent_uid}

    def list_drafts(self, branch_uid, object_type, object_uid):
        return []

    def create_draft(self, branch_uid, object_type, object_uid, content, expected_version, **kwargs):
        return {"draft_uid": "scene-draft", "status": "candidate"}

    def get_scene_timeline(self, branch_uid, chapter_uid):
        return {"branch_uid": branch_uid, "chapter_uid": chapter_uid,
                "scene_count": 1, "scenes": [{"scene_uid": "scene-1"}]}

    def get_continuity_index(self, branch_uid):
        return {"branch_uid": branch_uid, "scope": "explicit_scene_metadata_only",
                "natural_language_inference": False, "characters": [{"id": "char-1"}],
                "locations": [{"id": "loc-1"}], "events": [{"id": "evt-1"}],
                "facts": [{"id": "fact-1"}], "metadata_issues": []}

    def search_narrative(self, branch_uid, query, pov_char=None, participants=None,
                         kinds=None, limit=20, lang=None):
        self.search_calls.append({"branch_uid": branch_uid, "query": query,
                                  "pov_char": pov_char, "kinds": kinds, "limit": limit})
        return [{"branch_uid": branch_uid, "source_kind": "scene_draft",
                 "source_uid": "draft-1", "parent_uid": "scene-1",
                 "title": "Scene", "snippet": "…match…"}][:limit]

    def get_character_location_timeline(self, branch_uid, character_uid, book_uid=None):
        return {"branch_uid": branch_uid, "character_uid": character_uid,
                "scope": "explicit_scene_declarations_only", "natural_language_inference": False,
                "current_locations": ["loc-1"], "location_state_known": True,
                "timeline": [{"scene_uid": "scene-1", "scene_title": "Scene",
                              "evidence": [{"action": "arrived", "location_uid": "loc-1"}]}]}

    def get_event_link_timeline(self, branch_uid, event_id=None):
        return {"branch_uid": branch_uid, "event_id": event_id,
                "scope": "explicit_event_declarations_only", "natural_language_inference": False,
                "link_count": 1, "links": [{"event_id": event_id or "evt-1",
                    "character_uid": "char-1", "location_uid": "loc-1",
                    "story_time": "day-1", "scene_uid": "scene-1"}]}

    def analyze_writing_impact(self, branch_uid, target_type, target_uid):
        return {"branch_uid": branch_uid, "target_type": target_type, "target_uid": target_uid,
                "read_only": True, "model_called": False, "mutates_manuscript": False,
                "mutates_canon": False, "affected_scene_count": 1, "continuity": [],
                "reports": [], "report_counts": {"direct_source": 0, "context_reference": 0,
                    "branch_scope_unknown": 0, "not_stale": 0}}

    def find_repeated_phrases(self, branch_uid, object_type, object_uid, min_stem_len=4):
        self.repeated_calls.append({"branch_uid": branch_uid, "object_type": object_type,
                                    "object_uid": object_uid, "min_stem_len": min_stem_len})
        return {"branch_uid": branch_uid, "repeat_count": 1,
                "repeats": [{"sentence_index": 1, "shared_stems": ["lantern"],
                             "previous": "The lantern swung.", "current": "The lantern fell."}]}


    def get_writing_target(self, branch_uid, object_type, object_uid):
        return {"object": {"title": "Scene"}, "state": {"outline_text": "Goal"},
                "notes": [], "beats": []}

    def audit_writing_target(self, branch_uid, object_type, object_uid):
        return {"finding_count": 0, "findings": [], "scope": "deterministic_structure_and_candidate_integrity",
                "semantic_continuity_checked": False}

    def review_writing_target(self, branch_uid, object_type, object_uid):
        return {"target_type": object_type, "target_uid": object_uid, "finding_count": 0,
                "findings": [], "semantic_prose_review": False, "model_called": False,
                "mutates_manuscript": False, "mutates_candidates": False, "mutates_canon": False}

    def save_writing_outline(self, branch_uid, object_type, object_uid, outline_text, expected_version):
        self.version += 1
        return {"state": {"outline_text": outline_text}}

    def update_writing_metadata(self, branch_uid, object_type, object_uid, fields, expected_version):
        self.version += 1
        return {"object": fields}

    def split_scene_at(self, branch_uid, scene_uid, split_offset, expected_version,
                       reason="", actor="user", title=None):
        self.scene_split_calls.append({
            "branch_uid": branch_uid, "scene_uid": scene_uid,
            "split_offset": split_offset, "expected_version": expected_version,
            "reason": reason, "actor": actor, "title": title})
        self.version += 2
        return {"new_scene_uid": "scene-2", "source_scene_uid": scene_uid,
                "state_version": self.version}

    def merge_scene_with_previous(self, branch_uid, scene_uid, expected_version,
                                  reason="", actor="user"):
        self.scene_merge_calls.append({
            "branch_uid": branch_uid, "scene_uid": scene_uid,
            "expected_version": expected_version, "reason": reason, "actor": actor})
        self.version += 2
        return {"scene_uid": scene_uid, "previous_scene_uid": "scene-1",
                "state_version": self.version}

    def list_freeform_documents(self, branch_uid):
        return [x for x in self.documents if x["branch_uid"] == branch_uid]

    def list_freeform_drafts(self, branch_uid, document_uid):
        return [x for x in self.drafts if x["branch_uid"] == branch_uid and x["document_uid"] == document_uid]

    def ensure_branch(self, branch_uid, story_uid, chat_uid):
        if not any(x["branch_uid"] == branch_uid for x in self.branches):
            self.branches.append({"branch_uid": branch_uid, "story_uid": story_uid,
                                  "chat_uid": chat_uid, "state_version": self.version})

    def create_freeform_document(self, branch_uid, title="", actor="user"):
        doc = {"document_uid": "doc-1", "title": title, "branch_uid": branch_uid}
        self.documents.append(doc)
        return doc

    def create_freeform_draft(self, branch_uid, document_uid, content, expected_version,
                              source_type="manual", parent_draft_uid=None, reason="", actor="user"):
        draft = {"draft_uid": "draft-%d" % (len(self.drafts) + 1), "branch_uid": branch_uid,
                 "document_uid": document_uid, "content": content, "status": "candidate",
                 "source_type": source_type, "parent_draft_uid": parent_draft_uid,
                 "version_no": len(self.drafts) + 1}
        self.drafts.append(draft)
        self.version += 1
        return draft

    def resolve_canon_extract_after_accept(self, branch_uid):
        return bool(self.project_metadata.get("canon_extract_after_accept"))

    def create_canon_proposals_from_candidate(self, branch_uid, target_type,
                                              target_uid, draft_uid,
                                              expected_version, actor="user"):
        self.canon_extract_calls.append({
            "branch_uid": branch_uid, "target_type": target_type,
            "target_uid": target_uid, "draft_uid": draft_uid,
            "expected_version": expected_version, "actor": actor})
        return {"created": ["cprop-fake"], "count": 1, "existing": 0}

    def create_canon_proposals_from_records(self, branch_uid, target_type,
                                            target_uid, draft_uid, records,
                                            expected_version, actor="user",
                                            rationale=None):
        self.canon_record_calls.append({
            "branch_uid": branch_uid, "target_type": target_type,
            "target_uid": target_uid, "draft_uid": draft_uid,
            "records": records, "expected_version": expected_version,
            "actor": actor, "rationale": rationale})
        return {"created": ["cprop-rec"], "count": 1, "existing": 0}

    def update_project_metadata(self, branch_uid, fields, expected_version):
        self.project_metadata_calls.append({
            "branch_uid": branch_uid, "fields": dict(fields),
            "expected_version": expected_version})
        self.project_metadata.update(fields)
        self.version += 1
        return {"project": {"metadata": dict(self.project_metadata)}}

    def list_canon_proposals(self, branch_uid, status=None, target_type=None,
                             target_uid=None):
        return []

    def get_state_version(self, branch_uid):
        return self.version

    def save_agent_report(self, report):
        item = dict(report)
        item["report_uid"] = "areport-" + str(len(self.agent_reports) + 1)
        item["persisted"] = True
        self.agent_reports.append(item)
        return item

    def list_agent_reports(self, branch_uid, role_id=None, limit=50):
        return [x for x in self.agent_reports if x["branch_uid"] == branch_uid][:limit]

    def get_agent_report(self, branch_uid, report_uid):
        for item in self.agent_reports:
            if item["branch_uid"] == branch_uid and item["report_uid"] == report_uid:
                return item
        raise NotFoundError("unknown Agent Report for this branch")

    def review_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version, **kwargs):
        return self._change(draft_uid, "review")

    def reject_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version, **kwargs):
        return self._change(draft_uid, "rejected")

    def accept_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version, **kwargs):
        return self._change(draft_uid, "accepted")

    def _change(self, uid, status):
        for draft in self.drafts:
            if draft["draft_uid"] == uid:
                draft["status"] = status
                self.version += 1
                return draft
        raise ValueError("unknown draft")


class _Client:
    provider_name = "mock-provider"
    def __init__(self):
        self.block = False
        self.cancel_seen = False
        self.started = threading.Event()
    def health(self):
        return {"model": "mock"}
    def chat(self, messages, model, profile=None, stream=False, on_update=None,
             cancel_event=None, request_uid=None):
        self.started.set()
        if on_update:
            on_update("Mock role report")
        if self.block:
            while cancel_event is not None and not cancel_event.is_set():
                time.sleep(0.005)
            self.cancel_seen = True
            raise RuntimeError("mock provider cancelled")
        return "Mock role report"


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile = {"temperature": 0.7}
        self.context_budget = 1000
        self.calls = []
        self.adapter = None

    @staticmethod
    def _context_text(context):
        return ""

    def _build_context(self, branch_uid, mode, task, target_type, target_uid, pov_char,
                       participants, budget, selected_draft_uid=None, include_notes=True,
                       include_beats=False, scene_window=1):
        return {"blocks": [{"rec_type": "writing_target", "field_path": target_type,
                            "now_value": "Preview"}], "source_map": [], "dropped": [],
                "est_tokens": 42, "layers": {}, "fail_closed": False}

    def cancel_generation(self, request_uid):
        return request_uid == "req-active"

    def generate(self, branch_uid, prompt, **kwargs):
        self.calls.append((branch_uid, prompt, kwargs))
        return {"result": {"draft_uid": "draft-generated"}, "raw_response": "A scene."}


class AuthoringWebTests(unittest.TestCase):
    def setUp(self):
        self.adapter = _Adapter()
        self.runtime = _Runtime()
        self.runtime.adapter = self.adapter
        self.server = create_server(self.adapter, self.runtime, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = Request(self.base + path, data=data,
                      headers={"Content-Type": "application/json"} if data is not None else {})
        with urlopen(req, timeout=3) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_health_exposes_koboldcpp_version_and_records_safe_capabilities(self):
        with tempfile.TemporaryDirectory() as temp:
            diagnostics = RuntimeDiagnostics(Path(temp) / "runtime.jsonl")
            self.runtime.client.provider_name = "koboldcpp"
            self.runtime.client.diagnostics = diagnostics
            self.runtime.client.version_info = lambda: {
                "available": True, "version": "1.126",
                "capabilities": {"llm": True, "vision": False, "jinja": True}
            }
            status, payload = self.request("/api/health")
            self.assertEqual(status, 200)
            self.assertEqual(payload["provider"]["version_info"]["version"], "1.126")
            self.assertEqual(payload["koboldcpp"]["version_info"]["version"], "1.126")
            event = diagnostics.snapshot()["events"][-1]
            self.assertEqual(event["event"], "provider_version_detected")
            self.assertEqual(event["provider_version"], "1.126")
            self.assertEqual(event["provider_capabilities"], "jinja,llm")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE", raw)

    def test_browser_diagnostics_endpoint_records_only_allowlisted_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            diagnostics = RuntimeDiagnostics(Path(temp) / "runtime.jsonl")
            self.runtime.client.diagnostics = diagnostics
            status, payload = self.request("/api/diagnostics/ui", {
                "event_type": "window_error",
                "error_type": "TypeError",
                "source": "C:\\private\\project\\app.js",
                "line": 17,
                "column": 4,
                "message": "PRIVATE PROMPT AND MANUSCRIPT",
                "stack": "PRIVATE STACK",
            })
            self.assertEqual(status, 202)
            self.assertTrue(payload["recorded"])
            events = diagnostics.snapshot()["events"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event"], "ui_error")
            self.assertEqual(events[0]["stage"], "browser")
            self.assertEqual(events[0]["route"], "app.js")
            self.assertEqual(events[0]["error_type"], "TypeError")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE", raw)
            self.assertNotIn("project", raw)

    def test_early_asset_load_failures_are_logged_without_full_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            diagnostics = RuntimeDiagnostics(Path(temp) / "runtime.jsonl")
            self.runtime.client.diagnostics = diagnostics
            status, payload = self.request("/api/diagnostics/ui", {
                "event_type": "asset_load_error",
                "error_type": "AssetLoadError",
                "source": "C:\\private\\project\\modules\\app.js",
                "message": "PRIVATE SOURCE",
            })
            self.assertEqual(status, 202)
            self.assertTrue(payload["recorded"])
            event = diagnostics.snapshot()["events"][0]
            self.assertEqual(event["event"], "ui_error")
            self.assertEqual(event["route"], "app.js")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertNotIn("private", raw.lower())
            self.assertNotIn("PRIVATE", raw)

    def test_api_validation_failures_are_logged_without_error_message(self):
        with tempfile.TemporaryDirectory() as temp:
            diagnostics = RuntimeDiagnostics(Path(temp) / "runtime.jsonl")
            self.runtime.client.diagnostics = diagnostics
            request = Request(self.base + "/api/branches",
                data=json.dumps({"branch_uid": "only-one-field"}).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            with self.assertRaises(HTTPError) as caught:
                urlopen(request, timeout=3)
            self.assertEqual(caught.exception.code, 400)
            events = diagnostics.snapshot()["events"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event"], "api_request_failed")
            self.assertEqual(events[0]["route"], "/api/branches")
            self.assertEqual(events[0]["http_status"], 400)
            self.assertEqual(events[0]["error_type"], "ValueError")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertNotIn("only-one-field", raw)

    def test_sqlite_transaction_lock_spans_full_transaction(self):
        store = SQLiteStore(":memory:")
        store.exec("CREATE TABLE sample (value INTEGER)")
        started = threading.Event()
        completed = threading.Event()
        errors = []

        def reader():
            started.set()
            try:
                store.query("SELECT 1")
            except Exception as exc:
                errors.append(exc)
            finally:
                completed.set()

        store.begin()
        worker = threading.Thread(target=reader)
        worker.start()
        self.assertTrue(started.wait(1))
        time.sleep(0.05)
        self.assertFalse(completed.is_set(), "reader interleaved with an open transaction")
        store.commit()
        worker.join(timeout=2)
        self.assertTrue(completed.is_set())
        self.assertEqual(errors, [])
        store.close()

    def test_oversized_request_body_returns_payload_too_large(self):
        # Advertise an oversized body without transmitting megabytes: the server
        # must reject from Content-Length before trying to read the request payload.
        req = Request(self.base + "/api/branches", data=b"",
                      headers={"Content-Type": "application/json",
                               "Content-Length": str(2 * 1024 * 1024 + 1)})
        with self.assertRaises(HTTPError) as caught:
            urlopen(req, timeout=3)
        self.assertEqual(caught.exception.code, 413)

    def test_continuity_index_api_is_branch_scoped_and_explicit(self):
        status, result = self.request("/api/continuity/index?branch_uid=b1")
        self.assertEqual(status, 200)
        self.assertEqual(result["index"]["branch_uid"], "b1")
        self.assertFalse(result["index"]["natural_language_inference"])
        self.assertEqual(result["index"]["characters"][0]["id"], "char-1")

    def test_search_api_is_branch_scoped_and_forwards_pov_acl(self):
        status, result = self.request(
            "/api/search?branch_uid=b1&q=lantern&limit=5&kinds=scene_draft,ledger&pov_char=char-1")
        self.assertEqual(status, 200)
        self.assertEqual(result["results"][0]["source_uid"], "draft-1")
        self.assertEqual(self.adapter.search_calls, [{
            "branch_uid": "b1", "query": "lantern", "pov_char": "char-1",
            "kinds": ["scene_draft", "ledger"], "limit": 5}])

    def test_search_api_requires_branch_and_query(self):
        with self.assertRaises(HTTPError) as ctx:
            self.request("/api/search?q=lantern")
        self.assertEqual(ctx.exception.code, 400)
        status, result = self.request("/api/search?branch_uid=b1&q=")
        self.assertEqual(status, 200)
        self.assertEqual(result["results"], [])
        self.assertEqual(self.adapter.search_calls, [])

    def test_serves_ui_and_lists_empty_branches(self):
        with urlopen(self.base + "/", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Authoring Desk", response.read().decode("utf-8"))
        _, result = self.request("/api/branches")
        self.assertEqual(result["branches"], [])

    def test_serves_external_ui_assets_with_restricted_csp(self):
        with urlopen(self.base + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
            policy = response.headers.get("Content-Security-Policy", "")
            self.assertIn("script-src 'self'", policy)
            self.assertIn("style-src 'self' 'unsafe-inline'", policy)
            self.assertIn('<script src="/modules/diagnostics-bootstrap.js"></script>', html)
            self.assertLess(html.index('<script src="/modules/diagnostics-bootstrap.js"></script>'), html.index('<script src="/vendor/marked-18.4.0.umd.js"></script>'))
            self.assertIn('<script src="/vendor/marked-18.4.0.umd.js"></script>', html)
            self.assertIn('<script src="/vendor/purify-3.5.1.min.js"></script>', html)
            self.assertIn('<script type="module" src="/app.js"></script>', html)
            self.assertIn('<link rel="stylesheet" href="/style.css">', html)
            self.assertNotIn("<style>", html)
            self.assertNotIn("<script>", html)
        for path, content_type, marker in (
            ("/app.js", "text/javascript", 'import { api }'),
            ("/modules/api.js", "text/javascript", "export async function api("),
            ("/modules/dom.js", "text/javascript", "export const $"),
            ("/modules/state.js", "text/javascript", "export const state"),
            ("/modules/navigator.js", "text/javascript", "export function createNavigator"),
            ("/modules/editor.js", "text/javascript", "export function createEditor"),
            ("/modules/agents.js", "text/javascript", "export function createAgentFeature"),
            ("/modules/markdown.js", "text/javascript", "export function renderMarkdownFragment"),
            ("/modules/diagnostics-bootstrap.js", "text/javascript", "reportAssetFailure"),
            ("/modules/shortcuts.js", "text/javascript", "export function handleWorkspaceShortcut"),
            ("/modules/mentions.js", "text/javascript", "export function createMentionFeature"),
            ("/modules/lore.js", "text/javascript", "export function createLoreFeature"),
            ("/modules/canon.js", "text/javascript", "export function createCanonFeature"),
            ("/modules/workspace.js", "text/javascript", "export function createWorkspaceFeature"),
            ("/modules/palette.js", "text/javascript", "export function createPaletteFeature"),
            ("/modules/continuity.js", "text/javascript", "export function createContinuityFeature"),
            ("/modules/highlights.js", "text/javascript", "export function createHighlightFeature"),
            ("/modules/details.js", "text/javascript", "export function createDetailsFeature"),
            ("/modules/statusboard.js", "text/javascript", "export function createStatusBoardFeature"),
            ("/vendor/marked-18.4.0.umd.js", "text/javascript", "marked v18.4.0"),
            ("/vendor/purify-3.5.1.min.js", "text/javascript", "DOMPurify 3.5.1"),
            ("/vendor/i18n/ru.umd.js", "text/javascript", "Locale_ru"),
            ("/vendor/i18n/uk.umd.js", "text/javascript", "Locale_uk"),
            ("/vendor/i18n/de.umd.js", "text/javascript", "Locale_de"),
            ("/vendor/i18n/fr.umd.js", "text/javascript", "Locale_fr"),
            ("/vendor/i18n/es.umd.js", "text/javascript", "Locale_es"),
            ("/vendor/i18n/id.umd.js", "text/javascript", "Locale_id"),
            ("/vendor/i18n/ja.umd.js", "text/javascript", "Locale_ja"),
            ("/vendor/i18n/ko.umd.js", "text/javascript", "Locale_ko"),
            ("/vendor/i18n/vi.umd.js", "text/javascript", "Locale_vi"),
            ("/vendor/i18n/zh.umd.js", "text/javascript", "Locale_zh"),
            ("/vendor/icons.svg", "image/svg+xml", "<symbol"),
            ("/modules/help.js", "text/javascript", "export function createHelpFeature"),
            ("/modules/sceneblueprint.js", "text/javascript", "export function createSceneBlueprintFeature"),
            ("/modules/scenehud.js", "text/javascript", "export function createSceneHudFeature"),
            ("/modules/regexpost.js", "text/javascript", "export function createRegexPostFeature"),
            ("/diff.js", "text/javascript", "diffLines"),
            ("/locales/regions.json", "application/json", "\"en-US\":"),
            ("/locales/de.json", "application/json", "\"label\": \"Deutsch\""),
            ("/locales/fr.json", "application/json", "Français"),
            ("/style.css", "text/css", ":root{"),
            ("/patch-mobile.css", "text/css", "nf-patch-mobile"),
        ):
            with urlopen(self.base + path, timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(content_type, response.headers.get("Content-Type", ""))
                self.assertIn(marker, response.read().decode("utf-8"))
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/web.py", timeout=3)
        self.assertEqual(caught.exception.code, 404)

        vendor = Path(__file__).resolve().parents[1] / "novelforge_runtime" / "web" / "vendor"
        manifest = json.loads((vendor / "vendor-manifest.json").read_text(encoding="utf-8"))
        for package in manifest["packages"]:
            payload = (vendor / package["asset_file"]).read_bytes()
            self.assertEqual(len(payload), package["asset_size_bytes"])
            self.assertEqual(hashlib.sha256(payload).hexdigest(), package["asset_sha256"])

    def test_serves_font_subsets(self):
        for name in ("Literata-400", "Literata-700", "Inter-400", "Inter-700"):
            path = f"/vendor/fonts/woff2/{name}.woff2"
            with urlopen(self.base + path, timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertIn("font/woff2", response.headers.get("Content-Type", ""))
                payload = response.read()
            self.assertEqual(payload[:4], b"wOF2", f"{name} is not a WOFF2 archive")
            self.assertGreater(len(payload), 10000)

    def test_font_faces_use_self_hosted_subsets(self):
        css = (Path(__file__).resolve().parents[1] / "novelforge_runtime" / "web" / "style.css").read_text(encoding="utf-8")
        manifest = json.loads((Path(__file__).resolve().parents[1] / "novelforge_runtime" / "web" / "vendor" / "vendor-manifest.json").read_text(encoding="utf-8"))
        font_packages = {p["asset_file"]: p for p in manifest["packages"] if p["asset_file"].startswith("fonts/woff2/")}
        self.assertEqual(len(font_packages), 4)
        per_family: dict[str, int] = {}
        for rel, entry in font_packages.items():
            per_family[rel.split("/")[-1].rsplit("-", 1)[0]] = per_family.get(rel.split("/")[-1].rsplit("-", 1)[0], 0) + entry["asset_size_bytes"]
            self.assertIn("budget_bytes", entry)
            self.assertLessEqual(entry["asset_size_bytes"], entry["budget_bytes"])
        for family, total in per_family.items():
            self.assertLessEqual(total, 100000, f"{family} exceeds its 100 KB budget")
        for family in ("Literata", "Inter"):
            for weight in (400, 700):
                rel = f"fonts/woff2/{family}-{weight}.woff2"
                self.assertIn(rel, font_packages)
                entry = font_packages[rel]
                self.assertEqual(entry["license"], "SIL OFL 1.1")
                self.assertEqual(entry["loading"], "eager")
                self.assertEqual(entry["runtime_imports"], [])
                self.assertEqual(entry["bundled_dependencies"], [])
                self.assertEqual(entry["style_mode"], None)
                self.assertIn(f"url('/vendor/fonts/woff2/{family}-{weight}.woff2')", css)
                self.assertIn(f"font-weight: {weight};", css)
        # Cyrillic must be covered by unicode-range, not by a local() preference.
        self.assertNotIn("local('Literata')", css)
        self.assertNotIn("local('Inter')", css)
        self.assertLessEqual(css.count("U+0400-052F"), 8)
        for family in ("Literata", "Inter"):
            self.assertIn(f"font-family: '{family}';", css)
        # Atkinson remains local()-only pending the accessibility audit.
        atkinson = css[css.index("Atkinson Hyperlegible Next"):css.index("Atkinson Hyperlegible Next") + 400]
        self.assertIn("local(", atkinson)

    def test_branch_document_and_draft_workflow(self):
        status, _ = self.request("/api/branches", {"branch_uid": "b1", "story_uid": "s1", "chat_uid": "standalone"})
        self.assertEqual(status, 201)
        status, doc = self.request("/api/documents", {"branch_uid": "b1", "title": "My novel"})
        self.assertEqual(status, 201)
        document_uid = doc["document"]["document_uid"]
        _, docs = self.request("/api/documents?branch_uid=b1")
        self.assertEqual(len(docs["documents"]), 1)
        status, manual = self.request("/api/drafts/manual", {
            "branch_uid": "b1", "document_uid": document_uid,
            "content": "First version", "reason": "initial text"})
        self.assertEqual(status, 201)
        draft_uid = manual["draft"]["draft_uid"]
        self.request("/api/drafts/" + draft_uid + "/review", {
            "branch_uid": "b1", "document_uid": document_uid})
        _, drafts = self.request("/api/drafts?branch_uid=b1&document_uid=" + document_uid)
        self.assertEqual(drafts["drafts"][0]["status"], "review")

    def test_hierarchy_api_lists_and_creates_project(self):
        self.adapter.ensure_branch("b1", "s1", "standalone")
        _, result = self.request("/api/hierarchy?branch_uid=b1")
        self.assertIsNone(result["hierarchy"]["project"])
        status, created = self.request("/api/hierarchy", {
            "branch_uid": "b1", "object_type": "project", "title": "Novel"})
        self.assertEqual(status, 201)
        self.assertEqual(created["object"]["title"], "Novel")

    def test_writing_details_context_preview_and_audit_routes(self):
        self.adapter.ensure_branch("b1", "s1", "standalone")
        _, details = self.request("/api/writing/details?branch_uid=b1&target_type=scene&target_uid=sc1")
        self.assertEqual(details["details"]["object"]["title"], "Scene")
        _, audit = self.request("/api/audit?branch_uid=b1&target_type=scene&target_uid=sc1")
        self.assertFalse(audit["audit"]["semantic_continuity_checked"])
        _, context = self.request("/api/context?branch_uid=b1&target_type=scene&target_uid=sc1")
        self.assertEqual(context["context"]["estimated_tokens"], 42)
        self.assertEqual(context["context"]["blocks"][0]["now_value"], "Preview")

    def test_editorial_review_route_is_read_only(self):
        self.adapter.ensure_branch("b1", "s1", "standalone")
        _, result = self.request("/api/editorial-review?branch_uid=b1&target_type=scene&target_uid=sc1")
        self.assertFalse(result["review"]["semantic_prose_review"])
        self.assertFalse(result["review"]["model_called"])
        self.assertFalse(result["review"]["mutates_manuscript"])
        self.assertFalse(result["review"]["mutates_candidates"])
        self.assertFalse(result["review"]["mutates_canon"])

    def test_writing_save_route_uses_optimistic_version(self):
        self.adapter.ensure_branch("b1", "s1", "standalone")
        status, result = self.request("/api/writing/save", {"branch_uid": "b1",
            "target_type": "chapter", "target_uid": "ch1", "expected_version": 1,
            "action": "outline", "outline_text": "Chapter purpose"})
        self.assertEqual(status, 200)
        self.assertEqual(result["state_version"], 2)

    def test_character_location_timeline_route(self):
        _, result = self.request("/api/continuity/locations?branch_uid=b1&character_uid=char-1")
        self.assertEqual(result["timeline"]["current_locations"], ["loc-1"])
        self.assertFalse(result["timeline"]["natural_language_inference"])

    def test_event_link_timeline_route(self):
        _, result = self.request("/api/continuity/events?branch_uid=b1&event_id=evt-1")
        self.assertEqual(result["timeline"]["links"][0]["event_id"], "evt-1")

    def test_impact_analysis_route_is_read_only(self):
        _, result = self.request("/api/impact?branch_uid=b1&target_type=scene&target_uid=scene-1")
        self.assertTrue(result["impact"]["read_only"])
        self.assertFalse(result["impact"]["model_called"])

    def test_repeated_phrases_route_is_read_only_and_validates(self):
        # Phase 7 slice 2: stems feed the editor highlight overlay; the route
        # must validate at the HTTP boundary (400 before the adapter), clamp
        # min_stem_len via _query_int (default 4, range 1-32), and stay read-only.
        status, result = self.request(
            "/api/repeated-phrases?branch_uid=b1&target_type=scene&target_uid=sc1")
        self.assertEqual(status, 200)
        self.assertEqual(result["repeats"]["repeats"][0]["shared_stems"], ["lantern"])
        self.assertEqual(self.adapter.repeated_calls, [{
            "branch_uid": "b1", "object_type": "scene", "object_uid": "sc1",
            "min_stem_len": 4}])
        # Chapter is a valid target type as well.
        status, _ = self.request(
            "/api/repeated-phrases?branch_uid=b1&target_type=chapter&target_uid=ch1&min_stem_len=6")
        self.assertEqual(status, 200)
        self.assertEqual(self.adapter.repeated_calls[-1]["min_stem_len"], 6)
        # Out-of-range min_stem_len clamps instead of erroring.
        status, _ = self.request(
            "/api/repeated-phrases?branch_uid=b1&target_type=scene&target_uid=sc1&min_stem_len=999")
        self.assertEqual(status, 200)
        self.assertEqual(self.adapter.repeated_calls[-1]["min_stem_len"], 32)
        status, _ = self.request(
            "/api/repeated-phrases?branch_uid=b1&target_type=scene&target_uid=sc1&min_stem_len=0")
        self.assertEqual(status, 200)
        self.assertEqual(self.adapter.repeated_calls[-1]["min_stem_len"], 1)
        calls_before = len(self.adapter.repeated_calls)
        for path, needle in (
                ("/api/repeated-phrases?target_type=scene&target_uid=sc1",
                 "branch_uid, target_type (scene/chapter) and target_uid are required"),
                ("/api/repeated-phrases?branch_uid=b1&target_type=scene&target_uid=",
                 "branch_uid, target_type (scene/chapter) and target_uid are required"),
                ("/api/repeated-phrases?branch_uid=b1&target_type=bogus&target_uid=sc1",
                 "branch_uid, target_type (scene/chapter) and target_uid are required"),
                ("/api/repeated-phrases?branch_uid=b1&target_uid=sc1",
                 "branch_uid, target_type (scene/chapter) and target_uid are required"),
                ("/api/repeated-phrases?branch_uid=b1&target_type=scene&target_uid=sc1&min_stem_len=abc",
                 "min_stem_len must be an integer")):
            with self.assertRaises(HTTPError) as caught:
                self.request(path)
            self.assertEqual(caught.exception.code, 400, path)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], needle, path)
        # Validation failures must never reach the adapter.
        self.assertEqual(len(self.adapter.repeated_calls), calls_before)

    def test_scene_timeline_route(self):
        _, result = self.request("/api/writing/timeline?branch_uid=b1&chapter_uid=chapter-1")
        self.assertEqual(result["timeline"]["scene_count"], 1)
        self.assertEqual(result["timeline"]["scenes"][0]["scene_uid"], "scene-1")

    def test_provider_probe_checks_real_response_without_creating_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            diagnostics = RuntimeDiagnostics(Path(temp) / "runtime.jsonl")
            self.runtime.client.diagnostics = diagnostics
            before = list(self.adapter.drafts)
            _, result = self.request("/api/provider/test", {})
            probe = result["provider_test"]
            self.assertTrue(probe["ok"])
            self.assertTrue(probe["response_received"])
            self.assertFalse(probe["candidate_created"])
            self.assertFalse(probe["manuscript_changed"])
            self.assertEqual(self.adapter.drafts, before)
            event = diagnostics.snapshot()["events"][-1]
            self.assertEqual(event["event"], "provider_probe_completed")
            self.assertTrue(event["request_uid"].startswith("provider-probe-"))
            self.assertEqual(event["result_kind"], "non_empty")
            raw = diagnostics.path.read_text(encoding="utf-8")
            self.assertNotIn("Reply with exactly OK", raw)
            self.assertNotIn("Mock role report", raw)

    def test_generation_cancel_route(self):
        _, result = self.request("/api/generate/cancel", {"request_uid": "req-active"})
        self.assertTrue(result["cancelled"])
        _, result = self.request("/api/generate/cancel", {"request_uid": "unknown"})
        self.assertFalse(result["cancelled"])

    def test_generation_can_target_scene_or_chapter(self):
        self.request("/api/generate", {"branch_uid": "b1", "target_type": "scene",
            "target_uid": "scene-1", "prompt": "Write scene"})
        call = self.runtime.calls[-1][2]
        self.assertEqual(call["target_type"], "scene")
        self.assertEqual(call["target_uid"], "scene-1")

    def test_generation_route_passes_validated_runtime_profile_override(self):
        payload = {"branch_uid": "b1", "document_uid": "doc-1", "prompt": "Write a scene",
                   "profile_override": {"temperature": 1.1, "top_p": 0.91}}
        self.request("/api/generate", payload)
        override = self.runtime.calls[-1][2]["profile_override"]
        self.assertEqual(override, {"temperature": 1.1, "top_p": 0.91})

    def test_profiles_api_lists_loaded_profiles(self):
        self.runtime.profile_name = "balanced"
        self.runtime.profiles = {"stable": {"temperature": 0.7}, "balanced": {"temperature": 0.95}}
        _, result = self.request("/api/profiles")
        self.assertEqual(result["active"], "balanced")
        self.assertEqual(result["profiles"], self.runtime.profiles)

    def test_generation_routes_through_runtime_and_revision_source(self):
        payload = {"branch_uid": "b1", "document_uid": "doc-1", "prompt": "Write a scene",
                   "mode": "Novel", "selected_draft_uid": "draft-parent"}
        self.request("/api/generate", payload)
        self.assertEqual(self.runtime.calls[0][2]["task"], "revision")
        self.assertEqual(self.runtime.calls[0][2]["selected_draft_uid"], "draft-parent")

    def test_generate_normalizes_ui_mode_and_forwards_pov_output_lang(self):
        # Phase 4: the UI sends novel|co_writer|universal; the runtime needs
        # Novel|Co-writer|Universal, and pov_char/output_lang must travel.
        for ui_mode, runtime_mode in (("novel", "Novel"), ("co_writer", "Co-writer"),
                                      ("universal", "Universal")):
            self.request("/api/generate", {"branch_uid": "b1", "target_type": "scene",
                "target_uid": "scene-1", "prompt": "Write scene", "mode": ui_mode,
                "pov_char": "chr_watson", "output_lang": "Russian"})
            call = self.runtime.calls[-1][2]
            self.assertEqual(call["mode"], runtime_mode, ui_mode)
            self.assertEqual(call["pov_char"], "chr_watson")
            self.assertEqual(call["output_lang"], "Russian")

    def test_generate_freeform_forces_pov_none(self):
        # Phase 4 regression: a stale scene POV must never reach Freeform.
        self.request("/api/generate", {"branch_uid": "b1", "target_type": "freeform",
            "target_uid": "doc-1", "prompt": "Write prose", "pov_char": "chr_watson",
            "output_lang": "Ukrainian"})
        call = self.runtime.calls[-1][2]
        self.assertIsNone(call["pov_char"])
        self.assertEqual(call["output_lang"], "Ukrainian")

    def test_context_preview_returns_effective_pov_and_output_lang(self):
        _, scene = self.request("/api/context?branch_uid=b1&target_type=scene&target_uid=sc1"
                                "&mode=novel&pov_char=chr_watson&output_lang=German")
        self.assertEqual(scene["context"]["mode"], "Novel")
        self.assertEqual(scene["context"]["pov_char"], "chr_watson")
        self.assertEqual(scene["context"]["output_lang"], "German")
        # Freeform preview clears POV; project metadata supplies the default.
        self.adapter.get_writing_hierarchy = lambda branch_uid: {
            "story_uid": "s1", "project": {"metadata": {"output_lang": "French"}},
            "series": [], "books": [], "arcs": [], "chapters": [], "scenes": []}
        _, freeform = self.request("/api/context?branch_uid=b1&target_type=freeform&target_uid=doc-1"
                                   "&pov_char=chr_watson")
        self.assertIsNone(freeform["context"]["pov_char"])
        self.assertEqual(freeform["context"]["output_lang"], "French")

    def test_agent_role_run_normalizes_ui_mode_and_forwards_pov_language(self):
        # agents.js sends novel|co_writer|universal plus the Generate POV /
        # prose language; the endpoint must accept and forward both.
        status, _ = self.request("/api/agent-roles/run", {
            "role_id": "writer", "branch_uid": "b1", "prompt": "Write the next scene",
            "target_type": "scene", "target_uid": "scene-1", "mode": "co_writer",
            "pov_char": "chr_watson", "output_lang": "Russian",
            "request_uid": "phase4-role", "stream": False})
        self.assertEqual(status, 202)
        job = None
        for _ in range(50):
            _, snapshot = self.request("/api/agent-roles/status?request_uid=phase4-role")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "completed", job)
        self.assertEqual(job["agent_role"]["kind"], "candidate")
        writer_kwargs = self.runtime.calls[-1][2]
        self.assertEqual(writer_kwargs["mode"], "Co-writer")
        self.assertEqual(writer_kwargs["pov_char"], "chr_watson")
        self.assertEqual(writer_kwargs["output_lang"], "Russian")

    def test_agent_roles_list_and_planner_report_api_with_progress(self):
        _, roles = self.request("/api/agent-roles")
        self.assertEqual({item["role_id"] for item in roles["roles"]},
                         {"planner", "writer", "continuity_editor", "line_editor", "reader"})
        status, result = self.request("/api/agent-roles/run", {
            "role_id": "planner", "branch_uid": "b1",
            "prompt": "Suggest three scene directions", "request_uid": "role-123", "stream": True})
        self.assertEqual(status, 202)
        self.assertEqual(result["request_uid"], "role-123")
        job = None
        for _ in range(30):
            _, snapshot = self.request("/api/agent-roles/status?request_uid=role-123")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "completed", job)
        report = job["agent_role"]
        self.assertEqual(report["kind"], "report")
        self.assertEqual(report["provider"], "mock-provider")
        self.assertEqual(report["request_uid"], "role-123")
        self.assertFalse(report["mutates_manuscript"])
        self.assertFalse(report["mutates_canon"])
        self.assertEqual(report["report"], "Mock role report")
        self.assertGreaterEqual(job["progress_chars"], len("Mock role report"))

    def test_agent_role_cancel_interrupts_background_job(self):
        self.runtime.client.block = True
        status, started = self.request("/api/agent-roles/run", {
            "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
            "request_uid": "role-cancel-me", "stream": True})
        self.assertEqual(status, 202)
        _, cancelled = self.request("/api/agent-roles/cancel", {"request_uid": "role-cancel-me"})
        self.assertTrue(cancelled["cancelled"])
        job = None
        for _ in range(30):
            _, snapshot = self.request("/api/agent-roles/status?request_uid=role-cancel-me")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "cancelled", job)

    def test_agent_role_api_rejects_unknown_role(self):
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/agent-roles/run", {
                "role_id": "unknown", "branch_uid": "b1", "prompt": "Run"})
        self.assertEqual(caught.exception.code, 400)

    def test_agent_report_save_requires_server_cached_result_and_history(self):
        status, run = self.request("/api/agent-roles/run", {
            "role_id": "planner", "branch_uid": "b1",
            "prompt": "Suggest a scene direction", "request_uid": "persist-me"})
        self.assertEqual(status, 202)
        job = None
        for _ in range(30):
            _, snapshot = self.request("/api/agent-roles/status?request_uid=persist-me")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "completed", job)
        self.assertEqual(job["agent_role"]["kind"], "report")
        status, saved = self.request("/api/agent-reports/save", {"request_uid": "persist-me"})
        self.assertEqual(status, 201)
        self.assertEqual(saved["report"]["report_uid"], "areport-1")
        _, history = self.request("/api/agent-reports?branch_uid=b1")
        self.assertEqual(len(history["reports"]), 1)
        _, detail = self.request("/api/agent-reports/areport-1?branch_uid=b1")
        self.assertEqual(detail["report"]["report"], "Mock role report")

    def test_agent_report_save_rejects_browser_supplied_content(self):
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/agent-reports/save", {
                "request_uid": "not-generated-here", "report": "forged content"})
        self.assertEqual(caught.exception.code, 400)

    def test_agent_role_run_rejects_malformed_typed_fields_before_queueing(self):
        bad_payloads = [
            {"scene_window": "not-an-integer"},
            {"target_uid": {"unexpected": "object"}},
            {"stream": "false"},
            {"context_budget": True},
        ]
        for index, extra in enumerate(bad_payloads):
            payload = {"role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
                       "request_uid": "malformed-" + str(index)}
            payload.update(extra)
            with self.assertRaises(HTTPError) as caught:
                self.request("/api/agent-roles/run", payload)
            self.assertEqual(caught.exception.code, 400)

    def test_saved_agent_report_is_not_visible_from_another_branch(self):
        status, _ = self.request("/api/agent-roles/run", {
            "role_id": "planner", "branch_uid": "b1",
            "prompt": "Suggest a scene direction", "request_uid": "branch-private"})
        self.assertEqual(status, 202)
        job = None
        for _ in range(50):
            _, snapshot = self.request("/api/agent-roles/status?request_uid=branch-private")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "completed", job)
        _, saved = self.request("/api/agent-reports/save", {"request_uid": "branch-private"})
        report_uid = saved["report"]["report_uid"]
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/agent-reports/" + report_uid + "?branch_uid=another-branch")
        self.assertEqual(caught.exception.code, 404)

    def test_missing_saved_agent_report_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/agent-reports/not-a-report?branch_uid=b1")
        self.assertEqual(caught.exception.code, 404)

    def test_agent_roles_can_run_in_parallel(self):
        from threading import Barrier
        class ParallelClient(_Client):
            def __init__(self):
                super().__init__()
                self.barrier = Barrier(2)
            def chat(self, messages, model, profile=None, stream=False, on_update=None,
                     cancel_event=None, request_uid=None):
                self.barrier.wait(timeout=2)
                return "Parallel report"
        self.runtime.client = ParallelClient()
        for uid in ("parallel-a", "parallel-b"):
            status, _ = self.request("/api/agent-roles/run", {
                "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
                "request_uid": uid, "stream": False})
            self.assertEqual(status, 202)
        terminal = {}
        for _ in range(100):
            for uid in ("parallel-a", "parallel-b"):
                if uid not in terminal:
                    _, snapshot = self.request("/api/agent-roles/status?request_uid=" + uid)
                    state = snapshot["job"]["state"]
                    if state in ("completed", "failed", "cancelled"):
                        terminal[uid] = state
            if len(terminal) == 2:
                break
            time.sleep(0.02)
        self.assertEqual(terminal, {"parallel-a": "completed", "parallel-b": "completed"})

    def test_shutdown_cancels_active_agent_roles(self):
        self.runtime.client.block = True
        status, _ = self.request("/api/agent-roles/run", {
            "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
            "request_uid": "shutdown-role", "stream": True})
        self.assertEqual(status, 202)
        self.assertTrue(self.runtime.client.started.wait(timeout=2))
        self.server.shutdown()
        self.assertTrue(self.runtime.client.cancel_seen)

    def test_agent_role_concurrency_limit_returns_429(self):
        self.runtime.client.block = True
        for index in range(8):
            status, _ = self.request("/api/agent-roles/run", {
                "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
                "request_uid": "capacity-" + str(index), "stream": True})
            self.assertEqual(status, 202)
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/agent-roles/run", {
                "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
                "request_uid": "capacity-overflow", "stream": True})
        self.assertEqual(caught.exception.code, 429)
        self.server.shutdown()
        self.assertTrue(self.runtime.client.cancel_seen)

    def test_version_conflict_maps_to_409_and_unexpected_error_to_500(self):
        from novelforge_adapter.common import VersionConflict
        self.adapter.save_writing_outline = lambda *args: (_ for _ in ()).throw(VersionConflict("changed"))
        with self.assertRaises(HTTPError) as conflict:
            self.request("/api/writing/save", {"branch_uid": "b1", "target_type": "chapter",
                "target_uid": "ch1", "expected_version": 1, "action": "outline", "outline_text": "x"})
        self.assertEqual(conflict.exception.code, 409)
        self.adapter.list_branches = lambda: (_ for _ in ()).throw(RuntimeError("unexpected"))
        with self.assertRaises(HTTPError) as failure:
            self.request("/api/branches")
        self.assertEqual(failure.exception.code, 500)
        # 500 bodies must not leak internal exception details to the client.
        body = json.loads(failure.exception.read().decode("utf-8"))
        self.assertEqual(body["error"]["message"], "internal server error")
        self.assertNotIn("unexpected", json.dumps(body))

    def test_non_integer_limit_and_budget_return_stable_400(self):
        for path, needle in (("/api/agent-reports?branch_uid=b1&limit=abc", "limit must be an integer"),
                             ("/api/search?branch_uid=b1&q=x&limit=abc", "limit must be an integer"),
                             ("/api/context?branch_uid=b1&budget=abc", "budget must be an integer")):
            with self.assertRaises(HTTPError) as caught:
                self.request(path)
            self.assertEqual(caught.exception.code, 400, path)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], needle, path)
            self.assertNotIn("invalid literal", json.dumps(body), path)

    def test_post_requires_json_content_type(self):
        request = Request(self.base + "/api/branches",
                          data=json.dumps({"branch_uid": "b", "story_uid": "s", "chat_uid": "c"}).encode("utf-8"),
                          headers={"Content-Type": "text/plain"})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 415)

    def test_canon_review_validates_decision_and_uids(self):
        base = {"branch_uid": "b1", "action": "review", "expected_version": 1,
                "proposal_uid": "prop-1", "reason": "ok"}
        for payload, needle in (
                ({**base, "decision": "maybe"}, "decision must be approved or rejected"),
                ({**base, "decision": 42}, "decision must be approved or rejected"),
                ({**base, "decision": "approved", "proposal_uid": ""}, "proposal_uid is required"),
                ({**base, "decision": "approved", "reason": 7}, "reason must be text")):
            with self.assertRaises(HTTPError) as caught:
                self.request("/api/canon-proposals", payload)
            self.assertEqual(caught.exception.code, 400, payload)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], needle, payload)

    def test_target_type_is_validated_at_http_boundary(self):
        # details/audit: legacy UI always sends scene/chapter; anything else
        # must fail fast with 400 instead of reaching the adapter (which
        # would raise StorageError -> 422).
        for path in ("/api/writing/details?branch_uid=b1&target_type=bogus&target_uid=s1",
                     "/api/audit?branch_uid=b1&target_type=bogus&target_uid=s1",
                     "/api/writing/details?branch_uid=b1&target_uid=s1"):
            with self.assertRaises(HTTPError) as caught:
                self.request(path)
            self.assertEqual(caught.exception.code, 400, path)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertIn("target_type (scene/chapter)", body["error"]["message"], path)
        # context: an unknown non-empty type must not silently fall through
        # to the RP context, but "" alone is the documented RP preview.
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/context?branch_uid=b1&target_type=bogus")
        self.assertEqual(caught.exception.code, 400)
        body = json.loads(caught.exception.read().decode("utf-8"))
        self.assertEqual(body["error"]["message"], "target_type must be freeform, scene or chapter")
        status, body = self.request("/api/context?branch_uid=b1&target_type=")
        self.assertEqual(status, 200)
        self.assertIn("context", body)
        # drafts: strict trio, anything else is rejected before the adapter.
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/drafts?branch_uid=b1&target_type=bogus&target_uid=s1")
        self.assertEqual(caught.exception.code, 400)
        body = json.loads(caught.exception.read().decode("utf-8"))
        self.assertEqual(body["error"]["message"], "target_type must be freeform, scene or chapter")

    def test_draft_post_target_type_is_validated_at_http_boundary(self):
        # POST /api/drafts/manual and /api/drafts/<uid>/<action>: an invalid
        # target_type must fail fast with 400 instead of falling through to
        # create_draft / getattr(adapter, "..._draft") (StorageError -> 422).
        manual = {"branch_uid": "b1", "target_type": "bogus", "target_uid": "s1",
                  "content": "text", "reason": "initial text"}
        for path, payload in (("/api/drafts/manual", manual),
                              ("/api/drafts/draft-1/accept", manual),
                              ("/api/drafts/draft-1/review", manual)):
            with self.assertRaises(HTTPError) as caught:
                self.request(path, payload)
            self.assertEqual(caught.exception.code, 400, path)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], "target_type must be freeform, scene or chapter", path)

    def test_context_requires_branch_uid(self):
        # Every other GET endpoint requires branch_uid up front; /api/context
        # must do the same instead of forwarding "" into _build_context.
        for path in ("/api/context?target_type=scene&target_uid=sc1",
                     "/api/context?branch_uid=&target_type=scene&target_uid=sc1"):
            with self.assertRaises(HTTPError) as caught:
                self.request(path)
            self.assertEqual(caught.exception.code, 400, path)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], "branch_uid is required", path)

    def test_search_kinds_are_whitelisted_at_http_boundary(self):
        # kinds must be a subset of the FTS source_kind values the schema
        # triggers produce; unknown kinds fail fast with 400, valid subsets
        # (and no kinds at all) reach the adapter unchanged.
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/search?branch_uid=b1&q=x&kinds=ledger,bogus_kind")
        self.assertEqual(caught.exception.code, 400)
        body = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("kinds must be a comma-separated subset of:", body["error"]["message"])
        self.assertEqual(self.adapter.search_calls, [])
        status, body = self.request("/api/search?branch_uid=b1&q=x&kinds=scene_draft,ledger")
        self.assertEqual(status, 200)
        self.assertEqual(self.adapter.search_calls[-1]["kinds"], ["scene_draft", "ledger"])
        status, body = self.request("/api/search?branch_uid=b1&q=x")
        self.assertEqual(status, 200)
        self.assertIsNone(self.adapter.search_calls[-1]["kinds"])

    def test_writing_details_and_audit_accept_scene_and_chapter(self):
        status, body = self.request("/api/writing/details?branch_uid=b1&target_type=scene&target_uid=s1")
        self.assertEqual(status, 200)
        self.assertIn("details", body)
        status, body = self.request("/api/audit?branch_uid=b1&target_type=chapter&target_uid=c1")
        self.assertEqual(status, 200)
        self.assertIn("audit", body)

    def test_writing_save_validates_item_uid_and_content(self):
        base = {"branch_uid": "b1", "target_type": "scene", "target_uid": "sc1",
                "expected_version": 1}
        for payload, needle in (
                ({**base, "action": "archive_note", "item_uid": ""}, "item_uid is required"),
                ({**base, "action": "archive_beat", "item_uid": 9}, "item_uid is required"),
                ({**base, "action": "note", "note_type": "general", "content": "  "}, "content is required"),
                ({**base, "action": "beat", "beat_type": 3, "content": "x"}, "beat_type must be text")):
            with self.assertRaises(HTTPError) as caught:
                self.request("/api/writing/save", payload)
            self.assertEqual(caught.exception.code, 400, payload)
            body = json.loads(caught.exception.read().decode("utf-8"))
            self.assertEqual(body["error"]["message"], needle, payload)

    def test_agent_role_cancel_wins_race_after_provider_returns(self):
        from threading import Event
        from unittest.mock import patch
        from novelforge_runtime import web

        provider_returned = Event()
        release_runner = Event()

        class DelayedRunner:
            def __init__(self, runtime):
                self.runtime = runtime

            @staticmethod
            def list_roles():
                return [{"role_id": "planner", "label": "Planner", "kind": "report",
                         "requires_candidate": False}]

            def run(self, *args, **kwargs):
                provider_returned.set()
                release_runner.wait(2)
                return {
                    "kind": "report", "role_id": "planner", "request_uid": "role-race",
                    "branch_uid": "b1", "report": "must not be cached",
                    "persisted": False, "mutates_canon": False,
                }

        with patch.object(web, "AgentRoleRunner", DelayedRunner):
            status, _ = self.request("/api/agent-roles/run", {
                "role_id": "planner", "branch_uid": "b1", "prompt": "Plan.",
                "request_uid": "role-race"})
            self.assertEqual(status, 202)
            self.assertTrue(provider_returned.wait(1))
            _, cancelled = self.request("/api/agent-roles/cancel", {"request_uid": "role-race"})
            self.assertTrue(cancelled["cancelled"])
            release_runner.set()

            job = None
            for _ in range(50):
                _, snapshot = self.request("/api/agent-roles/status?request_uid=role-race")
                job = snapshot["job"]
                if job["state"] in ("completed", "failed", "cancelled"):
                    break
                time.sleep(0.02)
            self.assertEqual(job["state"], "cancelled", job)
            with self.assertRaises(HTTPError) as caught:
                self.request("/api/agent-reports/save", {"request_uid": "role-race"})
            self.assertEqual(caught.exception.code, 400)

    def test_agent_role_cancel_route(self):
        _, result = self.request("/api/agent-roles/cancel", {"request_uid": "req-active"})
        self.assertTrue(result["cancelled"])

    def test_rejects_non_loopback_bind(self):
        with self.assertRaises(ValueError):
            create_server(self.adapter, self.runtime, host="0.0.0.0")

    # ---- Phase 5: Canon Extract -------------------------------------------
    def _accept_freeform(self, draft_uid, extra=None):
        payload = {"branch_uid": "b1", "document_uid": "doc-1"}
        payload.update(extra or {})
        return self.request("/api/drafts/" + draft_uid + "/accept", payload)

    def test_accept_without_flag_skips_canon_extract(self):
        self.adapter.create_freeform_document("b1", title="Novel")
        status, draft = self.request("/api/drafts/manual", {
            "branch_uid": "b1", "document_uid": "doc-1", "content": "Text"})
        self.assertEqual(status, 201)
        uid = draft["draft"]["draft_uid"]
        _, accepted = self._accept_freeform(uid)
        self.assertEqual(accepted["draft"]["status"], "accepted")
        self.assertFalse(accepted["canon_extract"]["enabled"])
        self.assertEqual(self.adapter.canon_extract_calls, [])

    def test_accept_with_flag_creates_proposals(self):
        self.adapter.create_freeform_document("b1", title="Novel")
        _, draft = self.request("/api/drafts/manual", {
            "branch_uid": "b1", "document_uid": "doc-1", "content": "Text"})
        uid = draft["draft"]["draft_uid"]
        _, accepted = self._accept_freeform(uid, {"canon_extract": True})
        self.assertTrue(accepted["canon_extract"]["enabled"])
        self.assertEqual(accepted["canon_extract"]["count"], 1)
        self.assertEqual(len(self.adapter.canon_extract_calls), 1)

    def test_accept_with_project_flag_extracts(self):
        self.adapter.create_freeform_document("b1", title="Novel")
        _, draft = self.request("/api/drafts/manual", {
            "branch_uid": "b1", "document_uid": "doc-1", "content": "Text"})
        uid = draft["draft"]["draft_uid"]
        status, meta = self.request("/api/project/metadata", {
            "branch_uid": "b1", "expected_version": self.adapter.version,
            "fields": {"canon_extract_after_accept": True}})
        self.assertEqual(status, 200)
        _, accepted = self._accept_freeform(uid)
        self.assertTrue(accepted["canon_extract"]["enabled"])
        self.assertEqual(len(self.adapter.canon_extract_calls), 1)

    def test_project_metadata_route_validation(self):
        for payload, code in (
            ({"branch_uid": "b1", "expected_version": 1,
              "fields": {"bogus": 1}}, 400),
            ({"branch_uid": "b1", "expected_version": True,
              "fields": {"canon_extract_after_accept": True}}, 400),
            ({"branch_uid": "b1", "expected_version": 1,
              "fields": {"canon_extract_after_accept": "yes"}}, 400),
        ):
            with self.assertRaises(HTTPError) as caught:
                self.request("/api/project/metadata", payload)
            self.assertEqual(caught.exception.code, code, payload)

    def test_extract_records_action_requires_reason(self):
        with self.assertRaises(HTTPError) as caught:
            self.request("/api/canon-proposals", {
                "branch_uid": "b1", "action": "extract_records",
                "target_type": "freeform", "target_uid": "doc-1",
                "draft_uid": "draft-1", "records": [],
                "expected_version": 1, "reason": ""})
        self.assertEqual(caught.exception.code, 400)
        record = {"type": "item", "id": "k", "field": "owner", "scope": "mutable",
                  "ref": "E1", "was": "a", "now": "b", "cause": "c",
                  "when": "Day 1, 10:00", "certainty": "confirmed",
                  "status": "active"}
        status, result = self.request("/api/canon-proposals", {
            "branch_uid": "b1", "action": "extract_records",
            "target_type": "freeform", "target_uid": "doc-1",
            "draft_uid": "draft-1", "records": [record],
            "expected_version": 1, "reason": "author confirmed fact"})
        self.assertEqual(status, 200)
        self.assertEqual(result["result"]["count"], 1)
        self.assertEqual(self.adapter.canon_record_calls[0]["rationale"],
                         "author confirmed fact")

    def test_canon_extract_job_endpoint(self):
        # The fake client replies "Mock role report" (no JSON), so the job
        # must complete with a parse_error and zero proposals — never Canon.
        self.adapter.create_freeform_document("b1", title="Novel")
        _, draft = self.request("/api/drafts/manual", {
            "branch_uid": "b1", "document_uid": "doc-1", "content": "Text"})
        uid = draft["draft"]["draft_uid"]
        status, started = self.request("/api/canon-extract", {
            "branch_uid": "b1", "target_type": "freeform",
            "target_uid": "doc-1", "draft_uid": uid,
            "request_uid": "canon-job-1"})
        self.assertEqual(status, 202)
        job = None
        for _ in range(50):
            _, snapshot = self.request(
                "/api/canon-extract/status?request_uid=canon-job-1")
            job = snapshot["job"]
            if job["state"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "completed", job)
        self.assertIn("parse_error", job["result"])
        self.assertEqual(job["result"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
