"""Phase 8 slice 8.3: Plot Grid (plot matrix + Chekhov guns + Story Shape).

Contract (Plan.md 8.3): chapters across, story arcs/characters down, on
Event Linking + ``audit_narrative_threads()``; a deterministic
``foreshadow -> payoff`` tracker over ``establishes_events`` /
``requires_events`` and accepted ``[TRACKER_UPDATE] type:foreshadowing``
records (no LLM, no writes; badges/list, click navigates); a compact SVG
"Story Shape" sparkline of accepted volume + scene counts per chapter
(honest zeros, text fallback, no chart library). The grid payload is one
read-only aggregate (``GET /api/plot-grid``); the browser part stubs API
routes (Playwright, same harness as test_phase8_corkboard_e2e.py) and
skips honestly without Chromium. Everything renders via textContent.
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
    "fields": {"character.name": "mutable", "location.name": "mutable",
               "seed.detail": "mutable", "promise.detail": "mutable"},
}


def _uid(stem):
    return stem + "1"


class _Fixture:
    """Two chapters, three scenes; wires continuity + accepted tracker text.

    Scene order: S1 (ch1) -> S2 (ch1) -> S3 (ch2).
    - evt_council: established in S1, REQUIRED in S3 -> paid (not hanging).
    - evt_key: established in S1, never required -> HANGING (event).
    - evt_early: required in S1 BEFORE its establishing scene S2; the
      establish in S2 has no LATER requirement -> HANGING (event).
    - gun_old (tracker): planted in S1, paid_off in S3 -> not hanging.
    - gun_new (tracker): planted/hinted in S2, never paid -> HANGING.
    - gun_unaccepted: planted in an UNACCEPTED candidate of S3 -> ignored.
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
        self.arc = a.create_writing_object(
            "b1", "arc", "Arc One", parent_uid=self.book["book_uid"])
        self.ch1 = a.create_writing_object(
            "b1", "chapter", "Chapter One", parent_uid=self.arc["arc_uid"])
        self.ch2 = a.create_writing_object(
            "b1", "chapter", "Chapter Two", parent_uid=self.book["book_uid"])
        self.s1 = a.create_writing_object(
            "b1", "scene", "Opening", parent_uid=self.ch1["chapter_uid"])
        self.s2 = a.create_writing_object(
            "b1", "scene", "Middle", parent_uid=self.ch1["chapter_uid"])
        self.s3 = a.create_writing_object(
            "b1", "scene", "Climax", parent_uid=self.ch2["chapter_uid"])
        self._continuity()
        self._accepted_texts()

    def _continuity(self):
        def set_meta(scene, block):
            version = self.adapter.get_state_version("b1")
            self.adapter.save_continuity_metadata(
                "b1", scene["scene_uid"], block, version)

        set_meta(self.s1, {
            "establishes_events": [{"event_id": "evt_council"},
                                   {"event_id": "evt_key"}],
        })
        set_meta(self.s2, {
            "requires_events": [{"event_id": "evt_council"}],
            "establishes_events": [{"event_id": "evt_early"}],
        })
        # NOTE: evt_early is established in S2; nothing AFTER S2 requires it
        # (S1 required it earlier, which does not pay the S2 establishment).
        set_meta(self.s1, {
            "establishes_events": [{"event_id": "evt_council"},
                                   {"event_id": "evt_key"}],
            "requires_events": [{"event_id": "evt_early"}],
        })
        set_meta(self.s3, {
            "requires_events": [{"event_id": "evt_council"}],
        })

    def accept(self, scene, body):
        a = self.adapter
        draft = a.create_draft("b1", "scene", scene["scene_uid"], body,
                               a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "scene", scene["scene_uid"], draft["draft_uid"],
                       a.get_state_version("b1"))
        return draft

    def _tracker(self, seed_id, status, ref="E1", cause="seed text"):
        return ("[TRACKER_UPDATE]\n"
                f"type: foreshadowing\nid: {seed_id}\nfield: detail\n"
                f"scope: mutable\nref: {ref}\nwas: none\nnow: planted detail\n"
                f"cause: {cause}\nwhen: Day 1, 10:00\ncertainty: confirmed\n"
                f"status: {status}\n[/TRACKER_UPDATE]")

    def _accepted_texts(self):
        self.accept(self.s1,
                    "Opening prose here. " + self._tracker("gun_old", "planted"))
        self.accept(self.s2,
                    "Middle prose here. " + self._tracker("gun_new", "hinted"))
        self.accept(self.s3,
                    "Climax prose here. " + self._tracker("gun_old", "paid_off"))
        # Unaccepted candidate must never feed the tracker.
        a = self.adapter
        a.create_draft("b1", "scene", self.s3["scene_uid"],
                       "Draft only. " + self._tracker("gun_unaccepted", "planted"),
                       a.get_state_version("b1"), source_type="manual")

    def grid(self):
        return self.adapter.get_plot_grid("b1")

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class PlotGridBackendTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_grid_axes_links_and_flags(self):
        grid = self.fx.grid()
        self.assertEqual(grid["branch_uid"], "b1")
        self.assertIs(grid["read_only"], True)
        self.assertIs(grid["natural_language_inference"], False)
        chapters = grid["hierarchy"]["chapters"]
        self.assertEqual([c["title"] for c in chapters],
                         ["Chapter One", "Chapter Two"])
        self.assertEqual(len(grid["hierarchy"]["scenes"]), 3)
        shape = {r["chapter_uid"]: r for r in grid["book_shape"]}
        self.assertEqual(shape[self.fx.ch1["chapter_uid"]]["scene_count"], 2)
        self.assertEqual(shape[self.fx.ch2["chapter_uid"]]["scene_count"], 1)
        self.assertGreater(shape[self.fx.ch1["chapter_uid"]]["words"], 0)
        arc_titles = {r["chapter_uid"]: r["arc_title"] for r in grid["book_shape"]}
        self.assertEqual(arc_titles[self.fx.ch1["chapter_uid"]], "Arc One")
        event_types = {(l["event_id"], l["link_type"]) for l in grid["links"]}
        self.assertIn(("evt_council", "establishes_events"), event_types)
        self.assertIn(("evt_council", "requires_events"), event_types)
        self.assertIn(("evt_key", "establishes_events"), event_types)

    def test_hanging_guns_are_deterministic(self):
        guns = self.fx.grid()["hanging_guns"]
        by_id = {}
        for g in guns:
            by_id.setdefault(g["event_id"], []).append(g)
        # evt_key: established, never required anywhere later.
        self.assertIn("evt_key", by_id)
        self.assertEqual(by_id["evt_key"][0]["kind"], "event")
        self.assertEqual(by_id["evt_key"][0]["scene_uid"],
                         self.fx.s1["scene_uid"])
        # evt_early: required in S1 (earlier) but established in S2 with no
        # LATER requirement -> still hanging, anchored at S2.
        self.assertIn("evt_early", by_id)
        self.assertEqual(by_id["evt_early"][0]["scene_uid"],
                         self.fx.s2["scene_uid"])
        # evt_council is required later -> NOT hanging.
        self.assertNotIn("evt_council", by_id)
        # Tracker: gun_new planted/hinted and never paid -> hanging;
        # gun_old planted then paid_off -> not hanging;
        # gun_unaccepted lives only in an unaccepted candidate -> ignored.
        self.assertIn("gun_new", by_id)
        self.assertEqual(by_id["gun_new"][0]["kind"], "tracker")
        self.assertEqual(by_id["gun_new"][0]["status"], "hinted")
        self.assertNotIn("gun_old", by_id)
        self.assertNotIn("gun_unaccepted", by_id)
        # Deterministic order: by scene declaration order, then event id.
        keys = [(g["scene_uid"], g["event_id"]) for g in guns]
        self.assertEqual(keys, sorted(keys, key=lambda t: (
            {self.fx.s1["scene_uid"]: 0, self.fx.s2["scene_uid"]: 1,
             self.fx.s3["scene_uid"]: 2}[t[0]], t[1])))

    def test_empty_book_shape_keeps_honest_zeros(self):
        a = self.fx.adapter
        empty_ch = a.create_writing_object(
            "b1", "chapter", "Empty Chapter",
            parent_uid=self.fx.book["book_uid"])
        grid = self.fx.grid()
        shape = {r["chapter_uid"]: r for r in grid["book_shape"]}
        row = shape[empty_ch["chapter_uid"]]
        self.assertEqual(row["words"], 0)
        self.assertEqual(row["scene_count"], 0)
        self.assertEqual(row["accepted_scenes"], 0)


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


class PlotGridHttpTests(unittest.TestCase):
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
        for path, needle in (("/modules/plotgrid.js", "createPlotGrid"),):
            status, ctype, body = self._get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(ctype, "text/javascript", path)
            self.assertIn(needle.encode("utf-8"), body, path)

    def test_plotgrid_route_payload(self):
        status, _ctype, body = self._get("/api/plot-grid?branch_uid=b1")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        grid = data["grid"]
        self.assertIs(grid["read_only"], True)
        ids = {g["event_id"] for g in grid["hanging_guns"]}
        self.assertEqual(ids, {"evt_key", "evt_early", "gun_new"})
        self.assertEqual(len(grid["book_shape"]), 2)
        self.assertEqual(grid["unpaid_thread_count"], len(grid["unpaid_threads"]))

    def test_plotgrid_route_requires_branch(self):
        try:
            self._get("/api/plot-grid")
            self.fail("missing branch_uid must not succeed")
        except Exception as exc:
            self.assertIn("400", str(exc))


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _ClientE2E:
    provider_name = "grid-e2e"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "grid-e2e"}


class _AdapterE2E:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 5


class _RuntimeE2E:
    client = _ClientE2E()
    model = "grid-e2e"
    profile_name = "grid-e2e"
    profiles = {}

    def health(self):
        return {"ok": True}


BRANCH = "grid-branch"
BOOK = "book-1"
ARC = "arc-1"
CH1, CH2 = "chapter-1", "chapter-2"
SCENE_A, SCENE_B, SCENE_C = "scene-a", "scene-b", "scene-c"
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Grid Novel", "metadata": {}},
    "series": [],
    "books": [{"book_uid": BOOK, "title": "Book One"}],
    "arcs": [{"arc_uid": ARC, "book_uid": BOOK, "title": "Arc One"}],
    "chapters": [
        {"chapter_uid": CH1, "title": "Opening", "chapter_number": 1,
         "book_uid": BOOK, "arc_uid": ARC, "order_index": 0},
        {"chapter_uid": CH2, "title": "<i>Finale</i>", "chapter_number": 2,
         "book_uid": BOOK, "arc_uid": None, "order_index": 1},
    ],
    "scenes": [
        {"scene_uid": SCENE_A, "title": "Alpha", "scene_number": 1,
         "order_index": 0, "chapter_uid": CH1, "pov_uid": "mirra"},
        {"scene_uid": SCENE_B, "title": "Beta", "scene_number": 2,
         "order_index": 1, "chapter_uid": CH1, "pov_uid": "mirra"},
        {"scene_uid": SCENE_C, "title": "Gamma", "scene_number": 1,
         "order_index": 0, "chapter_uid": CH2, "pov_uid": None},
    ],
}
DETAILS = {
    "object": {"title": "Alpha", "chapter_uid": CH1,
               "pov_uid": "mirra", "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 5},
    "notes": [], "beats": [],
}
GRID = {
    "branch_uid": BRANCH,
    "scope": "explicit_declarations_and_accepted_text_only",
    "natural_language_inference": False,
    "read_only": True,
    "hierarchy": HIERARCHY,
    "book_shape": [
        {"chapter_uid": CH1, "chapter_title": "Opening", "chapter_number": 1,
         "book_uid": BOOK, "book_title": "Book One", "arc_uid": ARC,
         "arc_title": "Arc One", "words": 120, "sentences": 9,
         "scene_count": 2, "accepted_scenes": 2},
        {"chapter_uid": CH2, "chapter_title": "<i>Finale</i>", "chapter_number": 2,
         "book_uid": BOOK, "book_title": "Book One", "arc_uid": None,
         "arc_title": "", "words": 0, "sentences": 0,
         "scene_count": 1, "accepted_scenes": 0},
    ],
    "links": [
        {"event_id": "evt_council", "link_type": "establishes_events",
         "character_uid": "mirra", "location_uid": None, "story_time": "Day 1",
         "scene_uid": SCENE_A, "scene_title": "Alpha", "chapter_uid": CH1,
         "chapter_title": "Opening", "book_uid": BOOK, "book_title": "Book One"},
        {"event_id": "evt_council", "link_type": "requires_events",
         "character_uid": None, "location_uid": None, "story_time": "Day 3",
         "scene_uid": SCENE_C, "scene_title": "Gamma", "chapter_uid": CH2,
         "chapter_title": "<i>Finale</i>", "book_uid": BOOK, "book_title": "Book One"},
        {"event_id": "evt_key", "link_type": "establishes_events",
         "character_uid": "mirra", "location_uid": None, "story_time": "Day 1",
         "scene_uid": SCENE_A, "scene_title": "Alpha", "chapter_uid": CH1,
         "chapter_title": "Opening", "book_uid": BOOK, "book_title": "Book One"},
    ],
    "link_count": 3,
    "metadata_issues": [],
    "hanging_guns": [
        {"kind": "event", "event_id": "evt_key", "scene_uid": SCENE_A,
         "scene_title": "Alpha", "chapter_uid": CH1,
         "chapter_title": "Opening", "detail": "Day 1"},
        {"kind": "tracker", "event_id": "gun_new", "status": "hinted",
         "scene_uid": SCENE_B, "scene_title": "Beta", "chapter_uid": CH1,
         "chapter_title": "Opening", "detail": "seed text"},
    ],
    "unpaid_threads": [
        {"record_uid": "rec-1", "rec_type": "promise",
         "field_path": "detail", "now_value": "a vow"},
    ],
    "unpaid_thread_count": 1,
    "characters": ["mirra"],
}


def _fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json; charset=utf-8",
                  body=json.dumps(payload, ensure_ascii=False))


def _install_routes(page, captured):
    def handle(route):
        parsed = urlparse(route.request.url)
        path = parsed.path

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
        elif path == "/api/plot-grid":
            _fulfill(route, {"ok": True, "grid": GRID})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": [{
                "draft_uid": "draft-acc-1", "version_no": 1, "status": "accepted",
                "content": "Alpha body.", "parent_draft_uid": None,
                "source_type": "manual", "metadata": {}, "content_hash": "abc"}]})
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
                             "provider": {"id": "grid-e2e", "ok": True},
                             "model": "grid-e2e", "profile": "grid-e2e",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "grid-e2e", "profiles": {}})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        elif path.startswith("/api/"):
            captured.setdefault("other", []).append(path)
            _fulfill(route, {"ok": True})
        else:
            route.continue_()

    page.route("**/api/**", handle)


class PlotGridBrowserTests(unittest.TestCase):
    """Real-browser contract: sparkline + sticky matrix + guns list."""

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run Plot Grid E2E")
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
        return page

    def _open_plotgrid(self, page):
        page.evaluate("() => document.getElementById('viewPlotGrid')?.click()")
        page.wait_for_selector("[data-plot-open]",
                               state="attached", timeout=15000)
        page.wait_for_timeout(500)

    def test_sparkline_matrix_and_guns_render(self):
        page = self._open()
        try:
            self.assertEqual(self.page_errors, [])
            self._open_plotgrid(page)
            svg = page.evaluate("""() => {
              const s = document.querySelector('#plotGridSpark svg.plotgrid-spark');
              return s ? { titles: [...s.querySelectorAll('title')].map(t => t.textContent),
                           circles: s.querySelectorAll('circle').length,
                           zero: s.querySelectorAll('.plotgrid-spark-zero').length } : null;
            }""")
            self.assertIsNotNone(svg)
            self.assertEqual(svg["circles"], 2)
            self.assertEqual(svg["zero"], 1, "empty chapter keeps an honest zero point")
            self.assertTrue(any("Opening" in t for t in svg["titles"]))
            heads = page.evaluate("""() => [...document.querySelectorAll(
                '.plotgrid-chapter-head')].map(h => h.textContent)""")
            self.assertEqual(len(heads), 2)
            self.assertIn("Opening", heads[0] or "")
            self.assertFalse(page.evaluate("""() => !!document.querySelector(
                '.plotgrid-chapter-head i')"""),
                "HTML chapter title must render as text, not markup")
            row_labels = page.evaluate("""() => [...document.querySelectorAll(
                '.plotgrid-row-label')].map(n => n.textContent)""")
            self.assertIn("mirra", row_labels)
            buttons = page.evaluate("""() => [...document.querySelectorAll(
                '[data-plot-open]')].map(b => b.dataset.plotOpen)""")
            self.assertIn(SCENE_A, buttons)
            self.assertIn(SCENE_B, buttons)
            badge = page.evaluate("""() => document.querySelector(
                '.plotgrid-badge-hanging')?.textContent || null""")
            self.assertIn("evt_key", badge or "")
            gun_items = page.evaluate("""() => [...document.querySelectorAll(
                '.plotgrid-gun-link')].map(b => b.textContent)""")
            self.assertTrue(any("evt_key" in t for t in gun_items), gun_items)
            self.assertTrue(any("gun_new" in t for t in gun_items), gun_items)
            status = page.evaluate("""() => document.getElementById(
                'plotGridStatus')?.textContent || ''""")
            self.assertIn("3 event links", status)
            self.assertIn("2 hanging guns", status)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_gun_click_navigates_to_editor(self):
        page = self._open()
        try:
            self._open_plotgrid(page)
            first = page.evaluate("""() => document.querySelector(
                '.plotgrid-gun-link')?.dataset.plotOpen || null""")
            self.assertEqual(first, SCENE_A)
            page.click(".plotgrid-gun-link")
            page.wait_for_timeout(1200)
            view = page.evaluate("""() => !document.getElementById(
                'writingViewEditor')?.hidden""")
            self.assertTrue(view)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
