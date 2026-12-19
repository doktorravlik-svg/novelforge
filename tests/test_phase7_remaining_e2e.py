"""Phase 7 remaining items in a real browser (Playwright/Chromium).

Proves: (1) Ctrl+K Quick Switcher preview follows the active item without
navigation (buffer untouched), (2) scene HUD renders from details,
(3) Swipe Picker steps Candidates through openDraft, (4) Split-Screen
shows another scene read-only, (5) blueprint templates list missing beat
types and pace. API routes are Playwright-fulfilled stubs (DB-free boot).
"""
import json
import threading
import unittest
from urllib.parse import parse_qs, urlparse

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from novelforge_runtime.web import create_server

BRANCH = "p7-branch"
CHAPTER = "chapter-1"
S1, S2 = "scene-1", "scene-2"
D1, D2, D3 = "draft-1", "draft-2", "draft-3"

HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "P7 Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1}],
    "scenes": [
        {"scene_uid": S1, "title": "First Scene", "scene_number": 1,
         "order_index": 0, "chapter_uid": CHAPTER},
        {"scene_uid": S2, "title": "Second Scene", "scene_number": 2,
         "order_index": 1, "chapter_uid": CHAPTER},
    ],
}

DETAILS = {
    "object": {
        "title": "First Scene", "chapter_uid": CHAPTER,
        "pov_uid": "char-mirra", "location_uid": "loc-station",
        "story_time_anchor": "Day 1, morning",
    },
    "state": {
        "metadata": "{}", "outline_text": "Goal", "state_version": 5,
        "status": "drafting",
    },
    "notes": [{"note_uid": "note-1", "note_type": "general",
               "content": "Carries a brass key"}],
    "beats": [{"beat_uid": "beat-1", "beat_order": 0, "beat_type": "goal_setup",
               "content": "Enter the station", "status": "planned",
               "is_optional": 1}],
}

DRAFTS = {
    S1: [
        {"draft_uid": D1, "version_no": 1, "status": "accepted",
         "source_type": "manual", "parent_draft_uid": None,
         "content": "First accepted paragraph.\n\nSecond paragraph here.",
         "created_at": "2026-12-14 10:00:00"},
        {"draft_uid": D2, "version_no": 2, "status": "candidate",
         "source_type": "generation", "parent_draft_uid": D1,
         "content": "Second version body text.",
         "created_at": "2026-12-14 10:05:00"},
        {"draft_uid": D3, "version_no": 3, "status": "candidate",
         "source_type": "manual", "parent_draft_uid": D2,
         "content": "Third version body text.",
         "created_at": "2026-12-14 10:10:00"},
    ],
    S2: [
        {"draft_uid": "draft-s2", "version_no": 1, "status": "accepted",
         "source_type": "manual", "parent_draft_uid": None,
         "content": "Second scene accepted text for split preview.",
         "created_at": "2026-12-14 10:00:00"},
    ],
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "p7-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "p7-e2e"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _Runtime:
    client = _Client()
    model = "p7-e2e"
    profile_name = "p7-e2e"
    profiles = {}

    def health(self):
        return {"ok": True}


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
            _fulfill(route, {"ok": True, "branches": [
                {"branch_uid": BRANCH, "story_uid": "story-1", "state_version": 5}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [{"id": "char-mirra", "label": "Mirra"}],
                "locations": [{"id": "loc-station", "label": "Old Station"}],
                "events": [], "facts": []}})
        elif path == "/api/drafts":
            uid = one("target_uid")
            _fulfill(route, {"ok": True, "drafts": DRAFTS.get(uid, [])})
        elif path == "/api/writing/details":
            captured.setdefault("details", []).append(one("target_uid"))
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/search":
            _fulfill(route, {"ok": True, "results": [
                {"branch_uid": BRANCH, "source_kind": "scene_draft",
                 "source_uid": D1, "parent_uid": S1, "title": "First Scene",
                 "snippet": "…the «lantern» swung low…"},
                {"branch_uid": BRANCH, "source_kind": "ledger",
                 "source_uid": "char-mirra", "parent_uid": None,
                 "title": "Mirra", "snippet": "…Mirra carries the key…"},
            ]})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "p7-e2e", "ok": True},
                             "model": "p7-e2e", "profile": "p7-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "p7-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)


class Phase7RemainingE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run Phase 7 E2E")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(headless=True)
        except Exception as exc:
            cls.pw.stop()
            raise unittest.SkipTest(f"Chromium unavailable: {exc}")
        cls.server = create_server(_Adapter(), _Runtime(), port=0)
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

    def _open(self):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.captured = {}
        _install_routes(page, self.captured)
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            % json.dumps({
                "theme": "obsidian", "tab": "scene", "navTab": "manuscript",
                "writingView": "editor", "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene", "targetUid": S1,
            })
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
        page.select_option("#branchSelector", value=BRANCH)
        page.wait_for_selector(f"[data-node-select-id='{S1}']", state="attached", timeout=15000)
        page.click(f"[data-node-select-id='{S1}']")
        page.wait_for_timeout(1200)
        return page

    def _editor_text(self, page):
        return page.evaluate(
            "() => document.querySelector('#editor + .an-container .an-editable')?.textContent || ''")

    def test_hud_swipe_split_and_blueprint(self):
        page = self._open()
        try:
            # HUD renders POV/location/time from loaded details.
            page.wait_for_selector("#sceneHud:not([hidden])", timeout=10000)
            who = page.inner_text("#sceneHudWho")
            self.assertIn("Mirra", who)
            location = page.inner_text("#sceneHudLocation")
            self.assertIn("Old Station", location)
            self.assertIn("Day 1", page.inner_text("#sceneHudTime"))

            # Blueprint lists missing template types; goal_setup is present.
            self.assertTrue(page.is_visible("#sceneBlueprintPanel"))
            templates = page.inner_text("#sceneBlueprintTemplates")
            self.assertIn("✓", templates)  # goal_setup beat already present
            buttons = page.query_selector_all("[data-blueprint-template]")
            types = [b.get_attribute("data-blueprint-template") for b in buttons]
            self.assertIn("rising_tension", types)
            self.assertNotIn("goal_setup", types)
            self.assertTrue(len(buttons) >= 1)
            pace = page.inner_text("#sceneBlueprintPace")
            self.assertTrue(pace.strip())

            # Open the accepted draft so Swipe has a selection.
            page.click('[data-inspector-tab="candidates"]')
            page.wait_for_selector('[data-action="select"][data-id="draft-1"]', timeout=10000)
            page.click('[data-action="select"][data-id="draft-1"]')
            page.wait_for_timeout(600)
            self.assertIn("v1", page.inner_text("#swipeCount"))
            self.assertFalse(page.is_disabled("#swipeNext"))
            page.click("#swipeNext")
            page.wait_for_timeout(800)
            self.assertIn("Second version body text", self._editor_text(page))
            self.assertIn("v2", page.inner_text("#swipeCount"))

            # Split-Screen shows the OTHER scene read-only; main buffer intact.
            page.click("#editorSplitToggle")
            page.wait_for_selector("#editorSplitPane:not([hidden])", timeout=10000)
            page.wait_for_timeout(600)
            split_text = page.inner_text("#editorSplitBody")
            self.assertIn("Second scene accepted text", split_text)
            self.assertIn("Second version body text", self._editor_text(page))
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_quick_switcher_preview_without_navigation(self):
        page = self._open()
        try:
            page.click('[data-inspector-tab="candidates"]')
            page.wait_for_timeout(300)
            page.click('[data-action="select"][data-id="draft-1"]')
            page.wait_for_timeout(600)
            self.assertIn("First accepted paragraph", self._editor_text(page))
            page.keyboard.press("Control+K")
            page.wait_for_selector("#commandPalette:not([hidden])", timeout=10000)
            page.fill("#commandSearch", "lantern")
            page.wait_for_timeout(900)
            preview = page.inner_text("#commandPreviewBody")
            self.assertIn("lantern", preview)
            self.assertIn("First Scene", preview)
            # Arrows move only the preview: still on the same scene/buffer.
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(400)
            self.assertIn("First accepted paragraph", self._editor_text(page))
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            self.assertIn("First accepted paragraph", self._editor_text(page))
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()


