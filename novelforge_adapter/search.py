"""SearchMixin: full-text narrative search with branch isolation and POV ACL.

The FTS index (fts_narrative) is derived state populated by SQLite triggers.
This mixin only reads it and enforces the three-axis KnowledgeAccessController
so a limited-POV query never leaks secret/knowledge/clue records.
"""
from .common import *
from .morphology import tokenize_narrative, stem_narrative_token


def _load_simplemma():
    """Return the simplemma module if installed, else None (zero-dependency default)."""
    try:
        import simplemma  # noqa: F401
        return simplemma
    except Exception:
        return None


class SearchMixin:
    @staticmethod
    def _fts_query(query, lang=None):
        """Build a safe, language-agnostic FTS5 query with zero-dependency stemming.

        Tokens are produced by the script-aware tokenizer (hyphens/apostrophes
        preserved), then reduced to a conservative stem (Snowball-style RV + affix
        stripping for ru/uk, small suffix stemmer for en). Each token becomes an
        exact-form OR stem-prefix clause so both the surface form and all word
        forms sharing the stem match, with the exact form available for BM25.

        If ``simplemma`` is installed and ``lang`` is given, it overrides the
        built-in stemmer (query-time only; the index keeps raw text). Without it
        the module stays fully self-contained.
        """
        tokens = tokenize_narrative(query)
        if not tokens:
            return ""
        lemma = _load_simplemma()
        clauses = []
        for raw in tokens:
            token = raw.lower()
            esc_token = token.replace('"', '""')
            if len(token) < 3:
                clauses.append('"' + esc_token + '"')
                continue
            if lemma is not None and lang:
                try:
                    stem = lemma.lemmatize(token, lang=lang) or token
                except Exception:
                    stem = stem_narrative_token(token)
            else:
                stem = stem_narrative_token(token)
            esc_stem = stem.replace('"', '""')
            if stem != token:
                clauses.append('("' + esc_token + '" OR "' + esc_stem + '"*)')
            else:
                clauses.append('"' + esc_token + '"*')
        return " AND ".join(clauses)

    def search_narrative(self, branch_uid, query, pov_char=None, participants=None,
                         kinds=None, limit=20, lang=None):
        """Search accepted drafts, active notes and active Canon facts in one branch.

        Results whose source is a ledger record are filtered through the ACL for
        the current POV character, so secrets the POV does not know are dropped
        even when their text matched the query.
        """
        safe = self._fts_query(query, lang=lang)
        if not safe:
            return []
        if not isinstance(limit, int) or limit < 1:
            limit = 20
        clauses = ["fts_narrative MATCH ?", "branch_uid = ?"]
        params = [safe, branch_uid]
        if kinds:
            kinds = [k for k in kinds if isinstance(k, str) and k]
            if not kinds:
                return []
            clauses.append("source_kind IN (%s)" % ",".join("?" for _ in kinds))
            params.extend(kinds)
        params.append(limit)
        rows = self.db.query(
            "SELECT branch_uid, source_kind, source_uid, parent_uid, title, body "
            "FROM fts_narrative WHERE " + " AND ".join(clauses) +
            " ORDER BY rank LIMIT ?", tuple(params))
        results = []
        for row in rows:
            if row["source_kind"] == "ledger":
                rec = self.db.query(
                    "SELECT * FROM ledger WHERE branch_uid=? AND record_uid=?",
                    (branch_uid, row["source_uid"]))
                if not rec:
                    continue
                rec = dict(rec[0])
                ok, _ = self.acl.can_inject(rec, pov_char, participants)
                if not ok or not self.acl.can_narrate(rec, pov_char):
                    continue
            results.append(dict(row))
        return results