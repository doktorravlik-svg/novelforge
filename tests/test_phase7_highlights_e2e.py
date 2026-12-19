"""Phase 7 slice 2: editor highlight overlays in a real browser.

Proves that the CSS Custom Highlight overlays paint real ranges over the
live .an-editable text nodes, start from buffer text while stems come from
the accepted-text endpoint, never change the editor DOM/buffer, clear on
uncheck, and clear on target switch. API routes are Playwright-fulfilled
stubs so the real app bootstrap runs without a database.
"""
from __future__ import annotations

import json
import threading
import unittest
from urllib.parse import parse_qs, urlparse

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from novelforge_runtime.web import create_server


BRANCH = "highlight-branch"
CHAPTER = "chapter-1"
SCENE = "scene-1"
SCENE_2 = "scene-2"
TEXT = "The lantern swung low. Mara lifted the lantern.\n\nMara crossed the stone hall."
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Highlight Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1}],
    "scenes": [
        {"scene_uid": SCENE, "title": "First Scene", "scene_number": 1},
        {"scene_uid": SCENE_2, "title": "Second Scene", "scene_number": 2},
    ],
}
DETAILS = {
    "object": {"title": "First Scene", "chapter_uid": CHAPTER,
               "pov_uid": None, "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 1},
    "notes": [], "beats": [],
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "highlight-test"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "highlight-test"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "highlight-test"
    profile_name = "highlight-test"
    profiles = {}

    def health(self):
        return {"ok": True}


def _fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json; charset=utf-8",
                  body=json.dumps(payload, ensure_ascii=False))


def _install_routes(page):
    def handle(route):
        parsed = urlparse(route.request.url)
        path, query = parsed.path, parse_qs(parsed.query)

        def one(name):
            return (query.get(name) or [""])[0]

        if path == "/api/branches":
            _fulfill(route, {"ok": True, "branches": [{
                "branch_uid": BRANCH, "story_uid": "story-1", "state_version": 3}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [{"id": "mara", "label": "Mara", "source_refs": []}],
                "locations": [{"id": "stone_hall", "label": "Stone Hall", "source_refs": []}],
                "events": [], "facts": []}})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": []})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/repeated-phrases":
            repeats = [{
                "sentence_index": 1, "shared_stems": ["lantern"],
                "previous": "The lantern swung low.",
                "current": "Mara lifted the lantern.",
            }] if one("target_uid") == SCENE else []
            _fulfill(route, {"ok": True, "repeats": {
                "branch_uid": one("branch_uid"),
                "repeat_count": len(repeats), "repeats": repeats}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "highlight-test", "ok": True},
                             "model": "highlight-test", "profile": "highlight-test",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "highlight-test", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)


def _highlight_state(page):
    return page.evaluate("""() => {
      const root = document.querySelector('#editor + .an-container .an-editable');
      const dump = (key) => {
        const highlight = CSS.highlights?.get(key);
        return highlight ? [...highlight].map(range => range.toString()) : null;
      };
      return {
        supported: typeof CSS !== 'undefined' && !!CSS.highlights
          && typeof Highlight === 'function',
        repeats: dump('nf-repeat-highlight'),
        entities: dump('nf-entity-highlight'),
        status: document.getElementById('highlightsStatus')?.textContent || '',
        prefsRaw: localStorage.getItem('nf_highlight_prefs') || '{}',
        editorHTML: root ? root.innerHTML : '',
        editorText: root ? root.textContent : '',
        elementCount: root ? root.querySelectorAll('*').length : -1,
      };
    }""")



class HighlightsPhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run highlight E2E")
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
        _install_routes(page)
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            "localStorage.setItem('nf_highlight_prefs', %s);"
            % (
                json.dumps({
                    "theme": "obsidian", "tab": "checks", "navTab": "manuscript",
                    "writingView": "editor", "runtimeProfile": "stable",
                    "branchUid": BRANCH, "targetType": "scene", "targetUid": SCENE,
                }),
                json.dumps({"repeats": False, "entities": False}),
            )
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        # Drive the app through its real UI instead of depending on the
        # session-restore path: pick the branch, then the scene node.
        try:
            page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
            page.select_option("#branchSelector", value=BRANCH)
            page.wait_for_selector(
                "[data-node-select-id='scene-1']", state="attached", timeout=15000)
            page.click("[data-node-select-id='scene-1']")
            page.wait_for_timeout(800)
        except Exception:
            raise AssertionError(
                "scene target never selected; hierarchy HTML="
                + page.evaluate(
                    "() => document.getElementById('hierarchy')?.innerHTML || ''")[:500]
                + " branchSelector="
                + page.evaluate(
                    "() => document.getElementById('branchSelector')?.innerHTML || ''")[:500]
                + f" errors={self.page_errors}")
        page.evaluate("""() => {
          document.querySelector('[data-inspector-tab="checks"]')?.click();
          const panel = document.getElementById('panelChecks');
          if (panel) panel.hidden = false;
        }""")
        page.wait_for_timeout(400)
        page.click("#editor + .an-container .an-editable")
        page.keyboard.type(TEXT)
        page.wait_for_timeout(500)
        return page

    def test_both_toggles_paint_ranges_without_touching_buffer(self):
        page = self._open()
        try:
            before = _highlight_state(page)
            self.assertTrue(before["supported"], "Chromium must expose CSS.highlights")
            self.assertIsNone(before["repeats"])
            self.assertIsNone(before["entities"])
            self.assertIn("lantern", before["editorText"].lower())
            self.assertIn("Mara", before["editorText"])

            page.check("#toggleHighlightRepeats")
            page.wait_for_function(
                "() => CSS.highlights?.get('nf-repeat-highlight')?.size > 0",
                timeout=10000)
            page.wait_for_timeout(100)
            repeated = _highlight_state(page)
            self.assertEqual(sorted(x.lower() for x in repeated["repeats"]),
                             ["lantern", "lantern"])
            # Status is localized (ru in this env); assert the count shape.
            self.assertRegex(repeated["status"], r"(^|\D)1(\D|$)")
            self.assertEqual(json.loads(repeated["prefsRaw"]),
                             {"repeats": True, "entities": False})
            self.assertEqual(repeated["editorHTML"], before["editorHTML"])
            self.assertEqual(repeated["editorText"], before["editorText"])
            self.assertEqual(repeated["elementCount"], before["elementCount"])

            page.check("#toggleHighlightEntities")
            page.wait_for_function(
                "() => CSS.highlights?.get('nf-entity-highlight')?.size > 0",
                timeout=10000)
            page.wait_for_timeout(100)
            entities = _highlight_state(page)
            self.assertEqual(sorted(x.lower() for x in entities["entities"]),
                             ["mara", "mara", "stone hall"])
            self.assertRegex(entities["status"], r"(^|\D)3(\D|$)")
            self.assertEqual(entities["editorHTML"], before["editorHTML"])
            self.assertEqual(entities["editorText"], before["editorText"])
            self.assertEqual(entities["elementCount"], before["elementCount"])

            page.uncheck("#toggleHighlightRepeats")
            page.wait_for_function(
                "() => !CSS.highlights?.get('nf-repeat-highlight')", timeout=10000)
            page.uncheck("#toggleHighlightEntities")
            page.wait_for_function(
                "() => !CSS.highlights?.get('nf-entity-highlight')", timeout=10000)
            cleared = _highlight_state(page)
            self.assertIsNone(cleared["repeats"])
            self.assertIsNone(cleared["entities"])
            self.assertEqual(cleared["status"], "")
            self.assertEqual(cleared["editorHTML"], before["editorHTML"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_target_switch_clears_overlays(self):
        page = self._open()
        try:
            page.check("#toggleHighlightRepeats")
            page.wait_for_function(
                "() => CSS.highlights?.get('nf-repeat-highlight')?.size > 0",
                timeout=10000)
            # Typing made the buffer dirty: real click opens the native
            # #promptDialog discard confirm; accept it via its OK button
            # (#promptDialogOk, returnValue "ok"), then click scene 2 via the
            # delegated node handler.
            page.wait_for_selector(
                "[data-node-select-id='scene-2']", state="attached", timeout=15000)
            page.click("[data-node-select-id='scene-2']")
            try:
                page.wait_for_selector("#promptDialogOk", state="visible", timeout=3000)
                page.click("#promptDialogOk")
            except Exception:
                pass
            page.wait_for_function(
                """() => !CSS.highlights?.get('nf-repeat-highlight')
                    && !CSS.highlights?.get('nf-entity-highlight')""",
                timeout=10000)
            page.wait_for_timeout(600)
            state = _highlight_state(page)
            self.assertIsNone(state["repeats"])
            self.assertIsNone(state["entities"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
