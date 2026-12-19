"""ContextMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class ContextMixin:
    @staticmethod
    def _ledger_fact_key(rec):
        """Stable ``type:id:field`` key for one ledger row (pinned-facts match)."""
        parts = str(rec.get("idempotency_key") or "").split("|")
        entity = parts[1] if len(parts) > 1 else ""
        return "%s:%s" % (entity, rec.get("field_path") or "")

    def _pinned_fact_keys(self, branch_uid):
        resolve = getattr(self, "resolve_pinned_facts", None)
        if resolve is None:
            return set()
        try:
            return set(resolve(branch_uid) or [])
        except Exception:
            return set()

    def build_context(self, branch_uid, pov_char, participants, budget=2650, tokenizer=None):
        """Build an ACL-aware L1-L5 context pack without dumping the full branch history."""
        if branch_uid is None:
            return {"blocks": [], "fail_closed": True, "dropped": [], "est_tokens": 0,
                    "layers": {}, "sources": []}

        participants = list(participants or [])
        allowed_actors = set(str(x) for x in participants if x)
        if pov_char:
            allowed_actors.add(str(pov_char))
        blocks, dropped, sources = [], [], []

        def add_block(block, layer, priority, source_id):
            block["_layer"] = layer
            block["_layer_priority"] = priority
            block["_source_id"] = source_id
            block["_kv_order"] = _kv_order_for(block)
            blocks.append(block)

        # L1 — current working scene. It is the highest-priority context item.
        scene_rows = self.db.query(
            "SELECT * FROM scene_state WHERE branch_uid=? AND lifecycle_state='active'",
            (branch_uid,))
        scene = dict(scene_rows[0]) if scene_rows else None
        if scene:
            scene_block = {"rec_type": "scene", "field_path": "scene", "branch_uid": branch_uid,
                           "scope": "mutable", "assertion_status": "active",
                           "now_value": scene.get("payload") or json.dumps(scene, ensure_ascii=False)}
            add_block(scene_block, "L1", 1000, scene.get("scene_uid"))

        if scene and scene.get("present"):
            allowed_actors.update(parse_known(scene["present"]))

        # L2 — append-only event history. Prefer recent events; off-screen events
        # without an information channel are not injected into a limited POV.
        event_rows = self.db.query(
            "SELECT * FROM events WHERE branch_uid=? AND lifecycle_state='active' "
            "ORDER BY seq DESC LIMIT 40", (branch_uid,))
        selected_events = []
        for row in event_rows:
            ev = dict(row)
            actors = set(parse_known(ev.get("actors")))
            visible_actor = bool(actors.intersection(allowed_actors))
            if self.acl.pov_mode != "omniscient" and not visible_actor:
                # The event log is world history, not automatic character knowledge.
                # Only inject events involving the active POV/participants; off-screen
                # information becomes available through an ACL-approved L4 record.
                dropped.append((ev["event_uid"], "pov_filtered"))
                continue
            selected_events.append(ev)
        for ev in reversed(selected_events):
            block = {"rec_type": "event", "field_path": "E%d" % ev["seq"],
                     "branch_uid": branch_uid, "scope": "immutable", "assertion_status": "active",
                     "now_value": json.dumps(ev, ensure_ascii=False),
                     "_event_priority": PRIORITY_RANK.get(ev.get("priority"), 0)}
            add_block(block, "L2", 700 + block["_event_priority"], ev["event_uid"])

        # L3 — INIT cards, selected by current POV/participants/scene location.
        card_rows = self.db.query(
            "SELECT * FROM init_cards WHERE branch_uid=? AND lifecycle_state='active' "
            "ORDER BY card_type, entity_id", (branch_uid,))
        scene_terms = set()
        if scene:
            scene_terms.update(x.casefold() for x in (scene.get("location"), scene.get("region")) if x)
        relevant = set(allowed_actors)
        for row in card_rows:
            card = dict(row)
            try:
                fields = json.loads(card["payload"])
            except (ValueError, TypeError):
                dropped.append((card["card_uid"], "invalid_payload"))
                continue
            identity_values = {str(card.get("entity_id") or "")}
            for key in ("id", "identity"):
                if fields.get(key):
                    identity_values.add(str(fields[key]))
            matched = bool(identity_values.intersection(relevant))
            if card["card_type"] == "location" and any(
                value.casefold() in scene_terms for value in identity_values if value):
                matched = True
            if self.acl.pov_mode == "omniscient" and not relevant:
                matched = True
            if not matched:
                dropped.append((card["card_uid"], "not_relevant"))
                continue
            # A non-POV character's private knowledge is not a narrator shortcut.
            if self.acl.pov_mode != "omniscient" and card["card_type"] == "character":
                owns_card = bool(identity_values.intersection({str(pov_char)} if pov_char else set()))
                if not owns_card:
                    fields.pop("knowledge", None)
                    for key in list(fields):
                        if re.search(r"secret|private|hidden", key, re.I):
                            fields.pop(key, None)
            block = {"rec_type": "init", "field_path": "%s:%s" % (card["card_type"], card["entity_id"]),
                     "branch_uid": branch_uid, "scope": "immutable", "assertion_status": "active",
                     "now_value": json.dumps(fields, ensure_ascii=False)}
            add_block(block, "L3", 820, card["card_uid"])

        # L3/L4 — canon state and knowledge records. Knowledge ACL is applied
        # before a record can enter the context pack.
        ledger_rows = self.db.query(
            "SELECT * FROM ledger WHERE branch_uid=? AND lifecycle_state='active'",
            (branch_uid,))
        hidden_knowledge = False
        pinned_keys = self._pinned_fact_keys(branch_uid)
        for row in ledger_rows:
            rec = dict(row)
            is_knowledge = rec["rec_type"] in ("secret", "knowledge", "clue")
            if not self.acl.can_inject({"rec_type": rec["rec_type"], "known_by": rec["known_by"]},
                                       pov_char, participants)[0]:
                dropped.append((rec["record_uid"], "pov_filtered"))
                if is_knowledge:
                    hidden_knowledge = True
                continue
            if not self.acl.can_narrate({"rec_type": rec["rec_type"], "known_by": rec["known_by"]}, pov_char):
                dropped.append((rec["record_uid"], "pov_filtered"))
                if is_knowledge:
                    hidden_knowledge = True
                continue
            layer = "L4" if is_knowledge else "L3"
            pinned = self._ledger_fact_key(rec) in pinned_keys
            priority = 940 if is_knowledge else (780 if rec["rec_type"] in NEVER_DROP else 740)
            if pinned:
                # Author-pinned fact: never budget-dropped (ACL above still
                # applies — pinning never leaks a fact the POV may not know).
                priority = max(priority, 900)
            if rec.get("scope") == "transient":
                priority -= 350
            rec["_pinned"] = pinned
            rec["_layer"] = layer
            rec["_layer_priority"] = priority
            rec["_source_id"] = rec["record_uid"]
            rec["_kv_order"] = _kv_order_for(rec)
            blocks.append(rec)

        # L5 — summaries are lower precedence than events/canon. They do not
        # enter a limited-POV pack when hidden knowledge exists: the summary
        # grammar has no per-fact known_by metadata, so safe redaction is impossible.
        if hidden_knowledge and self.acl.pov_mode != "omniscient":
            for row in self.db.query(
                "SELECT summary_uid FROM summaries WHERE branch_uid=? AND lifecycle_state='active'",
                (branch_uid,)):
                dropped.append((row["summary_uid"], "pov_filtered_summary"))
        else:
            summary_rows = self.db.query(
                "SELECT * FROM summaries WHERE branch_uid=? AND lifecycle_state='active' "
                "ORDER BY last_event_id DESC, kind", (branch_uid,))
            seen_kinds = set()
            chapter_count = 0
            for row in summary_rows:
                summary = dict(row)
                kind = summary["kind"]
                if kind in seen_kinds:
                    if kind != "chapter" or chapter_count >= 3:
                        continue
                if kind == "chapter":
                    chapter_count += 1
                    if chapter_count > 3:
                        continue
                else:
                    seen_kinds.add(kind)
                block = {"rec_type": "summary", "field_path": kind,
                         "branch_uid": branch_uid, "scope": "immutable", "assertion_status": "active",
                         "now_value": summary["content"],
                         "_last_event_id": summary["last_event_id"]}
                add_block(block, "L5", 180, summary["summary_uid"])

        # L6 — SillyTavern World Info (Phase 6 slice 5). External exchange
        # layer BELOW Canon: it never overrides ledger facts, it only adds
        # authored reference context. Activation mirrors ST semantics that
        # NovelForge actually interprets: `disable` skips the entry,
        # `constant` entries always inject, keyword entries match against the
        # scan text (recent events + current scene payload), and the global /
        # per-entry `scanDepth` limits how many recent scan messages are
        # considered. `selective` + `selectiveLogic` gate secondary keys
        # (AND_ANY=0, NOT_ALL=1, NOT_ANY=2, AND_ALL=3); probability/sticky/
        # cooldown/delay/recursion are preserved on round-trip but not
        # interpreted here. Lowest layer priority (120) so budget pressure
        # drops World Info before summaries (L5=180) and Canon.
        world_info = None
        resolve_wi = getattr(self, "resolve_world_info", None)
        if resolve_wi is not None:
            try:
                world_info = resolve_wi(branch_uid)
            except Exception:
                world_info = None
        if world_info:
            scan_texts = []
            if scene and scene.get("payload"):
                scan_texts.append(str(scene["payload"]))
            for ev in reversed(selected_events[-10:]):
                scan_texts.append(json.dumps(ev, ensure_ascii=False))

            def _fold(text):
                return text.casefold()

            def _match(key, entry):
                if not isinstance(key, str) or not key.strip():
                    return False
                needle = _fold(key.strip())
                window = entry.get("scanDepth")
                if isinstance(window, bool) or not isinstance(window, int):
                    window = world_info.get("scanDepth")
                if isinstance(window, bool) or not isinstance(window, int):
                    window = 4
                window = max(0, min(window, 100))
                messages = scan_texts[-window:] if window else []
                for message in messages:
                    haystack = _fold(message)
                    if entry.get("caseSensitive"):
                        if key.strip() in message:
                            return True
                    elif needle in haystack:
                        return True
                return False

            def _matches(entry):
                primary = entry.get("key") or []
                if not primary:
                    return False
                primary_hit = any(_match(k, entry) for k in primary)
                if not entry.get("selective"):
                    return primary_hit
                secondary = entry.get("keysecondary") or []
                if not secondary:
                    return primary_hit
                logic = entry.get("selectiveLogic")
                if isinstance(logic, bool) or not isinstance(logic, int):
                    logic = 0
                hits = [_match(k, entry) for k in secondary]
                if logic == 3:  # AND_ALL
                    secondary_ok = all(hits)
                elif logic == 1:  # NOT_ALL
                    secondary_ok = not all(hits)
                elif logic == 2:  # NOT_ANY
                    secondary_ok = not any(hits)
                else:  # AND_ANY
                    secondary_ok = any(hits)
                return primary_hit and secondary_ok

            for entry in sorted(world_info.get("entries") or [],
                                key=lambda e: e.get("order", 100) if isinstance(e.get("order"), int) else 100):
                if not isinstance(entry, dict) or entry.get("disable"):
                    continue
                content = entry.get("content")
                if not isinstance(content, str) or not content.strip():
                    continue
                if not entry.get("constant") and not _matches(entry):
                    continue
                uid = entry.get("uid")
                block = {"rec_type": "world_info",
                         "field_path": "world_info:%s" % (uid if uid is not None else "?"),
                         "branch_uid": branch_uid, "scope": "immutable",
                         "assertion_status": "active",
                         "now_value": content.strip()}
                add_block(block, "L6", 120, "world_info:%s" % uid)

        def rank(rec):
            return (rec.get("_layer_priority", 0),
                    rec.get("_event_priority", 0),
                    rec.get("record_version", 0))

        blocks.sort(key=rank, reverse=True)
        kept, used = [], 0
        for rec in blocks:
            cost = self._token_cost(rec, tokenizer)
            layer = rec.get("_layer")
            rec_type = rec.get("rec_type")
            if layer == "L1" or rec_type in NEVER_DROP or rec.get("_pinned"):
                kept.append(rec)
                used += cost
            elif used + cost <= budget:
                kept.append(rec)
                used += cost
            else:
                dropped.append((rec.get("_source_id") or rec.get("record_uid") or rec.get("field_path"),
                                "budget_dropped"))

        layer_counts = {}
        # KV-cache deterministic serialization: static canon/lore first,
        # dynamic/current-scene last, so the provider KV-cache prefix is stable.
        kept.sort(key=lambda x: x.get("_kv_order", 999))
        for rec in kept:
            layer = rec.get("_layer", "unknown")
            layer_counts[layer] = layer_counts.get(layer, 0) + 1
            sources.append({"layer": layer, "source_id": rec.get("_source_id") or rec.get("record_uid")})
        return {"blocks": kept, "fail_closed": False, "dropped": dropped,
                "est_tokens": used, "layers": layer_counts, "sources": sources}

    def _token_cost(self, rec, tokenizer):
        payload = json.dumps({k: rec.get(k) for k in ("rec_type","field_path","was_value","now_value","cause")}, ensure_ascii=False)
        if tokenizer is not None:
            return len(tokenizer.encode(payload))
        return len(payload) // 4


    # ---------- Writing Context Builder (P1.7-D / Adapter 0.1.10) ----------
    def build_writing_context(self, branch_uid, pov_char=None, participants=None,
                              object_type=None, object_uid=None, budget=6000, tokenizer=None,
                              mode="novel", task="draft", selected_draft_uid=None,
                              include_notes=True, include_beats=False, scene_window=1,
                              search_query=None, search_limit=5, search_lang=None):
        """Build a bounded manuscript-aware Context Pack; RP remains chapter-context-free."""
        if not isinstance(budget, int) or budget < 1:
            raise StorageError("writing context budget must be a positive integer")
        if mode not in ("novel", "co_writer", "universal", "rp"):
            raise StorageError("unknown writing mode")
        if not isinstance(scene_window, int) or scene_window < 0 or scene_window > 3:
            raise StorageError("scene_window must be an integer from 0 to 3")
        base_budget = budget if mode == "rp" else max(budget + 12000, budget * 3)
        base = self.build_context(branch_uid, pov_char, participants, budget=base_budget, tokenizer=tokenizer)
        if mode == "rp":
            return {**base, "mode": mode, "writing": None, "writing_context": False,
                    "sources": list(base.get("sources", [])),
                    "source_map": [{"source_id": x.get("source_id"), "layer": x.get("layer"),
                                    "reason": {"L1":"active_runtime_scene_state",
                                               "L2":"recent_pov_relevant_event",
                                               "L3":"pov_relevant_canon_or_init",
                                               "L4":"knowledge_acl_approved",
                                               "L5":"recent_summary"}.get(x.get("layer"), "existing_narrative_context"),
                                    "token_cost": None}
                                   for x in base.get("sources", [])]}
        if object_type not in ("scene", "chapter", "freeform") or not object_uid:
            return {"blocks": [], "fail_closed": True, "reason": "writing target is required",
                    "dropped": [], "est_tokens": 0, "layers": {}, "sources": [],
                    "source_map": [], "mode": mode, "writing_context": True}
        if object_type == "freeform":
            belongs = self.db.query(
                "SELECT 1 FROM writing_freeform_documents d JOIN branches b ON b.story_uid=d.story_uid "
                "JOIN writing_freeform_state s ON s.branch_uid=b.branch_uid AND s.document_uid=d.document_uid "
                "WHERE b.branch_uid=? AND d.document_uid=?", (branch_uid, object_uid))
        else:
            belongs = self._writing_object_belongs(branch_uid, object_type, object_uid)
        if not belongs:
            return {"blocks": [], "fail_closed": True, "reason": "writing target does not belong to branch story",
                    "dropped": [], "est_tokens": 0, "layers": {}, "sources": [],
                    "source_map": [], "mode": mode, "writing_context": True}

        target = None
        chapter = None
        scene = None
        if object_type == "freeform":
            rows = self.db.query(
                "SELECT d.document_uid,d.title,s.status,s.accepted_draft_uid "
                "FROM writing_freeform_documents d JOIN branches b ON b.story_uid=d.story_uid "
                "JOIN writing_freeform_state s ON s.branch_uid=b.branch_uid AND s.document_uid=d.document_uid "
                "WHERE b.branch_uid=? AND d.document_uid=?", (branch_uid, object_uid))
            if rows:
                target = dict(rows[0])
        elif object_type == "scene":
            rows = self.db.query(
                "SELECT s.*,c.chapter_uid,c.title AS chapter_title,c.chapter_number,c.book_uid "
                "FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                "WHERE s.scene_uid=?", (object_uid,))
            if rows:
                scene = dict(rows[0])
                chapter = {"chapter_uid": scene["chapter_uid"], "title": scene["chapter_title"],
                           "chapter_number": scene["chapter_number"], "book_uid": scene["book_uid"]}
                target = scene
        else:
            rows = self.db.query(
                "SELECT c.*,b.title AS book_title,b.project_uid FROM writing_chapters c "
                "JOIN writing_books b ON b.book_uid=c.book_uid WHERE c.chapter_uid=?", (object_uid,))
            if rows:
                chapter = dict(rows[0])
                target = chapter
        if not target:
            return {"blocks": [], "fail_closed": True, "reason": "writing target not found",
                    "dropped": [], "est_tokens": 0, "layers": {}, "sources": [],
                    "source_map": [], "mode": mode, "writing_context": True}

        if object_type == "freeform":
            state = target
        else:
            state_rows = self.db.query(
                "SELECT * FROM writing_object_state WHERE branch_uid=? AND object_type=? AND object_uid=? "
                "AND lifecycle_state='active'", (branch_uid, object_type, object_uid))
            state = dict(state_rows[0]) if state_rows else None

        blocks = []
        dropped = list(base.get("dropped", []))
        source_map = []
        def add_writing_block(rec_type, field_path, value, layer, priority, source_id, reason, required=False):
            block = {"rec_type": rec_type, "field_path": field_path, "branch_uid": branch_uid,
                     "scope": "mutable", "assertion_status": "active",
                     "now_value": value, "_layer": layer, "_layer_priority": priority,
                     "_source_id": source_id, "_selection_reason": reason,
                     "_required": bool(required)}
            block["_kv_order"] = _kv_order_for(block)
            blocks.append(block)

        add_writing_block("writing_target", object_type, json.dumps({
            "uid": object_uid, "title": target.get("title"), "status": target.get("status"),
            "branch_status": state.get("status") if state else target.get("status"),
            "accepted_draft_uid": state.get("accepted_draft_uid") if state else None,
            "pov_uid": target.get("pov_uid") if object_type == "scene" else None,
            "location_uid": target.get("location_uid") if object_type == "scene" else None,
            "story_time_anchor": target.get("story_time_anchor") if object_type == "scene" else None,
            "chapter_uid": chapter.get("chapter_uid") if chapter else None,
            "chapter_title": chapter.get("title") if chapter else None
        }, ensure_ascii=False, sort_keys=True), "W0", 980, object_uid, "current_manuscript_target", True)

        if state and state.get("outline_text","").strip():
            add_writing_block("writing_outline", object_type+"_outline", state["outline_text"],
                              "W1", 930, object_uid+":outline", "target_outline")

        if object_type == "scene" and chapter:
            chapter_state = self.db.query(
                "SELECT outline_text FROM writing_object_state WHERE branch_uid=? AND object_type='chapter' "
                "AND object_uid=? AND lifecycle_state='active'", (branch_uid, chapter["chapter_uid"]))
            if chapter_state and chapter_state[0]["outline_text"].strip():
                add_writing_block("writing_outline", "chapter_outline", chapter_state[0]["outline_text"],
                                  "W1", 950, chapter["chapter_uid"]+":outline", "parent_chapter_outline")

            if include_notes:
                note_rows = self.db.query(
                    "SELECT * FROM writing_scene_notes WHERE branch_uid=? AND scene_uid=? "
                    "AND lifecycle_state='active' ORDER BY order_index,note_uid",
                    (branch_uid, object_uid))
                for row in note_rows:
                    add_writing_block("writing_note", row["note_type"], row["content"], "W2", 850,
                                      row["note_uid"], "active_note_for_target_scene")

            if include_beats:
                beat_rows = self.db.query(
                    "SELECT * FROM writing_scene_beats WHERE branch_uid=? AND scene_uid=? "
                    "AND lifecycle_state='active' AND status<>'skipped' ORDER BY beat_order,beat_uid",
                    (branch_uid, object_uid))
                for row in beat_rows:
                    add_writing_block("writing_beat", row["beat_type"], json.dumps({
                        "order": row["beat_order"], "content": row["content"],
                        "optional": bool(row["is_optional"]), "status": row["status"]
                    }, ensure_ascii=False, sort_keys=True), "W3", 700, row["beat_uid"],
                    "optional_scene_beat_requested")

            window = max(0, min(int(scene_window), 3))
            siblings = self.db.query(
                "SELECT s.scene_uid,s.scene_number,s.order_index,s.title,s.status,"
                "COALESCE(ws.status,s.status) AS branch_status,s.pov_uid,s.location_uid,s.story_time_anchor "
                "FROM writing_scenes s LEFT JOIN writing_object_state ws ON ws.branch_uid=? "
                "AND ws.object_type='scene' AND ws.object_uid=s.scene_uid AND ws.lifecycle_state='active' "
                # Phase 7 slice 5: merged-away scenes are not visible neighbors.
                "WHERE s.chapter_uid=? AND NOT EXISTS (SELECT 1 FROM writing_object_state ts "
                "WHERE ts.branch_uid=? AND ts.object_type='scene' AND ts.object_uid=s.scene_uid "
                "AND ts.lifecycle_state='tombstoned') "
                "ORDER BY s.order_index,s.scene_uid",
                (branch_uid,chapter["chapter_uid"],branch_uid))
            index = next((i for i,row in enumerate(siblings) if row["scene_uid"] == object_uid), None)
            if index is not None and window:
                neighbor_rows = []
                for offset in range(-window, window+1):
                    pos = index + offset
                    if pos < 0 or pos >= len(siblings):
                        continue
                    row = dict(siblings[pos])
                    neighbor_rows.append({
                        "relation": "current" if offset == 0 else ("previous" if offset < 0 else "next"),
                        "scene_uid": row["scene_uid"], "scene_number": row["scene_number"],
                        "title": row["title"], "status": row["branch_status"],
                        "pov_uid": row["pov_uid"], "location_uid": row["location_uid"],
                        "story_time_anchor": row["story_time_anchor"]
                    })
                if neighbor_rows:
                    add_writing_block("writing_scene_index", "neighbor_scenes",
                                      json.dumps(neighbor_rows, ensure_ascii=False, sort_keys=True),
                                      "W4", 560, chapter["chapter_uid"]+":scene-index",
                                      "bounded_previous_current_next_scene_index")
        elif object_type == "chapter":
            scene_rows = self.db.query(
                "SELECT s.scene_uid,s.scene_number,s.order_index,s.title,s.status,"
                "COALESCE(ws.status,s.status) AS branch_status,s.pov_uid,s.location_uid,s.story_time_anchor "
                "FROM writing_scenes s LEFT JOIN writing_object_state ws ON ws.branch_uid=? "
                "AND ws.object_type='scene' AND ws.object_uid=s.scene_uid AND ws.lifecycle_state='active' "
                "WHERE s.chapter_uid=? AND NOT EXISTS (SELECT 1 FROM writing_object_state ts "
                "WHERE ts.branch_uid=? AND ts.object_type='scene' AND ts.object_uid=s.scene_uid "
                "AND ts.lifecycle_state='tombstoned') "
                "ORDER BY s.order_index,s.scene_uid LIMIT 12",
                (branch_uid,object_uid,branch_uid))
            compact = [{"scene_uid": r["scene_uid"], "scene_number": r["scene_number"],
                        "title": r["title"], "status": r["branch_status"], "pov_uid": r["pov_uid"],
                        "location_uid": r["location_uid"], "story_time_anchor": r["story_time_anchor"]}
                       for r in scene_rows]
            if compact:
                add_writing_block("writing_scene_index", "chapter_scene_index",
                                  json.dumps(compact, ensure_ascii=False, sort_keys=True),
                                  "W4", 560, object_uid+":scene-index", "compact_chapter_scene_index")

        # Phase 6 slice 6 — hierarchical accepted-text summaries. For long
        # manuscripts the saved per-scene / per-chapter summaries stand in
        # for distant accepted text instead of a hard scene-window/budget
        # truncation. A summary is injected only while its stored
        # draft_uid/content_hash still match the object's accepted draft;
        # a stale summary is skipped (recorded in `dropped`) and the
        # ordinary fallback applies. Summaries never replace accepted text
        # in export/Accept — they are context-only, below outline/notes
        # (W1/W2) and above FTS retrieval (W5). RP mode returns earlier and
        # never reaches this block.
        resolve_summary = getattr(self, "resolve_summary", None)
        accepted_draft = getattr(self, "_summary_accepted_draft", None)
        if resolve_summary is not None and accepted_draft is not None and object_type in ("scene", "chapter"):
            def _summary_block(obj_type, obj_uid, field_path):
                try:
                    summary = resolve_summary(branch_uid, obj_type, obj_uid)
                except Exception:
                    summary = None
                if not summary:
                    return
                try:
                    accepted = accepted_draft(branch_uid, obj_type, obj_uid)
                except Exception:
                    accepted = None
                if (accepted is None or summary["draft_uid"] != accepted[0]
                        or summary["content_hash"] != accepted[2]):
                    dropped.append((obj_uid + ":summary", "stale_%s_summary" % obj_type))
                    return
                add_writing_block("%s_summary" % obj_type, field_path, summary["text"],
                                  "W4", 500, obj_uid + ":summary",
                                  "accepted_text_summary")
            _summary_block(object_type, object_uid, object_type + "_summary")
            if object_type == "scene" and chapter:
                _summary_block("chapter", chapter["chapter_uid"], "chapter_summary")

        if selected_draft_uid is not None:
            if task != "revision":
                return {"blocks": [], "fail_closed": True,
                        "reason": "selected draft is only allowed for revision tasks",
                        "dropped": dropped, "est_tokens": 0, "layers": {}, "sources": [],
                        "source_map": [], "mode": mode, "writing_context": True}
            table, object_col = (("writing_freeform_drafts", "document_uid")
                                 if object_type == "freeform" else self._draft_table(object_type))
            draft_rows = self.db.query(
                "SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" % (table, object_col),
                (branch_uid, object_uid, selected_draft_uid))
            if not draft_rows:
                return {"blocks": [], "fail_closed": True,
                        "reason": "selected draft does not belong to target branch and object",
                        "dropped": dropped, "est_tokens": 0, "layers": {}, "sources": [],
                        "source_map": [], "mode": mode, "writing_context": True}
            draft = dict(draft_rows[0])
            actual_hash = hashlib.sha256(draft["content"].encode("utf-8")).hexdigest()
            if actual_hash != draft["content_hash"]:
                return {"blocks": [], "fail_closed": True, "reason": "selected draft content hash mismatch",
                        "dropped": dropped, "est_tokens": 0, "layers": {}, "sources": [],
                        "source_map": [], "mode": mode, "writing_context": True}
            add_writing_block("selected_draft", "revision_target", draft["content"], "W0", 1200,
                              selected_draft_uid, "explicitly_selected_revision_source", True)

        if search_query and mode != "rp":
            # Opt-in FTS5 retrieval (POV-filtered) so agents can pull relevant
            # fragments from distant chapters outside scene_window. Lowest layer
            # priority (W5) so it is dropped first under budget pressure.
            hits = self.search_narrative(branch_uid, search_query, pov_char=pov_char,
                                         participants=participants, limit=search_limit,
                                         lang=search_lang)
            # Drop hits already present in the pack (L1-L4 / W0-W4) to avoid
            # injecting the same note or Canon fact twice and wasting budget.
            seen_ids = set()
            for item in base.get("blocks", []):
                seen_ids.add(item.get("_source_id") or item.get("record_uid") or item.get("field_path"))
            for item in blocks:
                sid = item.get("_source_id")
                if sid:
                    seen_ids.add(sid)
            hits = [h for h in hits if h["source_uid"] not in seen_ids]
            if hits:
                add_writing_block("writing_retrieval", "narrative_search",
                                  json.dumps([{"kind": h["source_kind"], "uid": h["source_uid"],
                                               "parent": h["parent_uid"], "title": h["title"],
                                               "snippet": (h.get("snippet") or h.get("body") or "")[:400]} for h in hits],
                                              ensure_ascii=False, sort_keys=True),
                                  "W5", 400, branch_uid + ":search", "fts5_pov_filtered_retrieval")

        base_reasons = {"L1":"active_runtime_scene_state",
                        "L2":"recent_pov_relevant_event",
                        "L3":"pov_relevant_canon_or_init",
                        "L4":"knowledge_acl_approved",
                        "L5":"recent_summary",
                        "L6":"world_info_keyword_or_constant"}
        for base_item in base.get("blocks", []):
            base_item["_selection_reason"] = base_reasons.get(base_item.get("_layer"), "existing_narrative_context")
            base_item["_kv_order"] = _kv_order_for(base_item)
        candidates = list(base.get("blocks", [])) + blocks
        for item in candidates:
            item["_required"] = item.get("_required", False) or item.get("_layer") == "L1" or item.get("rec_type") in NEVER_DROP or bool(item.get("_pinned"))
            item["_selection_reason"] = item.get("_selection_reason", "existing_narrative_context")
            item["_source_id"] = item.get("_source_id") or item.get("record_uid") or item.get("field_path")
            item["_cost"] = self._token_cost(item, tokenizer)
        candidates.sort(key=lambda x: (-int(x.get("_required", False)),
                                       -x.get("_layer_priority", 0),
                                       str(x.get("_source_id") or "")))
        required_cost = sum(x["_cost"] for x in candidates if x["_required"])
        if required_cost > budget:
            return {"blocks": [], "fail_closed": True,
                    "reason": "required scene/draft/canon context exceeds token budget",
                    "dropped": dropped, "est_tokens": required_cost, "layers": {},
                    "sources": [], "source_map": [], "mode": mode, "writing_context": True,
                    "required_tokens": required_cost, "budget": budget}
        kept_items, used, layers, sources = [], 0, {}, []
        for item in candidates:
            cost = item["_cost"]
            source_id = item["_source_id"]
            if item["_required"] or used + cost <= budget:
                kept_items.append(item)
                used += cost
                layer = item.get("_layer","unknown")
                layers[layer] = layers.get(layer,0)+1
                sources.append({"source_id": source_id, "layer": layer,
                                "reason": item["_selection_reason"], "token_cost": cost})
            else:
                dropped.append((source_id, "budget_dropped_writing_context"))
        # KV-cache deterministic serialization: static canon/lore first,
        # dynamic/current-scene last, so the provider KV-cache prefix is stable
        # across generations of the same target. Budget semantics (retention)
        # are unchanged; only output order is re-sequenced.
        kept_items.sort(key=lambda x: x.get("_kv_order", 999))
        kept = [{k:v for k,v in item.items() if not k.startswith("_")} for item in kept_items]
        return {"blocks": kept, "fail_closed": False, "dropped": dropped,
                "est_tokens": used, "layers": layers, "sources": sources,
                "source_map": sources, "mode": mode, "writing_context": True,
                "writing": {"object_type": object_type, "object_uid": object_uid,
                            "chapter_uid": chapter.get("chapter_uid") if chapter else None,
                            "scene_uid": scene.get("scene_uid") if scene else None,
                            "task": task, "selected_draft_uid": selected_draft_uid,
                            "include_notes": bool(include_notes), "include_beats": bool(include_beats),
                            "scene_window": scene_window}, "budget": budget}


# KV-cache deterministic block order: static canon/lore first, dynamic/user
# instruction last, so the provider KV-cache prefix stays valid across
# generations of the same target. Lower = serialized earlier.
_KV_ORDER = {
    "L4": 10, "L3": 20, "L5": 30, "W4": 40, "W1": 50, "W3": 60,
    "W2": 70, "W0": 80, "L2": 90, "W5": 100, "L6": 110, "L1": 120,
}


def _kv_order_for(item):
    layer = item.get("_layer", "")
    rec_type = item.get("rec_type", "")
    base = _KV_ORDER.get(layer, 900)
    if layer == "L5" and rec_type == "summary":
        # Previous chapter summaries before previous-scene summaries.
        return 25 if item.get("field_path") == "chapter" else 30
    if rec_type in ("scene_summary", "chapter_summary"):
        return 35
    if rec_type == "writing_scene_index":
        return 38
    return base
