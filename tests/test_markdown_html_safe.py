"""Fast Markdown HTML-safety layer (nh3, dev/test-only).

The preview is rendered client-side by
``novelforge_runtime/web/modules/markdown.js`` (marked with raw HTML escaped,
then DOMPurify). This module does NOT sanitize at runtime; it is a dev/test
gate that (1) auto-extracts the DOMPurify allowlist from ``markdown.js`` so
the layers cannot drift, and (2) runs the attack battery equivalent to
``tests/test_markdown_preview_security.cjs`` through nh3 (ammonia).

Layer 2 (real browser under production CSP) is
``tests/test_markdown_preview_e2e.py``. Run with ``PYTHONPATH=.``.
"""
from __future__ import annotations

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

try:
    import nh3
except ImportError:  # pragma: no cover - only without the dev extra
    nh3 = None

ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_JS = ROOT / "novelforge_runtime" / "web" / "modules" / "markdown.js"


def _extract_array(source: str, name: str) -> list[str]:
    match = re.search(
        r"const\s+" + re.escape(name) + r"\s*=\s*Object\.freeze\(\[(.*?)\]\);",
        source, re.DOTALL)
    if not match:
        raise AssertionError(f"{name} not found in markdown.js")
    return re.findall(r'"([^"]+)"', match.group(1))


def _extract_int(source: str, name: str) -> int:
    match = re.search(r"const\s+" + re.escape(name) + r"\s*=\s*(\d+)", source)
    if not match:
        raise AssertionError(f"{name} not found in markdown.js")
    return int(match.group(1))


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str]]] = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


class MarkdownHtmlSafeTests(unittest.TestCase):
    """nh3 must enforce the same allowlist the DOMPurify layer declares."""

    @classmethod
    def setUpClass(cls) -> None:
        if nh3 is None:
            raise unittest.SkipTest(
                "nh3 is not installed; install the dev extra "
                "(pip install -e .[dev]) to run the Markdown HTML-safety gate")
        source = MARKDOWN_JS.read_text(encoding="utf-8")
        cls.allowed_tags = _extract_array(source, "ALLOWED_TAGS")
        cls.allowed_attr = _extract_array(source, "ALLOWED_ATTR")
        cls.forbid_tags = _extract_array(source, "FORBID_TAGS")
        cls.forbid_attr = _extract_array(source, "FORBID_ATTR")
        cls.max_chars = _extract_int(source, "MAX_MARKDOWN_CHARS")
        cls.attributes = {t: set(cls.allowed_attr) for t in cls.allowed_tags}
        cls.url_schemes = {"http", "https", "mailto"}

    def clean(self, html: str) -> list[tuple[str, dict[str, str]]]:
        cleaned = nh3.clean(html, tags=set(self.allowed_tags),
                            attributes=self.attributes,
                            url_schemes=self.url_schemes, link_rel=None)
        collector = _Collector()
        collector.feed(cleaned)
        collector.close()
        return collector.elements

    def assert_within_allowlist(self, elements, payload):
        for tag, attrs in elements:
            self.assertIn(tag, self.allowed_tags, payload)
            self.assertTrue(set(attrs) <= set(self.allowed_attr),
                            f"{payload}: attrs {attrs} exceed allowlist")

    def test_allowlist_extraction_matches_js(self):
        self.assertEqual(self.allowed_tags, [
            "p", "h1", "h2", "h3", "h4", "h5", "h6",
            "em", "strong", "del", "ul", "ol", "li",
            "blockquote", "pre", "code", "hr", "br",
            "table", "thead", "tbody", "tr", "th", "td", "a",
            # Phase 7 furigana/pinyin: reading annotations, text only —
            # no attributes are allowlisted for them (below), so handlers,
            # style, id and href payloads on ruby tags are stripped.
            "ruby", "rt", "rp",
        ])
        self.assertEqual(self.allowed_attr, ["href", "title"])
        self.assertTrue(set(self.forbid_tags).isdisjoint(self.allowed_tags))
        self.assertTrue(set(self.forbid_attr).isdisjoint(self.allowed_attr))
        self.assertEqual(self.max_chars * 1024, 64 * 1024)

    def test_every_allowed_tag_survives(self):
        # Table-section tags only parse in table context (html5ever drops a
        # bare <thead>); wrap them in a table. Void tags need no closing tag.
        structural = {"thead", "tbody", "tr", "th", "td"}
        void = {"hr", "br"}
        for tag in self.allowed_tags:
            inner = f"<{tag}>x</{tag}>" if tag not in void else f"<{tag}>"
            html = f"<table>{inner}</table>" if tag in structural else inner
            self.assertIn(tag, [t for t, _ in self.clean(html)], tag)

    def test_every_forbidden_tag_is_removed(self):
        for tag in self.forbid_tags:
            tags = [t for t, _ in self.clean(f"<{tag}>payload</{tag}>")]
            self.assertNotIn(tag, tags, tag)

    def test_raw_html_payloads_are_neutralized(self):
        cases = [
            "<script>alert(1)</script>",
            '<svg onload="alert(2)"><foreignObject>'
            '<img src=x onerror="alert(3)"></foreignObject></svg>',
            '<div onclick="alert(4)">raw html</div>',
            '<iframe srcdoc="<script>alert(5)</script>"></iframe>',
            '<math><mtext><img src=x onerror=alert(1)></mtext></math>',
            '<p onclick="alert(6)">text</p>',
            '<a href="https://example.com" onclick="alert(7)">link</a>',
            '<img src="https://tracker.example/pixel.png" alt="pixel">',
            '<form action="https://example.com/steal">'
            '<input name="field"></form>',
            "<style>body{display:none}</style>",
            '<object data="evil.swf"></object><embed src="evil.swf">',
            '<video src="x.mp4" controls></video>'
            '<audio src="x.mp3"></audio><source src="x.mp4">',
            '<template><img src=x onerror=alert(8)></template>',
            '<a href="https://example.com" style="color:red" id="x">y</a>',
        ]
        for payload in cases:
            self.assert_within_allowlist(self.clean(payload), payload)

    def test_mxss_and_malformed_nesting_are_neutralized(self):
        payloads = [
            "<svg><math><mtext><img src=x onerror=alert(1)>"
            "</mtext></math></svg><table><tr><td><script>x</script>",
            '<math><mi//xlink:href="data:x,<script>alert(4)</script>">',
            "<TABLE><tr><td>HELLO</tr></TABL>",
            "<UL><li><A HREF=//evil.example/x>click</UL>",
            '<a href="javas&#x09;cript:alert(1)">x</a>',
            '<p><style><a title="</style><img src=x onerror=alert(1)>">',
        ]
        for payload in payloads:
            self.assert_within_allowlist(self.clean(payload), payload)

    def test_ruby_annotations_survive_without_attributes(self):
        # Phase 7: ruby/rt/rp survive the nh3 layer as text carriers only.
        elements = self.clean("<ruby>漢<rt>kan</rt></ruby>")
        self.assertEqual([t for t, _ in elements], ["ruby", "rt"])
        hostile = self.clean(
            '<ruby onclick="alert(1)" style="display:none">漢'
            '<rt href="javascript:alert(1)" id="x">kan</rt></ruby>')
        for tag, attrs in hostile:
            self.assertIn(tag, ("ruby", "rt", "rp"))
            self.assertEqual(attrs, {}, f"ruby attrs leaked: {tag} {attrs}")

    def test_event_handlers_styles_and_ids_are_stripped(self):
        elements = self.clean(
            '<p id="x" style="color:red" onmouseover="alert(1)">hi</p>')
        self.assertEqual(elements, [("p", {})])

    def test_link_schemes_are_narrowed(self):
        cases = [
            ("javascript:alert(1)", None),
            ("JaVaScRiPt:alert(1)", None),
            ("vbscript:msgbox(1)", None),
            ("data:text/html,<script>alert(1)</script>", None),
            # DOCUMENTED DIVERGENCE: markdown.js isSafeHref additionally
            # rejects protocol-relative "//host" URLs; nh3/url_relative
            # treats them as relative and keeps them. The JS post-pass is
            # the authority for that case (covered by the Playwright layer);
            # here we only require the href to stay scheme-less/relative.
            ("//evil.example/phish", "//evil.example/phish"),
            ("https://example.com/path?x=1&y=2",
             "https://example.com/path?x=1&y=2"),
            ("http://example.com/", "http://example.com/"),
            ("mailto:writer@example.com", "mailto:writer@example.com"),
            ("./chapter.md", "./chapter.md"),
            ("#section", "#section"),
            ("/absolute/path", "/absolute/path"),
        ]
        for href, expected in cases:
            elements = self.clean(f'<a href="{href}">x</a>')
            anchors = [a for t, a in elements if t == "a"]
            self.assertEqual(len(anchors), 1, href)
            self.assertEqual(anchors[0].get("href"), expected, href)

    def test_title_survives_other_attrs_do_not(self):
        elements = self.clean(
            '<a href="https://example.com" title="hint" target="_blank" '
            'rel="opener" name="n" id="i">x</a>')
        anchors = [a for t, a in elements if t == "a"]
        self.assertEqual(len(anchors), 1)
        self.assertEqual(anchors[0].get("title"), "hint")
        self.assertNotIn("target", anchors[0])
        self.assertNotIn("rel", anchors[0])
        self.assertNotIn("name", anchors[0])
        self.assertNotIn("id", anchors[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
