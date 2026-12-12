import json
import tempfile
import unittest
from pathlib import Path

from novelforge_adapter import Adapter


ROOT = Path(__file__).resolve().parents[1]


class AuthoringListAdapterTests(unittest.TestCase):
    def test_list_branches_and_freeform_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = json.loads((ROOT / "novelforge_fields.registry.json").read_text(encoding="utf-8"))
            adapter = Adapter(str(Path(directory) / "novelforge.sqlite3"), registry)
            try:
                self.assertEqual(adapter.list_branches(), [])
                adapter.ensure_branch("branch-a", "story-a", "standalone")
                adapter.ensure_branch("branch-b", "story-a", "standalone-b")
                doc = adapter.create_freeform_document("branch-a", title="Working manuscript")
                self.assertEqual({row["branch_uid"] for row in adapter.list_branches()}, {"branch-a", "branch-b"})
                docs = adapter.list_freeform_documents("branch-a")
                self.assertEqual(len(docs), 1)
                self.assertEqual(docs[0]["document_uid"], doc["document_uid"])
                self.assertEqual(docs[0]["title"], "Working manuscript")
                self.assertEqual(adapter.list_freeform_documents("branch-b"), [])
            finally:
                adapter.close()


if __name__ == "__main__":
    unittest.main()
