"""Phase 7: Alt+Up/Alt+Down neighbour-scene stepping in a real browser.

Proves that (1) Alt+ArrowDown/ArrowUp switch to the next/previous scene of
the CURRENT chapter through selectHierarchyTarget (details reload under the
new scene_uid), (2) the first/last scene boundary stays put and is announced
in the status bar — no wrap-around into another chapter, (3) a dirty editor buffer asks the same
discard confirm and a refusal keeps the current scene and buffer text, and
(4) Alt+Arrow inside the editor is left to the caret (no switch).
API routes are Playwright-fulfilled stubs so the real boot runs DB-free.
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


BRANCH = "step-branch"
CHAPTER = "chapter-1"
OTHER_CHAPTER = "chapter-2"
S1, S2, S3 = "scene-1", "scene-2", "scene-3"
S_OTHER = "scene-other"
TITLES = {S1: "First Scene", S2: "Second Scene", S3: "Third Scene", S_OTHER: "Other Scene"}


def _scene(uid, number, order, chapter=CHAPTER):
    return {"scene_uid": uid, "title": TITLES[uid],
            "scene_number": number, "order_index": order, "chapter_uid": chapter}


HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Step Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [
        {"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1},
        {"chapter_uid": OTHER_CHAPTER, "title": "Second", "chapter_number": 2},
    ],
    "scenes": [
        _scene(S_OTHER, 1, 0, OTHER_CHAPTER),
        _scene(S3, 3, 2),
        _scene(S1, 1, 0),
        _scene(S2, 2, 1),
    ],
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "step-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "step-e2e"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _Runtime:
    client = _Client()
    model = "step-e2e"
    profile_name = "step-e2e"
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
                "characters": [], "locations": [], "events": [], "facts": []}})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": []})
        elif path == "/api/writing/details":
            uid = one("target_uid")
            captured.setdefault("details", []).append(uid)
            chapter = OTHER_CHAPTER if uid == S_OTHER else CHAPTER
            _fulfill(route, {"ok": True, "details": {
                "object": {"title": TITLES.get(uid, "Scene"),
                           "chapter_uid": chapter, "pov_uid": None,
                           "location_uid": None, "story_time_anchor": ""},
                "state": {"metadata": "{}", "outline_text": "", "state_version": 5},
                "notes": [], "beats": []}})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "step-e2e", "ok": True},
                             "model": "step-e2e", "profile": "step-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "step-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)


class SceneStepPhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run scene-step E2E")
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
                "theme": "obsidian", "tab": "candidates", "navTab": "manuscript",
                "writingView": "editor", "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene", "targetUid": S1,
            })
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        try:
            page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
            page.select_option("#branchSelector", value=BRANCH)
            page.wait_for_selector(
                f"[data-node-select-id='{S1}']", state="attached", timeout=15000)
            page.click(f"[data-node-select-id='{S1}']")
            page.wait_for_timeout(800)
        except Exception:
            raise AssertionError(
                "scene target never selected; hierarchy HTML="
                + page.evaluate(
                    "() => document.getElementById('hierarchy')?.innerHTML || ''")[:500]
                + f" errors={self.page_errors}")
        return page

    def _details_for(self, uid):
        return [u for u in self.captured.get("details", []) if u == uid]

    def _editor_text(self, page):
        return page.evaluate(
            "() => document.querySelector('#editor + .an-container .an-editable')?.textContent || ''")


    def test_alt_arrows_step_between_scenes(self):
        page = self._open()
        try:
            # Focus outside the editor (workspace chrome) so the guard allows.
            page.evaluate("() => document.getElementById('viewEditor')?.focus()")
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_timeout(800)
            self.assertTrue(self._details_for(S2), "Alt+Down must load scene 2 details")
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_timeout(800)
            self.assertTrue(self._details_for(S3), "Alt+Down must load scene 3 details")
            page.keyboard.press("Alt+ArrowUp")
            page.wait_for_timeout(800)
            self.assertEqual(self._details_for(S2)[-1], S2)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_alt_arrows_stop_at_chapter_boundary(self):
        page = self._open()
        try:
            page.evaluate("() => document.getElementById('viewEditor')?.focus()")
            # First scene + Alt+Up: no wrap into another chapter, no reload,
            # and the boundary is announced in the status bar (localized).
            before = list(self.captured.get("details", []))
            page.keyboard.press("Alt+ArrowUp")
            page.wait_for_function(
                """() => ['First scene in chapter', 'Первая сцена главы']
                    .includes(document.getElementById('appStatus')?.textContent || '')""",
                timeout=10000)
            page.wait_for_timeout(300)
            self.assertEqual(self.captured.get("details", []), before)
            # Walk to the last scene, then Alt+Down must stay put.
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_timeout(700)
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_timeout(700)
            self.assertTrue(self._details_for(S3))
            before = list(self.captured.get("details", []))
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_function(
                """() => ['Last scene in chapter', 'Последняя сцена главы']
                    .includes(document.getElementById('appStatus')?.textContent || '')""",
                timeout=10000)
            page.wait_for_timeout(300)
            self.assertEqual(self.captured.get("details", []), before)
            self.assertFalse(self._details_for(S_OTHER))
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_dirty_buffer_refusal_keeps_scene(self):
        page = self._open()
        try:
            page.click("#editor + .an-container .an-editable")
            page.keyboard.type("unsaved step text")
            page.wait_for_timeout(400)
            # Move focus outside the editor, then step: the discard confirm
            # must appear; refusing it keeps scene 1 and the buffer text.
            page.evaluate("() => document.getElementById('viewEditor')?.focus()")
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_selector("#promptDialogCancel", state="visible", timeout=10000)
            page.wait_for_timeout(300)
            page.click("#promptDialogCancel")
            page.wait_for_timeout(600)
            self.assertFalse(self._details_for(S2))
            self.assertIn("unsaved step text", self._editor_text(page))
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_alt_arrow_inside_editor_is_left_to_caret(self):
        page = self._open()
        try:
            page.click("#editor + .an-container .an-editable")
            page.wait_for_timeout(300)
            before = list(self.captured.get("details", []))
            page.keyboard.press("Alt+ArrowDown")
            page.wait_for_timeout(600)
            self.assertEqual(self.captured.get("details", []), before)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
