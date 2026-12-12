import json
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import local_test_runner


class LocalTestRunnerTests(unittest.TestCase):
    def test_git_snapshot_reports_revision_and_worktree_state(self):
        completed = [
            __import__("subprocess").CompletedProcess([], 0, "a" * 40 + "\n", ""),
            __import__("subprocess").CompletedProcess([], 0, "", ""),
        ]
        with patch("local_test_runner.subprocess.run", side_effect=completed):
            result = local_test_runner.git_snapshot()
        self.assertEqual(result["source_revision"], "a" * 40)
        self.assertTrue(result["working_tree_clean"])

    def test_child_environment_prepends_repo_root_and_preserves_existing_pythonpath(self):
        env = local_test_runner.build_child_environment({"PYTHONPATH": "custom-path"})
        paths = env["PYTHONPATH"].split(os.pathsep)
        self.assertEqual(paths[0], str(ROOT))
        self.assertIn("custom-path", paths)

    def test_local_health_check_records_koboldcpp_version_and_capabilities(self):
        payload = {"ok": True, "provider": {"id": "koboldcpp", "ok": True,
            "version_info": {"available": True, "version": "1.126",
                             "capabilities": {"llm": True, "vision": False}}}}
        with patch("local_test_runner.urllib.request.urlopen",
                   return_value=io.BytesIO(json.dumps(payload).encode("utf-8"))):
            result = local_test_runner.check_local_ui_server()
        self.assertEqual(result["provider_version"], "1.126")
        self.assertEqual(result["provider_capabilities"], {"llm": True, "vision": False})

    def test_redaction_removes_tokens_credentials_and_home_path(self):
        source = 'Bearer abc.def token=secret "api_key": "json-secret" https://user:pass@example.test/v1?api_key=hidden ' + str(Path.home())
        result = local_test_runner.redact(source)
        self.assertNotIn("abc.def", result)
        self.assertNotIn("token=secret", result)
        self.assertNotIn("json-secret", result)
        self.assertNotIn("user:pass", result)
        self.assertNotIn("api_key=hidden", result)
        if str(Path.home()) not in ("/", "\\"):
            self.assertNotIn(str(Path.home()), result)

    def test_autumnnote_assets_have_platform_stable_line_endings(self):
        attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("/novelforge_runtime/web/vendor/autumnnote.umd.js text eol=lf", attributes)
        self.assertIn("/novelforge_runtime/web/vendor/autumnnote.css text eol=lf", attributes)
        self.assertIn("/novelforge_runtime/web/vendor/marked-18.4.0.umd.js text eol=lf", attributes)
        self.assertIn("/novelforge_runtime/web/vendor/purify-3.5.1.min.js text eol=lf", attributes)

    def test_vendor_manifest_hashes_are_verified(self):
        result = local_test_runner.verify_vendor_assets()
        self.assertEqual(result["status"], "passed")
        self.assertGreaterEqual(len(result["assets"]), 2)

    def test_diagnostics_export_uses_allowlist_and_removes_endpoint_path(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "runtime.jsonl"
            target = Path(temp) / "export.jsonl"
            source.write_text(json.dumps({
                "event": "generation_completed",
                "request_uid": "req-1",
                "endpoint": "https://user:secret@example.test/v1/private?token=hidden",
                "prompt": "PRIVATE PROMPT",
                "output": "PRIVATE MANUSCRIPT",
                "elapsed_ms": 12,
                "context_tokens": 321,
                "stage": "candidate_persistence",
                "provider_version": "1.126",
                "provider_capabilities": "jinja,llm",
            }) + "\n", encoding="utf-8")
            result = local_test_runner.export_diagnostics(source, target)
            exported = target.read_text(encoding="utf-8")
            self.assertEqual(result["status"], "exported")
            self.assertIn("https://example.test", exported)
            self.assertNotIn("/v1/private", exported)
            self.assertNotIn("secret", exported)
            self.assertNotIn("hidden", exported)
            self.assertNotIn("PRIVATE", exported)
            self.assertNotIn("prompt", exported)
            self.assertIn('"context_tokens": 321', exported)
            self.assertIn('"stage": "candidate_persistence"', exported)
            self.assertIn('"provider_version": "1.126"', exported)
            self.assertIn('"provider_capabilities": "jinja,llm"', exported)

    def test_manual_checklist_covers_core_local_gates(self):
        joined = " ".join(local_test_runner.MANUAL_CHECKLIST).lower()
        for phrase in ("koboldcpp", "candidate", "cancel", "retry", "markdown", "csp", "console"):
            self.assertIn(phrase, joined)

    def test_diagnostics_export_marks_old_events_as_stale_for_current_run(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "runtime.jsonl"
            target = Path(temp) / "export.jsonl"
            source.write_text(json.dumps({"event": "provider_health_passed",
                "timestamp": "2026-12-05T07:42:32Z"}) + "\n", encoding="utf-8")
            started = datetime(2026, 12, 5, 17, 2, tzinfo=timezone.utc)
            result = local_test_runner.export_diagnostics(source, target, run_started_at=started)
            self.assertFalse(result["fresh_for_run"])
            self.assertEqual(result["latest_event_timestamp"], "2026-12-05T07:42:32+00:00")
            self.assertGreater(result["latest_event_age_seconds"], 9 * 3600)

    def test_rotated_diagnostics_are_included_in_export(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "runtime.jsonl"
            rotated = source.with_suffix(source.suffix + ".1")
            target = Path(temp) / "export.jsonl"
            rotated.write_text(json.dumps({"event": "older_event", "elapsed_ms": 1}) + "\n", encoding="utf-8")
            source.write_text(json.dumps({"event": "newer_event", "elapsed_ms": 2}) + "\n", encoding="utf-8")
            result = local_test_runner.export_diagnostics(source, target)
            rows = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(result["rotated_file_included"])
            self.assertEqual([row["event"] for row in rows], ["older_event", "newer_event"])

    def test_guided_manual_checklist_records_pass_fail_skip_and_redacted_evidence(self):
        answers = iter(["p", "UI opened", "f", "Bearer abc.def leaked", "s", ""])
        results = local_test_runner.collect_manual_results(
            local_test_runner.GUIDED_MANUAL_CASES[:3],
            input_fn=lambda _prompt: next(answers),
            output_fn=lambda _line: None,
        )
        self.assertEqual([item["status"] for item in results], ["passed", "failed", "skipped"])
        self.assertEqual(len(results[0]["id"]), 3)
        self.assertNotIn("abc.def", results[1]["note"])
        self.assertGreaterEqual(len(local_test_runner.GUIDED_MANUAL_CASES), 25)


if __name__ == "__main__":
    unittest.main()
