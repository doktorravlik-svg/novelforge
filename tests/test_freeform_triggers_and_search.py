"""Tests for _mig_0113 (freeform draft integrity triggers) and _mig_0114 (FTS5 search).

Covers: freeform no-delete, status machine, accepted-pointer validation, and
SearchMixin branch isolation + POV ACL (no secret leakage).
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable", "secret.known_by": "mutable"},
}


def new_adapter():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    a = Adapter(f.name, REGISTRY)
    a.ensure_branch("b1", "story-1", "chat-1")
    return a, f.name


def cleanup(a, p):
    a.close()
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(p + suffix)
        except OSError:
            pass


def _make_freeform_draft(a, branch="b1", content="Alpha unique body."):
    doc = a.create_freeform_document(branch, title="Doc")
    draft = a.create_freeform_draft(branch, doc["document_uid"], content,
                                    a.get_state_version(branch))
    return doc, draft


def test_freeform_draft_cannot_be_deleted():
    a, p = new_adapter()
    try:
        _, draft = _make_freeform_draft(a)
        try:
            a.db.exec("DELETE FROM writing_freeform_drafts WHERE draft_uid=?", (draft["draft_uid"],))
        except sqlite3.Error:
            pass
        else:
            raise AssertionError("freeform draft delete should be aborted")
        assert a.db.query("SELECT COUNT(*) n FROM writing_freeform_drafts")[0]["n"] == 1
    finally:
        cleanup(a, p)


def test_freeform_invalid_status_transition_rejected():
    a, p = new_adapter()
    try:
        _, draft = _make_freeform_draft(a)  # candidate
        try:
            a.db.exec("UPDATE writing_freeform_drafts SET status='archived' WHERE draft_uid=?",
                      (draft["draft_uid"],))
        except sqlite3.Error:
            pass
        else:
            raise AssertionError("candidate -> archived should be aborted")
    finally:
        cleanup(a, p)


def test_freeform_accept_pointer_requires_accepted_draft():
    a, p = new_adapter()
    try:
        doc, draft = _make_freeform_draft(a)  # candidate, not accepted
        try:
            a.db.exec("UPDATE writing_freeform_state SET accepted_draft_uid=? "
                      "WHERE branch_uid=? AND document_uid=?",
                      (draft["draft_uid"], "b1", doc["document_uid"]))
        except sqlite3.Error:
            pass
        else:
            raise AssertionError("accepted pointer to a candidate should be aborted")
    finally:
        cleanup(a, p)


def test_fts_finds_accepted_scene_draft():
    a, p = new_adapter()
    try:
        c = a.db.conn
        c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p1", "story-1", "Project", "", "{}", 1, 1))
        c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("bk1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
        c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ch1", "bk1", None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc1", "ch1", 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1))
        c.commit()
        d = a.create_draft("b1", "scene", "sc1", "The lantern flickers quietly.", a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        hits = a.search_narrative("b1", "lantern")
        assert any(h["source_kind"] == "scene_draft" and h["source_uid"] == d["draft_uid"] for h in hits), hits
    finally:
        cleanup(a, p)


def test_fts_ledger_secret_respects_pov_acl():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|whispers|secret revealed|nobody hears|P1]\n"
            "[TRACKER_UPDATE]\n"
            "type: secret\nid: zorath\nfield: known_by\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: Zorath\ncause: overheard\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "source: chr_a\nreveal_condition: trust\nknown_by: chr_a\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"

        outsider = a.search_narrative("b1", "Zorath", pov_char="chr_b")
        assert not any(h["source_kind"] == "ledger" for h in outsider), outsider
        insider = a.search_narrative("b1", "Zorath", pov_char="chr_a")
        assert any(h["source_kind"] == "ledger" for h in insider), insider
    finally:
        cleanup(a, p)


def test_fts_branch_isolation():
    a, p = new_adapter()
    try:
        a.ensure_branch("b2", "story-2", "chat-2")
        doc = a.create_freeform_document("b2", title="Doc2")
        d = a.create_freeform_draft("b2", doc["document_uid"], "Quux branch secret.",
                                    a.get_state_version("b2"))
        a.accept_freeform_draft("b2", doc["document_uid"], d["draft_uid"], a.get_state_version("b2"))
        assert a.search_narrative("b1", "Quux") == []
        assert any(h["source_uid"] == d["draft_uid"] for h in a.search_narrative("b2", "Quux"))
    finally:
        cleanup(a, p)


def test_fts_query_sanitization_does_not_raise():
    a, p = new_adapter()
    try:
        for q in ['"', "*", "NEAR", "OR -", "(", "a OR b", 'he said "hi"']:
            a.search_narrative("b1", q)  # must not raise sqlite3.OperationalError
    finally:
        cleanup(a, p)


def test_fts_prefix_matches_word_forms_multilingual():
    a, p = new_adapter()
    try:
        ru = a.create_freeform_document("b1", title="Ru")
        a.accept_freeform_draft("b1", ru["document_uid"],
                                a.create_freeform_draft("b1", ru["document_uid"], "мечом рассекает тьму",
                                                        a.get_state_version("b1"))["draft_uid"],
                                a.get_state_version("b1"))
        en = a.create_freeform_document("b1", title="En")
        a.accept_freeform_draft("b1", en["document_uid"],
                                a.create_freeform_draft("b1", en["document_uid"], "running through the field",
                                                        a.get_state_version("b1"))["draft_uid"],
                                a.get_state_version("b1"))

        # Russian: prefix "меч" matches "мечом"; full form also matches.
        assert any(h["source_uid"] for h in a.search_narrative("b1", "меч"))
        assert any(h["source_uid"] for h in a.search_narrative("b1", "мечом"))
        # English: prefix "run" matches "running".
        assert any(h["source_uid"] for h in a.search_narrative("b1", "run"))
    finally:
        cleanup(a, p)


def test_fts_after_delete_purges_index():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|finds|purgeable token zephyr appears|nobody|P1]\n"
            "[TRACKER_UPDATE]\n"
            "type: item\nid: thing\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: zephyr\ncause: found\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        rec = a.db.query("SELECT record_uid FROM ledger WHERE source_message_uid='m1'")[0]
        assert any(h["source_uid"] == rec["record_uid"] for h in a.search_narrative("b1", "zephyr"))

        a.db.exec("DELETE FROM ledger WHERE record_uid=?", (rec["record_uid"],))
        assert not any(h["source_uid"] == rec["record_uid"] for h in a.search_narrative("b1", "zephyr"))
    finally:
        cleanup(a, p)


def test_build_writing_context_integrates_search():
    a, p = new_adapter()
    try:
        c = a.db.conn
        c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p1", "story-1", "Project", "", "{}", 1, 1))
        c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("bk1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
        c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ch1", "bk1", None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc1", "ch1", 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1))
        c.commit()
        d = a.create_draft("b1", "scene", "sc1", "The amulet glows faintly.", a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))

        pack = a.build_writing_context("b1", object_type="scene", object_uid="sc1",
                                       search_query="amulet")
        rec_types = {b["rec_type"] for b in pack["blocks"]}
        assert "writing_retrieval" in rec_types, rec_types
        # Without a query, no retrieval block is added (backward compatible).
        pack2 = a.build_writing_context("b1", object_type="scene", object_uid="sc1")
        assert "writing_retrieval" not in {b["rec_type"] for b in pack2["blocks"]}
    finally:
        cleanup(a, p)


def test_build_writing_context_retrieval_dedups_existing_layers():
    a, p = new_adapter()
    try:
        c = a.db.conn
        c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p1", "story-1", "Project", "", "{}", 1, 1))
        c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("bk1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
        c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ch1", "bk1", None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1))
        c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("sc1", "ch1", 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1))
        c.commit()
        # A note on the target scene is already loaded via layer W2.
        a.add_scene_note("b1", "sc1", "general", "dupsnote marker here",
                         a.get_state_version("b1"))
        # Search hits that note, but it must be filtered out as already present.
        pack = a.build_writing_context("b1", object_type="scene", object_uid="sc1",
                                       search_query="dupsnote", include_notes=True)
        rec_types = {b["rec_type"] for b in pack["blocks"]}
        assert "writing_retrieval" not in rec_types, rec_types
        # Sanity: the note itself is present via W2.
        assert any(b["rec_type"] == "writing_note" and b["field_path"] == "general"
                   for b in pack["blocks"])
    finally:
        cleanup(a, p)


def test_fts_optional_simplemma_lemma():
    try:
        import simplemma  # noqa: F401
    except ImportError:
        raise unittest.SkipTest("simplemma not installed")
    a, p = new_adapter()
    try:
        doc = a.create_freeform_document("b1", title="Ru")
        a.accept_freeform_draft(
            "b1", doc["document_uid"],
            a.create_freeform_draft("b1", doc["document_uid"], "мечом рассекает тьму",
                                    a.get_state_version("b1"))["draft_uid"],
            a.get_state_version("b1"))
        # "меча" -> lemma "меч" -> "меч"* matches "мечом" (surface prefixes diverge).
        hits = a.search_narrative("b1", "меча", lang="ru")
        assert any(h["source_uid"] for h in hits), hits
    finally:
        cleanup(a, p)


def load_tests(loader, tests, pattern):
    """Expose the module-level ``test_*`` functions to ``unittest discover``."""
    suite = unittest.TestSuite()
    for name, obj in sorted(globals().items()):
        if name.startswith("test_") and callable(obj):
            suite.addTest(unittest.FunctionTestCase(obj, description=name))
    return suite


if __name__ == "__main__":
    unittest.main()