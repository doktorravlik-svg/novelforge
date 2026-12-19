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


_COMPILE_MODES = ("accepted", "latest")
_COMPILE_PROVENANCE_TAGS = {
    "mixed": "[AI+Author]", "ai": "[AI]", "import": "[Import]",
    "human": "[Author]", "unknown": "[?]",
}
_COMPILE_PROVENANCE_DESCRIPTIONS = {
    "mixed": "AI basis + author revision", "ai": "AI Candidate",
    "import": "Imported", "human": "Human", "unknown": "Unknown origin",
}
_MENTION_RE = re.compile(r"@([\w][\w\-.:]*)", re.UNICODE)


class AnalyticsMixin:
    def _accepted_draft_row(self, branch_uid, object_type, object_uid):
        if object_type == "freeform":
            rows = self.db.query(
                "SELECT d.* FROM writing_freeform_drafts d "
                "JOIN writing_freeform_state s ON s.branch_uid=d.branch_uid "
                "AND s.document_uid=d.document_uid AND s.accepted_draft_uid=d.draft_uid "
                "WHERE d.branch_uid=? AND d.document_uid=?", (branch_uid, object_uid))
        else:
            table, col = self._draft_table(object_type)
            rows = self.db.query(
                "SELECT d.* FROM %s d JOIN writing_object_state s "
                "ON s.branch_uid=d.branch_uid AND s.object_type=? AND s.object_uid=d.%s "
                "AND s.accepted_draft_uid=d.draft_uid "
                "WHERE d.branch_uid=? AND d.%s=?" % (table, col, col),
                (object_type, branch_uid, object_uid))
        return dict(rows[0]) if rows else None

    def _latest_draft_row(self, branch_uid, object_type, object_uid):
        # "latest" compile mode: highest version_no among candidate/review/
        # accepted drafts (rejected/archived never export silently).
        if object_type == "freeform":
            table, col = "writing_freeform_drafts", "document_uid"
        else:
            table, col = self._draft_table(object_type)
        rows = self.db.query(
            "SELECT * FROM %s WHERE branch_uid=? AND %s=? "
            "AND status IN ('candidate','review','accepted') "
            "ORDER BY version_no DESC LIMIT 1" % (table, col),
            (branch_uid, object_uid))
        return dict(rows[0]) if rows else None

    def _compile_draft_row(self, branch_uid, object_type, object_uid, mode,
                           by_target):
        """Resolve the export draft for one target and record ``by_target``.

        ``mode == "accepted"`` follows the branch accepted pointer;
        ``"latest"`` takes the newest candidate/review/accepted version.
        Server-side mirror of editor.js provenanceForDraft(): walks the
        parent_draft_uid chain within the same branch+target (all versions),
        cycle- and missing-parent-safe.
        """
        if mode == "accepted":
            draft = self._accepted_draft_row(branch_uid, object_type, object_uid)
        else:
            draft = self._latest_draft_row(branch_uid, object_type, object_uid)
        if draft is None:
            return None, None
        if object_type == "freeform":
            table, col = "writing_freeform_drafts", "document_uid"
        else:
            table, col = self._draft_table(object_type)
        rows = self.db.query(
            "SELECT * FROM %s WHERE branch_uid=? AND %s=?" % (table, col),
            (branch_uid, object_uid))
        by_uid = {r["draft_uid"]: dict(r) for r in rows}
        chain, seen, cur = [], set(), draft
        while cur is not None and cur["draft_uid"] not in seen:
            seen.add(cur["draft_uid"])
            chain.append(cur)
            parent = cur.get("parent_draft_uid")
            cur = by_uid.get(parent) if parent else None
        has_generation = any(x.get("source_type") == "generation" for x in chain)
        has_import = any(x.get("source_type") == "import" for x in chain)
        has_author_edit = any(
            x.get("source_type") in ("revision", "manual") for x in chain)
        if has_generation and has_author_edit:
            kind = "mixed"
        elif has_generation:
            kind = "ai"
        elif draft.get("source_type") == "import":
            kind = "import"
        elif draft.get("source_type") in ("manual", "revision"):
            kind = "human"
        elif has_import and not has_author_edit:
            kind = "import"
        else:
            kind = "unknown"
        provenance = {
            "kind": kind,
            "tag": _COMPILE_PROVENANCE_TAGS[kind],
            "description": _COMPILE_PROVENANCE_DESCRIPTIONS[kind],
            "source_type": draft.get("source_type") or "",
            "draft_uid": draft["draft_uid"],
            "version_no": draft.get("version_no"),
            "parent_draft_uid": draft.get("parent_draft_uid") or None,
            "status": draft.get("status") or "",
            "chain_draft_uids": [x["draft_uid"] for x in chain],
        }
        by_target.setdefault(object_type, {})[object_uid] = provenance
        return draft, provenance

    def _accepted_draft(self, branch_uid, object_type, object_uid):
        row = self._accepted_draft_row(branch_uid, object_type, object_uid)
        return row["content"] if row else None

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
                    "AND NOT EXISTS (SELECT 1 FROM writing_object_state ts WHERE ts.branch_uid=? "
                    "AND ts.object_type='scene' AND ts.object_uid=writing_scenes.scene_uid "
                    "AND ts.lifecycle_state='tombstoned') "
                    "ORDER BY order_index,scene_uid", (chapter["chapter_uid"], branch_uid))
                for scene in scenes:
                    out.append("### " + (scene["title"] or "Scene"))
                    content = self._accepted_draft(branch_uid, "scene", scene["scene_uid"])
                    if content:
                        out.append(content)
        return "\n\n".join(out)

    def _compile_name_map(self, branch_uid):
        """Best display name per entity id for ``@uid`` expansion at compile.

        Priority: latest active ledger ``character.name``/``location.name``
        rows (id parsed from the idempotency key like ``story_aliases()``,
        falling back to ``entity_uid``), then continuity-index labels that
        differ from the id itself. Character/location names are not
        secret-classified, so the three-axis ACL does not filter them; rows
        must still be active lifecycle/assertion to count.
        """
        names = {}
        rows = self.db.query(
            "SELECT entity_uid,idempotency_key,now_value FROM ledger "
            "WHERE branch_uid=? AND rec_type IN ('character','location') "
            "AND field_path='name' AND lifecycle_state='active' "
            "AND assertion_status='active' ORDER BY record_version DESC",
            (branch_uid,))
        for row in rows:
            ident = ""
            parts = (row["idempotency_key"] or "").split("|")
            if len(parts) >= 2 and ":" in parts[1]:
                ident = parts[1].split(":", 1)[1].strip()
            if not ident:
                ident = (row["entity_uid"] or "").strip()
            value = (row["now_value"] or "").strip()
            if ident and value and ident not in names:
                names[ident] = value
        try:
            index = self.get_continuity_index(branch_uid)
        except Exception:
            index = {}
        for kind in ("characters", "locations", "events", "facts"):
            for item in index.get(kind, []) or []:
                ident = item.get("id")
                label = str(item.get("label") or "").strip()
                if ident and label and label != ident and ident not in names:
                    names[ident] = label
        return names

    def _expand_mentions(self, content, names):
        """Replace ``@uid`` tokens with display names (unknown ids untouched).

        Trailing ``.``/``:`` sentence punctuation is preserved: the token is
        looked up without it and only the core is replaced.
        """
        if not content or "@" not in content or not names:
            return content

        def _replace(match):
            token = match.group(1)
            core = token.rstrip(".:")
            suffix = token[len(core):]
            return "@" + names[core] + suffix if core in names else match.group(0)

        return _MENTION_RE.sub(_replace, content)

    def _compile_validate(self, branch_uid, mode, chapter_uid, document_uid,
                          include_titles, mark_missing, expand_mentions,
                          scene_separator):
        if not isinstance(branch_uid, str) or not branch_uid.strip():
            raise StorageError("branch_uid is required")
        if mode not in _COMPILE_MODES + ("freeform",):
            raise StorageError("compile mode must be accepted, latest or freeform")
        for name, value in (("chapter_uid", chapter_uid),
                            ("document_uid", document_uid)):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise StorageError(name + " must be a non-empty string or null")
        if chapter_uid and document_uid:
            raise StorageError("chapter_uid and document_uid cannot be combined")
        if document_uid and mode != "freeform":
            raise StorageError("document_uid requires freeform mode")
        if chapter_uid and mode == "freeform":
            raise StorageError("chapter_uid requires a manuscript mode")
        for name, value in (("include_titles", include_titles),
                            ("mark_missing", mark_missing),
                            ("expand_mentions", expand_mentions)):
            if not isinstance(value, bool):
                raise StorageError(name + " must be a boolean")
        if not isinstance(scene_separator, str) or len(scene_separator) > 64:
            raise StorageError(
                "scene_separator must be text of at most 64 characters")

    def _compile_finish(self, model, provenance, books_out, documents_out):
        title_by_target = {}
        for book in books_out:
            for chapter in book["chapters"]:
                title_by_target[("chapter", chapter["chapter_uid"])] = chapter["title"]
                for scene in chapter["scenes"]:
                    title_by_target[("scene", scene["scene_uid"])] = scene["title"]
        for document in documents_out:
            title_by_target[("freeform", document["document_uid"])] = document["title"]
        for target_type, entries in provenance.items():
            for uid, entry in entries.items():
                entry["title"] = title_by_target.get((target_type, uid), "")
        fallback = ("Freeform documents" if model["mode"] == "freeform"
                    else "Untitled manuscript")
        model["title"] = model.get("title") or fallback
        model["provenance"] = provenance
        return model

    def _compile_manuscript(self, branch_uid, chapter_uid, _text, model,
                            provenance):
        books = self.db.query(
            "SELECT b.book_uid,b.title FROM writing_books b "
            "JOIN writing_projects p ON p.project_uid=b.project_uid "
            "JOIN branches br ON br.story_uid=p.story_uid "
            "WHERE br.branch_uid=? ORDER BY b.order_index,b.book_uid",
            (branch_uid,))
        if not model.get("title") and books:
            model["title"] = books[0]["title"] or None
        only_book_uid = None
        if chapter_uid:
            owned = self.db.query(
                "SELECT c.book_uid FROM writing_chapters c "
                "JOIN writing_books b ON b.book_uid=c.book_uid "
                "JOIN writing_projects p ON p.project_uid=b.project_uid "
                "JOIN branches br ON br.story_uid=p.story_uid "
                "WHERE br.branch_uid=? AND c.chapter_uid=?",
                (branch_uid, chapter_uid))
            if not owned:
                raise StorageError("chapter does not belong to branch story")
            only_book_uid = owned[0]["book_uid"]
        books_out = []
        for book in books:
            if only_book_uid and book["book_uid"] != only_book_uid:
                continue
            chapters = self.db.query(
                "SELECT chapter_uid,title,chapter_number FROM writing_chapters "
                "WHERE book_uid=? ORDER BY chapter_number,chapter_uid",
                (book["book_uid"],))
            if chapter_uid:
                chapters = [c for c in chapters if c["chapter_uid"] == chapter_uid]
            chapters_out = []
            for chapter in chapters:
                scenes = self.db.query(
                    "SELECT scene_uid,title,scene_number FROM writing_scenes "
                    "WHERE chapter_uid=? AND NOT EXISTS (SELECT 1 FROM writing_object_state ts "
                    "WHERE ts.branch_uid=? AND ts.object_type='scene' "
                    "AND ts.object_uid=writing_scenes.scene_uid "
                    "AND ts.lifecycle_state='tombstoned') "
                    "ORDER BY order_index,scene_uid",
                    (chapter["chapter_uid"], branch_uid))
                scenes_out = [{
                    "scene_uid": scene["scene_uid"],
                    "title": scene["title"] or "Scene",
                    "number": scene["scene_number"],
                    "content": _text("scene", scene["scene_uid"]),
                } for scene in scenes]
                chapter_content = None
                if not any(s["content"] for s in scenes_out):
                    chapter_content = _text("chapter", chapter["chapter_uid"])
                if chapter_content:
                    for scene in scenes_out:
                        provenance["scene"].pop(scene["scene_uid"], None)
                else:
                    for scene in scenes_out:
                        if not scene["content"]:
                            model["missing"].append({
                                "target_type": "scene",
                                "uid": scene["scene_uid"],
                                "title": scene["title"],
                                "chapter_uid": chapter["chapter_uid"],
                            })
                chapters_out.append({
                    "chapter_uid": chapter["chapter_uid"],
                    "title": chapter["title"] or "Chapter",
                    "number": chapter["chapter_number"],
                    "content": chapter_content,
                    "scenes": scenes_out,
                })
            books_out.append({
                "book_uid": book["book_uid"],
                "title": book["title"] or "Book",
                "chapters": chapters_out,
            })
        model["books"] = books_out
        return model

    def _compile_freeform(self, branch_uid, document_uid, _text, model):
        documents = self.db.query(
            "SELECT d.document_uid,d.title FROM writing_freeform_documents d "
            "JOIN writing_freeform_state s ON s.document_uid=d.document_uid "
            "JOIN branches b ON b.branch_uid=s.branch_uid AND b.story_uid=d.story_uid "
            "WHERE s.branch_uid=? ORDER BY d.updated_at DESC,d.document_uid",
            (branch_uid,))
        if document_uid:
            owned = self.db.query(
                "SELECT 1 FROM writing_freeform_documents d "
                "JOIN branches b ON b.story_uid=d.story_uid "
                "WHERE b.branch_uid=? AND d.document_uid=?",
                (branch_uid, document_uid))
            if not owned:
                raise StorageError(
                    "freeform document does not belong to branch story")
            documents = [d for d in documents
                         if d["document_uid"] == document_uid]
        documents_out = []
        for document in documents:
            content = _text("freeform", document["document_uid"])
            doc_title = document["title"] or "Untitled manuscript"
            documents_out.append({
                "document_uid": document["document_uid"],
                "title": doc_title,
                "content": content,
            })
            if not content:
                model["missing"].append({
                    "target_type": "document",
                    "uid": document["document_uid"],
                    "title": doc_title,
                })
        model["documents"] = documents_out
        return model

    def compile_branch(self, branch_uid, mode="accepted", chapter_uid=None,
                       document_uid=None, include_titles=True,
                       mark_missing=False, expand_mentions=False,
                       scene_separator="\n\n***\n\n"):
        """Assemble an export-ready manuscript model for one branch (read-only).

        Mirrors ``export_branch_markdown()`` ordering/scope (branch ->
        ``story_uid``, books by ``order_index``, chapters by
        ``chapter_number``, scenes by ``order_index``) and returns structured
        data for the runtime exporter (md/txt/html/epub):

        - ``mode="accepted"`` follows each target's accepted pointer;
          ``"latest"`` takes the newest candidate/review/accepted draft;
          ``"freeform"`` compiles Freeform documents only (mode isolation:
          manuscript modes never include Freeform documents and vice versa).
        - ``chapter_uid`` (manuscript modes) / ``document_uid`` (freeform
          mode) narrow the scope to one chapter/document.
        - A chapter whose scenes all lack text falls back to its accepted /
          latest chapter-level draft (recorded in provenance); its scenes
          are then not reported missing.
        - ``provenance`` records, per target uid, the chain-aware origin of
          the exported draft (server mirror of ``provenanceForDraft()``).
        - ``expand_mentions`` rewrites ``@uid`` tokens to display names via
          ``_compile_name_map()``; unknown ids stay untouched.
        """
        self._compile_validate(branch_uid, mode, chapter_uid, document_uid,
                               include_titles, mark_missing, expand_mentions,
                               scene_separator)
        branch_rows = self.db.query(
            "SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))
        if not branch_rows:
            raise StorageError("unknown branch " + branch_uid)
        story_uid = branch_rows[0]["story_uid"]
        names = self._compile_name_map(branch_uid) if expand_mentions else {}
        provenance = {"scene": {}, "chapter": {}, "freeform": {}}

        def _text(target_type, target_uid):
            draft, _prov = self._compile_draft_row(
                branch_uid, target_type, target_uid, mode, provenance)
            if draft is None:
                return None
            content = draft.get("content") or ""
            return self._expand_mentions(content, names) if expand_mentions else content

        model = {
            "title": None,
            "mode": mode,
            "branch_uid": branch_uid,
            "story_uid": story_uid,
            "include_titles": include_titles,
            "mark_missing": mark_missing,
            "expand_mentions": expand_mentions,
            "scene_separator": scene_separator,
            "books": [],
            "documents": [],
            "missing": [],
        }
        project_rows = self.db.query(
            "SELECT title FROM writing_projects WHERE story_uid=?", (story_uid,))
        if project_rows and (project_rows[0]["title"] or "").strip():
            model["title"] = project_rows[0]["title"]
        if mode == "freeform":
            self._compile_freeform(branch_uid, document_uid, _text, model)
        else:
            self._compile_manuscript(branch_uid, chapter_uid, _text, model,
                                       provenance)
        return self._compile_finish(model, provenance, model["books"],
                                    model["documents"])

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

    def get_branch_manuscript_stats(self, branch_uid):
        """Branch manuscript volume + compile gaps (read-only, p. 304 tail).

        Counts words/sentences over ACCEPTED scene/chapter drafts only
        (same source as export), per chapter and for the branch, and marks
        scenes without accepted text as compile gaps ("пробелы" сборки).
        Never mutates state and never calls a model.
        """
        rows = self.db.query(
            "SELECT b.book_uid,b.title AS book_title,c.chapter_uid,"
            "c.chapter_number,c.title AS chapter_title,s.scene_uid,"
            "s.scene_number,s.title AS scene_title "
            "FROM writing_books b "
            "JOIN writing_chapters c ON c.book_uid=b.book_uid "
            "JOIN writing_scenes s ON s.chapter_uid=c.chapter_uid "
            # Phase 7 slice 5: merged-away scenes are not compile gaps here.
            "WHERE NOT EXISTS (SELECT 1 FROM writing_object_state ts WHERE ts.branch_uid=? "
            "AND ts.object_type='scene' AND ts.object_uid=s.scene_uid "
            "AND ts.lifecycle_state='tombstoned') "
            "ORDER BY b.title,c.chapter_number,s.order_index,s.scene_uid",
            (branch_uid,))
        chapters = {}
        order = []
        total = {"words": 0, "sentences": 0, "scenes": 0,
                 "accepted_scenes": 0, "gap_scenes": 0}
        for row in rows:
            chapter_key = row["chapter_uid"]
            if chapter_key not in chapters:
                chapters[chapter_key] = {
                    "chapter_uid": chapter_key,
                    "book_uid": row["book_uid"],
                    "book_title": row["book_title"],
                    "chapter_number": row["chapter_number"],
                    "chapter_title": row["chapter_title"],
                    "words": 0, "sentences": 0, "scenes": []}
                order.append(chapters[chapter_key])
            accepted = self._accepted_draft_row(branch_uid, "scene", row["scene_uid"])
            words = sentences = 0
            has_text = False
            if accepted:
                content = accepted.get("content") or ""
                words = len([t for t in tokenize_narrative(content)
                             if not t.isdigit()])
                sentences = len(split_narrative_sentences(content))
                has_text = bool(content.strip())
            chapters[chapter_key]["words"] += words
            chapters[chapter_key]["sentences"] += sentences
            chapters[chapter_key]["scenes"].append({
                "scene_uid": row["scene_uid"],
                "scene_number": row["scene_number"],
                "title": row["scene_title"],
                "has_accepted": has_text,
                "words": words,
                "sentences": sentences,
            })
            total["scenes"] += 1
            total["words"] += words
            total["sentences"] += sentences
            if has_text:
                total["accepted_scenes"] += 1
            else:
                total["gap_scenes"] += 1
        return {"branch_uid": branch_uid, "scope": "accepted_text_only",
                "totals": total, "chapters": order}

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

    # Phase 8.3 Plot Grid: one read-only aggregate over existing projections
    # (hierarchy + accepted-text stats + Event Linking +
    # audit_narrative_threads). The Chekhov-gun tracker is deterministic:
    # an established event (``establishes_events``) or a planted/hinted
    # ``[TRACKER_UPDATE] type:foreshadowing`` record in accepted text whose
    # event/id is never required (``requires_events``) or paid off in a
    # LATER scene of the branch (book -> chapter -> scene order). No LLM,
    # no writes — badges/list only; ``parse_update_block`` values are read
    # straight from accepted Candidate text, never re-validated here.

    _FORESHADOW_PLANTED = ("planted", "hinted")
    _FORESHADOW_PAID = ("paid_off", "paid", "redeemed", "resolved")

    def _tracker_foreshadows(self, content):
        rows = []
        for m in re.finditer(r"\[TRACKER_UPDATE\](.*?)\[/TRACKER_UPDATE\]", content or "", re.DOTALL):
            try:
                records = parse_update_block(m.group(1))
            except Exception:
                continue
            for rec in records:
                rtype = str(rec.get("type") or "").strip().lower()
                status = str(rec.get("status") or "").strip().lower()
                if rtype not in ("foreshadowing", "foreshadow"):
                    continue
                rows.append({
                    "id": (rec.get("id") or rec.get("field") or "").strip(),
                    "status": status,
                    "ref": (rec.get("ref") or "").strip(),
                    "cause": (rec.get("cause") or "").strip(),
                })
        return rows

    def get_plot_grid(self, branch_uid):
        """Branch Plot Grid payload (read-only, Phase 8.3).

        Returns the branch manuscript axis (books/arcs/chapters/scenes in
        hierarchy order, tombstoned-in-branch scenes excluded), per-chapter
        accepted volume for the Story Shape sparkline (empty chapters keep
        an honest zero), every explicit Event Linking declaration, the
        unpaid promise/thread/seed audit, and deterministic hanging
        Chekhov guns (see class notes above). Never mutates anything.
        """
        if not self.db.query("SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)):
            raise StorageError("unknown branch")
        hierarchy = self.get_writing_hierarchy(branch_uid)
        books = hierarchy.get("books") or []
        arcs = hierarchy.get("arcs") or []
        chapters = hierarchy.get("chapters") or []
        scenes = hierarchy.get("scenes") or []
        arc_by_uid = {a.get("arc_uid"): a for a in arcs}
        book_by_uid = {b.get("book_uid"): b for b in books}
        chapter_by_uid = {c.get("chapter_uid"): c for c in chapters}

        stats = self.get_branch_manuscript_stats(branch_uid)
        stat_by_chapter = {c["chapter_uid"]: c for c in stats.get("chapters") or []}
        scene_by_chapter = {}
        for s in scenes:
            scene_by_chapter.setdefault(s.get("chapter_uid"), []).append(s)

        def _num(value):
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        book_shape = []
        for ch in chapters:
            st = stat_by_chapter.get(ch.get("chapter_uid")) or {}
            book_shape.append({
                "chapter_uid": ch.get("chapter_uid"),
                "chapter_title": ch.get("title") or "",
                "chapter_number": ch.get("chapter_number"),
                "book_uid": ch.get("book_uid"),
                "book_title": (book_by_uid.get(ch.get("book_uid")) or {}).get("title") or "",
                "arc_uid": ch.get("arc_uid"),
                "arc_title": (arc_by_uid.get(ch.get("arc_uid")) or {}).get("title") or "",
                "words": _num(st.get("words")),
                "sentences": _num(st.get("sentences")),
                "scene_count": len(scene_by_chapter.get(ch.get("chapter_uid"), [])),
                "accepted_scenes": _num(st.get("accepted_scenes")),
            })

        events = self.get_event_link_timeline(branch_uid)
        links = events.get("links") or []

        # Scene declaration order across the branch (book/chapter/scene),
        # the order Event Linking/dedup already projects in.
        ordered_scenes = []
        for ch in chapters:
            for s in scene_by_chapter.get(ch.get("chapter_uid"), []):
                ordered_scenes.append(s)
        declared = {}
        for idx, s in enumerate(ordered_scenes):
            declared[s.get("scene_uid")] = idx

        requires_at = {}
        for link in links:
            if link.get("link_type") == "requires_events" and link.get("event_id"):
                requires_at.setdefault(link["event_id"], []).append(
                    declared.get(link.get("scene_uid"), -1))

        hanging = []
        seen_established = set()
        for link in links:
            if link.get("link_type") != "establishes_events":
                continue
            event_id = link.get("event_id")
            scene_uid = link.get("scene_uid")
            if not event_id or not scene_uid or event_id in seen_established:
                continue
            seen_established.add(event_id)
            origin = declared.get(scene_uid, -1)
            if not any(pos > origin for pos in requires_at.get(event_id, [])):
                hanging.append({
                    "kind": "event",
                    "event_id": event_id,
                    "scene_uid": scene_uid,
                    "scene_title": link.get("scene_title") or "",
                    "chapter_uid": link.get("chapter_uid"),
                    "chapter_title": link.get("chapter_title") or "",
                    "detail": link.get("story_time") or "",
                })

        # Tracker guns: planted/hinted foreshadowing in ACCEPTED text with
        # no later paid_off record (same id) and no later requires_events
        # matching its ref/event id.
        paid_at = {}
        planted = []
        for idx, s in enumerate(ordered_scenes):
            content = self._accepted_draft(branch_uid, "scene", s.get("scene_uid")) or ""
            if "[TRACKER_UPDATE]" not in content:
                continue
            for rec in self._tracker_foreshadows(content):
                key = rec["id"] or rec["ref"]
                if not key:
                    continue
                if rec["status"] in self._FORESHADOW_PAID:
                    paid_at.setdefault(key, []).append(idx)
                elif rec["status"] in self._FORESHADOW_PLANTED:
                    planted.append((idx, key, rec, s))
        for idx, key, rec, scene in planted:
            if any(pos > idx for pos in paid_at.get(key, [])):
                continue
            ref = rec.get("ref") or ""
            if ref and any(pos > idx for pos in requires_at.get(ref, [])):
                continue
            ch = chapter_by_uid.get(scene.get("chapter_uid")) or {}
            hanging.append({
                "kind": "tracker",
                "event_id": key,
                "status": rec.get("status") or "",
                "scene_uid": scene.get("scene_uid"),
                "scene_title": scene.get("title") or "",
                "chapter_uid": scene.get("chapter_uid"),
                "chapter_title": ch.get("title") or "",
                "detail": rec.get("cause") or "",
            })
        hanging.sort(key=lambda g: (declared.get(g.get("scene_uid"), 1 << 30), g.get("event_id") or ""))

        threads = self.audit_narrative_threads(branch_uid)
        unpaid_threads = [{
            "record_uid": t.get("record_uid"),
            "rec_type": t.get("rec_type"),
            "field_path": t.get("field_path"),
            "now_value": t.get("now_value"),
        } for t in threads.get("unpaid") or []]

        characters = sorted({c for c in (
            [l.get("character_uid") for l in links] +
            [s.get("pov_uid") for s in ordered_scenes]
        ) if isinstance(c, str) and c.strip()})
        return {
            "branch_uid": branch_uid,
            "scope": "explicit_declarations_and_accepted_text_only",
            "natural_language_inference": False,
            "read_only": True,
            "hierarchy": {
                "project": hierarchy.get("project"),
                "books": books, "arcs": arcs,
                "chapters": chapters, "scenes": scenes,
            },
            "book_shape": book_shape,
            "links": links,
            "link_count": events.get("link_count", len(links)),
            "metadata_issues": events.get("metadata_issues") or [],
            "hanging_guns": hanging,
            "unpaid_threads": unpaid_threads,
            "unpaid_thread_count": len(unpaid_threads),
            "characters": characters,
        }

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

    # Phase 8.5 Knowledge Graph: deterministic, branch-scoped, read-only
    # projection of the Ledger knowledge edges. Nodes are characters (the
    # only entities that can know something); edges come from active
    # secret/knowledge/clue records and point from every ``known_by``
    # character to the record's owning character (parsed from the
    # idempotency key) when that owner is known. The three-axis ACL is
    # applied with ``can_inject``/``can_narrate`` when a ``pov_char`` is
    # given, mirroring get_entity_state_at_event(). No LLM, no writes.

    _KNOWLEDGE_TYPES = ("secret", "knowledge", "clue")

    def get_knowledge_graph(self, branch_uid, pov_char=None, participants=None):
        """Character knowledge graph for the branch (read-only, Phase 8.5).

        Returns nodes (active character entities plus every character named
        by a surviving ``known_by`` edge) and deduplicated edges
        ``{from, to, rec_type, record_uid}``. Secrets the POV does not know
        are dropped entirely when ``pov_char`` is given (fail-closed), so a
        limited-POV viewer never sees the record, its owner, or its edges.
        """
        if not isinstance(branch_uid, str) or not branch_uid.strip():
            raise StorageError("branch_uid is required")
        if not self.db.query("SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)):
            raise StorageError("unknown branch " + branch_uid)
        names = self._compile_name_map(branch_uid)
        nodes = {}
        edges = {}

        def _ensure_node(entity_id):
            node = nodes.get(entity_id)
            if node is None:
                label = names.get(entity_id) or entity_id
                node = {
                    "id": entity_id,
                    "label": label,
                    "kind": "character",
                }
                nodes[entity_id] = node
            return node

        # Active character entities (names proven by ledger rows / init
        # cards / continuity index) always appear even without edges.
        for row in self.db.query(
                "SELECT entity_uid,idempotency_key FROM ledger "
                "WHERE branch_uid=? AND rec_type='character' "
                "AND lifecycle_state='active' AND assertion_status='active'",
                (branch_uid,)):
            parts = (row["idempotency_key"] or "").split("|")
            ident = ""
            if len(parts) >= 2 and ":" in parts[1]:
                ident = parts[1].split(":", 1)[1].strip()
            ident = ident or (row["entity_uid"] or "").strip()
            if ident:
                _ensure_node(ident)

        rows = self.db.query(
            "SELECT l.record_uid,l.rec_type,l.field_path,l.entity_uid,"
            "l.idempotency_key,l.known_by,l.now_value,l.ref_event_uid,"
            "e.actors AS event_actors FROM ledger l "
            "LEFT JOIN events e ON e.event_uid=l.ref_event_uid "
            "WHERE l.branch_uid=? AND l.rec_type IN ('secret','knowledge','clue') "
            "AND l.lifecycle_state='active' AND l.assertion_status='active' "
            "ORDER BY l.record_version DESC", (branch_uid,))
        for row in rows:
            rec = dict(row)
            if pov_char is not None:
                ok, _ = self.acl.can_inject(rec, pov_char, participants)
                if not ok or not self.acl.can_narrate(rec, pov_char):
                    continue
            # Owner resolution: explicit entity_uid wins; otherwise the
            # record's authoring event actor (events.actors[0]) — the
            # idempotency key only carries the record id (vault_code),
            # which is not a character. Key parsing stays as last resort.
            owner = (row["entity_uid"] or "").strip()
            if not owner:
                actors = parse_known(row["event_actors"])
                if actors:
                    owner = actors[0].strip()
            if not owner:
                parts = (row["idempotency_key"] or "").split("|")
                if len(parts) >= 2 and ":" in parts[1]:
                    owner = parts[1].split(":", 1)[1].strip()
            knowers = parse_known(row["known_by"])
            for knower in knowers:
                if not knower or knower == owner:
                    continue
                _ensure_node(knower)
                if owner:
                    _ensure_node(owner)
                key = (knower, owner, row["rec_type"], row["record_uid"])
                if key not in edges:
                    edges[key] = {
                        "from": knower,
                        "to": owner,
                        "rec_type": row["rec_type"],
                        "record_uid": row["record_uid"],
                    }
            if owner:
                _ensure_node(owner)
        node_list = sorted(nodes.values(), key=lambda n: n["id"])
        edge_list = sorted(
            edges.values(),
            key=lambda e: (e["from"], e["to"], e["rec_type"], e["record_uid"] or ""))
        return {
            "branch_uid": branch_uid,
            "pov_char": pov_char,
            "scope": "active_ledger_knowledge_records_only",
            "read_only": True,
            "nodes": node_list,
            "node_count": len(node_list),
            "edges": edge_list,
            "edge_count": len(edge_list),
            "hidden_by_pov": pov_char is not None,
        }