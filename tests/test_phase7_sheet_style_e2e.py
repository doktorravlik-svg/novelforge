"""Phase 7 slice 1: Sheet style presets and paragraph metrics in a real browser.

Proves (not just asserts source strings) that:
- the existing bg/font/width presets still apply through themeVars + --ed-*,
- --nf-paragraph-indent / --nf-paragraph-spacing are published by apply()
  and consumed by the editable's paragraphs (first paragraph spacing 0),
- named presets (manuscript/bookPage/webNovel) write the expected fields,
- manual edits clear the preset selection, reset restores defaults,
- legacy and corrupt nf_editor_style configs degrade to defaults,
- paragraph styling never leaks into the saved buffer HTML.
"""
from __future__ import annotations

import json
import threading
import unittest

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
    provider_name = "sheet-test"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "sheet-test"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "sheet-test"
    profile_name = "sheet-test"
    profiles = {}

    def health(self):
        return {"ok": True}


def _vars(page):
    return page.evaluate("""() => {
      const root = document.documentElement.style;
      const editable = document.querySelector('#editor + .an-container .an-editable');
      // AutumnNote puts the first paragraph as a bare text node in the root
      // and later paragraphs in <div> blocks — count both as paragraphs.
      const blockParas = editable ? [...editable.children] : [];
      const hasBareText = editable ? [...editable.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) : false;
      const cs = (hasBareText ? [{tag: 'BARE', indent: getComputedStyle(editable).textIndent, marginTop: '0px'}] : [])
        .concat(blockParas.map(el => {
          const s = getComputedStyle(el);
          return {tag: el.tagName, indent: s.textIndent, marginTop: s.marginTop, fontFamily: s.fontFamily};
        }));
      return {
        bg: root.getPropertyValue('--ed-bg').trim(),
        font: root.getPropertyValue('--ed-font').trim(),
        size: root.getPropertyValue('--ed-size').trim(),
        line: root.getPropertyValue('--ed-line').trim(),
        maxW: root.getPropertyValue('--ed-max-w').trim(),
        indent: root.getPropertyValue('--nf-paragraph-indent').trim(),
        spacing: root.getPropertyValue('--nf-paragraph-spacing').trim(),
        paras: cs,
        editableHTML: editable ? editable.innerHTML : '',
      };
    }""")


def _open_popover(page):
    page.evaluate("""() => {
      const pop = document.getElementById('editorStylePopover');
      if (pop && !pop.matches(':popover-open')) pop.showPopover?.();
    }""")
    page.wait_for_timeout(80)


def _pick(page, selector, value):
    _open_popover(page)
    page.select_option(selector, value=value)
    page.wait_for_timeout(120)


class SheetStylePhase7E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run sheet-style E2E")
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

    def _open(self, seed=None):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        if seed is not None:
            page.add_init_script(
                "localStorage.setItem('nf_editor_style', %s);" % json.dumps(seed)
            )
        page.goto(self.base + "/", wait_until="networkidle")
        page.wait_for_selector("#editor + .an-container .an-editable", timeout=15000)
        page.wait_for_timeout(250)
        # Type two paragraphs into the contenteditable root, as a user would.
        page.click("#editor + .an-container .an-editable")
        page.keyboard.type("First paragraph of the probe text.")
        page.keyboard.press("Enter")
        page.keyboard.type("Second paragraph follows here.")
        page.wait_for_timeout(150)
        return page

    def test_defaults_and_paragraph_vars(self):
        page = self._open()
        try:
            v = _vars(page)
            self.assertEqual(v["indent"], "0em")
            self.assertEqual(v["spacing"], "0em")
            self.assertEqual(v["maxW"], "100%")
            self.assertTrue(v["paras"], "editor must render typed paragraphs")
            block = [p for p in v["paras"] if p["tag"] != "BARE"]
            self.assertEqual(block[0]["marginTop"], "0px")
            for p in block:
                self.assertEqual(p["indent"], "0px")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_named_presets_and_manual_override(self):
        page = self._open()
        try:
            _pick(page, "#cfgEditorPreset", "bookPage")
            v = _vars(page)
            self.assertEqual(v["indent"], "1.5em")
            self.assertEqual(v["spacing"], "0em")
            self.assertEqual(v["maxW"], "680px")
            self.assertEqual(page.input_value("#cfgEditorParaIndent"), "1.5em")
            self.assertGreaterEqual(len(v["paras"]), 2)
            block = [p for p in v["paras"] if p["tag"] != "BARE"]
            self.assertGreater(len(block[0]["indent"], ), 0)
            self.assertNotEqual(block[0]["indent"], "0px")

            _pick(page, "#cfgEditorPreset", "webNovel")
            v = _vars(page)
            self.assertEqual(v["indent"], "0em")
            self.assertEqual(v["spacing"], "1em")
            self.assertEqual(v["maxW"], "860px")

            # Manual edit clears the preset selection back to "custom".
            _pick(page, "#cfgEditorParaSpacing", "0.5em")
            self.assertEqual(page.input_value("#cfgEditorPreset"), "")
            v = _vars(page)
            self.assertEqual(v["spacing"], "0.5em")

            _pick(page, "#cfgEditorPreset", "manuscript")
            v = _vars(page)
            self.assertEqual(v["line"], "2.0")
            self.assertEqual(v["maxW"], "680px")
            self.assertIn("Courier", v["font"])
            self.assertEqual(v["bg"], "#fcfbf8")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_existing_presets_still_apply(self):
        page = self._open()
        try:
            _pick(page, "#cfgEditorBg", "slate")
            v = _vars(page)
            self.assertEqual(v["bg"], "#1b1e26")
            _pick(page, "#cfgEditorWidth", "375px")
            v = _vars(page)
            self.assertEqual(v["maxW"], "375px")
            _pick(page, "#cfgEditorFont", "ui-monospace, Consolas, monospace")
            v = _vars(page)
            self.assertIn("monospace", v["font"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_reset_and_persistence(self):
        page = self._open()
        try:
            _pick(page, "#cfgEditorPreset", "bookPage")
            stored = json.loads(page.evaluate("() => localStorage.getItem('nf_editor_style')"))
            self.assertEqual(stored["paraIndent"], "1.5em")
            _open_popover(page)
            page.click("#btnResetEditorStyle")
            page.wait_for_timeout(150)
            v = _vars(page)
            self.assertEqual(v["indent"], "0em")
            self.assertEqual(v["spacing"], "0em")
            self.assertEqual(page.input_value("#cfgEditorPreset"), "")
            self.assertEqual(page.input_value("#cfgEditorParaIndent"), "0em")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_legacy_and_corrupt_configs(self):
        legacy = json.dumps({"bg": "sepia", "font": "ui-serif, Georgia, serif",
                             "size": 18, "line": "1.5", "width": "680px", "lang": "en"})
        page = self._open(seed=legacy)
        try:
            v = _vars(page)
            self.assertEqual(v["bg"], "#f8f1e5")
            self.assertEqual(v["size"], "18px")
            self.assertEqual(v["indent"], "0em")
            self.assertEqual(v["spacing"], "0em")
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

        corrupt = json.dumps({"paraIndent": "url(javascript:alert(1))",
                              "paraSpacing": "999em;margin:0", "bg": "paper"})
        page = self._open(seed=corrupt)
        try:
            v = _vars(page)
            self.assertEqual(v["indent"], "0em")
            self.assertEqual(v["spacing"], "0em")
            self.assertEqual(v["bg"], "#fcfbf8")
            self.assertNotIn("javascript:", v["editableHTML"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_styling_never_leaks_into_buffer(self):
        page = self._open()
        try:
            _pick(page, "#cfgEditorPreset", "bookPage")
            html = _vars(page)["editableHTML"]
            self.assertNotIn("text-indent", html)
            self.assertNotIn("margin-top", html)
            self.assertNotIn("--nf-paragraph", html)
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
