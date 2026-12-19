"""Phase 7 slice 5: Split/Merge Scene in a real browser.

Proves that (1) Split at caret POSTs /api/writing/save action=split_scene
with the caret offset, expected_version and an audit reason (through the
askConfirm/askText dialogs), then refreshes hierarchy/drafts, and (2) Merge
with previous POSTs action=merge_scene the same way. API routes are
Playwright-fulfilled stubs so the real app bootstrap runs without a
database (same harness as test_phase7_rewrite_e2e.py).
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


BRANCH = "sm-branch"
CHAPTER = "chapter-1"
SCENE = "scene-1"
SCENE2 = "scene-2"
TEXT = "Alpha one.\n\nBeta two."
TEXT2 = "Gamma three."
ACCEPTED = {
    "draft_uid": "draft-acc-1", "version_no": 1, "status": "accepted",
    "content": TEXT, "parent_draft_uid": None, "source_type": "manual",
    "metadata": {}, "content_hash": "abc",
}
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Split Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1}],
    "scenes": [
        {"scene_uid": SCENE, "title": "First Scene", "scene_number": 1, "order_index": 0, "chapter_uid": CHAPTER},
        {"scene_uid": SCENE2, "title": "Second Scene", "scene_number": 2, "order_index": 1, "chapter_uid": CHAPTER},
    ],
}
DETAILS = {
    "object": {"title": "First Scene", "chapter_uid": CHAPTER,
               "pov_uid": None, "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 5},
    "notes": [], "beats": [],
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "sm-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "sm-e2e"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _Runtime:
    client = _Client()
    model = "sm-e2e"
    profile_name = "sm-e2e"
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
            drafts = [ACCEPTED] if one("target_uid") == SCENE else [
                {**ACCEPTED, "draft_uid": "draft-acc-2", "content": TEXT2}]
            _fulfill(route, {"ok": True, "drafts": drafts})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/writing/save":
            body = json.loads(route.request.post_data or "{}")
            captured.setdefault("saves", []).append(body)
            result = {"new_scene_uid": "scene-new"} if body.get("action") == "split_scene" \
                else {"previous_scene_uid": SCENE}
            _fulfill(route, {"ok": True, "result": result, "state_version": 7})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "sm-e2e", "ok": True},
                             "model": "sm-e2e", "profile": "sm-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "sm-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)



class SceneSplitMergePhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run split/merge E2E")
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

    def _open(self, scene=SCENE):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.captured = {}
        _install_routes(page, self.captured)
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            % json.dumps({
                "theme": "obsidian", "tab": "checks", "navTab": "manuscript",
                "writingView": "editor", "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene", "targetUid": scene,
            })
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        try:
            page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
            page.select_option("#branchSelector", value=BRANCH)
            page.wait_for_selector(
                f"[data-node-select-id='{scene}']", state="attached", timeout=15000)
            page.click(f"[data-node-select-id='{scene}']")
            page.wait_for_timeout(800)
        except Exception:
            raise AssertionError(
                "scene target never selected; hierarchy HTML="
                + page.evaluate(
                    "() => document.getElementById('hierarchy')?.innerHTML || ''")[:500]
                + f" errors={self.page_errors}")
        page.evaluate("""() => {
          document.querySelector('[data-inspector-tab="checks"]')?.click();
          const panel = document.getElementById('panelChecks');
          if (panel) panel.hidden = false;
        }""")
        page.wait_for_timeout(400)
        return page

    def _select_accepted(self, page, draft_uid):
        page.evaluate("""() => {
          document.querySelector('[data-inspector-tab="candidates"]')?.click();
          const panel = document.getElementById('panelCandidates');
          if (panel) panel.hidden = false;
        }""")
        page.wait_for_timeout(300)
        page.wait_for_selector(
            f'[data-draft="{draft_uid}"] button[data-action="select"]',
            state="attached", timeout=15000)
        page.click(f'[data-draft="{draft_uid}"] button[data-action="select"]')
        page.wait_for_timeout(600)
        page.evaluate("""() => {
          document.querySelector('[data-inspector-tab="checks"]')?.click();
          const panel = document.getElementById('panelChecks');
          if (panel) panel.hidden = false;
        }""")
        page.wait_for_timeout(300)

    def _place_caret_before(self, page, needle):
        page.evaluate("""(needle) => {
          const root = document.querySelector('#editor + .an-container .an-editable');
          const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
          let node;
          while ((node = walker.nextNode())) {
            const at = (node.nodeValue || '').indexOf(needle);
            if (at >= 0) {
              const range = document.createRange();
              range.setStart(node, at);
              range.collapse(true);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
              break;
            }
          }
        }""", needle)
        page.wait_for_timeout(300)


    def test_split_at_caret_posts_split_scene(self):
        page = self._open()
        try:
            self._select_accepted(page, ACCEPTED["draft_uid"])
            self._place_caret_before(page, "Beta")
            page.wait_for_function(
                "() => !document.getElementById('splitSceneBtn')?.disabled",
                timeout=10000)
            page.click("#splitSceneBtn")
            # askConfirm dialog (promptDialog) -> confirm, then askText reason.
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
                input.value = 'e2e split reason';
              }
              const okBtn = document.getElementById('promptDialogOk');
              if (okBtn && document.getElementById('promptDialog')?.open) okBtn.click();
            }""")
            page.wait_for_function(
                "() => (document.getElementById('sceneSplitMergeStatus')?.textContent || '').length > 0",
                timeout=15000)
            page.wait_for_timeout(500)
            saves = self.captured.get("saves") or []
            self.assertEqual(len(saves), 1, saves)
            save = saves[0]
            self.assertEqual(save.get("action"), "split_scene")
            self.assertEqual(save.get("target_uid"), SCENE)
            self.assertIsInstance(save.get("split_offset"), int)
            self.assertGreater(save.get("split_offset"), 0)
            self.assertLess(save.get("split_offset"), len(TEXT))
            self.assertTrue(save.get("reason"))
            self.assertIn("expected_version", save)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_merge_with_previous_posts_merge_scene(self):
        page = self._open(scene=SCENE2)
        try:
            page.wait_for_function(
                "() => !document.getElementById('mergeSceneBtn')?.disabled",
                timeout=10000)
            page.click("#mergeSceneBtn")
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
                input.value = 'e2e merge reason';
              }
              const okBtn = document.getElementById('promptDialogOk');
              if (okBtn && document.getElementById('promptDialog')?.open) okBtn.click();
            }""")
            page.wait_for_function(
                "() => (document.getElementById('sceneSplitMergeStatus')?.textContent || '').length > 0",
                timeout=15000)
            page.wait_for_timeout(500)
            saves = self.captured.get("saves") or []
            self.assertEqual(len(saves), 1, saves)
            save = saves[0]
            self.assertEqual(save.get("action"), "merge_scene")
            self.assertEqual(save.get("target_uid"), SCENE2)
            self.assertTrue(save.get("reason"))
            self.assertIn("expected_version", save)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
