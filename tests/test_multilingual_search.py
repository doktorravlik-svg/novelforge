"""Stage 5 tests: multilingual search & morphology (no DB migration)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter.morphology import (
    stem_narrative_token,
    build_fts5_match_query,
    tokenize_narrative,
    split_narrative_sentences,
    heal_text,
)
from novelforge_adapter import Adapter
from helpers import make_load_tests

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable", "secret.known_by": "mutable"}}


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


# ---------- Stage 1/3: morphology ----------
def test_ukrainian_cases_and_apostrophe():
    assert stem_narrative_token("драконові") == "дракон"
    assert stem_narrative_token("містом") == "міст"
    # apostrophe is dropped and the ending is stripped
    assert stem_narrative_token("м\u02bcяч") == "мяч"


def test_russian_yo_expansion():
    q = build_fts5_match_query("артём")
    # ё/е both reachable: the ё form plus a shared prefix stem.
    assert "артём" in q and "арт" in q


def test_ukrainian_g_gh_variant():
    q = build_fts5_match_query("ґанок")
    assert "ганок" in q


def test_suppletive_uk_ru():
    assert stem_narrative_token("діти") == stem_narrative_token("дитина")
    assert stem_narrative_token("люди") == stem_narrative_token("человек")


def test_european_stemming_and_german_sharp_s():
    assert stem_narrative_token("Entwicklung") == "entwickl"
    assert stem_narrative_token("creación") in ("cre", "creac")
    q = build_fts5_match_query("Straße")
    assert "straße" in q  # ß variant present for index match


def test_cjk_bigrams_and_rtl():
    q = build_fts5_match_query("你好世界")
    assert "你好世界" in q  # whole-token prefix (unicode61 prefix is start-only)
    q2 = build_fts5_match_query("الكتاب")
    assert "كتاب" in q2 and "الكتاب" not in q2


def test_stopwords_are_words_not_chars():
    from novelforge_adapter.morphology import _STOPWORDS
    assert "в" in _STOPWORDS and "the" in _STOPWORDS
    assert len(_STOPWORDS) > 40  # words, not single characters
    q = build_fts5_match_query("меч в камне")
    assert q.count(" AND ") == 1 and " в" not in q  # "в" filtered out


def test_reverse_yo_expansion():
    # user types "артем" (no ё) -> must still reach "Артём" in the index
    q = build_fts5_match_query("артем")
    assert "артём" in q


def test_german_noun_not_capitalization_guarded():
    # German nouns are capitalized; the Cyrillic-only guard must not touch them.
    q = build_fts5_match_query("der Hund")
    assert "hund" in q


def test_over_fetch_does_not_lose_visible_row():
    a, p = new_adapter()
    try:
        # 5 secrets the POV cannot see + 1 public scene, all matching "ключ".
        for i in range(5):
            text = (
                "[EVENT|E%d|Day 1, 10:0%d|chr_a|whispers|secret key %d|none|P1]\n"
                "[TRACKER_UPDATE]\ntype: secret\nid: k%d\nfield: known_by\nscope: mutable\n"
                "ref: E%d\nwas: unknown\nnow: ключ %d\ncause: overheard\n"
                "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
                "source: chr_a\nreveal_condition: trust\nknown_by: chr_a\n[/TRACKER_UPDATE]"
                % (i + 1, i, i, i, i + 1, i)
            )
            assert a.orchestrate("b1", "m%d" % i, "swipe-a", a.get_state_version("b1"),
                                 text)["commit"] == "committed"
        doc = a.create_freeform_document("b1", title="Pub")
        a.accept_freeform_draft(
            "b1", doc["document_uid"],
            a.create_freeform_draft("b1", doc["document_uid"], "ключ на столе",
                                    a.get_state_version("b1"))["draft_uid"],
            a.get_state_version("b1"))
        hits = a.search_narrative("b1", "ключ", pov_char="chr_b", limit=5)
        assert any(h["source_kind"] == "freeform_draft" for h in hits), hits
    finally:
        cleanup(a, p)


def test_capitalization_guard():
    q = build_fts5_match_query("найти Ворона")
    assert "ворон" in q  # light stem, not aggressive "ворон*"-merge of нарицательные


def test_heal_and_split():
    assert heal_text("дра-\nкон") == "дракон"
    assert heal_text("сло\u00adво") == "слово"
    assert heal_text("сло\u200bво") == "слово"
    sents = split_narrative_sentences("Привет мир。 Это тест！")
    assert len(sents) == 2, sents


def test_ukrainian_apostrophe_is_stemmed():
    # apostrophe is part of the root; the ending is still stripped
    assert stem_narrative_token("м'ячем") == "мяч"
    assert stem_narrative_token("сім’єю") == "сімє"


def test_french_elision_typographic_apostrophe():
    assert stem_narrative_token("l’homme") == "homme"
    assert stem_narrative_token("d’amour") == "amour"


def test_capitalization_guard_after_leading_stopword():
    # "В" is a stop-word; "Вороне" must still be treated as non-initial.
    q = build_fts5_match_query("В Вороне скрыта тайна")
    assert "ворон" in q


def test_story_alias_no_false_positive_for_short_ids():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|tom|finds|item|nobody|P1]\n"
            "[TRACKER_UPDATE]\ntype: character\nid: tom\nfield: name\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: tom\ncause: intro\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        # "tomorrow" must not pull in the 3-letter id "tom".
        assert a.story_aliases("b1", "tomorrow") == []
    finally:
        cleanup(a, p)


# ---------- Stage 4: integration + POV ACL ----------
def test_search_ukrainian_inflected():
    a, p = new_adapter()
    try:
        doc = a.create_freeform_document("b1", title="Ru")
        a.accept_freeform_draft(
            "b1", doc["document_uid"],
            a.create_freeform_draft("b1", doc["document_uid"], "драконові крила",
                                    a.get_state_version("b1"))["draft_uid"],
            a.get_state_version("b1"))
        assert any(h["source_uid"] for h in a.search_narrative("b1", "дракон"))
        assert any("snippet" in h for h in a.search_narrative("b1", "дракон"))
    finally:
        cleanup(a, p)


def test_search_suppletive_ukrainian():
    a, p = new_adapter()
    try:
        doc = a.create_freeform_document("b1", title="Ru")
        a.accept_freeform_draft(
            "b1", doc["document_uid"],
            a.create_freeform_draft("b1", doc["document_uid"], "діти граються",
                                    a.get_state_version("b1"))["draft_uid"],
            a.get_state_version("b1"))
        assert any(h["source_uid"] for h in a.search_narrative("b1", "дитина"))
    finally:
        cleanup(a, p)


def test_pov_acl_still_enforced():
    a, p = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|whispers|secret zephyr revealed|none|P1]\n"
            "[TRACKER_UPDATE]\ntype: secret\nid: z\nfield: known_by\nscope: mutable\n"
            "ref: E1\nwas: unknown\nnow: zephyr\ncause: overheard\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "source: chr_a\nreveal_condition: trust\nknown_by: chr_a\n[/TRACKER_UPDATE]"
        )
        assert a.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        assert not any(h["source_kind"] == "ledger"
                       for h in a.search_narrative("b1", "zephyr", pov_char="chr_b"))
        assert any(h["source_kind"] == "ledger"
                   for h in a.search_narrative("b1", "zephyr", pov_char="chr_a"))
    finally:
        cleanup(a, p)


load_tests = make_load_tests()


if __name__ == "__main__":
    unittest.main()