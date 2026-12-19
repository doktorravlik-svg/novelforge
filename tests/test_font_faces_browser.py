"""Focused browser probe for the fonts pilot: self-hosted WOFF2 loading,
Cyrillic coverage without system fallback, and applied font families."""
from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from novelforge_runtime.web import create_server


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "font-probe"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "font-probe"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "font-probe"
    profile_name = "font-probe"
    profiles = {}

    def health(self):
        return {"ok": True}


PROBE_JS = """
() => {
  const out = {fonts: {}, requests: [], widths: {}};
  // Which webfont faces the browser has loaded and can render Cyrillic with.
  for (const family of ['Literata', 'Inter']) {
    for (const weight of [400, 700]) {
      const sample = 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ abey';
      const loaded = document.fonts.check(`${weight} 16px "${family}"`, sample);
      out.fonts[`${family}-${weight}`] = loaded;
    }
  }
  out.fonts.atkinsonLocal = document.fonts.check(
    '400 16px "Atkinson Hyperlegible Next"', 'Абв');
  // Confirm the webfont is really used (not a system fallback) by comparing
  // glyph widths against a generic stack that must differ for Cyrillic.
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  const measure = (font, text) => {
    ctx.font = font;
    return Math.round(ctx.measureText(text).width * 100) / 100;
  };
  const cyr = 'Абвгдеёжзи';
  const lat = 'abcdefghijklmnopqrstuvwxyz';
  out.widths.literataCyr = measure('400 16px "Literata"', cyr);
  out.widths.literataLat = measure('400 16px "Literata"', lat);
  out.widths.interCyr = measure('400 16px "Inter"', cyr);
  out.widths.interLat = measure('400 16px "Inter"', lat);
  out.widths.systemCyr = measure('400 16px system-ui, sans-serif', cyr);
  // A webfont is "really used" only if its metrics differ from the generic
  // fallback for the same script; identical widths would indicate fallback.
  out.widths.literataDiffersFromSystem =
    Math.abs(out.widths.literataCyr - out.widths.systemCyr) > 0.5;
  out.widths.interDiffersFromSystem =
    Math.abs(out.widths.interCyr - out.widths.systemCyr) > 0.5;
  // Computed families on the actual surfaces.
  const body = getComputedStyle(document.body).fontFamily;
  const editor = document.querySelector('#editor') || document.querySelector('.an-editable');
  out.computed = {
    body: body,
    editor: editor ? getComputedStyle(editor).fontFamily : null,
  };
  // Font faces actually loaded (status loaded) and their unicode-range.
  out.loadedFaces = Array.from(document.fonts).map(f => ({
    family: f.family, weight: f.weight, status: f.status,
  }));
  return out;
}
"""


class FontBrowserProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)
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

    def test_webfonts_load_and_cover_cyrillic_without_fallback(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        responses = []
        page.on("response", lambda r: responses.append(
            (r.url, r.status, r.headers.get("content-type", "")))
            if "/vendor/fonts/woff2/" in r.url else None)
        page.goto(self.base + "/", wait_until="load", timeout=20000)
        # Explicitly load every face so the assertion covers all four, not just
        # the ones the initial paint happens to use.
        page.evaluate("""async () => {
          await Promise.all([
            document.fonts.load('400 16px "Literata"'),
            document.fonts.load('700 16px "Literata"'),
            document.fonts.load('400 16px "Inter"'),
            document.fonts.load('700 16px "Inter"'),
          ]);
          await document.fonts.ready;
        }""")
        page.wait_for_timeout(1500)
        result = page.evaluate(PROBE_JS)
        page.close()

        font_reqs = [r for r in responses if "/vendor/fonts/woff2/" in r[0]]
        self.assertEqual(len(font_reqs), 4, f"expected 4 font requests, got {font_reqs}")
        for url, status, ctype in font_reqs:
            self.assertEqual(status, 200, url)
            self.assertIn("font/woff2", ctype, url)

        for family in ("Literata-400", "Literata-700", "Inter-400", "Inter-700"):
            self.assertTrue(
                result["fonts"].get(family),
                f"{family} not loadable/usable for Latin+Cyrillic: {result['fonts']}")

        # The decisive check: the webfont metrics must differ from a system
        # fallback for the same Cyrillic sample, otherwise the browser is
        # rendering with a system font instead of the subset.
        self.assertTrue(
            result["widths"]["literataDiffersFromSystem"],
            f"Literata Cyrillic matches system fallback -> fallback in use: {result['widths']}")
        self.assertTrue(
            result["widths"]["interDiffersFromSystem"],
            f"Inter Cyrillic matches system fallback -> fallback in use: {result['widths']}")

        # Atkinson stays local()-only: it may be unavailable in this headless
        # browser (no system install), which is expected and not a failure.
        print("Atkinson local availability (expected False headless):",
              result["fonts"]["atkinsonLocal"])

        # Report computed families so a regression to system stacks is visible.
        print("computed body family:", result["computed"]["body"])
        print("computed editor family:", result["computed"]["editor"])
        print("loaded faces:", result["loadedFaces"])
        print("widths:", json.dumps(result["widths"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    unittest.main()