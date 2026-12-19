"""Phase 7 slice 6: Cross-Branch Compare in a real browser (Plan.md p.335).

Proves that (1) Compare branches fetches the accepted texts of the current
target from both branches and renders the word-level Unified diff with
<del>/<ins> token parts, (2) picking "Use theirs" on a change block and
applying POSTs ONE new child Candidate via /api/drafts/manual (parent =
current accepted draft, audit reason through the dialogs) without touching
the editor buffer, and (3) Side-by-side mode is review-only (table, no pick
buttons, apply stays disabled). API routes are Playwright-fulfilled stubs
so the real app bootstrap runs without a database.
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


BRANCH = "bc-branch"
OTHER = "bc-other"
CHAPTER = "chapter-1"
SCENE = "scene-1"
TEXT_A = "Opening.\nBrave knight enters.\nMiddle stays.\nOld ending."
TEXT_B = "Opening.\nNew knight enters.\nMiddle stays.\nFresh ending."
MERGED = "Opening.\nNew knight enters.\nMiddle stays.\nOld ending."
ACCEPTED_A = {
    "draft_uid": "draft-a-1", "version_no": 1, "status": "accepted",
    "content": TEXT_A, "parent_draft_uid": None, "source_type": "manual",
    "metadata": {}, "content_hash": "aaa",
}
ACCEPTED_B = {
    "draft_uid": "draft-b-1", "version_no": 1, "status": "accepted",
    "content": TEXT_B, "parent_draft_uid": None, "source_type": "manual",
    "metadata": {}, "content_hash": "bbb",
}
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Compare Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening", "chapter_number": 1}],
    "scenes": [
        {"scene_uid": SCENE, "title": "First Scene", "scene_number": 1, "order_index": 0, "chapter_uid": CHAPTER},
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
    provider_name = "bc-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "bc-e2e"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _Runtime:
    client = _Client()
    model = "bc-e2e"
    profile_name = "bc-e2e"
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
                {"branch_uid": BRANCH, "story_uid": "story-1", "state_version": 5},
                {"branch_uid": OTHER, "story_uid": "story-1", "state_version": 2},
                {"branch_uid": "foreign", "story_uid": "story-2", "state_version": 1},
            ]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [], "locations": [], "events": [], "facts": []}})
        elif path == "/api/drafts":
            draft = ACCEPTED_B if one("branch_uid") == OTHER else ACCEPTED_A
            _fulfill(route, {"ok": True, "drafts": [draft]})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/drafts/manual":
            body = json.loads(route.request.post_data or "{}")
            captured["manual"] = body
            _fulfill(route, {"ok": True, "draft": {
                **ACCEPTED_A, "draft_uid": "draft-merged-1", "version_no": 2,
                "status": "candidate", "content": body.get("content", ""),
                "parent_draft_uid": body.get("parent_draft_uid")}}, status=201)
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 2,
                             "provider": {"id": "bc-e2e", "ok": True},
                             "model": "bc-e2e", "profile": "bc-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "bc-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)
class BranchComparePhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run branch-compare E2E")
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
                "branchUid": BRANCH, "targetType": "scene", "targetUid": SCENE,
            })
        )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        try:
            page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
            page.select_option("#branchSelector", value=BRANCH)
            page.wait_for_selector(
                f"[data-node-select-id='{SCENE}']", state="attached", timeout=15000)
            page.click(f"[data-node-select-id='{SCENE}']")
            page.wait_for_timeout(800)
        except Exception:
            raise AssertionError(
                "scene target never selected; hierarchy HTML="
                + page.evaluate(
                    "() => document.getElementById('hierarchy')?.innerHTML || ''")[:500]
                + f" errors={self.page_errors}")
        # Switch to the Diff view first (the panel is hidden in Editor view),
        # then the branch list must offer only same-story others.
        page.click("#viewDiff")
        page.wait_for_timeout(400)
        page.wait_for_function(
            """() => [...document.getElementById('branchCompareSelect').options]
                .some(o => o.value === '%s')""" % OTHER, timeout=15000)
        options = page.eval_on_selector(
            "#branchCompareSelect", "el => [...el.options].map(o => o.value)")
        self.assertEqual(options, [OTHER])
        page.select_option("#branchCompareSelect", value=OTHER)
        return page

    def _select_accepted(self, page, draft_uid):
        # Load the accepted Candidate into the editor buffer (pattern from
        # test_phase7_rewrite_e2e.py) so the buffer-untouched assert below
        # compares a real buffer, not an empty one.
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
        page.click("#viewDiff")
        page.wait_for_timeout(400)
        page.select_option("#branchCompareSelect", value=OTHER)
    def _confirm_dialogs(self, page, reason):
        page.wait_for_selector("#promptDialog", state="visible", timeout=10000)
        page.wait_for_timeout(300)
        page.evaluate("""() => {
          const okBtn = document.getElementById('promptDialogOk');
          if (okBtn) okBtn.click();
        }""")
        page.wait_for_timeout(500)
        page.evaluate("""(reason) => {
          const input = document.getElementById('promptDialogInput');
          if (input && input.offsetParent !== null && !input.value) {
            input.value = reason;
          }
          const okBtn = document.getElementById('promptDialogOk');
          if (okBtn && document.getElementById('promptDialog')?.open) okBtn.click();
        }""", reason)

    def test_unified_word_diff_and_pick_merge_apply(self):
        page = self._open()
        try:
            self._select_accepted(page, ACCEPTED_A["draft_uid"])
            page.wait_for_function(
                "() => !document.getElementById('compareBranchesBtn')?.disabled",
                timeout=10000)
            page.click("#compareBranchesBtn")
            page.wait_for_selector(
                "#branchDiffOutput .diff-change-block", state="attached",
                timeout=15000)
            page.wait_for_timeout(400)
            rendered = page.evaluate("""() => {
              const out = document.getElementById('branchDiffOutput');
              return {
                dels: [...out.querySelectorAll('del.diff-tok-del')].map(x => x.textContent),
                inss: [...out.querySelectorAll('ins.diff-tok-ins')].map(x => x.textContent),
                blocks: out.querySelectorAll('.diff-change-block').length,
                applyDisabled: document.getElementById('applyBranchMergeBtn').disabled,
                applyHidden: document.getElementById('applyBranchMergeBtn').hidden,
                editorText: document.querySelector('#editor + .an-container .an-editable')?.textContent || '',
              };
            }""")
            # Two change blocks (lines 2 and 4); only the differing words are
            # wrapped — the shared " knight enters." stays plain text.
            self.assertEqual(rendered["blocks"], 2)
            self.assertEqual(rendered["dels"], ["Brave", "Old"])
            self.assertEqual(rendered["inss"], ["New", "Fresh"])
            self.assertTrue(rendered["applyDisabled"])  # nothing picked yet
            self.assertFalse(rendered["applyHidden"])

            # Pick just the first block from theirs; keep the rest mine.
            page.click('button[data-hunk="0"][data-side="b"]')
            page.wait_for_timeout(300)
            page.wait_for_function(
                "() => !document.getElementById('applyBranchMergeBtn')?.disabled",
                timeout=10000)
            page.click("#applyBranchMergeBtn")
            self._confirm_dialogs(page, "e2e pick theirs")
            page.wait_for_function(
                "() => (document.getElementById('branchCompareStatus')?.textContent || '').length > 0",
                timeout=15000)
            page.wait_for_timeout(500)

            manual = self.captured.get("manual") or {}
            self.assertEqual(manual.get("branch_uid"), BRANCH)
            self.assertEqual(manual.get("target_type"), "scene")
            self.assertEqual(manual.get("target_uid"), SCENE)
            self.assertEqual(manual.get("parent_draft_uid"),
                             ACCEPTED_A["draft_uid"])
            self.assertEqual(manual.get("content"), MERGED)
            self.assertEqual(manual.get("reason"), "e2e pick theirs")
            # The editor buffer was never rewritten by the merge apply.
            self.assertIn("Brave knight", rendered["editorText"])
            editor_now = page.evaluate(
                "() => document.querySelector('#editor + .an-container .an-editable')?.textContent || ''")
            self.assertEqual(editor_now, rendered["editorText"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_side_by_side_is_review_only(self):
        page = self._open()
        try:
            page.select_option("#diffMode", value="side-by-side")
            page.wait_for_function(
                "() => !document.getElementById('compareBranchesBtn')?.disabled",
                timeout=10000)
            page.click("#compareBranchesBtn")
            page.wait_for_selector(
                "#branchDiffOutput table.diff-table", state="attached",
                timeout=15000)
            page.wait_for_timeout(400)
            rendered = page.evaluate("""() => {
              const out = document.getElementById('branchDiffOutput');
              return {
                pickButtons: out.querySelectorAll('[data-side]').length,
                rows: out.querySelectorAll('tbody tr').length,
                applyDisabled: document.getElementById('applyBranchMergeBtn').disabled,
              };
            }""")
            self.assertEqual(rendered["pickButtons"], 0)  # review-only
            self.assertEqual(rendered["rows"], 4)
            self.assertTrue(rendered["applyDisabled"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()



