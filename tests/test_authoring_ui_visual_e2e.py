"""Playwright visual regression checks for the NovelForge authoring workspace.

Runs the real loopback HTTP server and production UI in Chromium. It records
screenshots, browser errors, HTTP failures and layout geometry at desktop,
tablet and mobile widths.
"""
from __future__ import annotations

import json
import os
import threading
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from novelforge_runtime.web import create_server


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "visual-test"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "visual-test"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "visual-test"
    profile_name = "visual-test"
    profiles = {}

    def health(self):
        return {"ok": True}


class NovelForgeVisualE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run UI visual E2E")
        cls.out = Path(os.environ.get("NOVELFORGE_VISUAL_OUT", "test-results/novelforge-ui"))
        cls.out.mkdir(parents=True, exist_ok=True)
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

    def test_responsive_layout_and_key_controls(self):
        report = {
            "base_url": self.base,
            "viewports": [],
            "checks": {},
            "page_errors": [],
            "console_errors": [],
            "failed_requests": [],
            "bad_responses": [],
        }
        page = self.browser.new_page()
        page.on("pageerror", lambda exc: report["page_errors"].append(str(exc)))
        page.on("console", lambda msg: report["console_errors"].append(msg.text)
                if msg.type == "error" else None)
        def _on_failed(req):
            # The diagnostics unload beacon is aborted by the looped goto
            # navigations between viewports; ignore only that known case.
            if "/api/diagnostics/ui" in req.url and req.failure == "net::ERR_ABORTED":
                return
            report["failed_requests"].append({"url": req.url, "error": req.failure})
        page.on("requestfailed", _on_failed)
        page.on("response", lambda resp: report["bad_responses"].append(
            {"url": resp.url, "status": resp.status})
                if resp.status >= 400 else None)

        for width, height in ((1440, 900), (1024, 768), (768, 900), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            response = page.goto(self.base + "/", wait_until="networkidle")
            self.assertIsNotNone(response, "UI navigation returned no response")
            self.assertEqual(response.status, 200, "UI document did not load")
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            page.wait_for_timeout(150)
            data = page.evaluate("""() => {
              const rect = (selector) => {
                const el = document.querySelector(selector);
                if (!el) return { found: false };
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return {found:true, x:r.x, y:r.y, width:r.width, height:r.height,
                  right:r.right, bottom:r.bottom, display:s.display,
                  overflowX:s.overflowX, flexWrap:s.flexWrap, maxHeight:s.maxHeight,
                  scrollWidth:el.scrollWidth, clientWidth:el.clientWidth};
              };
              const selectors = {
                workspace: '#workspace',
                navigatorPane: '#navigatorPane',
                inspectorPane: '#inspectorPane',
                navResize: '#navResize',
                inspectorResize: '#inspectorResize',
                writingPane: '.writing-pane',
                writingToolbar: '.writing-toolbar',
                workspaceControls: '.workspace-controls',
                language: '#langSelect',
                theme: '#themeSelect',
                revisionRow: '.revision-row',
                parentLabel: '#editParentLabel',
                sceneSaveRow: '.scene-save-row',
                sceneSaveButtons: '.scene-save-row .field-grow',
                autumnToolbar: '#writingViewEditor .an-toolbar',
                autumnSelect: '#writingViewEditor .an-select',
                documents: '#documents'
              };
              const elements = Object.fromEntries(Object.entries(selectors)
                .map(([k,v]) => [k, rect(v)]));
              // Stress the same status slot that can contain Freeform target
              // feedback; long text must wrap below/alongside actions, not
              // collide with Save details / outline / target buttons.
              const detailsStatus = document.querySelector('.scene-save-row > #detailsStatus');
              if (detailsStatus) detailsStatus.textContent =
                'Freeform target: 5,000 words · current draft is below target · saved locally';
              const doc = document.documentElement;
              return {viewport:{width:innerWidth,height:innerHeight},
                document:{scrollWidth:doc.scrollWidth,clientWidth:doc.clientWidth,
                  scrollHeight:doc.scrollHeight,clientHeight:doc.clientHeight},
                elements,
                autumnSelects: [...document.querySelectorAll('#writingViewEditor .an-toolbar .an-select')]
                  .map(el => { const r=el.getBoundingClientRect(); return {width:r.width,right:r.right}; }),
                sceneActionItems: [...document.querySelectorAll(
                  '.scene-save-row .field-grow button, .scene-save-row > #detailsStatus'
                )].map(el => { const r=el.getBoundingClientRect(); return {
                  tag:el.tagName, text:(el.textContent||'').trim().slice(0,60),
                  x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height
                }; })};
            }""")
            report["viewports"].append(data)
            page.screenshot(path=str(self.out / f"workspace-{width}x{height}.png"),
                            full_page=True, animations="disabled")

        # Exercise the real exported factory rather than assuming formatDate is
        # a top-level module export. This catches both module and API regressions.
        date_result = page.evaluate("""async () => {
          const module = await import('/modules/i18n.js');
          if (typeof module.createI18n !== 'function') {
            throw new Error('i18n.js does not export createI18n');
          }
          const i18n = module.createI18n({
            $: selector => document.querySelector(selector),
            state: {}
          });
          return {
            seconds: i18n.formatDate(1765281600, 'en-US'),
            milliseconds: i18n.formatDate(1765281600000, 'en-US'),
            numericString: i18n.formatDate('1765281600', 'en-US'),
            zero: i18n.formatDate(0, 'en-US'),
            nullValue: i18n.formatDate(null, 'en-US')
          };
        }""")
        report["checks"]["dateFormatting"] = date_result
        report["checks"]["pageErrors"] = report["page_errors"]
        report["checks"]["consoleErrors"] = report["console_errors"]
        report["checks"]["failedRequests"] = report["failed_requests"]
        report["checks"]["badResponses"] = report["bad_responses"]
        (self.out / "visual-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        # The diagnostics unload beacon fires on each looped goto; let the
        # last one complete before closing so it is not ERR_ABORTED.
        page.wait_for_timeout(800)
        page.close()

        self.assertEqual(report["page_errors"], [], "Browser JavaScript errors detected")
        self.assertEqual(report["failed_requests"], [], "Browser requests failed")
        self.assertEqual(report["bad_responses"], [], "UI/API returned HTTP errors")
        self.assertEqual(date_result["seconds"], date_result["milliseconds"])
        self.assertEqual(date_result["seconds"], date_result["numericString"])
        self.assertEqual(date_result["seconds"], "12/9/2025",
                         "Unix seconds must format to the expected calendar date, not 1970")
        self.assertEqual(date_result["zero"], "")
        self.assertEqual(date_result["nullValue"], "")

        for viewport in report["viewports"]:
            w = viewport["viewport"]["width"]
            doc = viewport["document"]
            els = viewport["elements"]
            self.assertLessEqual(doc["scrollWidth"], doc["clientWidth"] + 1,
                                 f"Horizontal page overflow at {w}px: {doc}")

            for key in ("workspace", "navigatorPane", "inspectorPane", "writingPane", "writingToolbar", "language"):
                self.assertTrue(els[key]["found"], f"Missing {key} at {w}px")

            if w <= 760:
                nav = els["navigatorPane"]
                writing = els["writingPane"]
                inspector = els["inspectorPane"]
                self.assertEqual(els["navResize"]["display"], "none",
                                 f"Navigator resize handle should be hidden on mobile ({w}px)")
                self.assertEqual(els["inspectorResize"]["display"], "none",
                                 f"Inspector resize handle should be hidden on mobile ({w}px)")
                self.assertLessEqual(abs(nav["x"] - writing["x"]), 2,
                                     f"Navigator and writing pane should share mobile column ({w}px)")
                self.assertGreaterEqual(writing["y"], nav["bottom"] - 1,
                                        f"Writing pane should follow navigator on mobile ({w}px)")
                self.assertGreaterEqual(inspector["y"], writing["bottom"] - 1,
                                        f"Inspector should follow writing pane on mobile ({w}px)")

            lang = els["language"]
            self.assertGreaterEqual(lang["width"], 72,
                                    f"Language selector collapsed at {w}px")
            self.assertLessEqual(lang["right"], els["writingToolbar"]["right"] + 2,
                                 f"Language selector escapes toolbar at {w}px")

            row = els["sceneSaveButtons"]
            if row["found"] and row["width"] > 0:
                self.assertLessEqual(row["scrollWidth"], row["clientWidth"] + 2,
                                     f"Scene action row overflows at {w}px")

            toolbar = els["autumnToolbar"]
            if toolbar["found"] and toolbar["width"] > 0:
                self.assertEqual(toolbar["flexWrap"], "wrap",
                                 f"AutumnNote toolbar must wrap instead of squeezing controls at {w}px")
                self.assertEqual(toolbar["maxHeight"], "none",
                                 f"AutumnNote toolbar must not be clamped to 44px at {w}px")
                self.assertNotIn(toolbar["overflowX"], ("auto", "scroll"),
                                f"AutumnNote toolbar must not hide controls in a horizontal scroller at {w}px")
                self.assertGreaterEqual(toolbar["height"], 30,
                                   f"AutumnNote toolbar row is below the 30px touch target at {w}px")
                self.assertLessEqual(toolbar["scrollWidth"], toolbar["clientWidth"] + 2,
                                     f"AutumnNote toolbar content overflows at {w}px")
                for select in viewport["autumnSelects"]:
                    self.assertGreaterEqual(select["width"], 64,
                                            f"AutumnNote selector is squeezed ({select['width']}px) at {w}px")

            # Scene action controls and status text must not overlap after wrapping.
            actions = viewport["sceneActionItems"]
            scene_row = els["sceneSaveRow"]
            for action in actions:
                self.assertGreaterEqual(action["x"], scene_row["x"] - 1,
                                        f"Scene action/status begins outside its row at {w}px: {action}")
                self.assertLessEqual(action["right"], scene_row["right"] + 2,
                                     f"Scene action/status escapes its row at {w}px: {action}")
            for i, first in enumerate(actions):
                for second in actions[i + 1:]:
                    overlap_x = min(first["right"], second["right"]) - max(first["x"], second["x"])
                    overlap_y = min(first["bottom"], second["bottom"]) - max(first["y"], second["y"])
                    self.assertFalse(overlap_x > 1 and overlap_y > 1,
                                     f"Scene action items overlap at {w}px: {first} / {second}")

            parent = els["parentLabel"]
            revision = els["revisionRow"]
            if parent["found"] and parent["width"] > 0 and revision["found"]:
                self.assertLessEqual(parent["right"], revision["right"] + 2,
                                     f"Revision parent label escapes its row at {w}px")

        # Browser console errors are recorded for diagnosis, but only uncaught
        # exceptions and failed network/API responses fail this test. Third-party
        # editor warnings may be benign and should not create false negatives.


if __name__ == "__main__":
    unittest.main(verbosity=2)
