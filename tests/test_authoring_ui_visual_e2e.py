"""Playwright visual regression checks for the NovelForge authoring workspace.

Runs against the real loopback server and production HTML/CSS/JS. Screenshots
and a compact geometry report are written to test-results/novelforge-ui/.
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


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = None

    def health(self):
        return {"model": "visual-test"}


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
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls.browser.close()
        cls.pw.stop()

    def test_responsive_layout_and_key_controls(self):
        report = {"viewports": [], "checks": {}, "page_errors": []}
        page = self.browser.new_page()
        page.on("pageerror", lambda exc: report["page_errors"].append(str(exc)))
        for width, height in ((1440, 900), (1024, 768), (768, 900), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            page.goto(self.base + "/", wait_until="networkidle")
            page.wait_for_timeout(350)
            data = page.evaluate("""() => {
              const rect = (selector) => {
                const el = document.querySelector(selector);
                if (!el) return { found: false };
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return {found:true, x:r.x, y:r.y, width:r.width, height:r.height,
                  right:r.right, bottom:r.bottom, display:s.display,
                  overflowX:s.overflowX, flexWrap:s.flexWrap,
                  scrollWidth:el.scrollWidth, clientWidth:el.clientWidth};
              };
              const selectors = {
                workspace: '#workspace', writingPane: '.writing-pane',
                writingToolbar: '.writing-toolbar', workspaceControls: '.workspace-controls',
                language: '#langSelect', revisionRow: '.revision-row',
                parentLabel: '#editParentLabel', sceneSaveRow: '.scene-save-row',
                sceneSaveButtons: '.scene-save-row .field-grow',
                autumnToolbar: '#writingViewEditor .an-toolbar',
                autumnSelect: '#writingViewEditor .an-select',
                documents: '#documents'
              };
              const elements = Object.fromEntries(Object.entries(selectors)
                .map(([k,v]) => [k, rect(v)]));
              const doc = document.documentElement;
              return {viewport:{width:innerWidth,height:innerHeight},
                document:{scrollWidth:doc.scrollWidth,clientWidth:doc.clientWidth,
                  scrollHeight:doc.scrollHeight,clientHeight:doc.clientHeight},
                elements};
            }""")
            report["viewports"].append(data)
            page.screenshot(path=str(self.out / f"workspace-{width}x{height}.png"),
                            full_page=True, animations="disabled")
        page.goto(self.base + "/", wait_until="networkidle")
        date_result = page.evaluate("""() => import('/modules/i18n.js').then(m => ({
          seconds: m.formatDate(1765281600, 'en-US'),
          milliseconds: m.formatDate(1765281600000, 'en-US'),
          numericString: m.formatDate('1765281600', 'en-US'),
          zero: m.formatDate(0, 'en-US')
        }))""")
        report["checks"]["dateFormatting"] = date_result
        report["checks"]["pageErrors"] = report["page_errors"]
        (self.out / "visual-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        page.close()

        self.assertEqual(report["page_errors"], [], "Browser JavaScript errors detected")
        self.assertEqual(date_result["seconds"], date_result["milliseconds"])
        self.assertEqual(date_result["seconds"], date_result["numericString"])
        self.assertEqual(date_result["zero"], "")
        for viewport in report["viewports"]:
            w = viewport["viewport"]["width"]
            doc = viewport["document"]
            self.assertLessEqual(doc["scrollWidth"], doc["clientWidth"] + 1,
                                 f"Horizontal page overflow at {w}px: {doc}")
            lang = viewport["elements"]["language"]
            if lang["found"] and lang["width"] > 0:
                self.assertGreaterEqual(lang["width"], 90,
                                        f"Language selector collapsed at {w}px")
            row = viewport["elements"]["sceneSaveButtons"]
            if row["found"] and row["width"] > 0:
                self.assertLessEqual(row["scrollWidth"], row["clientWidth"] + 2,
                                     f"Scene action row overflows at {w}px")
        for viewport in report["viewports"]:
            parent = viewport["elements"]["parentLabel"]
            if parent["found"] and parent["width"] > 0:
                self.assertLessEqual(parent["right"],
                                     viewport["viewport"]["width"] + 2,
                                     "Revision parent label extends past viewport")


if __name__ == "__main__":
    unittest.main(verbosity=2)
