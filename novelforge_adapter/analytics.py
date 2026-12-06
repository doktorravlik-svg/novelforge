"""AnalyticsMixin: read-only narrative analytics built on existing tables.

No schema migration: export to Markdown, sentence-level draft diff, pacing /
readability metrics, point-in-time character state, Chekhov's-gun thread audit
and adjacent-sentence repetition detection. All methods are branch-scoped and
never mutate state.
"""
import difflib
import re

from .common import *
from .morphology import split_narrative_sentences, stem_narrative_token, tokenize_narrative

_DIALOGUE_PREFIXES = ("\u2014", "-", "\u00ab", "\u201c", "\"", "\u2013")


class AnalyticsMixin:
    def _accepted_draft(self, branch_uid, object_type, object_uid):
        if object_type == "freeform":
            rows = self.db.query(
                "SELECT d.content FROM writing_freeform_drafts d "
                "JOIN writing_freeform_state s ON s.branch_uid=d.branch_uid "
                "AND s.document_uid=d.document_uid AND s.accepted_draft_uid=d.draft_uid "
                "WHERE d.branch_uid=? AND d.document_uid=?", (branch_uid, object_uid))
        else:
            table, col = self._draft_table(object_type)
            rows = self.db.query(
                "SELECT d.content FROM %s d JOIN writing_object_state s "
                "ON s.branch_uid=d.branch_uid AND s.object_type=? AND s.object_uid=d.%s "
                "AND s.accepted_draft_uid=d.draft_uid "
                "WHERE d.branch_uid=? AND d.%s=?" % (table, col, col),
                (object_type, branch_uid, object_uid))
        return rows[0]["content"] if rows else None

    def export_branch_markdown(self, branch_uid):
        """Render Book -> Arc -> Chapter -> Scene with accepted drafts as Markdown."""
        if not self.db.query("SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)):
            raise StorageError("unknown branch " + branch_uid)
        out = []
        books = self.db.query(
            "SELECT b.book_uid,b.title FROM writing_books b "
            "JOIN writing_projects p ON p.project_uid=b.project_uid "
            "JOIN branches br ON br.story_uid=p.story_uid "
            "WHERE br.branch_uid=? ORDER BY b.order_index,b.book_uid", (branch_uid,))
        for book in books:
            out.append("# " + (book["title"] or "Book"))
            chapters = self.db.query(
                "SELECT chapter_uid,title FROM writing_chapters WHERE book_uid=? "
                "ORDER BY chapter_number,chapter_uid", (book["book_uid"],))
            for chapter in chapters:
                out.append("## " + (chapter["title"] or "Chapter"))
                scenes = self.db.query(
                    "SELECT scene_uid,title FROM writing_scenes WHERE chapter_uid=? "
                    "ORDER BY order_index,scene_uid", (chapter["chapter_uid"],))
                for scene in scenes:
                    out.append("### " + (scene["title"] or "Scene"))
                    content = self._accepted_draft(branch_uid, "scene", scene["scene_uid"])
                    if content:
                        out.append(content)
        return "\n\n".join(out)

    def diff_drafts(self, branch_uid, object_type, object_uid, draft_a, draft_b):
        """Sentence-level diff between two draft versions (difflib.SequenceMatcher)."""
        if object_type == "freeform":
            table, col = "writing_freeform_drafts", "document_uid"
        else:
            table, col = self._draft_table(object_type)
        rows = self.db.query(
            "SELECT draft_uid,content FROM %s WHERE branch_uid=? AND %s=? AND draft_uid IN (?,?)"
            % (table, col), (branch_uid, object_uid, draft_a, draft_b))
        content = {r["draft_uid"]: r["content"] for r in rows}
        if draft_a not in content or draft_b not in content:
            raise StorageError("one or both drafts do not belong to this branch and target")
        a = split_narrative_sentences(content[draft_a])
        b = split_narrative_sentences(content[draft_b])
        ops = difflib.SequenceMatcher(a=a, b=b).get_opcodes()
        changes = []
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                continue
            changes.append({"op": tag, "old": a[i1:i2], "new": b[j1:j2]})
        return {"draft_a": draft_a, "draft_b": draft_b, "changes": changes}

    def analyze_writing_metrics(self, branch_uid, object_type, object_uid):
        """Word/sentence/dialogue metrics and character frequency for one target."""
        content = self._accepted_draft(branch_uid, object_type, object_uid) or ""
        tokens = tokenize_narrative(content)
        sentences = split_narrative_sentences(content)
        words = [t for t in tokens if not t.isdigit()]
        dialogue = sum(
            1 for line in content.splitlines()
            if line.strip().startswith(_DIALOGUE_PREFIXES))
        names = set()
        for row in self.db.query(
            "SELECT idempotency_key FROM ledger WHERE branch_uid=? AND rec_type='character' "
            "AND lifecycle_state='active' AND assertion_status='active'", (branch_uid,)):
            parts = row["idempotency_key"].split("|")
            if len(parts) >= 2 and ":" in parts[1]:
                names.add(parts[1].split(":", 1)[1])
        for row in self.db.query(
            "SELECT entity_id FROM init_cards WHERE branch_uid=? AND card_type='character' "
            "AND lifecycle_state='active'", (branch_uid,)):
            if row["entity_id"]:
                names.add(row["entity_id"])
        freq = {}
        for name in names:
            if name and len(name) >= 3:
                cnt = len(re.findall(r"(?<!\w)" + re.escape(name) + r"(?!\w)",
                                     content, re.IGNORECASE))
                if cnt:
                    freq[name] = cnt
        avg = round(sum(len(s) for s in sentences) / len(sentences), 1) if sentences else 0
        return {"word_count": len(words), "sentence_count": len(sentences),
                "avg_sentence_chars": avg, "dialogue_lines": dialogue,
                "character_mentions": freq}

    def get_entity_state_at_event(self, branch_uid, entity_id, max_seq,
                                  pov_char=None, participants=None):
        """Reconstruct latest field values for an entity up to a given event seq.

        When ``pov_char`` is given, secret/knowledge/clue fields the POV does not
        know are dropped (KnowledgeAccessController), so this is safe for agents.
        """
        if isinstance(max_seq, bool) or not isinstance(max_seq, int) or max_seq < 0:
            raise StorageError("max_seq must be a non-negative integer")
        rows = self.db.query(
            "SELECT l.rec_type,l.field_path,l.now_value,l.ref_event_uid,l.known_by,e.seq AS event_seq "
            "FROM ledger l JOIN events e ON e.event_uid=l.ref_event_uid "
            "WHERE l.branch_uid=? AND (l.entity_uid=? OR l.idempotency_key LIKE ?) "
            "AND e.seq<=? AND l.lifecycle_state='active' AND l.assertion_status='active' "
            "ORDER BY e.seq DESC,l.record_version DESC",
            (branch_uid, entity_id, "%:" + entity_id + "|%", max_seq))
        state = {}
        for row in rows:
            if pov_char is not None and row["rec_type"] in ("secret", "knowledge", "clue"):
                rec = dict(row)
                ok, _ = self.acl.can_inject(rec, pov_char, participants)
                if not ok or not self.acl.can_narrate(rec, pov_char):
                    continue
            key = (row["rec_type"], row["field_path"])
            if key not in state:
                state[key] = {"rec_type": row["rec_type"], "field": row["field_path"],
                              "value": row["now_value"], "at_seq": row["event_seq"]}
        return {"entity_id": entity_id, "max_seq": max_seq, "fields": list(state.values())}

    def audit_narrative_threads(self, branch_uid, max_seq=None, pov_char=None, participants=None):
        """Report unpaid Chekhov's guns: active promise/thread/seed with no dependents.

        When ``pov_char`` is given, ACL applies to any secret-classified rows.
        """
        params = [branch_uid]
        seq_filter = ""
        if isinstance(max_seq, int) and not isinstance(max_seq, bool):
            seq_filter = " AND e.seq<=?"
            params.append(max_seq)
        rows = self.db.query(
            "SELECT l.record_uid,l.rec_type,l.field_path,l.now_value,l.known_by,e.seq AS seq, "
            "(SELECT COUNT(*) FROM record_deps d WHERE d.parent_record_uid=l.record_uid) AS deps "
            "FROM ledger l JOIN events e ON e.event_uid=l.ref_event_uid "
            "WHERE l.branch_uid=? AND l.rec_type IN ('promise','thread','seed') "
            "AND l.lifecycle_state='active' AND l.assertion_status='active'" + seq_filter +
            " ORDER BY e.seq", tuple(params))
        unpaid = []
        for row in rows:
            if pov_char is not None and row["rec_type"] in ("secret", "knowledge", "clue"):
                rec = dict(row)
                ok, _ = self.acl.can_inject(rec, pov_char, participants)
                if not ok or not self.acl.can_narrate(rec, pov_char):
                    continue
            if row["deps"] == 0:
                unpaid.append(dict(row))
        return {"branch_uid": branch_uid, "total": len(rows), "unpaid": unpaid}

    def find_repeated_phrases(self, branch_uid, object_type, object_uid, min_stem_len=4):
        """Detect adjacent-sentence tautology via shared stems (line_editor aid)."""
        content = self._accepted_draft(branch_uid, object_type, object_uid) or ""
        sentences = split_narrative_sentences(content)
        stems = []
        for s in sentences:
            st = {stem_narrative_token(t) for t in tokenize_narrative(s)}
            st = {x for x in st if isinstance(x, str) and len(x) >= min_stem_len}
            stems.append(st)
        repeats = []
        for i in range(1, len(stems)):
            shared = stems[i] & stems[i - 1]
            if shared:
                repeats.append({"sentence_index": i, "shared_stems": sorted(shared),
                                "previous": sentences[i - 1], "current": sentences[i]})
        return {"branch_uid": branch_uid, "repeat_count": len(repeats), "repeats": repeats}