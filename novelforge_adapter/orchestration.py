"""OrchestrationMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class OrchestrationMixin:
    def _verify_orchestration(self, branch_uid, source, source_hash, evmap,
                              staged, inits, summaries, scenes):
        """Read back every structured layer before the branch version is advanced."""
        if source.get("message_uid") is not None:
            row = self.db.query(
                "SELECT content_hash,source_state_version,lifecycle_state FROM message_revisions "
                "WHERE message_uid=? AND swipe_uid=? AND revision=?",
                (source["message_uid"], source["swipe_uid"], source["revision"]))
            if (len(row) != 1 or row[0]["content_hash"] != source_hash
                    or row[0]["source_state_version"] != source["state_version"]
                    or row[0]["lifecycle_state"] != "active"):
                return False
        for seq, event_uid in evmap.items():
            rows = self.db.query(
                "SELECT event_uid,source_message_uid,source_swipe_uid,source_revision,source_state_version "
                "FROM events WHERE branch_uid=? AND seq=?", (branch_uid, seq))
            if len(rows) != 1 or rows[0]["event_uid"] != event_uid:
                return False
            if source.get("message_uid") is not None and (
                rows[0]["source_message_uid"] != source["message_uid"]
                or rows[0]["source_swipe_uid"] != source["swipe_uid"]
                or rows[0]["source_revision"] != source["revision"]
                or rows[0]["source_state_version"] != source["state_version"]):
                return False
        if staged and not self._verify_staged(branch_uid, staged):
            return False
        for card in inits:
            entity_id = card["fields"].get("id") or card["fields"].get("identity") or "anon"
            rows = self.db.query(
                "SELECT content_hash,source_message_uid,source_swipe_uid,source_revision,source_state_version "
                "FROM init_cards WHERE branch_uid=? AND card_type=? AND entity_id=?",
                (branch_uid, card["card_type"], entity_id))
            if len(rows) != 1 or rows[0]["content_hash"] != sha256(card["fields"]):
                return False
            if source.get("message_uid") is not None and (
                rows[0]["source_message_uid"] != source["message_uid"]
                or rows[0]["source_swipe_uid"] != source["swipe_uid"]
                or rows[0]["source_revision"] != source["revision"]
                or rows[0]["source_state_version"] != source["state_version"]):
                return False
        for summary in summaries:
            rows = self.db.query(
                "SELECT content_hash,source_message_uid,source_swipe_uid,source_revision,source_state_version "
                "FROM summaries WHERE branch_uid=? AND kind=? AND span_start IS ? AND span_end IS ?",
                (branch_uid, summary["kind"], summary.get("span_start"), summary.get("span_end")))
            if not rows or rows[0]["content_hash"] != sha256(summary):
                return False
            if source.get("message_uid") is not None and (
                rows[0]["source_message_uid"] != source["message_uid"]
                or rows[0]["source_swipe_uid"] != source["swipe_uid"]
                or rows[0]["source_revision"] != source["revision"]
                or rows[0]["source_state_version"] != source["state_version"]):
                return False
        for scene in scenes:
            rows = self.db.query(
                "SELECT message_uid,source_swipe_uid,source_revision,source_state_version,content_hash "
                "FROM scene_state WHERE branch_uid=? AND lifecycle_state='active'", (branch_uid,))
            if len(rows) != 1 or rows[0]["content_hash"] != sha256(scene):
                return False
            if source.get("message_uid") is not None and (
                rows[0]["message_uid"] != source["message_uid"]
                or rows[0]["source_swipe_uid"] != source["swipe_uid"]
                or rows[0]["source_revision"] != source["revision"]
                or rows[0]["source_state_version"] != source["state_version"]):
                return False
        return True

    # ---------- единый orchestration (EVENT + UPDATE + INIT + SUMMARY атомарно) ----------
    def validate_output_contract(self, branch_uid, raw_text, user_correction=False,
                                  mode=None, task=None, allow_no_state_change=True):
        """Validate untouched model output against Core, Schema and Registry without writes.

        Branch-local event references are checked against all persisted event sequence
        numbers in this branch. This method is intentionally side-effect-free.
        """
        known_event_ids = None
        last_event_seq = None
        if branch_uid is not None:
            rows = self.db.query("SELECT seq FROM events WHERE branch_uid=?", (branch_uid,))
            known_event_ids = {"E%d" % row["seq"] for row in rows}
            last_event_seq = max((row["seq"] for row in rows), default=0)
        registry = {
            "fields": self.registry.fields,
            "dynamic_path_rules": self.registry.dynamic,
        }
        return _validate_raw_output(
            raw_text,
            registry=registry,
            known_event_ids=known_event_ids,
            last_event_seq=last_event_seq,
            user_correction=user_correction,
            mode=mode,
            task=task,
            allow_no_state_change=allow_no_state_change,
        )

    def orchestrate_strict(self, branch_uid, message_uid, swipe_uid, expected_version, raw_text,
                           user_correction=False, source_revision=None, mode=None, task=None,
                           allow_no_state_change=True, persist_state=False):
        """Strict entry point: validate untouched output before any persistence.

        Invalid output is rejected without quarantine or partial writes. A valid
        prose-only response is a no-op. State-bearing output is validation-only by
        default; persistence requires explicit persist_state=True.
        """
        validation = self.validate_output_contract(
            branch_uid, raw_text, user_correction=user_correction, mode=mode, task=task,
            allow_no_state_change=allow_no_state_change,
        )
        if not validation["valid"]:
            return {
                "events": {}, "commit": "rejected", "inits": 0, "scenes": 0,
                "summaries": 0, "errors": validation["diagnostics"],
                "validation": validation,
            }

        # Parser parity gate: even a raw-validator success is rejected if the
        # persistence parser interprets the same untouched source differently.
        parser_result = parse_message(raw_text)
        parity_counts = {
            "events": len(parser_result.events),
            "updates": len(parser_result.updates),
            "inits": len(parser_result.inits),
            "summaries": len(parser_result.summaries),
            "scenes": len(parser_result.scenes),
        }
        expected_counts = {
            name: len(validation["blocks"][name])
            for name in ("events", "updates", "inits", "summaries", "scenes")
        }
        if parser_result.errors or parity_counts != expected_counts:
            for block, reason, raw in parser_result.errors:
                validation["diagnostics"].append({
                    "code": "parser_disagreement", "block": block,
                    "message": reason, "raw_preview": raw[:160],
                })
            if parity_counts != expected_counts:
                validation["diagnostics"].append({
                    "code": "parser_count_disagreement", "block": "message",
                    "message": "raw validator and persistence parser discovered different block counts",
                    "expected": expected_counts, "parsed": parity_counts,
                })
            validation["valid"] = False
            validation["status"] = "invalid"
            return {
                "events": {}, "commit": "rejected", "inits": 0, "scenes": 0,
                "summaries": 0, "errors": validation["diagnostics"],
                "validation": validation,
            }

        if validation["status"] == "valid_no_state_change":
            return {
                "events": {}, "commit": "noop", "inits": 0, "scenes": 0,
                "summaries": 0, "errors": [], "validation": validation,
            }
        branch_exists = bool(self.db.query(
            "SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)
        )) if branch_uid is not None else False
        if not branch_exists:
            diagnostic = {"code": "branch_required", "block": "message",
                          "message": "state-bearing output requires an existing branch"}
            validation["valid"] = False
            validation["status"] = "invalid"
            validation["diagnostics"].append(diagnostic)
            return {
                "events": {}, "commit": "rejected", "inits": 0, "scenes": 0,
                "summaries": 0, "errors": [diagnostic], "validation": validation,
            }
        if not persist_state:
            return {
                "events": {}, "commit": "validated_no_persist", "inits": 0,
                "scenes": 0, "summaries": 0, "errors": [],
                "proposed_state": validation["blocks"], "validation": validation,
            }
        result = self.orchestrate(
            branch_uid, message_uid, swipe_uid, expected_version, raw_text,
            user_correction=user_correction, source_revision=source_revision,
        )
        result["validation"] = validation
        return result

    def orchestrate(self, branch_uid, message_uid, swipe_uid, expected_version, text,
                    user_correction=False, source_revision=None):
        """Обрабатывает разобранный ответ модели (EVENT/UPDATE/INIT/SCENE/SUMMARY) в одной транзакции.
        Возвращает {events, commit, inits, scenes, summaries, errors}."""
        pr = parse_message(text)

        # Политика pr.errors: ошибки парсинга фиксируются в карантин ДО раннего noop,
        # чтобы ответ только с ошибочными блоками не обходил карантин.
        # Валидные блоки обрабатываются (lenient), errors возвращаются вызывающему.
        for block, reason, raw in pr.errors:
            self.db.exec("INSERT INTO quarantine (reason,payload,created_at) VALUES (?,?,?)",
                         ("parse_error: " + block + ": " + reason,
                          json.dumps(raw, ensure_ascii=False), now_ts()))
        if branch_uid is None:
            for r in pr.updates:
                self.db.exec("INSERT INTO quarantine (reason,payload,created_at) VALUES ('unknown_branch',?,?)",
                             (json.dumps(r, ensure_ascii=False), now_ts()))
            return {"events": {}, "commit": "quarantined", "inits": 0, "summaries": 0, "errors": pr.errors}
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        if not pr.updates and not pr.events and not pr.inits and not pr.scenes and not pr.summaries:
            return {"events": {}, "commit": "noop", "inits": 0, "scenes": 0,
                    "summaries": 0, "errors": pr.errors}

        # Ошибки парсинга уже помещены в quarantine выше; валидные блоки
        # продолжают обрабатываться (lenient), ошибки возвращаются вызывающему.
        if source_revision is None:
            rows = self.db.query("SELECT current_revision FROM messages WHERE message_uid=?", (message_uid,)) if message_uid else []
            source_revision = rows[0]["current_revision"] if rows else 1
        if not isinstance(source_revision, int) or source_revision < 1:
            raise StorageError("source_revision must be a positive integer")
        source_swipe_uid = swipe_uid if swipe_uid is not None else "__default__"
        source = {"message_uid": message_uid, "swipe_uid": source_swipe_uid if message_uid else None,
                  "revision": source_revision if message_uid else None, "state_version": expected_version}
        parsed_payload = {"events": pr.events, "updates": pr.updates, "inits": pr.inits,
                          "scenes": pr.scenes, "summaries": pr.summaries, "errors": pr.errors}
        source_hash = sha256({"text": text})
        txid = str(uuid.uuid4())
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                self.db.rollback()
                raise VersionConflict("expected %d, got %d" % (expected_version, current))

            if message_uid is not None:
                self.db.exec("INSERT OR IGNORE INTO messages (message_uid, branch_uid, current_revision) VALUES (?,?,1)",
                             (message_uid, branch_uid))
                msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?", (message_uid,))
                if not msg or msg[0]["branch_uid"] != branch_uid:
                    raise StorageError("message_uid belongs to another branch")
                if source_revision < msg[0]["current_revision"]:
                    raise VersionConflict("stale message revision %d < current %d" %
                                           (source_revision, msg[0]["current_revision"]))
                existing_source = self.db.query(
                    "SELECT content_hash,parsed_payload FROM message_revisions "
                    "WHERE message_uid=? AND swipe_uid=? AND revision=?",
                    (message_uid, source_swipe_uid, source_revision))
                payload_json = json.dumps(parsed_payload, ensure_ascii=False, sort_keys=True)
                if existing_source:
                    if existing_source[0]["content_hash"] != source_hash or existing_source[0]["parsed_payload"] != payload_json:
                        raise VersionConflict("message/swipe/revision already exists with different source content")
                    self.db.exec("UPDATE message_revisions SET lifecycle_state='active' "
                                 "WHERE message_uid=? AND swipe_uid=? AND revision=?",
                                 (message_uid, source_swipe_uid, source_revision))
                else:
                    self.db.exec(
                        "INSERT INTO message_revisions (message_uid,branch_uid,swipe_uid,revision,"
                        "source_state_version,content_hash,parsed_payload,lifecycle_state,created_at) "
                        "VALUES (?,?,?,?,?,?,?,'active',?)",
                        (message_uid, branch_uid, source_swipe_uid, source_revision,
                         expected_version, source_hash, payload_json, now_ts()))
                self.db.exec("UPDATE messages SET current_revision=?,current_swipe_uid=?,content_hash=? "
                             "WHERE message_uid=?",
                             (max(source_revision, msg[0]["current_revision"]), source_swipe_uid,
                              source_hash, message_uid))

            evmap = self.ingest_events(branch_uid, pr.events, message_uid, source["swipe_uid"],
                                       source["revision"], source["state_version"]) if pr.events else {}
            # Stage after events so E# references resolve inside the same transaction.
            staged = self._stage(branch_uid, pr.updates, message_uid, source["swipe_uid"], user_correction,
                                 source_revision, expected_version)

            pre_image = {}
            for key in staged:
                rows = self.db.query("SELECT * FROM ledger WHERE branch_uid=? AND idempotency_key=?", (branch_uid, key))
                pre_image[key] = dict(rows[0]) if rows else None
            payload = {"pre_image": pre_image, "staged": staged, "expected_version": expected_version}
            if staged:
                self._wal(txid, "prepared", branch_uid, payload)
                self._apply_staged(branch_uid, staged)
                self._wal(txid, "applied", branch_uid, payload)
                if not self._verify_staged(branch_uid, staged):
                    # Полный откат транзакции: EVENT + UPDATE + INIT + SUMMARY + WAL.
                    self.db.rollback()
                    return {"events": evmap, "commit": "rolled_back", "inits": 0, "summaries": 0, "errors": pr.errors}
                self._wal(txid, "verified", branch_uid, payload)

            if pr.inits:
                self.save_inits(branch_uid, pr.inits, source)
            if pr.summaries:
                self.save_summaries(branch_uid, pr.summaries, source)
            if pr.scenes:
                self.save_scenes(branch_uid, pr.scenes, source)

            if not self._verify_orchestration(branch_uid, source, source_hash, evmap,
                                              staged, pr.inits, pr.summaries, pr.scenes):
                self.db.rollback()
                return {"events": evmap, "commit": "rolled_back", "inits": 0,
                        "scenes": 0, "summaries": 0, "errors": pr.errors,
                        "reason": "source/read-back verification failed"}

            cur = self.db.exec("UPDATE branches SET state_version = state_version + 1 WHERE branch_uid=? AND state_version=?",
                               (branch_uid, expected_version))
            if cur.rowcount != 1:
                # Полный откат транзакции (EVENT/UPDATE/INIT/SUMMARY/SCENE/WAL).
                self.db.rollback()
                raise VersionConflict("version bump failed (rowcount=%d)" % cur.rowcount)

            self._wal(txid, "committed", branch_uid, {"pre_image": pre_image})
            self.db.commit()
            # Статус committed, если обработан хотя бы один блок (EVENT/UPDATE/INIT/SCENE/SUMMARY).
            had_work = bool(staged) or bool(pr.events) or bool(pr.inits) or bool(pr.scenes) or bool(pr.summaries)
            return {"events": evmap, "commit": "committed" if had_work else "noop",
                    "inits": len(pr.inits), "scenes": len(pr.scenes),
                    "summaries": len(pr.summaries), "errors": pr.errors}
        except VersionConflict:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise


    # ---------- Freeform manuscript manager ----------
