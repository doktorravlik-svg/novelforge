import os
import tempfile
import unittest

from novelforge_adapter import Adapter, StorageError

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}


class CanonProposalTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = handle.name
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("branch-a", "story-a", "chat-a")
        self.adapter.ingest_events("branch-a", [{
            "seq": 1, "when": "Day 1, 10:00", "actors": ["chr_a"],
            "action": "found a key", "outcome": "key found",
            "consequence": "key is with hero", "priority": "P1",
        }], None)
        self.doc = self.adapter.create_freeform_document("branch-a", title="Novel")
        record = {"type": "item", "id": "key_a", "field": "owner", "scope": "mutable",
                  "ref": "E1", "was": "nobody", "now": "chr_a", "cause": "hero picked up key",
                  "when": "Day 1, 10:01", "certainty": "confirmed", "status": "active"}
        version = self.adapter.get_state_version("branch-a")
        self.draft = self.adapter.create_freeform_draft(
            "branch-a", self.doc["document_uid"], "The hero picked up the key.", version,
            metadata={"proposed_state": [record]})

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_explicit_proposal_review_and_apply(self):
        version = self.adapter.get_state_version("branch-a")
        created = self.adapter.create_canon_proposals_from_candidate(
            "branch-a", "freeform", self.doc["document_uid"], self.draft["draft_uid"], version)
        self.assertEqual(created["count"], 1)
        proposal_uid = created["created"][0]
        proposal = self.adapter.list_canon_proposals("branch-a", status="pending")[0]
        self.assertEqual(proposal["proposed_record"]["id"], "key_a")
        version = self.adapter.get_state_version("branch-a")
        approved = self.adapter.review_canon_proposal(
            "branch-a", proposal_uid, "approved", version, reason="Reviewed by author")
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)
        version = self.adapter.get_state_version("branch-a")
        applied = self.adapter.apply_canon_proposal(
            "branch-a", proposal_uid, version, reason="Add confirmed key ownership")
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 1)
        self.assertEqual(self.adapter.list_canon_proposals("branch-a", status="applied")[0]["applied_record_uid"],
                         applied["record_uid"])
        actions = [x["action"] for x in self.adapter.db.query(
            "SELECT action FROM writing_canon_proposal_audit WHERE proposal_uid=? ORDER BY created_at,audit_uid",
            (proposal_uid,))]
        self.assertEqual(set(actions), {"created", "approved", "applied"})

    def test_rejected_proposal_cannot_be_applied(self):
        version = self.adapter.get_state_version("branch-a")
        created = self.adapter.create_canon_proposals_from_candidate(
            "branch-a", "freeform", self.doc["document_uid"], self.draft["draft_uid"], version)
        proposal_uid = created["created"][0]
        version = self.adapter.get_state_version("branch-a")
        self.adapter.review_canon_proposal("branch-a", proposal_uid, "rejected", version, reason="Not canon")
        with self.assertRaises(StorageError):
            self.adapter.apply_canon_proposal(
                "branch-a", proposal_uid, self.adapter.get_state_version("branch-a"))

    def test_candidate_extraction_is_idempotent(self):
        version = self.adapter.get_state_version("branch-a")
        first = self.adapter.create_canon_proposals_from_candidate(
            "branch-a", "freeform", self.doc["document_uid"], self.draft["draft_uid"], version)
        version = self.adapter.get_state_version("branch-a")
        second = self.adapter.create_canon_proposals_from_candidate(
            "branch-a", "freeform", self.doc["document_uid"], self.draft["draft_uid"], version)
        self.assertEqual(first["created"], second["created"])
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_canon_proposals")[0]["n"], 1)


if __name__ == "__main__":
    unittest.main()
