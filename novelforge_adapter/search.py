"""SearchMixin: full-text narrative search with branch isolation and POV ACL.

The FTS index (fts_narrative) is derived state populated by SQLite triggers.
This mixin only reads it and enforces the three-axis KnowledgeAccessController
so a limited-POV query never leaks secret/knowledge/clue records.
"""
from .common import *


class SearchMixin:
    @staticmethod
    def _fts_query(query):
        """Turn arbitrary user text into a safe, language-agnostic FTS5 query.

        Each whitespace-separated token is wrapped in double quotes (internal
        quotes doubled) so FTS5 metacharacters (", *, NEAR, OR, -, parentheses)
        are treated literally and cannot raise a syntax error.

        Tokens of length >= 3 get a trailing ``*`` (prefix match). This is a
        library-free way to match word forms across languages (Russian cases,
        English -ing/-s, etc.) without a stemmer: the index stores raw text and
        a prefix query matches any indexed token that starts with the query.
        Short tokens (1-2 chars) stay exact to avoid matching almost everything.
        """
        tokens = [t for t in str(query or "").split() if t]
        if not tokens:
            return ""
        parts = []
        for token in tokens:
            safe = token.replace('"', '""')
            if len(token) >= 3:
                parts.append('"' + safe + '"*')
            else:
                parts.append('"' + safe + '"')
        return " ".join(parts)

    def search_narrative(self, branch_uid, query, pov_char=None, participants=None,
                         kinds=None, limit=20):
        """Search accepted drafts, active notes and active Canon facts in one branch.

        Results whose source is a ledger record are filtered through the ACL for
        the current POV character, so secrets the POV does not know are dropped
        even when their text matched the query.
        """
        safe = self._fts_query(query)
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