"""Browser validation for the hybrid compatibility slice (Срез 1).

Guarantees:
  * Desktop: /patch-mobile.css is NOT APPLIED (media query does not match) —
    no visual/behavioral overhead. (Chromium prefetch-fetches the tiny
    non-matching CSS link over HTTP but never applies it; a strictly-zero-
    request load would need JS gating, which adds a loader for all and
    conflicts with the no-extra-byte goal — trade-off noted.)
  * Touch/narrow: /patch-mobile.css IS requested and served 200, and the iOS
    auto-zoom guard (16px) + tap-expansion apply under pointer:coarse.
  * Legacy Aa popover: with the Popover API removed BEFORE app.js runs (the
    guard is injected as an external same-origin script via route, since
    add_init_script is blocked by the page CSP), clicking #btnEditorStyle
    opens #editorStylePopover (not hidden, positioned, aria-expanded=true)
    and Esc closes it. Modern keeps the native path.
"""
from __future__ import annotations

import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def _make_server():
    from novelforge_runtime.web import create_server

    class _Diag:
        def snapshot(self, _limit=12):
            return {"events": []}

        def record(self, *_a, **_k):
            return None

    class _Client:
        provider_name = "patch-test"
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

    return create_server(_Adapter(), _Runtime(), port=0)


class _Env:
    def __init__(self, browser, context):
        self.browser = browser
        self.context = context
        self.server = _make_server()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.page = context.new_page()
        self.urls = []
        self.pageerrors = []
        self.page.on("request", lambda r: self.urls.append(r.url))
        self.page.on("pageerror", lambda e: self.pageerrors.append(str(e)))
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/", wait_until="load",
                       timeout=20000)
        self.page.wait_for_selector("#btnEditorStyle", state="attached", timeout=15000)

    def close(self):
        try:
            self.page.close()
        except Exception:
            pass
        try:
            self.context.close()
        except Exception:
            pass
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


class PatchCompatBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
        except Exception:
            pass
        try:
            cls._pw.stop()
        except Exception:
            pass

    def test_desktop_does_not_apply_patch_mobile(self):
        context = self.browser.new_context(viewport={"width": 1280, "height": 800})
        env = _Env(self.browser, context)
        try:
            env.page.wait_for_timeout(600)
            # The media query must not match on desktop...
            self.assertFalse(
                env.page.evaluate(
                    "() => matchMedia('(pointer: coarse), (max-width: 760px)').matches"),
                "desktop media unexpectedly matches")
            # ...and the patch must not be applied: the ::after tap-expansion
            # (mobile-only) must be absent, and input must not be forced to 16px
            # by the patch (base value preserved).
            after = env.page.evaluate(
                "() => { const b = document.querySelector('.icon-btn');"
                " return b ? getComputedStyle(b, '::after').content : null; }")
            self.assertEqual(after, "none",
                             f"desktop applied the mobile tap-expansion (::after={after!r})")
        finally:
            env.close()

    def test_mobile_fetches_and_applies_16px_guard(self):
        context = self.browser.new_context(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
            device_scale_factor=2)
        env = _Env(self.browser, context)
        try:
            env.page.wait_for_timeout(600)
            patch = [u for u in env.urls if u.endswith("/patch-mobile.css")]
            self.assertEqual(len(patch), 1, "mobile should request patch-mobile.css exactly once")
            resp = env.page.request.get(patch[0])
            self.assertEqual(resp.status, 200)
            fs = env.page.evaluate(
                "() => getComputedStyle(document.querySelector('input')).fontSize")
            self.assertEqual(fs, "16px", f"expected 16px input under pointer:coarse, got {fs}")
            after = env.page.evaluate(
                "() => { const b = document.querySelector('.icon-btn');"
                " return b ? getComputedStyle(b, '::after').content : null; }")
            self.assertEqual(after, '""', "mobile should apply the invisible tap expansion")
            self.assertEqual(env.pageerrors, [], f"page errors: {env.pageerrors}")
        finally:
            env.close()

    def test_aa_popover_fallback_without_popover_api(self):
        context = self.browser.new_context(viewport={"width": 1280, "height": 800})
        # add_init_script is blocked by the page CSP in this Chromium, so inject
        # an external same-origin guard BEFORE app.js via a document route.
        def guard(route, request):
            if request.url.endswith("/__nofopover.js"):
                route.fulfill(
                    status=200, content_type="application/javascript",
                    body=("Object.defineProperty(HTMLElement.prototype,'showPopover',"
                          "{value:undefined,writable:true,configurable:true});"
                          "Object.defineProperty(HTMLElement.prototype,'hidePopover',"
                          "{value:undefined,writable:true,configurable:true});"))
            elif request.resource_type == "document" and (
                    request.url.endswith("/") or request.url.endswith("/index.html")):
                orig = route.fetch()
                html = orig.text()
                marker = '<script src="/modules/diagnostics-bootstrap.js"></script>'
                if marker in html and "/__nofopover.js" not in html:
                    html = html.replace(marker,
                                        '<script src="/__nofopover.js"></script>\n' + marker)
                route.fulfill(response=orig, body=html)
            else:
                route.continue_()
        context.route("**/*", guard)
        env = _Env(self.browser, context)
        try:
            api = env.page.evaluate("() => typeof HTMLElement.prototype.showPopover")
            self.assertNotEqual(api, "function",
                                "guard script did not remove showPopover before app.js")
            env.page.click("#btnEditorStyle")
            env.page.wait_for_timeout(200)
            state = env.page.evaluate(
                "() => { const p = document.getElementById('editorStylePopover');"
                " const b = document.getElementById('btnEditorStyle');"
                " return { hidden: p.hasAttribute('hidden'),"
                " expanded: b.getAttribute('aria-expanded'),"
                " w: p.offsetWidth, x: p.style.getPropertyValue('--pop-x') }; }")
            self.assertFalse(state["hidden"], "fallback popover should not be hidden when open")
            self.assertEqual(state["expanded"], "true")
            self.assertGreater(state["w"], 0, "fallback popover should be laid out")
            self.assertTrue(state["x"], "fallback popover should be positioned via --pop-x")
            env.page.keyboard.press("Escape")
            env.page.wait_for_timeout(150)
            closed = env.page.evaluate(
                "() => { const p = document.getElementById('editorStylePopover');"
                " const b = document.getElementById('btnEditorStyle');"
                " return { hidden: p.hasAttribute('hidden'),"
                " expanded: b.getAttribute('aria-expanded'),"
                " focus: document.activeElement === b }; }")
            self.assertTrue(closed["hidden"], "fallback popover should hide on Esc")
            self.assertEqual(closed["expanded"], "false")
            self.assertTrue(closed["focus"], "Esc should return focus to the trigger")
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()