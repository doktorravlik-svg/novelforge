import json
import threading
import unittest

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
  const out = {selectors: {}, widths: {}};
  const candidates = [
    '.an-editable',
    '#editor',
    '[contenteditable="true"]',
    '#writingPane',
    'body',
  ];
  for (const sel of candidates) {
    const el = document.querySelector(sel);
    if (!el) { out.selectors[sel] = null; continue; }
    const cs = getComputedStyle(el);
    out.selectors[sel] = {
      fontFamily: cs.fontFamily,
      fontSize: cs.fontSize,
      exists: true,
    };
  }
  // Which element actually receives typed prose: the closest contenteditable.
  const ce = document.querySelector('[contenteditable="true"]');
  if (ce) {
    const cs = getComputedStyle(ce);
    out.selectors['[contenteditable="true"]'] = {
      fontFamily: cs.fontFamily, fontSize: cs.fontSize, exists: true,
    };
  }
  // Measure the real editor text metrics vs a generic serif fallback.
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  const measure = (font, text) => { ctx.font = font; return Math.round(ctx.measureText(text).width * 100) / 100; };
  const cyr = 'Абвгдеёжзи';
  const ed = out.selectors['.an-editable'] || out.selectors['[contenteditable="true"]'];
  if (ed) {
    const fam = ed.fontFamily.split(',')[0].replace(/["']/g, '');
    out.widths.editorFamily = fam;
    out.widths.editorCyr = measure(`400 16px "${fam}"`, cyr);
    out.widths.systemCyr = measure('400 16px ui-serif, Georgia, serif', cyr);
    out.widths.editorDiffersFromSystem =
      Math.abs(out.widths.editorCyr - out.widths.systemCyr) > 0.5;
  }
  out.loadedFaces = Array.from(document.fonts).map(f => ({
    family: f.family, weight: f.weight, status: f.status,
  }));
  return out;
}
"""


class FontEditorProbe(unittest.TestCase):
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

    def test_editor_uses_literata_self_hosted(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(self.base + "/", wait_until="load", timeout=20000)
        page.evaluate("""async () => {
          await Promise.all([
            document.fonts.load('400 16px "Literata"'),
            document.fonts.load('700 16px "Literata"'),
          ]);
          await document.fonts.ready;
        }""")
        page.wait_for_timeout(1200)
        result = page.evaluate(PROBE_JS)
        page.close()

        print("selectors:", json.dumps(result["selectors"], ensure_ascii=False, indent=1))
        print("widths:", json.dumps(result["widths"], ensure_ascii=False, indent=1))
        print("faces:", result["loadedFaces"])

        editable = result["selectors"].get(".an-editable") or result["selectors"].get(
            "[contenteditable=\"true\"]")
        self.assertIsNotNone(editable, "no editable surface found")
        family = editable["fontFamily"].split(",")[0].strip().strip('"')
        self.assertEqual(
            family, "Literata",
            f"editor does not use Literata; computed family = {editable['fontFamily']!r}")
        self.assertTrue(
            result["widths"].get("editorDiffersFromSystem"),
            f"editor metrics equal generic serif fallback: {result['widths']}")


if __name__ == "__main__":
    unittest.main()