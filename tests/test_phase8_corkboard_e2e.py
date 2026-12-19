"""Phase 8 slice 8.2: Corkboard view (scene cards + SortableJS drag propose).

Contract (Plan.md 8.2): the Corkboard is a fourth writing-view tab over
``GET /api/writing/timeline`` (enriched with ``synopsis``/``summary_stale``/
``hook``; no new endpoint). SortableJS is vendored lazy (dynamic import on
first Corkboard open, never at cold start); a drag only PROPOSES — the
commit goes through Navigator ``requestMove`` (confirm + audit reason +
``expected_version``, rollback on conflict); ↑/↓ buttons are the keyboard
fallback. Card text renders via ``textContent`` only. Backend part uses a
real Adapter on a temp DB; the browser part stubs API routes (Playwright,
same harness as test_phase7_scenesplitmerge_e2e.py) and skips honestly
without Chromium.
"""

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}


class _Fixture:
    """One book/chapter with scenes A..D (creation order = chapter order)."""

    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        self.project = self.adapter.create_writing_object("b1", "project", "Novel")
        self.book = self.adapter.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = self.adapter.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scenes = {}
        for key, title in (("A", "Alpha"), ("B", "Beta"), ("C", "Gamma"), ("D", "Delta")):
            self.scenes[key] = self.adapter.create_writing_object(
                "b1", "scene", title, parent_uid=self.chapter["chapter_uid"])

    def accept(self, scene_key, body):
        a = self.adapter
        uid = self.scenes[scene_key]["scene_uid"]
        draft = a.create_draft("b1", "scene", uid, body,
                               a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "scene", uid, draft["draft_uid"],
                       a.get_state_version("b1"))
        return draft

    def save_summary(self, scene_key, text, draft_uid):
        a = self.adapter
        a.save_summary("b1", "scene", self.scenes[scene_key]["scene_uid"],
                       {"text": text, "draft_uid": draft_uid, "role": "planner"},
                       a.get_state_version("b1"), reason="corkboard test")

    def add_beat(self, scene_key, beat_type, content):
        a = self.adapter
        return a.add_scene_beat("b1", self.scenes[scene_key]["scene_uid"],
                                beat_type, content, a.get_state_version("b1"))

    def timeline(self):
        return self.adapter.get_scene_timeline(
            "b1", self.chapter["chapter_uid"])["scenes"]

    def by_uid(self, scenes):
        return {s["scene_uid"]: s for s in scenes}

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

class TimelineEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_synopsis_stale_and_hook_fields(self):
        fx = self.fx
        # A: fresh summary + last ACTIVE hook beat wins (type case-insensitive).
        draft_a = fx.accept("A", "Alpha body.")
        fx.save_summary("A", "Alpha synopsis.", draft_a["draft_uid"])
        fx.add_beat("A", "hook", "Old hook")
        fx.add_beat("A", "setup", "not a hook")
        fx.add_beat("A", "Hook", "Real hook")
        # B: summary, then a NEW accepted draft -> summary is stale.
        draft_b = fx.accept("B", "Beta body v1.")
        fx.save_summary("B", "Beta synopsis.", draft_b["draft_uid"])
        fx.accept("B", "Beta body v2.")
        # C: accepted text but no summary, no beats -> honest empty fields.
        fx.accept("C", "Gamma body.")
        # D: fresh summary, no beats.
        draft_d = fx.accept("D", "Delta body.")
        fx.save_summary("D", "Delta synopsis.", draft_d["draft_uid"])

        got = fx.by_uid(fx.timeline())
        a = got[fx.scenes["A"]["scene_uid"]]
        self.assertEqual(a["synopsis"], "Alpha synopsis.")
        self.assertIs(a["summary_stale"], False)
        self.assertEqual(a["hook"], "Real hook")

        b = got[fx.scenes["B"]["scene_uid"]]
        self.assertEqual(b["synopsis"], "Beta synopsis.")
        self.assertIs(b["summary_stale"], True)
        self.assertIsNone(b["hook"])

        c = got[fx.scenes["C"]["scene_uid"]]
        self.assertIsNone(c["synopsis"])
        self.assertIs(c["summary_stale"], False)
        self.assertIsNone(c["hook"])

        d = got[fx.scenes["D"]["scene_uid"]]
        self.assertEqual(d["synopsis"], "Delta synopsis.")
        self.assertIs(d["summary_stale"], False)

    def test_archived_hook_beat_is_excluded(self):
        fx = self.fx
        fx.accept("A", "Alpha body.")
        stale_hook = fx.add_beat("A", "hook", "Archived hook")
        fx.adapter.archive_scene_item(
            "b1", fx.scenes["A"]["scene_uid"], "beat", stale_hook["beat_uid"],
            fx.adapter.get_state_version("b1"))
        got = fx.by_uid(fx.timeline())
        self.assertIsNone(got[fx.scenes["A"]["scene_uid"]]["hook"])
        fx.add_beat("A", "hook", "Active hook")
        got = fx.by_uid(fx.timeline())
        self.assertEqual(got[fx.scenes["A"]["scene_uid"]]["hook"], "Active hook")

    def test_move_index_semantics_match_sortable_newindex(self):
        # Backend new_index = FINAL 0-based position after removal — exactly
        # SortableJS evt.newIndex inside one sortable list. Examples over
        # [A, B, C, D] (verified semantics, examples from the 8.2 design):
        fx = self.fx
        ch = fx.chapter["chapter_uid"]

        def order():
            return [s["title"] for s in fx.timeline()]

        def move(scene_key, new_index):
            fx.adapter.move_writing_object(
                "b1", "scene", fx.scenes[scene_key]["scene_uid"],
                "chapter", ch, new_index, fx.adapter.get_state_version("b1"),
                reason="corkboard semantics")

        self.assertEqual(order(), ["Alpha", "Beta", "Gamma", "Delta"])
        move("A", 3)  # A -> end (newIndex 3 in a 4-item Sortable list)
        self.assertEqual(order(), ["Beta", "Gamma", "Delta", "Alpha"])
        move("A", 0)  # A -> start
        self.assertEqual(order(), ["Alpha", "Beta", "Gamma", "Delta"])
        move("B", 2)  # B -> final position 2
        self.assertEqual(order(), ["Alpha", "Gamma", "Beta", "Delta"])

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


class CorkboardHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        from novelforge_runtime.web import create_server
        self.server = create_server(self.fx.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.fx.close()

    def _get(self, path):
        with urlopen(self.base + path, timeout=5) as resp:
            return resp.status, resp.headers.get_content_type(), resp.read()

    def test_static_assets_served_200(self):
        for path, needle in (("/modules/corkboard.js", "createCorkboard"),
                             ("/vendor/sortable.min.js", "Sortable")):
            status, ctype, body = self._get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(ctype, "text/javascript", path)
            self.assertIn(needle.encode("utf-8"), body, path)

    def test_timeline_route_enriches_cards(self):
        fx = self.fx
        draft = fx.accept("A", "Alpha body.")
        fx.save_summary("A", "Alpha synopsis.", draft["draft_uid"])
        fx.add_beat("A", "hook", "Real hook")
        fx.accept("B", "Beta body v1.")
        draft_b = fx.accept("B", "Beta body v2.")
        fx.save_summary("B", "Beta synopsis.", draft_b["draft_uid"])
        fx.accept("B", "Beta body v3.")  # summary now stale

        status, _ctype, body = self._get(
            "/api/writing/timeline?branch_uid=b1&chapter_uid="
            + fx.chapter["chapter_uid"])
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        scenes = {s["scene_uid"]: s for s in data["timeline"]["scenes"]}
        self.assertEqual(scenes[fx.scenes["A"]["scene_uid"]]["synopsis"],
                         "Alpha synopsis.")
        self.assertIs(scenes[fx.scenes["A"]["scene_uid"]]["summary_stale"], False)
        self.assertEqual(scenes[fx.scenes["A"]["scene_uid"]]["hook"], "Real hook")
        self.assertIs(scenes[fx.scenes["B"]["scene_uid"]]["summary_stale"], True)
        self.assertIsNone(scenes[fx.scenes["D"]["scene_uid"]]["synopsis"])

class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _ClientE2E:
    provider_name = "cork-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "cork-e2e"}


class _AdapterE2E:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _RuntimeE2E:
    client = _ClientE2E()
    model = "cork-e2e"
    profile_name = "cork-e2e"
    profiles = {}

    def health(self):
        return {"ok": True}


BRANCH = "cork-branch"
CHAPTER = "chapter-1"
BOOK = "book-1"
SCENES = [
    {"scene_uid": "scene-a", "title": "Alpha", "scene_number": 1, "order_index": 0,
     "chapter_uid": CHAPTER, "synopsis": "Alpha synopsis.",
     "summary_stale": False, "hook": "Real hook",
     "story_time_anchor": "", "pov_uid": None, "location_uid": None,
     "beat_count": 1, "note_count": 0, "branch_status": "visible"},
    {"scene_uid": "scene-b", "title": "<b>Beta</b>", "scene_number": 2, "order_index": 1,
     "chapter_uid": CHAPTER, "synopsis": "Beta synopsis.",
     "summary_stale": True, "hook": None,
     "story_time_anchor": "", "pov_uid": None, "location_uid": None,
     "beat_count": 0, "note_count": 0, "branch_status": "visible"},
    {"scene_uid": "scene-c", "title": "Gamma", "scene_number": 3, "order_index": 2,
     "chapter_uid": CHAPTER, "synopsis": None,
     "summary_stale": False, "hook": None,
     "story_time_anchor": "", "pov_uid": None, "location_uid": None,
     "beat_count": 0, "note_count": 0, "branch_status": "visible"},
]
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Cork Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": BOOK, "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening",
                  "chapter_number": 1, "book_uid": BOOK}],
    "scenes": [{k: v for k, v in s.items() if k in
                ("scene_uid", "title", "scene_number", "order_index", "chapter_uid")}
               for s in SCENES],
}
DETAILS = {
    "object": {"title": "Alpha", "chapter_uid": CHAPTER,
               "pov_uid": None, "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 5},
    "notes": [], "beats": [],
}

def _fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json; charset=utf-8",
                  body=json.dumps(payload, ensure_ascii=False))


def _install_routes(page, captured):
    def handle(route):
        parsed = urlparse(route.request.url)
        path, query = parsed.path, parse_qs(parsed.query)

        def one(name):
            return (query.get(name) or [""])[0]

        if path == "/api/branches":
            _fulfill(route, {"ok": True, "branches": [{
                "branch_uid": BRANCH, "story_uid": "story-1", "state_version": 5}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [], "locations": [], "events": [], "facts": []}})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": [{
                "draft_uid": "draft-acc-1", "version_no": 1, "status": "accepted",
                "content": "Alpha body.", "parent_draft_uid": None,
                "source_type": "manual", "metadata": {}, "content_hash": "abc"}]})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": SCENES}})
        elif path == "/api/writing/save":
            body = json.loads(route.request.post_data or "{}")
            captured.setdefault("saves", []).append(body)
            _fulfill(route, {"ok": True, "result": {"moved": True},
                             "state_version": 6})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "cork-e2e", "ok": True},
                             "model": "cork-e2e", "profile": "cork-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "cork-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)

class CorkboardBrowserTests(unittest.TestCase):
    """Real-browser contract: lazy SortableJS, textContent cards, ↑/↓ propose."""

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run Corkboard E2E")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(headless=True)
        except Exception as exc:
            cls.pw.stop()
            raise unittest.SkipTest(f"Chromium unavailable: {exc}")
        from novelforge_runtime.web import create_server
        cls.server = create_server(_AdapterE2E(), _RuntimeE2E(), port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "server"):
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join(timeout=3)
        if hasattr(cls, "browser"):
            cls.browser.close()
        if hasattr(cls, "pw"):
            cls.pw.stop()

    def _open(self, writing_view="editor"):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.captured = {}
        _install_routes(page, self.captured)
        self.requested = []
        page.on("request", lambda req: self.requested.append(req.url))
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            % json.dumps({
                "theme": "obsidian", "tab": "checks", "navTab": "manuscript",
                "writingView": writing_view, "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene", "targetUid": "scene-a",
            }))
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
        page.select_option("#branchSelector", value=BRANCH)
        page.wait_for_selector("[data-node-select-id='scene-a']",
                               state="attached", timeout=15000)
        page.click("[data-node-select-id='scene-a']")
        page.wait_for_timeout(800)
        return page

    def _open_corkboard(self, page):
        page.evaluate("() => document.getElementById('viewCorkboard')?.click()")
        page.wait_for_selector("[data-cork-scene='scene-a']",
                               state="attached", timeout=15000)
        page.wait_for_timeout(500)

    def _confirm_move_dialogs(self, page):
        page.wait_for_selector("#promptDialog", state="visible", timeout=10000)
        page.wait_for_timeout(300)
        page.evaluate("""() => {
          const okBtn = document.getElementById('promptDialogOk');
          if (okBtn) okBtn.click();
        }""")
        page.wait_for_timeout(500)
        page.evaluate("""() => {
          const input = document.getElementById('promptDialogInput');
          if (input && input.offsetParent !== null && !input.value) {
            input.value = 'e2e corkboard move reason';
          }
          const okBtn = document.getElementById('promptDialogOk');
          if (okBtn && document.getElementById('promptDialog')?.open) okBtn.click();
        }""")

    def test_cold_start_lazy_sortable_and_cards(self):
        page = self._open()
        try:
            self.assertFalse(any("sortable.min.js" in u for u in self.requested),
                             self.requested)
            self.assertEqual(self.page_errors, [])
            self._open_corkboard(page)
            cards = page.evaluate("""() => [...document.querySelectorAll(
                '[data-cork-scene]')].map(c => c.dataset.corkScene)""")
            self.assertEqual(cards, ["scene-a", "scene-b", "scene-c"])
            stale = page.evaluate("""() => document.querySelector(
                "[data-cork-scene='scene-b'] .corkboard-stale")?.textContent || null""")
            self.assertTrue(stale)
            hook = page.evaluate("""() => document.querySelector(
                "[data-cork-scene='scene-a'] .corkboard-hook")?.textContent || null""")
            self.assertIn("Real hook", hook or "")
            syn_hits = page.evaluate("""() => document.body.innerText.includes(
                'Alpha synopsis.')""")
            self.assertTrue(syn_hits)
            bold_tag = page.evaluate("""() => !!document.querySelector(
                "[data-cork-scene='scene-b'] b b")""")
            self.assertFalse(bold_tag, "HTML scene title must not render as markup")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_up_button_proposes_move_through_requestmov(self):
        page = self._open()
        try:
            self._open_corkboard(page)
            page.click("[data-cork-down='scene-a']")
            self._confirm_move_dialogs(page)
            page.wait_for_function(
                "() => (window.__moves || 0) >= 0", timeout=5000)
            page.wait_for_timeout(800)
            saves = [s for s in (self.captured.get("saves") or [])
                     if s.get("action") == "move"]
            self.assertEqual(len(saves), 1, saves)
            save = saves[0]
            self.assertEqual(save.get("target_uid"), "scene-a")
            self.assertEqual(save.get("new_parent_uid"), CHAPTER)
            self.assertEqual(save.get("new_index"), 1)
            self.assertTrue(save.get("reason"))
            self.assertIn("expected_version", save)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()





