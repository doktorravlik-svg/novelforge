"""SearchMixin: full-text narrative search with branch isolation and POV ACL.

The FTS index (fts_narrative) is derived state populated by SQLite triggers.
This mixin only reads it and enforces the three-axis KnowledgeAccessController
so a limited-POV query never leaks secret/knowledge/clue records.
"""
from .common import *
from .morphology import build_fts5_match_query, tokenize_narrative


class SearchMixin:
    @staticmethod
    def _fts_query(query, lang=None):
        """Build a safe FTS5 MATCH query (zero-dependency multilingual morphology).

        ``lang`` is accepted for API compatibility; the built-in stemmer is
        language-agnostic (script-based) and needs no external data.
        """
        return build_fts5_match_query(query)

    def story_aliases(self, branch_uid, query):
        """Character identifiers referenced by the query (from idempotency keys).

        Lets a search for a short name reach the character's canonical id (e.g.
        "artem" -> "chr_artem") without a separate lexicon table.
        """
        tokens = [t.casefold() for t in tokenize_narrative(query) if len(t) >= 3]
        if not tokens:
            return []
        rows = self.db.query(
            "SELECT idempotency_key FROM ledger WHERE branch_uid=? "
            "AND rec_type='character' AND lifecycle_state='active'", (branch_uid,))
        aliases = []
        for row in rows:
            parts = row["idempotency_key"].split("|")
            if len(parts) < 2 or ":" not in parts[1]:
                continue
            cand = parts[1].split(":", 1)[1]
            if not cand:
                continue
            folded = cand.casefold()
            # Only match when the query token is part of the id (artem -> chr_artem),
            # not the reverse (which makes "tom" match "tomorrow").
            if any(len(tok) >= 4 and tok in folded for tok in tokens) or folded in tokens:
                if cand not in aliases:
                    aliases.append(cand)
        return aliases

    def search_narrative(self, branch_uid, query, pov_char=None, participants=None,
                         kinds=None, limit=20, lang=None):
        """Search accepted drafts, active notes and active Canon facts in one branch.

        Ranked by bm25 (title weighted 2x body) and returns a native FTS5 snippet.
        Ledger results are filtered through the ACL for the current POV character,
        so secrets the POV does not know are dropped even when their text matched.
        """
        safe = self._fts_query(query, lang=lang)
        if not safe:
            return []
        aliases = self.story_aliases(branch_uid, query)
        if aliases:
            alias_clause = " OR ".join('"' + a.replace('"', '""') + '"*' for a in aliases)
            safe = "(" + safe + ") OR (" + alias_clause + ")"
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
        # Over-fetch: ACL filtering of ledger rows happens in Python after the
        # SQL LIMIT, so a page of secrets must not crowd out visible rows.
        fetch_limit = limit * 4
        params.append(fetch_limit)
        rows = self.db.query(
            "SELECT branch_uid, source_kind, source_uid, parent_uid, title, "
            "snippet(fts_narrative, 5, '\u00ab', '\u00bb', '\u2026', 24) AS snippet "
            "FROM fts_narrative WHERE " + " AND ".join(clauses) +
            " ORDER BY bm25(fts_narrative, 0, 0, 0, 0, 2.0, 1.0) LIMIT ?", tuple(params))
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
            if len(results) >= limit:
                break
        return results