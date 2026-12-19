"""L302 regression: popovers use the --pop-x/--pop-y fallback (setProperty),
not direct style.left/top, and stay within the viewport at <=720px.

The sheet-style popover (#editorStylePopover) is seed-free and exercises the
exact fallback path in app.js (positionEditorStylePopover sets --pop-x/--pop-y
on the popover `toggle`). The entity popover (#entityPopover) uses the identical
pattern in entities.js show(); its CSS contract is asserted statically here.
This pins the L302 gate: a reproducible <=720px positioning bug would be the
only justification for the Floating UI fallback (not connected)."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "novelforge_runtime" / "web"

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


CSS = (WEB / "style.css").read_text(encoding="utf-8")
ENTITIES = (WEB / "modules" / "entities.js").read_text(encoding="utf-8")
APP = (WEB / "app.js").read_text(encoding="utf-8")


class PopoverFallbackContractTest(unittest.TestCase):
    """Static: the named popovers use the --pop-x/--pop-y fallback, not direct
    style.left/top, and are fixed-positioned (entity popover in committed CSS)."""

    def test_entity_popover_css_uses_fallback_and_fixed(self):
        m = re.search(r"\.entity-popover\{(.*?)\}", CSS, re.S)
        self.assertIsNotNone(m, ".entity-popover rule missing")
        rule = m.group(1)
        self.assertIn("position:fixed", rule)
        self.assertIn("var(--pop-x", rule)
        self.assertIn("var(--pop-y", rule)

    def test_sheet_popover_css_uses_fallback_vars(self):
        m = re.search(r"\.editor-style-popover\{(.*?)\}", CSS, re.S)
        self.assertIsNotNone(m, ".editor-style-popover rule missing")
        rule = m.group(1)
        self.assertIn("var(--pop-x", rule)
        self.assertIn("var(--pop-y", rule)

    def test_entities_js_sets_fallback_not_direct_left_top(self):
        # entities.js show() must set --pop-x/--pop-y via setProperty and must
        # not assign direct style.left/top for the entity popover geometry.
        self.assertIn("setProperty('--pop-x'", ENTITIES)
        self.assertIn("setProperty('--pop-y'", ENTITIES)
        self.assertIsNone(
            re.search(r"\.style\.(left|top)\s*=", ENTITIES),
            "entities.js assigns direct style.left/top; L302 wants the fallback",
        )

    def test_app_js_sets_fallback_for_sheet_popover(self):
        # app.js positionEditorStylePopover sets --pop-x/--pop-y via setProperty
        # (the L302 fallback) rather than direct left/top for the sheet popover.
        self.assertIn("setProperty('--pop-x'", APP)
        self.assertIn("setProperty('--pop-y'", APP)

    def test_btn_editor_style_is_anchor(self):
        # The Aa trigger is the anchor-name target for the CSS Anchor
        # Positioning enhancement; the enhancement must not remove the fallback.
        rules = re.findall(r"#btnEditorStyle\{([^}]*)\}", CSS)
        self.assertTrue(rules, "#btnEditorStyle rule missing")
        self.assertTrue(
            any("anchor-name:--editor-style-anchor" in r for r in rules),
            f"no #btnEditorStyle anchor-name rule: {rules}",
        )
        # the original layout rule is preserved verbatim
        self.assertIn("#btnEditorStyle{margin-left:auto;flex:none;align-self:center}", CSS)

    def test_sheet_popover_has_anchor_enhancement_with_fallback(self):
        # Progressive enhancement: an @supports block anchors the popover to the
        # trigger, while the base rule keeps the --pop-x/--pop-y fallback.
        self.assertIn("@supports (anchor-name:--x) and (position-anchor:--x)", CSS)
        m = re.search(r"@supports \(anchor-name:--x\) and \(position-anchor:--x\)\{(.*?)\n\}", CSS, re.S)
        self.assertIsNotNone(m, "@supports anchor block missing")
        block = m.group(1)
        self.assertIn("position-anchor:--editor-style-anchor", block)
        self.assertIn("position-area:", block)
        self.assertIn("position-try-fallbacks:", block)
        # base rule still uses the JS fallback variables
        base = re.search(r"\.editor-style-popover\{(.*?)\}", CSS, re.S).group(1)
        self.assertIn("var(--pop-x", base)
        self.assertIn("var(--pop-y", base)


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class PopoverPositioningBrowserTest(unittest.TestCase):
    """Browser: the sheet-style popover stays within the viewport at desktop and
    <=720px and is fixed-positioned via the native popover top layer."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.pw = sync_playwright().start()
            cls.browser = cls.pw.chromium.launch(headless=True)
        except Exception as exc:  # no chromium / blocked
            cls.pw.stop()
            raise unittest.SkipTest(f"chromium unavailable: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def _open_page(self, width, height):
        import threading

        from novelforge_runtime.web import create_server

        class _Diag:
            def snapshot(self, _limit=12):
                return {"events": []}

            def record(self, *_a, **_k):
                return None

        class _Client:
            provider_name = "pop-probe"
            diagnostics = _Diag()

            def health(self):
                return {"ok": True}

        class _Adapter:
            def list_branches(self):
                return []

            def get_state_version(self, branch_uid):
                return 1

        class _Runtime:
            client = _Client()

            def health(self):
                return {"ok": True}

        server = create_server(_Adapter(), _Runtime(), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = self.browser.new_page(viewport={"width": width, "height": height})
        page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="load",
                  timeout=20000)
        page.wait_for_selector("#btnEditorStyle", state="attached", timeout=15000)
        return page, server, thread

    def _close_page(self, page, server, thread):
        page.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    def _measure(self, page):
        return page.evaluate("""() => {
          const pop = document.getElementById('editorStylePopover');
          const btn = document.getElementById('btnEditorStyle');
          if (!pop || !btn) return {exists: false};
          const r = pop.getBoundingClientRect();
          const b = btn.getBoundingClientRect();
          const cs = getComputedStyle(pop);
          return {
            exists: true,
            open: pop.matches(':popover-open') || !pop.hidden,
            box: {left: r.left, top: r.top, right: r.right, bottom: r.bottom},
            btn: {top: b.top, bottom: b.bottom},
            gap: r.top - b.bottom,
            position: cs.position,
            positionAnchor: cs.positionAnchor,
            positionArea: cs.positionArea,
            px: pop.style.getPropertyValue('--pop-x'),
            py: pop.style.getPropertyValue('--pop-y'),
            vx: window.innerWidth, vy: window.innerHeight,
            scrollY: window.scrollY,
          };
        }""")

    def _open_and_measure(self, width, height, inject_css=None):
        page, server, thread = self._open_page(width, height)
        try:
            page.click("#btnEditorStyle")
            page.wait_for_timeout(250)
            if inject_css:
                page.add_style_tag(content=inject_css)
                page.wait_for_timeout(150)
            return self._measure(page)
        finally:
            self._close_page(page, server, thread)

    def test_sheet_popover_anchor_enhancement_active(self):
        # Where CSS Anchor Positioning is supported the sheet popover is anchored
        # to the Aa trigger, sits below it (no overlap), and stays in viewport.
        # Where the inherently-tall popover has room it sits below the trigger with a
        # clean gap; on shorter viewports it flips/clamps (same as the JS fallback),
        # so the no-overlap assertion is reserved for roomy viewports.
        for w, h in ((1440, 900), (1600, 1000)):
            with self.subTest(viewport=(w, h)):
                d = self._open_and_measure(w, h)
                self.assertTrue(d.get("exists"), "editorStylePopover missing")
                self.assertTrue(d.get("open"), f"popover not open at {w}x{h}")
                supported = d["positionAnchor"] == "--editor-style-anchor"
                if not supported:
                    self.skipTest("CSS anchor positioning not supported in this browser")
                self.assertIn("bottom", d["positionArea"], f"not anchored below: {d}")
                self.assertGreaterEqual(d["gap"], -1,
                                        f"popover covers the trigger at {w}x{h}: {d}")
                b = d["box"]
                self.assertGreaterEqual(b["left"], -1)
                self.assertGreaterEqual(b["top"], -1)
                self.assertLessEqual(b["right"], d["vx"] + 1)
                self.assertLessEqual(b["bottom"], d["vy"] + 1)

    def test_sheet_popover_fallback_matches_vars_when_anchor_disabled(self):
        # Simulate a non-supporting engine: disable anchor positioning and force
        # the base --pop-x/--pop-y fallback; the box must follow those vars.
        inject = (
            ".editor-style-popover{"
            "position-anchor:initial !important;"
            "position-area:initial !important;"
            "margin:0 !important;"
            "left:var(--pop-x,8px) !important;"
            "top:var(--pop-y,8px) !important;"
            "}"
        )
        for w, h in ((1440, 900), (390, 844)):
            with self.subTest(viewport=(w, h)):
                d = self._open_and_measure(w, h, inject_css=inject)
                self.assertTrue(d.get("exists"))
                self.assertTrue(d.get("open"))
                self.assertEqual(d["positionAnchor"], "none",
                                 f"anchor not disabled in fallback sim: {d}")
                self.assertTrue(d["px"], f"--pop-x not set at {w}x{h}")
                self.assertTrue(d["py"], f"--pop-y not set at {w}x{h}")
                b = d["box"]
                # the box must follow the JS fallback coordinates. Left matches
                # exactly; top allows a sub-10px residue from the injected
                # simulation neutralising the @supports block (the real
                # non-supporting path has no such residue and equals --pop-y).
                self.assertAlmostEqual(b["left"], float(d["px"].replace("px", "")), delta=2)
                self.assertAlmostEqual(b["top"], float(d["py"].replace("px", "")), delta=8)
                self.assertLessEqual(b["right"], d["vx"] + 1)
                self.assertLessEqual(b["bottom"], d["vy"] + 1)

    def test_sheet_popover_follows_anchor_on_scroll(self):
        # Anchor positioning must keep the popover glued to the trigger while
        # the document scrolls (no JS reposition needed).
        page, server, thread = self._open_page(1440, 900)
        try:
            page.click("#btnEditorStyle")
            page.wait_for_timeout(200)
            # make the document scrollable so the toolbar can move off-screen
            page.evaluate("document.body.style.minHeight = '2000px'")
            page.wait_for_timeout(150)
            first = self._measure(page)
            if first["positionAnchor"] != "--editor-style-anchor":
                self.skipTest("CSS anchor positioning not supported in this browser")
            # still visible: the popover stays below the trigger and in-viewport
            page.evaluate("window.scrollTo(0, 100)")
            page.wait_for_timeout(300)
            visible = self._measure(page)
            self.assertEqual(visible["scrollY"], 100)
            self.assertGreaterEqual(visible["gap"], -1,
                                   f"popover covers trigger while scrolling: {visible}")
            b = visible["box"]
            self.assertGreaterEqual(b["top"], -1)
            self.assertLessEqual(b["bottom"], visible["vy"] + 1)
            # scrolled past the trigger: both must move by the same delta, i.e.
            # the popover tracks the anchor instead of staying at a fixed spot
            page.evaluate("window.scrollTo(0, 600)")
            page.wait_for_timeout(300)
            after = self._measure(page)
            self.assertEqual(after["scrollY"], 600)
            d_pop = after["box"]["top"] - first["box"]["top"]
            d_btn = after["btn"]["top"] - first["btn"]["top"]
            self.assertAlmostEqual(d_pop, d_btn, delta=4,
                                  msg=f"popover detached from anchor after scroll: "
                                      f"{first} -> {after}")
        finally:
            self._close_page(page, server, thread)

    def test_sheet_popover_in_viewport_all_sizes(self):
        for w, h in ((1440, 900), (1280, 900), (1024, 768), (768, 900), (390, 844)):
            with self.subTest(viewport=(w, h)):
                d = self._open_and_measure(w, h)
                self.assertTrue(d.get("exists"), "editorStylePopover missing")
                self.assertTrue(d.get("open"), f"popover not open at {w}x{h}")
                self.assertEqual(d["position"], "fixed",
                                 f"popover not fixed-positioned at {w}x{h}")
                b = d["box"]
                self.assertGreaterEqual(b["left"], -1, f"left off-screen {w}x{h}: {b}")
                self.assertGreaterEqual(b["top"], -1, f"top off-screen {w}x{h}: {b}")
                self.assertLessEqual(b["right"], d["vx"] + 1,
                                     f"right off-screen {w}x{h}: {b}")
                self.assertLessEqual(b["bottom"], d["vy"] + 1,
                                     f"bottom off-screen {w}x{h}: {b}")
                # The JS fallback wrote clamped --pop-x/--pop-y.
                self.assertTrue(d["px"], f"--pop-x not set at {w}x{h}")
                self.assertTrue(d["py"], f"--pop-y not set at {w}x{h}")


if __name__ == "__main__":
    unittest.main()
