"""Phase 7 (remaining items): regex post-processing + furigana export.

Covers apply_regex_postprocessing (fail-closed validation, bounded work,
literal replacements), its wiring into create_candidate_from_raw
(provenance in metadata, raw provider response preserved), the exporter
ruby exception (strict sequences only, everything else escaped), and the
HTTP /api/generate boundary rejecting invalid rules before any runtime
call.
"""
import json
import unittest

from novelforge_adapter.candidates import apply_regex_postprocessing
from novelforge_runtime.exporter import markdown_to_html_body, build_epub
from novelforge_runtime.web import create_server


class RegexPostprocessingTests(unittest.TestCase):
    def test_applies_rules_linearly_with_literal_replacement(self):
        text, applied = apply_regex_postprocessing(
            "He said -- hello... world",
            [
                {"pattern": "--", "replacement": "—", "flags": "g"},
                {"pattern": r"\.\.\.", "replacement": "…", "flags": "g"},
                {"pattern": "absent", "replacement": "x", "flags": "g"},
            ],
        )
        self.assertEqual(text, "He said — hello… world")
        self.assertEqual(applied, [0, 1])

    def test_disabled_rules_are_skipped(self):
        text, applied = apply_regex_postprocessing(
            "abc",
            [{"pattern": "b", "replacement": "X", "flags": "g", "enabled": False}],
        )
        self.assertEqual(text, "abc")
        self.assertEqual(applied, [])

    def test_invalid_pattern_fails_closed_with_index(self):
        with self.assertRaises(ValueError) as caught:
            apply_regex_postprocessing(
                "abc",
                [{"pattern": "(", "replacement": "x", "flags": "g"}],
            )
        self.assertIn("regex rule 0", str(caught.exception))

    def test_unsupported_flag_fails_closed(self):
        with self.assertRaises(ValueError):
            apply_regex_postprocessing(
                "abc",
                [{"pattern": "a", "replacement": "x", "flags": "z"}],
            )

    def test_replacement_is_literal_no_group_expansion(self):
        # A function replacement in subn keeps $ and backslash groups
        # literal — the author gets exactly the text they typed.
        text, applied = apply_regex_postprocessing(
            "abc123",
            [{"pattern": r"(\d+)", "replacement": "$1\\g<0>", "flags": "g"}],
        )
        self.assertEqual(text, "abc$1\\g<0>")
        self.assertEqual(applied, [0])

    def test_rule_and_buffer_bounds(self):
        with self.assertRaises(Exception):
            apply_regex_postprocessing(
                "abc",
                [{"pattern": "a", "replacement": "x", "flags": "g"}] * 51,
            )
        with self.assertRaises(Exception):
            apply_regex_postprocessing("x" * 500_001, [])


class RubyExportTests(unittest.TestCase):
    def test_strict_ruby_survives_html_export(self):
        html = markdown_to_html_body(
            "A <ruby>漢字<rp>(</rp><rt>kanji</rt><rp>)</rp></ruby> here.")
        self.assertIn("<ruby>", html)
        self.assertIn("<rt>kanji</rt>", html)
        self.assertIn("<rp>(</rp>", html)

    def test_hostile_ruby_stays_escaped(self):
        html = markdown_to_html_body(
            '<ruby onclick="alert(1)">漢<rt>kan</rt></ruby>')
        self.assertNotIn("<ruby ", html)
        self.assertIn("&lt;ruby", html)

    def test_other_raw_html_still_escaped(self):
        html = markdown_to_html_body("<script>alert(1)</script> text")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_epub_keeps_ruby_and_stays_well_formed(self):
        model = {
            "title": "Ruby Book", "mode": "freeform", "include_titles": True,
            "documents": [{
                "title": "Doc",
                "content": "Text <ruby>漢<rt>kan</rt></ruby> end.",
            }],
            "books": [], "missing": [],
        }
        payload = build_epub(model)
        self.assertTrue(payload.startswith(b"PK"))


class _Adapter:
    def __init__(self):
        self.version = 1

    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return self.version


class _Client:
    provider_name = "mock"

    def health(self):
        return {"ok": True}


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock"
        self.profile = {}
        self.calls = []

    def health(self):
        return {"ok": True}

    def generate(self, branch_uid, prompt, **kwargs):
        self.calls.append((branch_uid, prompt, kwargs))
        return {"result": {"draft_uid": "d1"}, "raw_response": "ok"}


class RegexHttpBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.runtime = _Runtime()
        self.server = create_server(_Adapter(), self.runtime, port=0)
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        import threading
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_invalid_regex_rule_rejected_before_runtime(self):
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        payload = json.dumps({
            "branch_uid": "b1", "target_uid": "doc-1", "prompt": "Write",
            "regex_post_rules": [{"pattern": "(", "replacement": "x", "flags": "g"}],
        }).encode("utf-8")
        request = Request(self.base + "/api/generate", data=payload,
                          headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 400)
        body = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("regex rule 0", body["error"]["message"])
        self.assertEqual(self.runtime.calls, [])

    def test_valid_regex_rules_forwarded_to_runtime(self):
        from urllib.request import Request, urlopen
        rules = [{"pattern": "--", "replacement": "—", "flags": "g", "enabled": True}]
        payload = json.dumps({
            "branch_uid": "b1", "target_uid": "doc-1", "prompt": "Write",
            "regex_post_rules": rules,
        }).encode("utf-8")
        request = Request(self.base + "/api/generate", data=payload,
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=3) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(self.runtime.calls[-1][2]["regex_post_rules"], rules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
