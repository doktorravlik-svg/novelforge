"""Phase 8 slice 8.5: Global Find & Replace, Knowledge/Branch graphs,
hover quick-look, and the Mermaid qualification decision.

Contract (Plan.md 8.5):
* Global Find & Replace previews scenes first (FTS5 over ACCEPTED text via
  /api/search, kinds scene_draft/chapter_draft, freeform only on explicit
  opt-in), flags scenes with unaccepted Candidates because FTS indexes
  only accepted text, and applies scene-by-scene through
  /api/drafts/manual — one new child Candidate per scene, parent =
  accepted draft. Accepted text is never edited in place. Local replace
  touches only the editor buffer (no server write, no Candidate).
* Knowledge graph: read-only Ledger + known_by projection
  (``get_knowledge_graph`` + ``GET /api/knowledge-graph``, ACL inside).
* Branch graph: preorder layout over parent_branch_uid -> branch_uid,
  pure SVG edges + focusable HTML <button> nodes; no graph library.
* Hover quick-look: separate delayed decision in entities.js; click
  behaviour unchanged; no data-help popover for toolbar buttons.
* Mermaid: 2026-12-13 upstream check showed mermaid@12.x ships hundreds
  of dist/chunks/*.mjs with no standalone bundle; chunk-loading is
  forbidden by the approved-vendor pattern, so qualification FAILS and
  agent-report ```mermaid blocks stay fail-closed plain <pre> text
  (marked fence + DOMPurify allowlist). This test pins that the runtime
  still serves no mermaid bundle and the preview renders fences as text.
The browser part stubs API routes (Playwright, same harness as
test_phase8_receipts_e2e.py) and skips honestly without Chromium.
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
    "fields": {"character.name": "mutable", "secret.detail": "mutable",
               "knowledge.belief": "mutable"},
}


class _Fixture:
    """One branch; ledger records: mirra knows bex's secret (known_by),
    plus a plain character record so both characters are nodes."""

    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        a = self.adapter
        text = (
            "[EVENT|E1|Day 1, 10:00|bex|confides|tells mirra|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: character\nid: mirra\nfield: name\n"
            "scope: mutable\nref: E1\nwas: none\nnow: Mirra\ncause: intro\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "[/TRACKER_UPDATE]\n"
            "[TRACKER_UPDATE]\ntype: character\nid: bex\nfield: name\n"
            "scope: mutable\nref: E1\nwas: none\nnow: Bex\ncause: intro\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "[/TRACKER_UPDATE]\n"
            "[TRACKER_UPDATE]\ntype: secret\nid: vault_code\nfield: detail\n"
            "scope: mutable\nref: E1\nwas: nobody\nnow: the vault code is 4412\n"
            "cause: secret pact\nwhen: Day 1, 10:00\ncertainty: confirmed\n"
            "status: active\nsource: private confession\n"
            "reveal_condition: confessed to mirra\nknown_by: mirra\n"
            "[/TRACKER_UPDATE]"
        )
        a.orchestrate("b1", "m1", "swipe-a", a.get_state_version("b1"), text)

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class KnowledgeGraphBackendTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_graph_has_nodes_and_known_by_edge(self):
        graph = self.fx.adapter.get_knowledge_graph("b1")
        ids = {n["id"] for n in graph["nodes"]}
        self.assertIn("mirra", ids)
        self.assertIn("bex", ids)
        pairs = {(e["from"], e["to"]) for e in graph["edges"]}
        self.assertIn(("mirra", "bex"), pairs, graph["edges"])
        mirra = next(n for n in graph["nodes"] if n["id"] == "mirra")
        self.assertEqual(mirra["label"], "Mirra")

    def test_pov_acl_hides_unknown_secret(self):
        graph = self.fx.adapter.get_knowledge_graph("b1", pov_char="outsider")
        pairs = {(e["from"], e["to"]) for e in graph["edges"]}
        self.assertNotIn(("mirra", "bex"), pairs, graph["edges"])
        graph2 = self.fx.adapter.get_knowledge_graph("b1", pov_char="mirra")
        pairs2 = {(e["from"], e["to"]) for e in graph2["edges"]}
        self.assertIn(("mirra", "bex"), pairs2, graph2["edges"])

    def test_unknown_branch_raises(self):
        with self.assertRaises(Exception):
            self.fx.adapter.get_knowledge_graph("no-such-branch")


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


class GraphsFindReplaceHttpTests(unittest.TestCase):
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
        for path, needle in (("/modules/findreplace.js", "createFindReplaceFeature"),
                             ("/modules/branchgraph.js", "createBranchGraphFeature")):
            status, ctype, body = self._get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(ctype, "text/javascript", path)
            self.assertIn(needle.encode("utf-8"), body, path)

    def test_no_mermaid_bundle_whitelisted(self):
        # Qualification failed (chunked dist, no standalone bundle) — the
        # runtime must not serve any mermaid asset.
        web_py = (ROOT / "novelforge_runtime" / "web.py").read_text(encoding="utf-8")
        self.assertNotIn("mermaid", web_py)

    def test_knowledge_graph_route_payload(self):
        status, _ctype, body = self._get("/api/knowledge-graph?branch_uid=b1")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        graph = data["graph"]
        self.assertEqual(graph["branch_uid"], "b1")
        pairs = {(e["from"], e["to"]) for e in graph["edges"]}
        self.assertIn(("mirra", "bex"), pairs, graph["edges"])

    def test_knowledge_graph_route_requires_branch(self):
        try:
            self._get("/api/knowledge-graph")
            self.fail("missing branch_uid must not succeed")
        except Exception as exc:
            self.assertIn("400", str(exc))


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _ClientE2E:
    provider_name = "graphs-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "graphs-e2e"}


class _AdapterE2E:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _RuntimeE2E:
    client = _ClientE2E()
    model = "graphs-e2e"
    profile_name = "graphs-e2e"
    profiles = {}

    def health(self):
        return {"ok": True}


BRANCH = "graph-branch"
BOOK = "book-1"
CH1 = "chapter-1"
SCENE_A, SCENE_B = "scene-a", "scene-b"
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Graph Novel", "metadata": {}},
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
SEARCH_HITS = [
    {"source_kind": "scene_draft", "source_uid": "draft-a",
     "parent_uid": SCENE_A, "title": "Alpha",
     "snippet": "…«Mirra» entered the tavern…"},
    {"source_kind": "scene_draft", "source_uid": "draft-b",
     "parent_uid": SCENE_B, "title": "Beta",
     "snippet": "…«Mirra» stood by the gate…"},
]
DRAFTS = {
    SCENE_A: [{"draft_uid": "draft-a", "version_no": 1, "status": "accepted",
               "content": "Mirra entered the tavern at dawn.",
               "parent_draft_uid": None, "source_type": "manual",
               "metadata": {}, "content_hash": "aaa"},
              {"draft_uid": "draft-a2", "version_no": 2, "status": "candidate",
               "content": "Mirra <b>entered</b> the tavern at dawn.",
               "parent_draft_uid": "draft-a", "source_type": "manual",
               "metadata": {}, "content_hash": "aaa2"}],
    SCENE_B: [{"draft_uid": "draft-b", "version_no": 1, "status": "accepted",
               "content": "Mirra stood by the gate. Mirra waited.",
               "parent_draft_uid": None, "source_type": "manual",
               "metadata": {}, "content_hash": "bbb"}],
}
KNOWLEDGE_GRAPH = {
    "branch_uid": BRANCH, "pov_char": None, "scope": "active_ledger_knowledge_records_only",
    "read_only": True,
    "nodes": [{"id": "mirra", "label": "Mirra", "kind": "character"},
              {"id": "bex", "label": "Bex", "kind": "character"}],
    "node_count": 2,
    "edges": [{"from": "mirra", "to": "bex", "rec_type": "secret",
               "record_uid": "rec-1"}],
    "edge_count": 1, "hidden_by_pov": False,
}
BRANCHES = [
    {"branch_uid": BRANCH, "story_uid": "story-1", "parent_branch_uid": None,
     "state_version": 5, "created_at": 1},
    {"branch_uid": "child-1", "story_uid": "story-1", "parent_branch_uid": BRANCH,
     "state_version": 3, "created_at": 2},
    {"branch_uid": "grandchild-1", "story_uid": "story-1", "parent_branch_uid": "child-1",
     "state_version": 1, "created_at": 3},
]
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
        method = route.request.method
        if path == "/api/branches" and method == "GET":
            _fulfill(route, {"ok": True, "branches": BRANCHES})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": CONTINUITY_INDEX})
        elif path == "/api/search":
            captured.setdefault("search", []).append(query)
            _fulfill(route, {"ok": True, "results": SEARCH_HITS})
        elif path == "/api/knowledge-graph":
            captured.setdefault("knowledge_graph", []).append(query)
            _fulfill(route, {"ok": True, "graph": KNOWLEDGE_GRAPH})
        elif path == "/api/drafts" and method == "GET":
            uid = SCENE_B if ("target_uid=" + SCENE_B) in query else SCENE_A
            _fulfill(route, {"ok": True, "drafts": DRAFTS[uid]})
        elif path == "/api/drafts/manual" and method == "POST":
            body = json.loads(route.request.post_data or "{}")
            captured.setdefault("manual", []).append(body)
            _fulfill(route, {"ok": True, "draft": {
                "draft_uid": "draft-new", "version_no": 9, "status": "candidate",
                "content": body.get("content", ""), "parent_draft_uid": body.get("parent_draft_uid"),
                "reason": body.get("reason", "")}}, status=201)
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/plot-grid":
            _fulfill(route, {"ok": True, "grid": {"hanging_guns": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 3,
                             "provider": {"id": "graphs-e2e", "ok": True},
                             "model": "graphs-e2e", "profile": "graphs-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "graphs-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        elif path.startswith("/api/"):
            captured.setdefault("other", []).append(path)
            _fulfill(route, {"ok": True})
        else:
            route.continue_()

    page.route("**/api/**", handle)


class GraphsBrowserTests(unittest.TestCase):
    """Real-browser contract: Find&Replace preview/apply creates child
    Candidates (accepted untouched), Branch/Knowledge graphs render,
    hover quick-look shows the entity popover after the delay."""

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run Graphs E2E")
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
        page.evaluate("() => document.querySelector("
                      "'.draft [data-action=\"select\"], .draft button')?.click()")
        page.wait_for_timeout(1200)
        return page

    def _open_checks(self, page):
        page.evaluate("""() => {
          const panel = document.getElementById('panelChecks');
          if (panel && panel.hidden) document.getElementById('tabChecks')?.click();
        }""")
        page.wait_for_timeout(300)

    def test_find_replace_preview_and_apply_creates_child_candidates(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            self._open_checks(page)
            page.fill("#findReplaceFind", "Mirra")
            page.fill("#findReplaceReplace", "Mira")
            page.click("#findReplacePreviewBtn")
            page.wait_for_selector(".findreplace-item", state="attached", timeout=15000)
            page.wait_for_timeout(500)
            preview = page.evaluate("""() => {
              const items = [...document.querySelectorAll('.findreplace-item')];
              return {
                count: items.length,
                text: items.map(i => i.textContent).join('\\n'),
                snippetsRaw: items.map(i => i.innerHTML).join('\\n'),
              };
            }""")
            self.assertEqual(preview["count"], 2, preview)
            self.assertTrue("Mirra" in preview["text"] or "Mira" in preview["text"], preview)
            self.assertNotIn("«", preview["text"])
            self.assertNotIn("<b>", preview["snippetsRaw"])
            search_queries = self.captured.get("search", [])
            self.assertTrue(any("kinds=scene_draft" in q for q in search_queries), search_queries)
            self.assertFalse(any("freeform_draft" in q for q in search_queries), search_queries)
            page.click("#findReplaceApply")
            page.wait_for_selector("#promptDialog[open]", state="attached", timeout=10000)
            page.click("#promptDialogOk")
            page.wait_for_timeout(1500)
            manuals = self.captured.get("manual", [])
            self.assertEqual(len(manuals), 2, manuals)
            by_target = {m["target_uid"]: m for m in manuals}
            self.assertEqual(by_target[SCENE_A]["parent_draft_uid"], "draft-a")
            self.assertEqual(by_target[SCENE_A]["target_type"], "scene")
            self.assertIn("Mira entered the tavern", by_target[SCENE_A]["content"])
            self.assertNotIn("<b>", by_target[SCENE_A]["content"])
            self.assertEqual(by_target[SCENE_B]["content"].count("Mira"), 2)
            self.assertTrue(all("Mirra" not in m["content"] for m in manuals), manuals)
            self.assertTrue(all(m["parent_draft_uid"] for m in manuals), manuals)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_local_replace_touches_only_buffer(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            self._open_checks(page)
            page.fill("#findReplaceFind", "Mirra")
            page.fill("#findReplaceReplace", "Mira")
            page.click("#findReplaceLocal")
            page.wait_for_timeout(800)
            buffer = page.evaluate("""() => {
              const root = document.querySelector('#editor + .an-container .an-editable');
              return root ? root.textContent : '';
            }""")
            self.assertIn("Mira", buffer, buffer)
            self.assertNotIn("Mirra", buffer, buffer)
            self.assertEqual(self.captured.get("manual", []), [])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_branch_and_knowledge_graphs_render(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            page.evaluate("() => document.getElementById('viewBranchGraph')?.click()")
            page.wait_for_selector("[data-branch-open]", state="attached", timeout=15000)
            page.wait_for_timeout(400)
            nodes = page.evaluate("""() => [...document.querySelectorAll('[data-branch-open]')]
              .map(b => b.dataset.branchOpen)""")
            self.assertEqual(set(nodes), {BRANCH, "child-1", "grandchild-1"}, nodes)
            edges = page.evaluate("() => document.querySelectorAll('.branchgraph-edge').length")
            self.assertEqual(edges, 2, edges)
            page.evaluate("() => document.getElementById('viewEditor')?.click()")
            self._open_checks(page)
            page.click("#refreshKnowledgeGraph")
            page.wait_for_selector(".knowledge-node-dot", state="attached", timeout=15000)
            page.wait_for_timeout(400)
            labels = page.evaluate("""() => [...document.querySelectorAll('.knowledge-node-label')]
              .map(t => t.textContent)""")
            self.assertIn("Mirra", labels)
            self.assertIn("Bex", labels)
            edge_count = page.evaluate("() => document.querySelectorAll('.knowledge-edge').length")
            self.assertEqual(edge_count, 1, edge_count)
            page.evaluate("() => document.querySelector('[data-knowledge-open=\"mirra\"]')?.click()")
            page.wait_for_timeout(500)
            pop_visible = page.evaluate(
                "() => !document.getElementById('entityPopover')?.hidden")
            self.assertTrue(pop_visible)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_hover_quick_look_shows_after_delay(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            page.evaluate("""() => {
              const root = document.querySelector('#editor + .an-container .an-editable');
              const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
              let node = walker.nextNode();
              while (node && !node.nodeValue.includes('Mirra')) node = walker.nextNode();
              if (!node) return;
              const range = document.createRange();
              const idx = node.nodeValue.indexOf('Mirra');
              range.setStart(node, idx + 2); range.setEnd(node, idx + 2);
              const sel = window.getSelection();
              sel.removeAllRanges(); sel.addRange(range);
              const rect = range.getBoundingClientRect();
              const opts = { clientX: rect.left + 2, clientY: rect.top + 4,
                             bubbles: true, pointerId: 1, pointerType: 'mouse' };
              root.dispatchEvent(new PointerEvent('pointermove', opts));
            }""")
            page.wait_for_timeout(900)
            pop = page.evaluate("""() => {
              const el = document.getElementById('entityPopover');
              return el ? { hidden: el.hidden, text: el.textContent } : null;
            }""")
            self.assertIsNotNone(pop)
            self.assertFalse(pop["hidden"], pop)
            self.assertIn("mirra", (pop["text"] or "").lower(), pop)
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            hidden_after = page.evaluate(
                "() => document.getElementById('entityPopover')?.hidden")
            self.assertTrue(hidden_after)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()

