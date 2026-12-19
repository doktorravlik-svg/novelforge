import hashlib
import unittest
import io
from contextlib import redirect_stdout

from novelforge_runtime.cli import main

from novelforge_runtime.agent_roles import AgentRoleRunner, AgentRoleError


class FakeAdapter:
    def __init__(self):
        self.version = 4
        self.calls = []
        self.candidate = {
            "draft_uid": "draft-1", "version_no": 2, "status": "candidate",
            "content": "She entered the old station.", 
            "content_hash": hashlib.sha256(b"She entered the old station.").hexdigest(),
        }
    def get_state_version(self, branch_uid):
        return self.version
    def list_freeform_drafts(self, branch_uid, target_uid):
        self.calls.append(("list_freeform_drafts", branch_uid, target_uid))
        return [self.candidate]
    def list_drafts(self, branch_uid, target_type, target_uid):
        self.calls.append(("list_drafts", branch_uid, target_type, target_uid))
        return [self.candidate]
    def build_writing_context(self, *args, **kwargs):
        self.calls.append(("build_writing_context", args, kwargs))
        return {"blocks": [{"_layer":"L1"}], "dropped": [], "est_tokens": 12}


class FakeClient:
    provider_name = "mock-provider"
    def __init__(self):
        self.calls = []
        self.response = "Evidence-backed report"
        self.on_chat = None
    def chat(self, messages, model, profile=None, stream=False, on_update=None,
             cancel_event=None, request_uid=None):
        self.calls.append((messages, model, profile, stream, request_uid))
        if on_update:
            on_update("partial report")
        if self.on_chat:
            self.on_chat()
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class FakeRuntime:
    def __init__(self):
        self.adapter = FakeAdapter()
        self.client = FakeClient()
        self.model = "mock-model"
        self.profile = {"temperature": 0.7}
        self.context_budget = 1000
        self.writer_calls = []
    @staticmethod
    def _context_text(context):
        return "context" if context.get("blocks") else ""
    def generate(self, *args, **kwargs):
        self.writer_calls.append((args, kwargs))
        return {"provider":"mock-provider","model":"mock-model",
                "result":{"status":"candidate_created","draft_uid":"new-draft"}}


class AgentRoleTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FakeRuntime()
        self.runner = AgentRoleRunner(self.runtime)

    def test_role_registry_is_explicit_and_writer_is_candidate_role(self):
        roles = {item["role_id"]: item for item in self.runner.list_roles()}
        self.assertEqual(set(roles), {"planner","writer","continuity_editor","line_editor","reader"})
        self.assertEqual(roles["writer"]["kind"], "candidate")
        self.assertTrue(roles["reader"]["requires_candidate"])

    def test_review_role_returns_ephemeral_report_with_provenance(self):
        result = self.runner.run("continuity_editor", "branch-1", "Check continuity.",
            target_type="freeform", target_uid="doc-1", source_draft_uid="draft-1",
            request_uid="role-123")
        self.assertEqual(result["kind"], "report")
        self.assertEqual(result["provider"], "mock-provider")
        self.assertEqual(result["source"]["content_hash"], self.runtime.adapter.candidate["content_hash"])
        self.assertFalse(result["persisted"])
        self.assertFalse(result["mutates_canon"])
        self.assertEqual(self.runtime.adapter.version, 4)
        self.assertEqual(len(self.runtime.client.calls), 1)

    def test_review_role_rejects_missing_candidate(self):
        with self.assertRaises(AgentRoleError):
            self.runner.run("line_editor", "branch-1", "Review.")

    def test_review_role_fails_closed_on_hash_mismatch(self):
        self.runtime.adapter.candidate["content"] = "Tampered text"
        with self.assertRaises(AgentRoleError):
            self.runner.run("reader", "branch-1", "Read.", target_uid="doc-1",
                source_draft_uid="draft-1")

    def test_planner_can_return_report_without_candidate(self):
        result = self.runner.run("planner", "branch-1", "Suggest three scene directions.")
        self.assertEqual(result["kind"], "report")
        self.assertIsNone(result["source"])
        self.assertFalse(result["mutates_manuscript"])

    def test_writer_delegates_to_existing_candidate_generation(self):
        result = self.runner.run("writer", "branch-1", "Write the next scene.",
                                profile_override={"temperature": 1.2})
        self.assertEqual(result["kind"], "candidate")
        self.assertTrue(result["candidate_created"])
        self.assertEqual(self.runtime.writer_calls[0][1]["agent_role"], "writer")
        self.assertEqual(self.runtime.writer_calls[0][1]["profile_override"], {"temperature": 1.2})
        writer_prompt = self.runtime.writer_calls[0][0][1]
        self.assertIn("AUTHOR REQUEST:", writer_prompt)
        self.assertIn("reasonable, reversible assumptions", writer_prompt)
        self.assertIn("do not stop to ask preference questions", writer_prompt)
        self.assertIn("Write the next scene.", writer_prompt)

    def test_writer_forwards_pov_and_output_lang(self):
        result = self.runner.run("writer", "branch-1", "Write the next scene.",
            target_type="scene", target_uid="scene-1", pov_char=" chr_watson ",
            output_lang="Russian")
        self.assertEqual(result["kind"], "candidate")
        kwargs = self.runtime.writer_calls[0][1]
        self.assertEqual(kwargs["pov_char"], "chr_watson")
        self.assertEqual(kwargs["output_lang"], "Russian")

    def test_freeform_writer_forces_pov_none(self):
        # Phase 4: Freeform Agent Roles never carry a structural POV, even
        # when the UI passes a stale scene value.
        self.runner.run("writer", "branch-1", "Write freeform.",
                        target_type="freeform", pov_char="chr_watson")
        self.assertIsNone(self.runtime.writer_calls[0][1]["pov_char"])

    def test_report_role_appends_output_lang_directive(self):
        self.runner.run("planner", "branch-1", "Plan.", output_lang="Ukrainian")
        system = self.runtime.client.calls[-1][0][0]["content"]
        self.assertIn("Write the prose strictly in Ukrainian, while keeping all structural tags, "
                      "JSON keys and [TRACKER_UPDATE] fields strictly in English.", system)

    def test_report_role_rejects_prompt_over_limit(self):
        with self.assertRaises(AgentRoleError):
            self.runner.run("planner", "branch-1", "x" * 20001)
        self.assertEqual(self.runtime.client.calls, [])

    def test_review_role_rejects_oversized_source_candidate(self):
        self.runtime.adapter.candidate["content"] = "x" * 500001
        self.runtime.adapter.candidate["content_hash"] = hashlib.sha256(
            self.runtime.adapter.candidate["content"].encode()).hexdigest()
        with self.assertRaises(AgentRoleError):
            self.runner.run("reader", "branch-1", "Review.", target_uid="doc-1",
                source_draft_uid="draft-1")
        self.assertEqual(self.runtime.client.calls, [])

    def test_report_role_rejects_oversized_provider_output(self):
        self.runtime.client.response = "x" * 300001
        with self.assertRaises(AgentRoleError):
            self.runner.run("planner", "branch-1", "Plan.")
        
    def test_provider_errors_propagate_without_state_mutation(self):
        self.runtime.client.response = RuntimeError("mock provider timeout")
        with self.assertRaisesRegex(RuntimeError, "mock provider timeout"):
            self.runner.run("planner", "branch-1", "Plan.")
        self.assertEqual(self.runtime.adapter.version, 4)

    def test_source_branch_change_marks_report_stale(self):
        self.runtime.client.on_chat = lambda: setattr(self.runtime.adapter, "version", 5)
        with self.assertRaisesRegex(AgentRoleError, "branch changed"):
            self.runner.run("planner", "branch-1", "Plan.")

    def test_streaming_progress_callback_and_mid_call_cancellation(self):
        import threading
        event = threading.Event()
        progress = []
        self.runtime.client.on_chat = event.set
        with self.assertRaisesRegex(AgentRoleError, "role execution cancelled"):
            self.runner.run("planner", "branch-1", "Plan.", stream=True,
                            on_update=progress.append, cancel_event=event)
        self.assertEqual(progress, ["partial report"])
        self.assertTrue(self.runtime.client.calls[0][3])

    def test_cancellation_before_provider_call_fails_closed(self):
        import threading
        event = threading.Event()
        event.set()
        with self.assertRaisesRegex(AgentRoleError, "cancelled before provider request"):
            self.runner.run("planner", "branch-1", "Plan.", cancel_event=event)
        self.assertEqual(self.runtime.client.calls, [])

    def test_rp_is_not_an_agent_role_mode(self):
        with self.assertRaises(AgentRoleError):
            self.runner.run("planner", "branch-1", "Plan RP.", mode="RP")

    def test_cli_can_list_roles_without_database_or_provider(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["role", "list"])
        self.assertEqual(code, 0)
        self.assertIn("continuity_editor", output.getvalue())
        self.assertIn("writer", output.getvalue())

    def test_unknown_role_is_rejected(self):
        with self.assertRaises(AgentRoleError):
            self.runner.run("critic", "branch-1", "Review.")


if __name__ == "__main__":
    unittest.main()
