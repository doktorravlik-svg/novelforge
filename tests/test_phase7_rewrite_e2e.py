"""Phase 7 slice 4: Paragraph Focus + inline rewrite in a real browser.

Proves that (1) Paragraph Focus paints a CSS Custom Highlight over every
paragraph except the caret one without changing the editor DOM/buffer,
clears on uncheck, and (2) the inline-rewrite button runs the polled
``/api/rewrite`` job and saves the spliced text as a NEW child Candidate
via ``/api/drafts/manual`` (parent = selected Candidate), leaving the
editor buffer untouched. API routes are Playwright-fulfilled stubs so the
real app bootstrap runs without a database.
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


BRANCH = "rewrite-branch"
CHAPTER = "chapter-1"
SCENE = "scene-1"
TEXT = "The lantern swung low over the pier.\n\nMara crossed the stone hall."
REPLACEMENT = "The lantern dipped low over the pier."
PARENT_DRAFT = "draft-parent-1"
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Rewrite Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1}],
    "scenes": [{"scene_uid": SCENE, "title": "First Scene", "scene_number": 1}],
}
DETAILS = {
    "object": {"title": "First Scene", "chapter_uid": CHAPTER,
               "pov_uid": None, "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 1},
    "notes": [], "beats": [],
}
DRAFT = {
    "draft_uid": PARENT_DRAFT, "version_no": 2, "status": "candidate",
    "content": TEXT, "parent_draft_uid": None, "source_type": "manual",
    "metadata": {}, "content_hash": "abc",
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "rewrite-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "rewrite-e2e"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "rewrite-e2e"
    profile_name = "rewrite-e2e"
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
                "branch_uid": BRANCH, "story_uid": "story-1", "state_version": 3}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [], "locations": [], "events": [], "facts": []}})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": [DRAFT]})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/rewrite":
            body = json.loads(route.request.post_data or "{}")
            captured["rewrite_start"] = body
            _fulfill(route, {"ok": True, "request_uid": body.get("request_uid") or "rw-e2e",
                             "job": {"state": "queued", "phase": "queued"}}, status=202)
        elif path == "/api/rewrite/status":
            _fulfill(route, {"ok": True, "job": {
                "state": "completed", "phase": "completed",
                "result": {"replacement": REPLACEMENT, "dial": "polish"}}})
        elif path == "/api/drafts/manual":
            body = json.loads(route.request.post_data or "{}")
            captured["manual"] = body
            _fulfill(route, {"ok": True, "draft": {
                **DRAFT, "draft_uid": "draft-patch-1", "version_no": 3,
                "content": body.get("content", ""), "parent_draft_uid": body.get("parent_draft_uid")}}, status=201)
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "rewrite-e2e", "ok": True},
                             "model": "rewrite-e2e", "profile": "rewrite-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "rewrite-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)


def _focus_state(page):
    return page.evaluate("""() => {
      const root = document.querySelector('#editor + .an-container .an-editable');
      const dump = (key) => {
        const highlight = CSS.highlights?.get(key);
        return highlight ? [...highlight].map(range => range.toString()) : null;
      };
      return {
        supported: typeof CSS !== 'undefined' && !!CSS.highlights
          && typeof Highlight === 'function',
        dimmed: dump('nf-paragraph-focus'),
        status: document.getElementById('paragraphFocusStatus')?.textContent || '',
        prefRaw: localStorage.getItem('nf_paragraph_focus') || '',
        editorHTML: root ? root.innerHTML : '',
        editorText: root ? root.textContent : '',
        elementCount: root ? root.querySelectorAll('*').length : -1,
      };
    }""")


class RewritePhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run rewrite E2E")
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

    def _open(self, type_text=True):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.captured = {}
        _install_routes(page, self.captured)
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            "localStorage.setItem('nf_paragraph_focus', '0');"
            % json.dumps({
                "theme": "obsidian", "tab": "checks", "navTab": "manuscript",
                "writingView": "editor", "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene", "targetUid": SCENE,
            })
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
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
        if type_text:
            page.click("#editor + .an-container .an-editable")
            page.keyboard.type(TEXT)
            page.wait_for_timeout(500)
        return page

    def test_paragraph_focus_dims_other_paragraphs_only(self):
        page = self._open()
        try:
            before = _focus_state(page)
            self.assertTrue(before["supported"], "Chromium must expose CSS.highlights")
            self.assertIsNone(before["dimmed"])
            self.assertEqual(before["prefRaw"], "0")
            self.assertIn("lantern", before["editorText"].lower())

            page.check("#toggleParagraphFocus")
            page.wait_for_function(
                "() => CSS.highlights?.get('nf-paragraph-focus')?.size > 0",
                timeout=10000)
            page.wait_for_timeout(100)
            focused = _focus_state(page)
            # Caret sits in the second paragraph (end of typed text): the
            # first paragraph is the dimmed one, the caret paragraph is not.
            self.assertEqual(
                [x.strip() for x in focused["dimmed"]],
                ["The lantern swung low over the pier."])
            self.assertEqual(focused["prefRaw"], "1")
            self.assertEqual(focused["editorHTML"], before["editorHTML"])
            self.assertEqual(focused["editorText"], before["editorText"])
            self.assertEqual(focused["elementCount"], before["elementCount"])
            self.assertTrue(focused["status"].strip())

            page.uncheck("#toggleParagraphFocus")
            page.wait_for_function(
                "() => !CSS.highlights?.get('nf-paragraph-focus')", timeout=10000)
            cleared = _focus_state(page)
            self.assertIsNone(cleared["dimmed"])
            self.assertEqual(cleared["status"], "")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_inline_rewrite_creates_patch_candidate(self):
        page = self._open(type_text=False)
        try:
            # Select the patch Candidate (parent) via its card action button;
            # the editor is clean, so no discard confirm interrupts.
            page.evaluate("""() => {
              document.querySelector('[data-inspector-tab="candidates"]')?.click();
              const panel = document.getElementById('panelCandidates');
              if (panel) panel.hidden = false;
            }""")
            page.wait_for_timeout(300)
            page.wait_for_selector(
                f'[data-draft="{PARENT_DRAFT}"] button[data-action="select"]',
                state="attached", timeout=15000)
            page.click(f'[data-draft="{PARENT_DRAFT}"] button[data-action="select"]')
            page.wait_for_timeout(600)
            self.assertIn("lantern", _focus_state(page)["editorText"].lower())
            # The rewrite panel lives in Checks: switch back so its button
            # is clickable (selection survives the tab switch).
            page.evaluate("""() => {
              document.querySelector('[data-inspector-tab="checks"]')?.click();
              const panel = document.getElementById('panelChecks');
              if (panel) panel.hidden = false;
            }""")
            page.wait_for_timeout(300)

            # Select the first sentence in the editor.
            page.evaluate("""() => {
              const root = document.querySelector('#editor + .an-container .an-editable');
              const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
              const needle = 'The lantern swung low over the pier.';
              let node;
              while ((node = walker.nextNode())) {
                const at = (node.nodeValue || '').indexOf(needle);
                if (at >= 0) {
                  const range = document.createRange();
                  range.setStart(node, at);
                  range.setEnd(node, at + needle.length);
                  const sel = window.getSelection();
                  sel.removeAllRanges();
                  sel.addRange(range);
                  break;
                }
              }
            }""")
            page.wait_for_timeout(300)
            page.wait_for_function(
                "() => !document.getElementById('rewriteSelectionBtn')?.disabled",
                timeout=10000)

            page.click("#rewriteSelectionBtn")
            page.wait_for_function(
                "() => (document.getElementById('rewriteStatus')?.textContent || '').length > 0",
                timeout=15000)
            page.wait_for_timeout(500)

            start = self.captured.get("rewrite_start") or {}
            self.assertEqual(start.get("fragment"),
                             "The lantern swung low over the pier.")
            self.assertEqual(start.get("dial"), "polish")
            self.assertTrue(start.get("request_uid", "").startswith("nfrewrite-"))
            self.assertIn("Light polish", start.get("instruction", ""))

            manual = self.captured.get("manual") or {}
            self.assertEqual(manual.get("parent_draft_uid"), PARENT_DRAFT)
            expected = REPLACEMENT + "\n\nMara crossed the stone hall."
            self.assertEqual(manual.get("content"), expected)
            self.assertIn("(polish)", manual.get("reason", ""))

            # The editor buffer itself was never mutated by the job.
            self.assertIn("The lantern swung low", _focus_state(page)["editorText"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()


