"""Playwright E2E layer of the Markdown-security gate (dev/test-only).

Serves the real loopback UI (``create_server``) and drives Chromium against
``/modules/markdown.js`` + the vendored marked/DOMPurify globals under the
production CSP (``script-src 'self'``). This replaces the jsdom-based gate
(``tests/test_markdown_preview_security.cjs``, kept as a CI extra) with a
real-browser signal: if no Chromium is available the whole class is skipped
explicitly — run ``python -m playwright install chromium``.

Run with ``PYTHONPATH=. python tests/test_markdown_preview_e2e.py``.
"""
from __future__ import annotations

import threading
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - only without the dev extra
    sync_playwright = None  # type: ignore[assignment]

from novelforge_runtime.web import create_server


class _Adapter:
    """Minimal adapter surface; only static serving is exercised here."""

    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = None  # web._error probes runtime.client.diagnostics safely

    def health(self):
        return {"model": "mock"}


ATTACK_MARKDOWN = "\n\n".join([
    "<script>alert(1)</script>",
    '<svg onload="alert(2)"><foreignObject>'
    '<img src=x onerror="alert(3)"></foreignObject></svg>',
    '<div onclick="alert(4)">raw html</div>',
    '<iframe srcdoc="<script>alert(5)</script>"></iframe>',
    "<svg><math><mtext><img src=x onerror=alert(1)></mtext></math></svg>"
    "<table><tr><td><script>x</script>",
])

LINKS_MARKDOWN = "\n\n".join([
    "[bad](javascript:alert%281%29)",
    "[bad mixed](JaVaScRiPt:alert%281%29)",
    "[bad vb](vbscript:alert%281%29)",
    "[good](https://example.com/path)",
    "[mail](mailto:writer@example.com)",
    "[relative](./chapter.md)",
    "[anchor](#section)",
    "![remote](https://tracker.example/pixel.png)",
    "![data](data:image/svg+xml,%3Csvg%3E)",
])


class MarkdownPreviewE2ETests(unittest.TestCase):
    """Real-browser contract for modules/markdown.js under production CSP."""

    @classmethod
    def setUpClass(cls) -> None:
        if sync_playwright is None:
            raise unittest.SkipTest(
                "playwright is not installed; install the dev extra "
                "(pip install -e .[dev]) to run the Markdown E2E gate")
        cls._playwright = sync_playwright().start()
        try:
            cls._browser = cls._playwright.chromium.launch(headless=True)
        except Exception as exc:  # browser binary missing -> explicit skip
            cls._playwright.stop()
            raise unittest.SkipTest(
                "Chromium is not available for Playwright; run "
                f"`python -m playwright install chromium` ({exc})")
        cls.server = create_server(_Adapter(), _Runtime(), port=0)
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls._browser.close()
        cls._playwright.stop()

    def setUp(self) -> None:
        self.page = self._browser.new_page()
        self.page_errors: list[str] = []
        self.page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.page.goto(self.base + "/", wait_until="load")
        # The index loads marked/DOMPurify as classic scripts and app.js as a
        # module; renderMarkdownFragment reads the globals at call time.
        self.page.wait_for_function(
            "() => typeof window.marked?.parse === 'function'"
            " && typeof window.DOMPurify?.sanitize === 'function'")

    def tearDown(self) -> None:
        self.page.close()

    def render(self, source: str) -> dict:
        return self.page.evaluate(
            """(src) => import('/modules/markdown.js').then(m => {
              const fragment = m.renderMarkdownFragment(src);
              const box = document.createElement('div');
              box.append(fragment);
              return {
                nodeType: fragment.nodeType,
                html: box.innerHTML,
                text: box.textContent,
                tags: [...box.querySelectorAll('*')].map(e => e.tagName),
                // [target] is excluded on purpose: markdown.js sets
                // target=_blank on external http(s) links (see policy test).
                dangerous: box.querySelectorAll(
                  'script,svg,math,img,iframe,object,embed,form,input,'
                  + '[onclick],[onerror],[onload],[style],[id],[name],'
                  + '[src],[srcset],[srcdoc],[formaction]').length,
                hrefs: [...box.querySelectorAll('a')].map(
                  a => a.getAttribute('href')),
                targets: [...box.querySelectorAll('a')].map(
                  a => a.getAttribute('target')),
                rels: [...box.querySelectorAll('a')].map(
                  a => a.getAttribute('rel')),
                headings: [...box.querySelectorAll('h1')]
                  .map(e => e.textContent),
                strong: [...box.querySelectorAll('strong')]
                  .map(e => e.textContent),
                listItems: box.querySelectorAll('ul li').length,
                quote: box.querySelector('blockquote')?.textContent.trim(),
                code: box.querySelector('pre code')?.textContent || '',
                cell: box.querySelector('table td')?.textContent,
              };
            })""", source)

    def test_positive_markdown_renders(self):
        result = self.render(
            "# Heading\n\nA **bold** paragraph.\n\n- first\n- second\n\n"
            "> quoted text\n\n```js\nconst value = 1;\n```\n\n"
            "| Name | Value |\n| --- | --- |\n| chapter | 3 |")
        self.assertEqual(result["nodeType"], 11)
        self.assertEqual(result["headings"], ["Heading"])
        self.assertEqual(result["strong"], ["bold"])
        self.assertEqual(result["listItems"], 2)
        self.assertEqual(result["quote"], "quoted text")
        self.assertIn("const value = 1", result["code"])
        self.assertEqual(result["cell"], "chapter")

    def test_raw_html_and_mxss_are_neutralized(self):
        result = self.render(ATTACK_MARKDOWN)
        self.assertEqual(result["dangerous"], 0)
        self.assertIn("<script>alert(1)</script>", result["text"])
        for tag in ("SCRIPT", "SVG", "MATH", "IMG", "IFRAME"):
            self.assertNotIn(tag, result["tags"])

    def test_link_and_image_policy(self):
        result = self.render(LINKS_MARKDOWN)
        self.assertNotIn("IMG", result["tags"])
        self.assertEqual(
            [href for href in result["hrefs"] if href],
            ["https://example.com/path", "mailto:writer@example.com",
             "./chapter.md", "#section"])
        # markdown.js deliberately opens external http(s) links in a new tab
        # (target=_blank + rel="noopener noreferrer nofollow") so a click
        # cannot unload the editor; every other surviving link stays
        # target-less. "dangerous" therefore excludes [target] by design.
        external = [target for href, target in zip(result["hrefs"], result["targets"])
                    if href and href.startswith("https://")]
        self.assertEqual(external, ["_blank"])
        external_rels = [rel for href, rel in zip(result["hrefs"], result["rels"])
                         if href and href.startswith("https://")]
        self.assertEqual(external_rels, ["noopener noreferrer nofollow"])
        others = [target for href, target in zip(result["hrefs"], result["targets"])
                  if href and not href.startswith("https://")]
        self.assertEqual(others, [None, None, None])

    def test_size_limit_and_fail_closed_without_sanitizer(self):
        too_large = self.page.evaluate(
            """() => import('/modules/markdown.js').then(m => ({
              max: m.MARKDOWN_PREVIEW_MAX_CHARS,
              error: (() => { try {
                m.renderMarkdownFragment('x'.repeat(
                  m.MARKDOWN_PREVIEW_MAX_CHARS + 1));
                return null;
              } catch (e) { return e.message; } })(),
            }))""")
        self.assertEqual(too_large["max"], 65536)
        self.assertIn("too large", too_large["error"].lower())
        unavailable = self.page.evaluate(
            """() => import('/modules/markdown.js').then(m => {
              const saved = window.DOMPurify;
              window.DOMPurify = undefined;
              try { m.renderMarkdownFragment('plain text'); return null; }
              catch (e) { return e.message; }
              finally { window.DOMPurify = saved; }
            })""")
        self.assertIn("DOMPurify is unavailable", unavailable)

    def test_ruby_furigana_and_pinyin_survive_safely(self):
        # Phase 7: a strict ruby sequence renders as real annotation
        # markup; attribute-bearing or nested variants stay escaped text.
        result = self.render(
            "<ruby>漢字<rp>(</rp><rt>kanji</rt><rp>)</rp></ruby> and "
            "<ruby>北京<rt>beijing</rt></ruby> and "
            "<ruby onclick=\"alert(1)\">漢<rt>kan</rt></ruby>")
        self.assertIn("RUBY", result["tags"])
        self.assertIn("RT", result["tags"])
        self.assertIn("RP", result["tags"])
        self.assertEqual(result["dangerous"], 0)
        # The hostile variant was NOT unescaped (handler stays as text).
        self.assertIn('onclick="alert(1)"', result["text"])

    def test_no_page_errors(self):
        self.render(ATTACK_MARKDOWN)
        self.render(LINKS_MARKDOWN)
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
