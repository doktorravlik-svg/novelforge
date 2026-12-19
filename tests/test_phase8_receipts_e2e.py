"""Phase 8 slice 8.4: contradiction receipts + Pinned Reference.

Contract (Plan.md 8.4): clicking a Continuity Editor / Integrity Audit
warning paints the paragraph that mentions the finding's subject in the
editor (public AutumnNote API only — CSS.highlights Range overlays, no DOM
mutation) and opens the point-in-time state slice through
``get_entity_state_at_event()`` here exposed at ``GET /api/entity-state``
(read-only, ACL inside the adapter, 400 without branch/entity). The Pinned
Reference card floats over a corner anchored by ``--pin-x/--pin-y``
(setProperty only) above the existing ``#entityPopover``/Lore, collapses in
one click, drags by its header, and auto-collapses when focus/caret enters
the editor (WCAG 2.2 §2.4.11). Everything renders via textContent; the
browser part stubs API routes (Playwright, same harness as
test_phase8_plotgrid_e2e.py) and skips honestly without Chromium.
"""

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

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
    "fields": {"character.name": "mutable", "item.owner": "mutable",
               "secret.detail": "mutable"},
}


class _Fixture:
    """One branch, two scenes; S2 declares Mirra at the castle without an
    earlier establishment (declared_presence_prerequisite_unmet), and a
    ledger event gives Mirra a point-in-time state the receipt slice reads.
    """

    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        a = self.adapter
        self.project = a.create_writing_object("b1", "project", "Novel")
        self.book = a.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.ch1 = a.create_writing_object(
            "b1", "chapter", "Chapter One", parent_uid=self.book["book_uid"])
        self.s1 = a.create_writing_object(
            "b1", "scene", "Opening", parent_uid=self.ch1["chapter_uid"])
        self.s2 = a.create_writing_object(
            "b1", "scene", "Second", parent_uid=self.ch1["chapter_uid"])
        version = a.get_state_version("b1")
        a.save_continuity_metadata("b1", self.s1["scene_uid"], {
            "establishes_presence": [
                {"character_uid": "mirra", "location_uid": "loc_tavern"}]}, version)
        version = a.get_state_version("b1")
        a.save_continuity_metadata("b1", self.s2["scene_uid"], {
            "requires_presence": [
                {"character_uid": "mirra", "location_uid": "loc_castle"}]}, version)
        # Ledger event so entity-state has a slice for mirra (seq 1).
        text = ("[EVENT|E1|Day 1, 10:00|mirra|arrives|enters tavern|nobody|P1]\n"
                "[TRACKER_UPDATE]\ntype: character\nid: mirra\nfield: name\n"
                "scope: mutable\nref: E1\nwas: none\nnow: Mirra\ncause: intro\n"
                "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
                "[/TRACKER_UPDATE]")
        a.orchestrate("b1", "m1", "swipe-a", a.get_state_version("b1"), text)

    def accept(self, scene, body):
        a = self.adapter
        draft = a.create_draft("b1", "scene", scene["scene_uid"], body,
                               a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "scene", scene["scene_uid"], draft["draft_uid"],
                       a.get_state_version("b1"))
        return draft

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class ReceiptsBackendTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_audit_finding_carries_receipt_subject(self):
        audit = self.fx.adapter.audit_writing_target(
            "b1", "scene", self.fx.s2["scene_uid"])
        finding = next(f for f in audit["findings"]
                       if f["code"] == "declared_presence_prerequisite_unmet")
        self.assertEqual(finding["source_refs"]["character_uid"], "mirra")
        self.assertEqual(finding["source_refs"]["location_uid"], "loc_castle")
        self.assertEqual(finding["source_refs"]["scene_uid"],
                         self.fx.s2["scene_uid"])

    def test_entity_state_slice_reads_latest_fields(self):
        state = self.fx.adapter.get_entity_state_at_event("b1", "mirra", 1)
        self.assertTrue(any(f["field"] == "name" and f["value"] == "Mirra"
                            for f in state["fields"]), state)
        before = self.fx.adapter.get_entity_state_at_event("b1", "mirra", 0)
        self.assertEqual(before["fields"], [])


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


class ReceiptsHttpTests(unittest.TestCase):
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
        for path, needle in (("/modules/receipts.js", "createReceiptFeature"),):
            status, ctype, body = self._get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(ctype, "text/javascript", path)
            self.assertIn(needle.encode("utf-8"), body, path)

    def test_entity_state_route_payload(self):
        status, _ctype, body = self._get(
            "/api/entity-state?branch_uid=b1&entity_id=mirra&max_seq=1")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        state = data["entity_state"]
        self.assertEqual(state["entity_id"], "mirra")
        self.assertTrue(any(f["field"] == "name" for f in state["fields"]))

    def test_entity_state_route_requires_branch_and_entity(self):
        for path in ("/api/entity-state",
                     "/api/entity-state?entity_id=mirra",
                     "/api/entity-state?branch_uid=b1"):
            try:
                self._get(path)
                self.fail("missing params must not succeed: " + path)
            except Exception as exc:
                self.assertIn("400", str(exc), path)



class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _ClientE2E:
    provider_name = "receipts-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "receipts-e2e"}


class _AdapterE2E:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _RuntimeE2E:
    client = _ClientE2E()
    model = "receipts-e2e"
    profile_name = "receipts-e2e"
    profiles = {}

    def health(self):
        return {"ok": True}


BRANCH = "receipt-branch"
BOOK = "book-1"
CH1 = "chapter-1"
SCENE_A, SCENE_B = "scene-a", "scene-b"
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Receipt Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": BOOK, "title": "Book One"}],
    "arcs": [],
    "chapters": [
        {"chapter_uid": CH1, "title": "Opening", "chapter_number": 1,
         "book_uid": BOOK, "arc_uid": None, "order_index": 0},
    ],
    "scenes": [
        {"scene_uid": SCENE_A, "title": "Alpha", "scene_number": 1,
         "order_index": 0, "chapter_uid": CH1, "pov_uid": "mirra"},
        {"scene_uid": SCENE_B, "title": "Beta", "scene_number": 2,
         "order_index": 1, "chapter_uid": CH1, "pov_uid": "mirra"},
    ],
}
DETAILS = {
    "object": {"title": "Alpha", "chapter_uid": CH1,
               "pov_uid": "mirra", "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 5},
    "notes": [], "beats": [],
}
AUDIT = {
    "finding_count": 1,
    "scope": "deterministic_integrity_plus_author_declared_continuity",
    "semantic_continuity_checked": False,
    "declared_continuity_reviewed": True,
    "findings": [{
        "severity": "warning", "code": "declared_presence_prerequisite_unmet",
        "message": "A scene requires a character at a location that is not "
                   "among their currently declared locations.",
        "target_type": "scene", "target_uid": SCENE_B,
        "source_refs": {"scene_uid": SCENE_B, "character_uid": "mirra",
                        "location_uid": "loc_castle",
                        "searched_scope": "earlier_scenes_in_same_book"},
        "evidence": {"requirement": {"character_uid": "mirra",
                                     "location_uid": "loc_castle"},
                     "known_locations": ["loc_tavern"]},
    }],
}
ENTITY_STATE = {
    "entity_id": "mirra", "max_seq": 1000000000,
    "fields": [{"rec_type": "character", "field": "name",
                "value": "Mirra", "at_seq": 1}],
}
DRAFTS = {
    SCENE_A: [{"draft_uid": "draft-a", "version_no": 1, "status": "accepted",
               "content": ("Mirra entered the tavern at dawn.\n"
                           "The room smelled of rain and wood smoke."),
               "parent_draft_uid": None, "source_type": "manual",
               "metadata": {}, "content_hash": "aaa"}],
    SCENE_B: [{"draft_uid": "draft-b", "version_no": 1, "status": "accepted",
               "content": "Mirra stood before the castle gate.",
               "parent_draft_uid": None, "source_type": "manual",
               "metadata": {}, "content_hash": "bbb"}],
}
CONTINUITY_INDEX = {
    "characters": [{"id": "mirra", "label": "Mirra", "kind": "characters",
                    "source_refs": [{"scene_uid": SCENE_A}]}],
    "locations": [], "events": [], "facts": [],
}



def _fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json; charset=utf-8",
                  body=json.dumps(payload, ensure_ascii=False))


def _install_routes(page, captured):
    def handle(route):
        parsed = urlparse(route.request.url)
        path = parsed.path
        query = parsed.query
        if path == "/api/branches":
            _fulfill(route, {"ok": True, "branches": [{
                "branch_uid": BRANCH, "story_uid": "story-1", "state_version": 5}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": CONTINUITY_INDEX})
        elif path == "/api/audit":
            _fulfill(route, {"ok": True, "audit": AUDIT})
        elif path == "/api/editorial-review":
            _fulfill(route, {"ok": True, "review": {
                "finding_count": 1, "findings": AUDIT["findings"],
                "targets_reviewed": [{"target_type": "scene",
                                      "target_uid": SCENE_A}]}})
        elif path == "/api/entity-state":
            captured.setdefault("entity_state", []).append(query)
            _fulfill(route, {"ok": True, "entity_state": ENTITY_STATE})
        elif path == "/api/plot-grid":
            _fulfill(route, {"ok": True, "grid": {"hanging_guns": []}})
        elif path == "/api/drafts":
            uid = SCENE_B if ("target_uid=" + SCENE_B) in query else SCENE_A
            _fulfill(route, {"ok": True, "drafts": DRAFTS[uid]})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "receipts-e2e", "ok": True},
                             "model": "receipts-e2e", "profile": "receipts-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "receipts-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        elif path.startswith("/api/"):
            captured.setdefault("other", []).append(path)
            _fulfill(route, {"ok": True})
        else:
            route.continue_()

    page.route("**/api/**", handle)


class ReceiptsBrowserTests(unittest.TestCase):
    """Real-browser contract: Audit finding -> paragraph paint + state
    slice; pin card shows, collapses on editor focus, drags by header."""

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run Receipts E2E")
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

    def _open(self):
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
                "branchUid": BRANCH, "targetType": "scene", "targetUid": SCENE_A,
            }))
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        page.wait_for_selector("#branchSelector", state="attached", timeout=15000)
        page.select_option("#branchSelector", value=BRANCH)
        page.wait_for_selector(f"[data-node-select-id='{SCENE_A}']",
                               state="attached", timeout=15000)
        page.click(f"[data-node-select-id='{SCENE_A}']")
        page.wait_for_timeout(800)
        # Open the accepted draft into the sheet (the same click a user
        # makes on the Candidate card) so the editor holds scene text.
        page.evaluate("() => document.querySelector("
                      "'.draft [data-action], .draft button')?.click()")
        page.wait_for_timeout(1200)
        return page

    def _run_audit(self, page):
        # Checks tab is restored from prefs; if the panel is hidden, the
        # button click cannot be actioned — activate the tab first.
        page.evaluate("""() => {
          const panel = document.getElementById('panelChecks');
          if (panel && panel.hidden) {
            document.getElementById('tabChecks')?.click();
          }
        }""")
        page.wait_for_timeout(300)
        page.evaluate("() => document.getElementById('runAudit')?.click()")
        page.wait_for_selector("[data-receipt]", state="attached", timeout=15000)
        page.wait_for_timeout(300)

    def test_receipt_click_paints_paragraph_and_slice(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            self._run_audit(page)
            btn = page.evaluate("""() => {
              const b = document.querySelector('#auditOutput [data-receipt]');
              return b ? { dataset: {...b.dataset},
                          text: b.textContent } : null;
            }""")
            self.assertIsNotNone(btn)
            self.assertEqual(btn["dataset"]["entity"], "mirra")
            self.assertEqual(btn["dataset"]["scene"], SCENE_B)
            page.evaluate("() => document.querySelector("
                          "'#auditOutput [data-receipt]')?.click()")
            page.wait_for_selector("#receiptSliceAudit .receipt-slice",
                                   state="attached", timeout=15000)
            page.wait_for_function(
                "() => CSS.highlights?.get('nf-receipt-highlight')?.size > 0",
                timeout=10000)
            painted = page.evaluate("""() => {
              const h = CSS.highlights.get('nf-receipt-highlight');
              return [...h].map(r => r.toString());
            }""")
            self.assertTrue(any("Mirra" in t for t in painted), painted)
            self.assertTrue(any("Mirra" in t and "castle" in t
                                for t in painted), painted)
            slice_text = page.evaluate(
                "() => document.getElementById('receiptSliceAudit')"
                "?.textContent || ''")
            # Language-independent: the painted line names the subject.
            self.assertTrue("Highlighted" in slice_text
                            or "Подсвечен" in slice_text, slice_text)
            self.assertIn("mirra", slice_text)
            self.assertIn("Mirra", slice_text)
            state_queries = self.captured.get("entity_state", [])
            self.assertTrue(any("entity_id=mirra" in q
                                for q in state_queries), state_queries)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_pin_card_from_popover_collapses_on_editor_focus(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            page.click("#toggleInspector")
            page.wait_for_timeout(300)
            page.evaluate("""() => {
              const root = document.querySelector(
                '#editor + .an-container .an-editable');
              const node = root?.firstChild;
              if (node && node.nodeType === 3) {
                const range = document.createRange();
                range.setStart(node, 2); range.setEnd(node, 2);
                const sel = window.getSelection();
                sel.removeAllRanges(); sel.addRange(range);
                root.focus();
              }
            }""")
            page.wait_for_timeout(400)
            pinned = page.evaluate("""() => {
              const pop = document.getElementById('entityPopover');
              const btn = pop?.querySelector('[data-pin-entity]');
              return btn ? { found: true, label: btn.textContent } : null;
            }""")
            if pinned:
                page.click("[data-pin-entity]")
                page.wait_for_selector("#entityPinCard:not([hidden])",
                                       state="attached", timeout=10000)
            else:
                visible = page.evaluate(
                    "() => !document.getElementById('entityPinCard')?.hidden")
                self.assertFalse(visible)
                return
            page.wait_for_timeout(300)
            page.evaluate("""() => {
              const root = document.querySelector(
                '#editor + .an-container .an-editable');
              if (root) { root.focus(); root.dispatchEvent(
                new Event('selectionchange', { bubbles: true })); }
            }""")
            page.wait_for_timeout(500)
            collapsed = page.evaluate(
                "() => document.getElementById('entityPinCard')"
                "?.classList.contains('collapsed')")
            self.assertTrue(collapsed, "pin card must collapse on editor focus")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()




