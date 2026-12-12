"""Tests for AnalyticsMixin, story aliases and auto-RAG wiring (no migration)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from helpers import make_load_tests

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable", "character.name": "mutable",
               "promise.status": "mutable", "secret.known_by": "mutable"},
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


def _hierarchy(a):
    c = a.db.conn
    c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p1", "story-1", "Project", "", "{}", 1, 1))
    c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("bk1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
    c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("ch1", "bk1", None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc1", "ch1", 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1))
    c.commit()


def test_export_branch_markdown():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        d = a.create_draft("b1", "scene", "sc1", "The accepted scene body.", a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        md = a.export_branch_markdown("b1")
        assert "# Book" in md and "## Chapter" in md and "### Scene" in md
        assert "The accepted scene body." in md
    finally:
        cleanup(a, p)


def test_diff_drafts_by_sentence():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        d1 = a.create_draft("b1", "scene", "sc1", "Он шёл домой. Было темно.", a.get_state_version("b1"))
        d2 = a.create_draft("b1", "scene", "sc1", "Он шёл домой. Было светло.", a.get_state_version("b1"))
        diff = a.diff_drafts("b1", "scene", "sc1", d1["draft_uid"], d2["draft_uid"])
        assert diff["changes"], diff
        assert any(c["new"] == ["Было светло."] for c in diff["changes"])
    finally:
        cleanup(a, p)


def test_analyze_writing_metrics():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        body = "Он сказал: привет.\n\u2014 Как дела?\nОна молчала."
        d = a.create_draft("b1", "scene", "sc1", body, a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        m = a.analyze_writing_metrics("b1", "scene", "sc1")
        assert m["word_count"] > 0 and m["sentence_count"] > 0
        assert m["dialogue_lines"] >= 1
    finally:
        cleanup(a, p)


def test_get_entity_state_at_event():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|finds|item appears|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: item\nid: sword\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: chr_a\ncause: found\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        state = a.get_entity_state_at_event("b1", "sword", 1)
        assert any(f["field"] == "owner" and f["value"] == "chr_a" for f in state["fields"])
        empty = a.get_entity_state_at_event("b1", "sword", 0)
        assert empty["fields"] == []
    finally:
        cleanup(a, p)


def test_audit_narrative_threads_flags_unpaid():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens|door opens|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: promise\nid: p1\nfield: status\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: open\ncause: made\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        report = a.audit_narrative_threads("b1")
        assert report["total"] >= 1
        assert any(u["rec_type"] == "promise" and u["deps"] == 0 for u in report["unpaid"])
    finally:
        cleanup(a, p)


def test_find_repeated_phrases():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        body = "Врач осмотрел рану. Врач перевязал рану."
        d = a.create_draft("b1", "scene", "sc1", body, a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        rep = a.find_repeated_phrases("b1", "scene", "sc1")
        assert rep["repeat_count"] >= 1
    finally:
        cleanup(a, p)


def test_story_alias_expands_search():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_artem|finds|item|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: character\nid: chr_artem\nfield: name\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: chr_artem\ncause: intro\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        # Searching the short form reaches the canonical id.
        hits = a.search_narrative("b1", "artem")
        assert any(h["source_kind"] == "ledger" for h in hits), hits
    finally:
        cleanup(a, p)


def test_export_scoped_to_branch_story():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        a.ensure_branch("b2", "story-2", "chat-2")
        a.db.conn.execute(
            "INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p2", "story-2", "Project", "", "{}", 1, 1))
        a.db.conn.execute(
            "INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("bk2", "p2", None, "OtherBook", 0, "planned", "{}", 1, 1))
        a.db.conn.commit()
        d = a.create_draft("b1", "scene", "sc1", "Story one body.", a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        md = a.export_branch_markdown("b1")
        assert "Book" in md and "Story one body." in md
        assert "OtherBook" not in md
    finally:
        cleanup(a, p)


def test_metrics_word_boundary_no_false_positive():
    a, p = new_adapter()
    try:
        _hierarchy(a)
        text = (
            "[EVENT|E1|Day 1, 10:00|Аня|finds|item|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: character\nid: Аня\nfield: name\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: Аня\ncause: intro\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        d = a.create_draft("b1", "scene", "sc1", "баня и мания", a.get_state_version("b1"))
        a.accept_draft("b1", "scene", "sc1", d["draft_uid"], a.get_state_version("b1"))
        m = a.analyze_writing_metrics("b1", "scene", "sc1")
        # "Аня" must not be counted inside "баня"/"мания".
        assert "Аня" not in m["character_mentions"]
    finally:
        cleanup(a, p)


def test_point_in_time_state_respects_pov_acl():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|whispers|secret|none|P1]\n"
            "[TRACKER_UPDATE]\ntype: secret\nid: sec1\nfield: known_by\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: hidden\ncause: overheard\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "source: chr_a\nreveal_condition: trust\nknown_by: chr_a\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        outsider = a.get_entity_state_at_event("b1", "sec1", 1, pov_char="chr_b")
        assert outsider["fields"] == []
        insider = a.get_entity_state_at_event("b1", "sec1", 1, pov_char="chr_a")
        assert insider["fields"], insider
    finally:
        cleanup(a, p)


load_tests = make_load_tests()


if __name__ == "__main__":
    unittest.main()