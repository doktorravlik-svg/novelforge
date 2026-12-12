"""Story manuscript hierarchy API over the existing 0.1.7 tables."""
from .common import *


class WritingMixin:
    _WRITING_TABLES = {
        "series": ("writing_series", "series_uid"),
        "book": ("writing_books", "book_uid"),
        "arc": ("writing_arcs", "arc_uid"),
        "chapter": ("writing_chapters", "chapter_uid"),
        "scene": ("writing_scenes", "scene_uid"),
    }

    def get_writing_hierarchy(self, branch_uid):
        """Return the shared manuscript tree for the story owned by a branch."""
        branches = self.db.query("SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))
        if not branches:
            raise StorageError("unknown branch")
        story_uid = branches[0]["story_uid"]
        projects = self.db.query("SELECT * FROM writing_projects WHERE story_uid=?", (story_uid,))
        if not projects:
            return {"story_uid": story_uid, "project": None, "series": [], "books": [],
                    "arcs": [], "chapters": [], "scenes": []}
        project = dict(projects[0])
        result = {"story_uid": story_uid, "project": project}
        for key, (table, _) in self._WRITING_TABLES.items():
            if key == "series":
                rows = self.db.query("SELECT * FROM writing_series WHERE project_uid=? ORDER BY order_index,series_uid",
                                     (project["project_uid"],))
            elif key == "book":
                rows = self.db.query("SELECT * FROM writing_books WHERE project_uid=? ORDER BY order_index,book_uid",
                                     (project["project_uid"],))
            elif key == "arc":
                rows = self.db.query("SELECT a.* FROM writing_arcs a JOIN writing_books b ON b.book_uid=a.book_uid "
                                     "WHERE b.project_uid=? ORDER BY b.order_index,a.order_index,a.arc_uid",
                                     (project["project_uid"],))
            elif key == "chapter":
                rows = self.db.query("SELECT c.* FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                                     "WHERE b.project_uid=? ORDER BY b.order_index,c.order_index,c.chapter_uid",
                                     (project["project_uid"],))
            else:
                rows = self.db.query("SELECT s.* FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                                     "JOIN writing_books b ON b.book_uid=c.book_uid WHERE b.project_uid=? "
                                     "ORDER BY b.order_index,c.order_index,s.order_index,s.scene_uid",
                                     (project["project_uid"],))
            plural_key = {"series": "series", "book": "books", "arc": "arcs", "chapter": "chapters", "scene": "scenes"}[key]
            result[plural_key] = [dict(row) for row in rows]
        return result

    def create_writing_object(self, branch_uid, object_type, title, parent_uid=None, object_uid=None):
        """Create one structural node. Structure is story-shared, not branch-local."""
        if not isinstance(title, str) or not title.strip():
            raise StorageError("title must be non-empty text")
        title = title.strip()
        branches = self.db.query("SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))
        if not branches:
            raise StorageError("unknown branch")
        story_uid = branches[0]["story_uid"]
        now = now_ts()
        uid = object_uid or ({"project":"wproj-", "series":"wser-", "book":"wbook-",
                              "arc":"warc-", "chapter":"wch-", "scene":"wscene-"}.get(object_type, ""))
        if not uid:
            raise StorageError("unsupported writing object_type")
        uid += uuid.uuid4().hex if object_uid is None else ""
        self.db.begin()
        try:
            if object_type == "project":
                existing = self.db.query("SELECT * FROM writing_projects WHERE story_uid=?", (story_uid,))
                if existing:
                    raise StorageError("this story already has a writing project")
                self.db.exec("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                             (uid, story_uid, title, "", "{}", now, now))
            elif object_type == "series":
                project = self._project_for_story(story_uid)
                if parent_uid and parent_uid != project["project_uid"]:
                    raise StorageError("series parent must be the story project")
                order = self._next_order("writing_series", "project_uid", project["project_uid"])
                self.db.exec("INSERT INTO writing_series VALUES(?,?,?,?,?,?,?)",
                             (uid, project["project_uid"], title, order, "{}", now, now))
            elif object_type == "book":
                project = self._project_for_story(story_uid)
                series_uid = None
                if parent_uid:
                    series = self.db.query("SELECT series_uid,project_uid FROM writing_series WHERE series_uid=?",
                                            (parent_uid,))
                    if series:
                        if series[0]["project_uid"] != project["project_uid"]:
                            raise StorageError("series belongs to another story")
                        series_uid = parent_uid
                    elif parent_uid != project["project_uid"]:
                        raise StorageError("book parent must be this project or one of its series")
                if series_uid:
                    order = self._next_order("writing_books", "series_uid", series_uid)
                else:
                    order = self.db.query("SELECT COALESCE(MAX(order_index),-1)+1 AS n FROM writing_books "
                                          "WHERE project_uid=? AND series_uid IS NULL",
                                          (project["project_uid"],))[0]["n"]
                self.db.exec("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                             (uid, project["project_uid"], series_uid, title, order, "planned", "{}", now, now))
            elif object_type == "arc":
                book = self._book_for_story(parent_uid, story_uid)
                order = self._next_order("writing_arcs", "book_uid", parent_uid)
                self.db.exec("INSERT INTO writing_arcs VALUES(?,?,?,?,?,?,?,?)",
                             (uid, parent_uid, title, order, "planned", "{}", now, now))
            elif object_type == "chapter":
                parent_kind = "book"
                arc_uid = None
                arc = self.db.query("SELECT a.arc_uid,a.book_uid FROM writing_arcs a JOIN writing_books b ON b.book_uid=a.book_uid "
                                    "JOIN writing_projects p ON p.project_uid=b.project_uid WHERE a.arc_uid=? AND p.story_uid=?",
                                    (parent_uid, story_uid)) if parent_uid else []
                if arc:
                    arc_uid, book_uid = arc[0]["arc_uid"], arc[0]["book_uid"]
                else:
                    book_uid = parent_uid
                self._book_for_story(book_uid, story_uid)
                order = self._next_order("writing_chapters", "book_uid", book_uid)
                number = self.db.query("SELECT COALESCE(MAX(chapter_number),0)+1 AS n FROM writing_chapters WHERE book_uid=?",
                                       (book_uid,))[0]["n"]
                self.db.exec("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (uid, book_uid, arc_uid, number, order, title, "planned", None, None, None, "{}", now, now))
            elif object_type == "scene":
                chapter = self.db.query("SELECT c.chapter_uid FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                                        "JOIN writing_projects p ON p.project_uid=b.project_uid WHERE c.chapter_uid=? AND p.story_uid=?",
                                        (parent_uid, story_uid))
                if not chapter:
                    raise StorageError("chapter parent does not belong to this story")
                order = self._next_order("writing_scenes", "chapter_uid", parent_uid)
                number = self.db.query("SELECT COALESCE(MAX(scene_number),0)+1 AS n FROM writing_scenes WHERE chapter_uid=?",
                                       (parent_uid,))[0]["n"]
                self.db.exec("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                             (uid, parent_uid, number, order, title, "planned", None, None, None, "{}", now, now))
            else:
                raise StorageError("unsupported writing object_type")
            row = self._get_writing_row(object_type, uid)
            self.db.commit()
            return row
        except Exception:
            self.db.rollback()
            raise

    def _project_for_story(self, story_uid):
        rows = self.db.query("SELECT * FROM writing_projects WHERE story_uid=?", (story_uid,))
        if not rows:
            raise StorageError("create the Project before adding child objects")
        return dict(rows[0])

    def _book_for_story(self, book_uid, story_uid):
        rows = self.db.query("SELECT b.* FROM writing_books b JOIN writing_projects p ON p.project_uid=b.project_uid "
                             "WHERE b.book_uid=? AND p.story_uid=?", (book_uid, story_uid))
        if not rows:
            raise StorageError("book parent does not belong to this story")
        return dict(rows[0])

    def _next_order(self, table, column, value):
        return self.db.query("SELECT COALESCE(MAX(order_index),-1)+1 AS n FROM %s WHERE %s=?" %
                             (table, column), (value,))[0]["n"]

    def _get_writing_row(self, object_type, uid):
        if object_type == "project":
            table, col = "writing_projects", "project_uid"
        else:
            table, col = self._WRITING_TABLES[object_type]
        rows = self.db.query("SELECT * FROM %s WHERE %s=?" % (table, col), (uid,))
        if not rows:
            raise StorageError("created writing object could not be read back")
        return dict(rows[0])

    def get_scene_timeline(self, branch_uid, chapter_uid):
        """Return an ordered, branch-aware chapter timeline with authoring progress."""
        belongs = self.db.query(
            "SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
            "JOIN writing_projects p ON p.project_uid=b.project_uid "
            "JOIN branches br ON br.story_uid=p.story_uid WHERE br.branch_uid=? AND c.chapter_uid=?",
            (branch_uid, chapter_uid))
        if not belongs:
            raise StorageError("chapter does not belong to branch story")
        rows = self.db.query(
            "SELECT s.*,COALESCE(st.status,s.status) AS branch_status,st.outline_text,st.metadata,"
            "st.accepted_draft_uid,"
            "(SELECT COUNT(*) FROM writing_scene_notes n WHERE n.branch_uid=? AND n.scene_uid=s.scene_uid "
            "AND n.lifecycle_state='active') AS note_count,"
            "(SELECT COUNT(*) FROM writing_scene_beats bt WHERE bt.branch_uid=? AND bt.scene_uid=s.scene_uid "
            "AND bt.lifecycle_state='active') AS beat_count,"
            "(SELECT COUNT(*) FROM writing_scene_drafts d WHERE d.branch_uid=? AND d.scene_uid=s.scene_uid) AS draft_count "
            "FROM writing_scenes s LEFT JOIN writing_object_state st ON st.branch_uid=? "
            "AND st.object_type='scene' AND st.object_uid=s.scene_uid AND st.lifecycle_state='active' "
            "WHERE s.chapter_uid=? ORDER BY s.order_index,s.scene_uid",
            (branch_uid, branch_uid, branch_uid, branch_uid, chapter_uid))
        scenes = []
        for row in rows:
            item = dict(row)
            try:
                metadata = json.loads(item.get("metadata") or "{}")
            except (TypeError, ValueError):
                metadata = {}
            block = metadata.get("continuity_review", {}) if isinstance(metadata, dict) else {}
            item["continuity_review"] = block if isinstance(block, dict) else {}
            item.pop("metadata", None)
            item.pop("outline_text", None)
            scenes.append(item)
        return {"chapter_uid": chapter_uid, "branch_uid": branch_uid,
                "scene_count": len(scenes), "scenes": scenes}

    def get_writing_target(self, branch_uid, object_type, object_uid):
        """Return a branch-authorized writing target, its accepted pointer, outline, notes and beats."""
        if object_type not in ("chapter", "scene"):
            raise StorageError("object_type must be chapter or scene")
        if not self._writing_object_belongs(branch_uid, object_type, object_uid):
            raise StorageError("writing object does not belong to branch story")
        table, key = (("writing_chapters", "chapter_uid") if object_type == "chapter"
                      else ("writing_scenes", "scene_uid"))
        rows = self.db.query("SELECT * FROM %s WHERE %s=?" % (table, key), (object_uid,))
        if not rows:
            raise StorageError("writing target not found")
        state = self.db.query("SELECT * FROM writing_object_state WHERE branch_uid=? AND object_type=? "
                              "AND object_uid=? AND lifecycle_state='active'",
                              (branch_uid, object_type, object_uid))
        result = {"object": dict(rows[0]), "state": dict(state[0]) if state else None,
                  "notes": [], "beats": []}
        if object_type == "scene":
            result["notes"] = [dict(x) for x in self.db.query(
                "SELECT * FROM writing_scene_notes WHERE branch_uid=? AND scene_uid=? "
                "AND lifecycle_state='active' ORDER BY order_index,note_uid", (branch_uid, object_uid))]
            result["beats"] = [dict(x) for x in self.db.query(
                "SELECT * FROM writing_scene_beats WHERE branch_uid=? AND scene_uid=? "
                "AND lifecycle_state='active' ORDER BY beat_order,beat_uid", (branch_uid, object_uid))]
        return result

    def save_writing_outline(self, branch_uid, object_type, object_uid, outline_text, expected_version):
        if object_type not in ("chapter", "scene") or not isinstance(outline_text, str):
            raise StorageError("valid chapter/scene and outline text are required")
        if not self._writing_object_belongs(branch_uid, object_type, object_uid):
            raise StorageError("writing object does not belong to branch story")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            self.db.exec("INSERT INTO writing_object_state "
                         "(branch_uid,object_type,object_uid,status,outline_text,metadata,updated_at) "
                         "VALUES (?,?,?,'drafting',?,'{}',?) ON CONFLICT(branch_uid,object_type,object_uid) "
                         "DO UPDATE SET outline_text=excluded.outline_text,updated_at=excluded.updated_at",
                         (branch_uid, object_type, object_uid, outline_text, now_ts()))
            result = self.get_writing_target(branch_uid, object_type, object_uid)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def save_writing_target_count(self, branch_uid, object_type, object_uid, targets, expected_version):
        """Persist optional word/character targets in existing object-state metadata.

        Values live in ``writing_object_state.metadata`` (no schema migration),
        so branch forks copy them with the rest of the row. ``None`` clears a
        target; keys outside the allowlist are rejected.
        """
        allowed = {"target_word_count", "target_char_count"}
        if object_type not in ("chapter", "scene") or not isinstance(targets, dict) \
                or not targets or set(targets) - allowed:
            raise StorageError("valid chapter/scene and target counts are required")
        for key, value in targets.items():
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1000000:
                raise StorageError(key + " must be a positive integer or null")
        if not self._writing_object_belongs(branch_uid, object_type, object_uid):
            raise StorageError("writing object does not belong to branch story")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query(
                "SELECT metadata FROM writing_object_state WHERE branch_uid=? AND object_type=? "
                "AND object_uid=? AND lifecycle_state='active'",
                (branch_uid, object_type, object_uid))
            metadata = {}
            if rows:
                try:
                    metadata = json.loads(rows[0]["metadata"] or "{}")
                except (TypeError, ValueError):
                    metadata = {}
            if not isinstance(metadata, dict):
                metadata = {}
            for key, value in targets.items():
                if value is None:
                    metadata.pop(key, None)
                else:
                    metadata[key] = value
            self.db.exec(
                "INSERT INTO writing_object_state "
                "(branch_uid,object_type,object_uid,status,outline_text,metadata,updated_at) "
                "VALUES (?,?,?,'drafting','',?,?) "
                "ON CONFLICT(branch_uid,object_type,object_uid) DO UPDATE SET "
                "metadata=excluded.metadata,updated_at=excluded.updated_at",
                (branch_uid, object_type, object_uid, json.dumps(metadata, ensure_ascii=False), now_ts()))
            self.db.exec("UPDATE branches SET state_version=state_version+1 "
                         "WHERE branch_uid=? AND state_version=?",
                         (branch_uid, expected_version))
            if self.get_state_version(branch_uid) != expected_version + 1:
                raise VersionConflict("branch state changed while saving target count")
            result = self.get_writing_target(branch_uid, object_type, object_uid)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def update_writing_metadata(self, branch_uid, object_type, object_uid, fields, expected_version):
        allowed = ({"title", "pov_uid", "story_time_start", "story_time_end"}
                   if object_type == "chapter" else
                   {"title", "pov_uid", "location_uid", "story_time_anchor"})
        if object_type not in ("chapter", "scene") or not isinstance(fields, dict):
            raise StorageError("invalid writing metadata update")
        changes = {k: v for k, v in fields.items() if k in allowed}
        if not changes or any(v is not None and not isinstance(v, str) for v in changes.values()):
            raise StorageError("no valid metadata fields supplied")
        if "title" in changes and (not changes["title"] or not changes["title"].strip()):
            raise StorageError("title must not be empty")
        if not self._writing_object_belongs(branch_uid, object_type, object_uid):
            raise StorageError("writing object does not belong to branch story")
        table, key = (("writing_chapters", "chapter_uid") if object_type == "chapter"
                      else ("writing_scenes", "scene_uid"))
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            assignments = ",".join(k + "=?" for k in changes)
            values = [v.strip() if isinstance(v, str) else None for v in changes.values()]
            values.extend([now_ts(), object_uid])
            self.db.exec("UPDATE %s SET %s,updated_at=? WHERE %s=?" % (table, assignments, key), tuple(values))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid, expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed while saving metadata")
            result = self.get_writing_target(branch_uid, object_type, object_uid)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def add_scene_note(self, branch_uid, scene_uid, note_type, content, expected_version):
        if not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("scene does not belong to branch story")
        if not isinstance(content, str) or not content.strip():
            raise StorageError("note content must not be empty")
        note_type = note_type.strip() if isinstance(note_type, str) else "general"
        if not note_type:
            note_type = "general"
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            order = self.db.query("SELECT COALESCE(MAX(order_index),-1)+1 AS n FROM writing_scene_notes "
                                  "WHERE branch_uid=? AND scene_uid=? AND lifecycle_state='active'",
                                  (branch_uid, scene_uid))[0]["n"]
            uid = "wnote-" + uuid.uuid4().hex
            now = now_ts()
            self.db.exec("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?, 'active',?,?)",
                         (uid, branch_uid, scene_uid, note_type, content.strip(), order, now, now))
            result = dict(self.db.query("SELECT * FROM writing_scene_notes WHERE note_uid=?", (uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def add_scene_beat(self, branch_uid, scene_uid, beat_type, content, expected_version,
                       is_optional=True):
        if not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("scene does not belong to branch story")
        if not isinstance(content, str) or not content.strip():
            raise StorageError("beat content must not be empty")
        beat_type = beat_type.strip() if isinstance(beat_type, str) else "custom"
        if not beat_type:
            beat_type = "custom"
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            order = self.db.query("SELECT COALESCE(MAX(beat_order),-1)+1 AS n FROM writing_scene_beats "
                                  "WHERE branch_uid=? AND scene_uid=? AND lifecycle_state='active'",
                                  (branch_uid, scene_uid))[0]["n"]
            uid = "wbeat-" + uuid.uuid4().hex
            now = now_ts()
            self.db.exec("INSERT INTO writing_scene_beats VALUES(?,?,?,?,?,?,?,'planned','active',?,?)",
                         (uid, branch_uid, scene_uid, order, beat_type, content.strip(),
                          1 if is_optional else 0, now, now))
            result = dict(self.db.query("SELECT * FROM writing_scene_beats WHERE beat_uid=?", (uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def archive_scene_item(self, branch_uid, scene_uid, item_type, item_uid, expected_version):
        if item_type not in ("note", "beat") or not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("invalid scene item")
        table, key = (("writing_scene_notes", "note_uid") if item_type == "note"
                      else ("writing_scene_beats", "beat_uid"))
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            changed = self.db.exec("UPDATE %s SET lifecycle_state='tombstoned',updated_at=? "
                                   "WHERE %s=? AND branch_uid=? AND scene_uid=? AND lifecycle_state='active'"
                                   % (table, key), (now_ts(), item_uid, branch_uid, scene_uid)).rowcount
            if changed != 1:
                raise StorageError("active scene item not found")
            self.db.commit()
            return {"archived": True, "item_uid": item_uid, "item_type": item_type}
        except Exception:
            self.db.rollback()
            raise

    def audit_writing_target(self, branch_uid, object_type, object_uid):
        """Check structural integrity and deterministic continuity signals without changing data."""
        from datetime import datetime
        details = self.get_writing_target(branch_uid, object_type, object_uid)
        obj, state = details["object"], details["state"] or {}
        findings = []

        def add(severity, code, message, evidence=None):
            item = {"severity": severity, "code": code, "message": message}
            if evidence is not None:
                item["evidence"] = evidence
            findings.append(item)

        def parse_time(value):
            if not isinstance(value, str) or not value.strip():
                return None
            raw = value.strip().replace("Z", "+00:00")
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                return None

        if not str(obj.get("title") or "").strip():
            add("error", "missing_title", "Writing target has no title.")
        if not str(state.get("outline_text") or "").strip():
            add("suggestion", "missing_outline", "No author outline or intent is recorded.")
        if not obj.get("pov_uid"):
            add("suggestion", "missing_pov", "POV character is not assigned.")

        if state.get("metadata"):
            try:
                metadata = json.loads(state["metadata"])
                if not isinstance(metadata, dict):
                    raise ValueError("metadata must be an object")
            except (TypeError, ValueError):
                add("error", "invalid_state_metadata", "Writing state metadata is not a valid JSON object.")

        if object_type == "scene":
            if not obj.get("story_time_anchor"):
                add("suggestion", "missing_story_time", "Scene has no story-time anchor.")
            elif parse_time(obj.get("story_time_anchor")) is None:
                add("info", "unparsed_story_time", "Story-time anchor is not ISO-8601; automatic ordering was skipped.",
                    {"value": obj.get("story_time_anchor")})
            if not obj.get("location_uid"):
                add("info", "missing_location", "Scene has no structured location reference.")
            if not details["notes"]:
                add("info", "no_scene_notes", "No author notes are attached to this scene.")
            if not details["beats"]:
                add("suggestion", "no_scene_beats", "No scene beats are defined.")
            table, key = "writing_scene_drafts", "scene_uid"
            parent_rows = self.db.query(
                "SELECT c.chapter_uid,c.pov_uid AS chapter_pov,c.story_time_start,c.story_time_end "
                "FROM writing_chapters c JOIN writing_scenes s ON s.chapter_uid=c.chapter_uid WHERE s.scene_uid=?",
                (object_uid,))
            if parent_rows:
                parent = dict(parent_rows[0])
                siblings = [dict(x) for x in self.db.query(
                    "SELECT scene_uid,scene_number,order_index,story_time_anchor,pov_uid FROM writing_scenes "
                    "WHERE chapter_uid=? ORDER BY order_index,scene_uid", (parent["chapter_uid"],))]
                numbers = [int(x["scene_number"]) for x in siblings]
                if numbers != list(range(1, len(numbers) + 1)):
                    add("warning", "scene_number_gap", "Scene numbering contains gaps or is not ordered consecutively.",
                        {"scene_numbers": numbers})
                if parent.get("chapter_pov") and obj.get("pov_uid") and parent["chapter_pov"] != obj["pov_uid"]:
                    add("info", "scene_chapter_pov_override", "Scene POV differs from the chapter POV; verify this is intentional.",
                        {"chapter_pov_uid": parent["chapter_pov"], "scene_pov_uid": obj["pov_uid"]})
                current_index = next((i for i, x in enumerate(siblings) if x["scene_uid"] == object_uid), None)
                current_time = parse_time(obj.get("story_time_anchor"))
                if current_index is not None and current_time is not None:
                    for neighbour_index in (current_index - 1, current_index + 1):
                        if 0 <= neighbour_index < len(siblings):
                            neighbour = siblings[neighbour_index]
                            neighbour_time = parse_time(neighbour.get("story_time_anchor"))
                            if neighbour_time is not None:
                                try:
                                    reversed_order = (neighbour_index < current_index and neighbour_time > current_time) or (
                                        neighbour_index > current_index and neighbour_time < current_time)
                                except TypeError:
                                    reversed_order = False
                                if reversed_order:
                                    add("warning", "scene_time_order_conflict",
                                        "Scene story-time anchor conflicts with the adjacent scene order.",
                                        {"scene_uid": object_uid, "neighbour_scene_uid": neighbour["scene_uid"],
                                         "scene_time": obj.get("story_time_anchor"),
                                         "neighbour_time": neighbour.get("story_time_anchor")})
        else:
            table, key = "writing_chapter_drafts", "chapter_uid"
            chapter_times = [parse_time(obj.get("story_time_start")), parse_time(obj.get("story_time_end"))]
            if obj.get("story_time_start") and chapter_times[0] is None:
                add("info", "unparsed_chapter_start", "Chapter start time is not ISO-8601; ordering checks may be incomplete.")
            if obj.get("story_time_end") and chapter_times[1] is None:
                add("info", "unparsed_chapter_end", "Chapter end time is not ISO-8601; ordering checks may be incomplete.")
            if all(chapter_times):
                try:
                    if chapter_times[0] > chapter_times[1]:
                        add("warning", "chapter_time_range_reversed", "Chapter start time is later than its end time.")
                except TypeError:
                    add("info", "mixed_timezone_awareness", "Chapter time range mixes timezone-aware and naive values.")
            scenes = [dict(x) for x in self.db.query(
                "SELECT scene_uid,scene_number,order_index,story_time_anchor FROM writing_scenes "
                "WHERE chapter_uid=? ORDER BY order_index,scene_uid", (object_uid,))]
            numbers = [int(x["scene_number"]) for x in scenes]
            if numbers != list(range(1, len(numbers) + 1)):
                add("warning", "scene_number_gap", "Scene numbering contains gaps or is not ordered consecutively.",
                    {"scene_numbers": numbers})
            previous = None
            for scene in scenes:
                parsed = parse_time(scene.get("story_time_anchor"))
                if parsed is None:
                    continue
                if previous is not None:
                    try:
                        if parsed < previous[1]:
                            add("warning", "chapter_scene_time_order_conflict",
                                "Scene time anchors move backwards relative to scene order.",
                                {"previous_scene_uid": previous[0], "scene_uid": scene["scene_uid"]})
                    except TypeError:
                        add("info", "mixed_scene_timezones",
                            "Scene time anchors use incompatible timezone awareness; comparison was skipped.")
                        break
                previous = (scene["scene_uid"], parsed)

        drafts = [dict(x) for x in self.db.query(
            "SELECT draft_uid,content,content_hash,status,version_no,parent_draft_uid,created_at "
            "FROM %s WHERE branch_uid=? AND %s=? ORDER BY version_no,draft_uid" % (table, key),
            (branch_uid, object_uid))]
        draft_by_uid = {x["draft_uid"]: x for x in drafts}
        for index, draft in enumerate(drafts, 1):
            actual = hashlib.sha256(draft["content"].encode("utf-8")).hexdigest()
            if actual != draft["content_hash"]:
                add("error", "candidate_hash_mismatch",
                    "Candidate %s failed its content hash check." % draft["draft_uid"],
                    {"draft_uid": draft["draft_uid"], "stored_hash": draft["content_hash"],
                     "actual_hash": actual})
            if int(draft["version_no"]) != index:
                add("error", "candidate_version_sequence_gap", "Candidate version sequence is not contiguous.",
                    {"draft_uid": draft["draft_uid"], "version_no": draft["version_no"]})
            parent_uid = draft.get("parent_draft_uid")
            if parent_uid:
                parent_draft = draft_by_uid.get(parent_uid)
                if not parent_draft:
                    add("error", "candidate_parent_missing", "Candidate parent is missing from this branch and target.",
                        {"draft_uid": draft["draft_uid"], "parent_draft_uid": parent_uid})
                elif int(parent_draft["version_no"]) >= int(draft["version_no"]):
                    add("error", "candidate_parent_order_invalid", "Candidate parent must be an earlier version.",
                        {"draft_uid": draft["draft_uid"], "parent_draft_uid": parent_uid})
        accepted = [x for x in drafts if x["status"] == "accepted"]
        accepted_uid = state.get("accepted_draft_uid")
        if accepted_uid and not any(x["draft_uid"] == accepted_uid and x["status"] == "accepted" for x in drafts):
            add("error", "accepted_pointer_invalid", "Accepted Candidate pointer does not resolve to an accepted version.",
                {"accepted_draft_uid": accepted_uid})
        if len(accepted) > 1:
            add("error", "multiple_accepted_candidates", "More than one Candidate is marked accepted for this target.",
                {"draft_uids": [x["draft_uid"] for x in accepted]})
        if accepted and not accepted_uid:
            add("error", "accepted_pointer_missing", "An accepted Candidate exists but the target has no accepted pointer.")
        if not drafts:
            add("info", "no_candidates", "No Candidate versions exist yet.")

        # Only explicit author-declared continuity metadata is reviewed here.
        # This is not prose-level semantic analysis and never mutates story data.
        if object_type == "scene":
            review = self.review_declared_continuity(branch_uid, object_uid)
            findings.extend(review["findings"])

        counts = {severity: sum(1 for item in findings if item["severity"] == severity)
                  for severity in ("error", "warning", "suggestion", "info")}
        return {"target_type": object_type, "target_uid": object_uid,
                "finding_count": len(findings), "counts": counts, "findings": findings,
                "scope": "deterministic_integrity_plus_author_declared_continuity",
                "semantic_continuity_checked": False,
                "declared_continuity_reviewed": object_type == "scene",
                "checks": ["target_ownership", "metadata_json", "candidate_hashes",
                           "candidate_parent_chain", "accepted_pointer", "scene_numbering",
                           "parseable_story_time_order", "pov_and_location_metadata",
                           "author_declared_knowledge_event_dependencies",
                           "author_declared_arrivals_departures"]}
