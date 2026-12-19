"""LedgerMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class LedgerMixin:
    def get_branch_snapshot(self, child_branch_uid):
        rows = self.db.query("SELECT * FROM branch_snapshots WHERE child_branch_uid=?",(child_branch_uid,))
        if not rows:
            return None
        row = dict(rows[0])
        if row["content_hash"] != sha256(json.loads(row["payload"])):
            raise StorageError("branch snapshot content hash mismatch")
        return row

    def get_state_version(self, branch_uid):
        rows = self.db.query("SELECT state_version FROM branches WHERE branch_uid=?", (branch_uid,))
        if not rows:
            raise StorageError("unknown branch " + branch_uid)
        return rows[0]["state_version"]

    # ---------- WAL ----------
    def _wal(self, txid, state, branch_uid, payload):
        seq = len(self.db.query("SELECT seq FROM wal WHERE txid=?", (txid,))) + 1
        self.db.exec("INSERT INTO wal (txid, seq, state, branch_uid, payload, created_at) VALUES (?,?,?,?,?,?)",
                     (txid, seq, state, branch_uid, json.dumps(payload, ensure_ascii=False), now_ts()))

    def _tx_last_state(self, txid):
        rows = self.db.query("SELECT state FROM wal WHERE txid=? ORDER BY seq DESC LIMIT 1", (txid,))
        return rows[0]["state"] if rows else None

    def _tx_payload(self, txid):
        rows = self.db.query("SELECT payload FROM wal WHERE txid=? ORDER BY seq DESC", (txid,))
        for r in rows:
            p = json.loads(r["payload"]) if r["payload"] else {}
            if p.get("staged") or p.get("pre_image"):
                return p
        return json.loads(rows[0]["payload"]) if rows else {}

    # ---------- EventManager ----------
    def ingest_events(self, branch_uid, events, message_uid, swipe_uid=None,
                      source_revision=None, source_state_version=None):
        """Persist events with message/swipe/revision provenance.
        Branch-global seq remains unique in this release; a conflicting alternate
        event is rejected rather than overwriting an earlier event."""
        mapping = {}
        if message_uid is not None:
            self.db.exec("INSERT OR IGNORE INTO messages (message_uid, branch_uid, current_revision) VALUES (?,?,1)",
                         (message_uid, branch_uid))
        for ev in events:
            seq = ev["seq"]
            h = sha256(ev)
            dup = self.db.query("SELECT event_uid,content_hash,source_message_uid,source_swipe_uid,"
                                "source_revision FROM events WHERE branch_uid=? AND seq=?", (branch_uid, seq))
            if dup:
                old = dup[0]
                same_source = (old["source_message_uid"] == message_uid
                               and old["source_swipe_uid"] == swipe_uid
                               and old["source_revision"] == source_revision)
                if same_source and old["content_hash"] == h:
                    mapping[seq] = old["event_uid"]
                    continue
                raise StorageError("duplicate seq %d in branch %s (different source or payload)" % (seq, branch_uid))
            event_uid = "evt-" + uuid.uuid4().hex[:12]
            self.db.exec(
                "INSERT INTO events (event_uid, branch_uid, seq, when_day, when_clock, actors, action, "
                "outcome, consequence, priority, offscreen, channel, source_message_uid, source_swipe_uid, "
                "source_revision, source_state_version, content_hash, lifecycle_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active')",
                (event_uid, branch_uid, seq, _day(ev["when"]), _clock(ev["when"]),
                 dump_known(parse_known(ev["actors"])), ev["action"], ev["outcome"], ev["consequence"], ev["priority"],
                 1 if ev.get("offscreen") else 0, ev.get("channel"), message_uid, swipe_uid,
                 source_revision, source_state_version, h))
            mapping[seq] = event_uid
        return mapping

    def resolve_ref(self, branch_uid, ref):
        rows = self.db.query("SELECT event_uid FROM events WHERE branch_uid=? AND seq=?", (branch_uid, int(ref[1:])))
        return rows[0]["event_uid"] if rows else None

    # ---------- soft entity name → technical uid resolution ----------
    def _entity_ids_by_type(self, branch_uid, rec_type):
        """Existing technical ids for one rec_type, parsed from ledger idempotency_keys."""
        rows = self.db.query(
            "SELECT idempotency_key FROM ledger WHERE branch_uid=? AND rec_type=? AND lifecycle_state='active'",
            (branch_uid, rec_type))
        ids = set()
        for row in rows:
            parts = row["idempotency_key"].split("|")
            if len(parts) >= 2 and ":" in parts[1]:
                ids.add(parts[1].split(":", 1)[1])
        return ids

    def _resolve_entity_id(self, branch_uid, rec_type, raw_id):
        """Softly resolve a human-readable entity name to its technical uid.

        Character ids are resolved through ``story_aliases()`` (ledger
        idempotency keys, rec_type='character'). Location ids are resolved
        through the init_cards location registry (card_type='location').

        Returns (resolved_id, resolved). ``resolved`` is True only when exactly
        one unambiguous match was found and the id was substituted; otherwise
        ``raw_id`` is returned untouched (no silent substitution on ambiguous
        or empty matches — the block stays quarantine-compatible).
        """
        raw_id = str(raw_id or "").strip()
        if not raw_id:
            return (raw_id, False)
        rec_type = (rec_type or "").strip()
        # Already a technical uid? Exact match against stored ids for this type.
        existing = self._entity_ids_by_type(branch_uid, rec_type)
        if raw_id in existing:
            return (raw_id, True)
        matches = []
        if rec_type == "character":
            story_aliases = getattr(self, "story_aliases", None)
            if story_aliases is not None:
                try:
                    matches = list(story_aliases(branch_uid, raw_id) or [])
                except Exception:
                    matches = []
        elif rec_type == "location":
            rows = self.db.query(
                "SELECT entity_id FROM init_cards WHERE branch_uid=? AND card_type='location' "
                "AND lifecycle_state='active'", (branch_uid,))
            q = raw_id.casefold()
            for lr in rows:
                eid = (lr["entity_id"] or "").strip()
                if not eid:
                    continue
                ef = eid.casefold()
                if ef == q or q in ef or ef in q:
                    if eid not in matches:
                        matches.append(eid)
        if len(matches) == 1:
            return (matches[0], True)
        # Zero or multiple matches → ambiguous, leave raw_id untouched.
        return (raw_id, False)

    # ---------- staging (валидация + дедупликация, вне транзакции) ----------
    def _stage(self, branch_uid, records, message_uid, swipe_uid, user_correction=False,
               source_revision=1, source_state_version=None):
        staged = {}
        for rec in records:
            verdict, detail = self.validator.validate_update(rec, user_correction)
            if verdict != "accept":
                self.db.exec("INSERT INTO quarantine (reason,payload,created_at) VALUES (?,?,?)",
                             (verdict + ": " + detail, json.dumps(rec, ensure_ascii=False), now_ts()))
                continue
            event_uid = self.resolve_ref(branch_uid, rec["ref"])
            if event_uid is None:
                self.db.exec("INSERT INTO quarantine (reason,payload,created_at) VALUES ('unresolved_ref',?,?)",
                             (json.dumps(rec, ensure_ascii=False), now_ts()))
                continue
            # Soft name→uid resolution for character/location ids. Ambiguous or
            # empty matches leave raw_id untouched (no silent substitution).
            rec_id, _resolved = self._resolve_entity_id(branch_uid, rec.get("type", ""), rec.get("id", ""))
            key_parts = [branch_uid, rec["type"] + ":" + rec_id, rec["field"], rec["ref"], swipe_uid or ""]
            if source_revision != 1:
                key_parts.append("r%d" % source_revision)
            key = "|".join(key_parts)
            h = sha256(rec)
            existing = self.db.query("SELECT record_uid, content_hash, record_version FROM ledger WHERE branch_uid=? AND idempotency_key=?",
                                     (branch_uid, key))
            if existing and existing[0]["content_hash"] == h:
                continue
            # Контентная дедупликация: тот же факт с тем же содержимым уже существует
            # под тем же swipe того же сообщения (regenerate с идентичным выводом) -> noop.
            # Дедуп ограничен тем же swipe_uid: одинаковый факт под ДРУГИМ swipe должен
            # создать свою запись, иначе при переключении свайпа факт исчезнет из канона.
            base = "|".join([branch_uid, rec["type"] + ":" + rec_id, rec["field"], rec["ref"]])
            dup = self.db.query(
                "SELECT record_uid FROM ledger WHERE branch_uid=? AND idempotency_key LIKE ? "
                "AND content_hash=? AND source_message_uid IS ?",
                (branch_uid, base + "|" + (swipe_uid or "") + "%", h, message_uid))
            if dup:
                continue
            staged[key] = {
                "record_uid": existing[0]["record_uid"] if existing else "rec-" + uuid.uuid4().hex[:12],
                "idempotency_key": key, "rec_type": rec["type"], "field_path": rec["field"], "scope": rec["scope"],
                "ref_event_uid": event_uid, "was_value": rec["was"], "now_value": rec["now"],
                "cause": rec["cause"], "when_day": _day(rec["when"]), "when_clock": _clock(rec["when"]),
                "certainty": rec["certainty"], "assertion_status": rec["status"],
                "known_by": dump_known(parse_known(rec.get("known_by"))) if rec["type"] in ("secret","knowledge","clue") else (rec.get("known_by") or ""),
                "links": dump_known(parse_known(rec.get("links"))),
                "source": rec.get("source",""), "reveal_condition": rec.get("reveal_condition",""),
                "source_message_uid": message_uid, "source_swipe_uid": swipe_uid,
                "source_revision": source_revision, "source_state_version": source_state_version,
                "content_hash": h,
            }
        return staged

    # ---------- commit (атомарный, optimistic locking, read-back) ----------
    def commit(self, branch_uid, records, message_uid, swipe_uid, expected_version,
               user_correction=False, source_revision=None):
        if branch_uid is None:
            for r in records:
                self.db.exec("INSERT INTO quarantine (reason,payload,created_at) VALUES ('unknown_branch',?,?)",
                             (json.dumps(r, ensure_ascii=False), now_ts()))
            return "quarantined"
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")

        # Resolve the message revision before staging; never stamp every update as revision 1.
        if source_revision is None:
            rows = self.db.query("SELECT current_revision FROM messages WHERE message_uid=?", (message_uid,)) if message_uid else []
            source_revision = rows[0]["current_revision"] if rows else 1
        if not isinstance(source_revision, int) or source_revision < 1:
            raise StorageError("source_revision must be a positive integer")
        # staging вне транзакции (только чтение/валидация)
        staged = self._stage(branch_uid, records, message_uid, swipe_uid, user_correction,
                             source_revision, expected_version)

        txid = str(uuid.uuid4())

        # --- единая транзакция БД ---
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                self.db.rollback()
                raise VersionConflict("expected %d, got %d" % (expected_version, current))

            if not staged:
                self.db.commit()
                return "noop"

            if message_uid is not None:
                self.db.exec("INSERT OR IGNORE INTO messages (message_uid, branch_uid, current_revision) VALUES (?,?,1)",
                             (message_uid, branch_uid))
                msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?",
                                    (message_uid,))
                if not msg or msg[0]["branch_uid"] != branch_uid:
                    self.db.rollback()
                    raise StorageError("message_uid belongs to another branch")
                if source_revision < msg[0]["current_revision"]:
                    self.db.rollback()
                    raise VersionConflict("stale message revision %d < current %d" %
                                           (source_revision, msg[0]["current_revision"]))
                self.db.exec("UPDATE messages SET current_revision=?,current_swipe_uid=? "
                             "WHERE message_uid=?",
                             (max(source_revision, msg[0]["current_revision"]), swipe_uid, message_uid))

            pre_image = {}
            for key in staged:
                rows = self.db.query("SELECT * FROM ledger WHERE branch_uid=? AND idempotency_key=?", (branch_uid, key))
                pre_image[key] = dict(rows[0]) if rows else None

            payload = {"pre_image": pre_image, "staged": staged, "expected_version": expected_version}
            self._wal(txid, "prepared", branch_uid, payload)
            self._apply_staged(branch_uid, staged)
            self._wal(txid, "applied", branch_uid, payload)

            # read-back
            ok = self._verify_staged(branch_uid, staged)
            if not ok:
                self._rollback(pre_image)
                self._wal(txid, "rolled_back", branch_uid, {"pre_image": pre_image})
                self.db.commit()
                return "rolled_back"
            self._wal(txid, "verified", branch_uid, payload)

            cur = self.db.exec("UPDATE branches SET state_version = state_version + 1 WHERE branch_uid=? AND state_version=?",
                               (branch_uid, expected_version))
            if cur.rowcount != 1:
                self._rollback(pre_image)
                self._wal(txid, "rolled_back", branch_uid, {"pre_image": pre_image})
                self.db.commit()
                raise VersionConflict("version bump failed (rowcount=%d)" % cur.rowcount)

            self._wal(txid, "committed", branch_uid, {"pre_image": pre_image})
            self.db.commit()
            return "committed"
        except VersionConflict:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise
        except StorageError:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def _apply_staged(self, branch_uid, staged):
        for key, rec in staged.items():
            # UPSERT: сохраняем record_uid, увеличиваем record_version при конфликте.
            self.db.exec(
                "INSERT INTO ledger (record_uid, branch_uid, idempotency_key, rec_type, field_path, scope, "
                "ref_event_uid, was_value, now_value, cause, when_day, when_clock, certainty, assertion_status, lifecycle_state, "
                "known_by, links, source, reveal_condition, record_version, source_message_uid, source_swipe_uid, "
                "source_revision, source_state_version, content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'active', ?,?,?,?,1,?,?,?,?,?) "
                "ON CONFLICT(branch_uid, idempotency_key) DO UPDATE SET "
                "rec_type=excluded.rec_type, field_path=excluded.field_path, scope=excluded.scope, "
                "ref_event_uid=excluded.ref_event_uid, was_value=excluded.was_value, now_value=excluded.now_value, "
                "cause=excluded.cause, when_day=excluded.when_day, when_clock=excluded.when_clock, "
                "certainty=excluded.certainty, assertion_status=excluded.assertion_status, "
                "lifecycle_state='active', known_by=excluded.known_by, links=excluded.links, source=excluded.source, "
                "reveal_condition=excluded.reveal_condition, record_version=ledger.record_version+1, "
                "source_message_uid=excluded.source_message_uid, source_swipe_uid=excluded.source_swipe_uid, "
                "source_revision=excluded.source_revision, source_state_version=excluded.source_state_version, "
                "content_hash=excluded.content_hash",
                (rec["record_uid"], branch_uid, key, rec["rec_type"], rec["field_path"], rec["scope"],
                 rec["ref_event_uid"], rec["was_value"], rec["now_value"], rec["cause"],
                 rec.get("when_day"), rec.get("when_clock"), rec["certainty"],
                 rec["assertion_status"], rec["known_by"], rec.get("links") or "", rec["source"], rec["reveal_condition"],
                 rec["source_message_uid"], rec["source_swipe_uid"], rec["source_revision"],
                 rec.get("source_state_version"), rec["content_hash"]))

    def _verify_staged(self, branch_uid, staged):
        for key, rec in staged.items():
            rows = self.db.query("SELECT record_uid, content_hash, source_message_uid, source_swipe_uid, "
                                 "source_revision, source_state_version FROM ledger "
                                 "WHERE branch_uid=? AND idempotency_key=?",
                                 (branch_uid, key))
            if len(rows) != 1:
                return False
            if rows[0]["content_hash"] != rec["content_hash"]:
                return False
            if rows[0]["record_uid"] != rec["record_uid"]:
                return False
            for field in ("source_message_uid","source_swipe_uid","source_revision","source_state_version"):
                if rows[0][field] != rec.get(field):
                    return False
        return True

    def _rollback(self, pre_image):
        # Полное восстановление pre-image: UPDATE существующих (по branch_uid+key),
        # INSERT отсутствующих, DELETE новых. Ловим реальные sqlite3.Error.
        # Бросает StorageError, если полное восстановление невозможно после всех попыток.
        cols = ["record_uid","branch_uid","entity_uid","idempotency_key","rec_type","field_path",
                "scope","ref_event_uid","was_value","now_value","cause","when_day","when_clock",
                "certainty","assertion_status","lifecycle_state","known_by","links","source",
                "reveal_condition","record_version","source_message_uid","source_swipe_uid",
                "source_revision","source_state_version","content_hash"]
        set_cols = [c for c in cols if c != "idempotency_key"]
        set_clause = ", ".join("%s=?" % c for c in set_cols)
        insert_cols = ", ".join(cols)
        insert_ph = ", ".join("?" for _ in cols)
        last_err = None
        for attempt in range(ROLLBACK_MAX_RETRIES):
            try:
                for key, prev in pre_image.items():
                    # branch_uid: из pre-image, иначе из ключа (branch_uid|type:id|field|ref|swipe).
                    branch = prev.get("branch_uid") if prev else key.split("|", 1)[0]
                    if prev is None:
                        self.db.exec("DELETE FROM ledger WHERE idempotency_key=? AND branch_uid=?",
                                     (key, branch))
                    else:
                        vals = [prev.get(c) for c in set_cols]
                        cur = self.db.exec(
                            "UPDATE ledger SET " + set_clause +
                            " WHERE idempotency_key=? AND branch_uid=?",
                            vals + [key, branch])
                        if cur.rowcount == 0:
                            # Строка отсутствует (была удалена) — восстанавливаем INSERT.
                            self.db.exec(
                                "INSERT INTO ledger (" + insert_cols + ") VALUES (" + insert_ph + ")",
                                [prev.get(c) for c in cols])
                return
            except sqlite3.Error as e:
                last_err = e
                continue
        raise StorageError("rollback failed after %d attempts: %s" % (ROLLBACK_MAX_RETRIES, last_err))

    # ---------- восстановление при запуске ----------
    def _recover_on_startup(self):
        txids = self.db.query("SELECT DISTINCT txid FROM wal WHERE state NOT IN ('committed','rolled_back')")
        for row in txids:
            txid = row["txid"]
            last = self._tx_last_state(txid)
            entries = self.db.query("SELECT * FROM wal WHERE txid=? ORDER BY seq", (txid,))
            branch = entries[0]["branch_uid"] if entries else None
            payload = self._tx_payload(txid)
            staged = payload.get("staged", {})
            pre_image = payload.get("pre_image", {})
            expected = payload.get("expected_version")

            if last == "prepared":
                try:
                    self._rollback(pre_image)
                    self._wal(txid, "rolled_back", branch, {"pre_image": pre_image})
                except StorageError:
                    self._wal(txid, "needs_manual", branch,
                              {"pre_image": pre_image, "reason": "rollback failed"})
                continue

            if last in ("applied", "verified"):
                all_present = bool(staged) and self._verify_staged(branch, staged) if branch else False
                if all_present:
                    # данные записаны; версия могла не успеть обновиться
                    cur = self.get_state_version(branch) if branch else None
                    if expected is not None and cur == expected:
                        self.db.exec("UPDATE branches SET state_version = state_version + 1 WHERE branch_uid=? AND state_version=?",
                                     (branch, expected))
                        self._wal(txid, "committed", branch, {"pre_image": pre_image})
                    else:
                        # Версия уже изменена другой транзакцией — не помечаем committed,
                        # иначе последующие транзакции увидят устаревшую версию.
                        self._wal(txid, "needs_manual", branch,
                                  {"pre_image": pre_image, "reason": "version mismatch", "cur": cur, "expected": expected})
                else:
                    try:
                        self._rollback(pre_image)
                        self._wal(txid, "rolled_back", branch, {"pre_image": pre_image})
                    except StorageError:
                        self._wal(txid, "needs_manual", branch,
                                  {"pre_image": pre_image, "reason": "rollback failed"})

    # ---------- lifecycle (transactional across every source projection) ----------
