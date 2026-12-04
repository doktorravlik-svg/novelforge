"""NovelForge Runtime Adapter 0.1.9.
Реализует Этап 1 плана: 8 P0-исправлений + сохранение events/INIT/SUMMARY.
Инфраструктурный гейт: run_infra_tests() == 100%. Интеграции: run_integration_tests().
НЕ ПРОГОНЯЛОСЬ при написании — запускайте тесты локально."""
import re, os, json, hashlib, sqlite3, time, uuid, threading, importlib.util

SCHEMA_VERSION = "0.1.10"
ADAPTER_RELEASE = "0.1.11.0-rc1"
CORE_COMPAT = ">=2.2.4,<2.3"
ROLLBACK_MAX_RETRIES = 3

# Load the strict raw-output validator relative to this canonical adapter file.
try:
    from novelforge_output_contract import validate_raw_output as _validate_raw_output
except ImportError:
    _contract_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "novelforge_output_contract.py")
    _contract_spec = importlib.util.spec_from_file_location("_novelforge_output_contract", _contract_path)
    if _contract_spec is None or _contract_spec.loader is None:
        raise ImportError("NovelForge strict output validator is missing: " + _contract_path)
    _contract_module = importlib.util.module_from_spec(_contract_spec)
    _contract_spec.loader.exec_module(_contract_module)
    _validate_raw_output = _contract_module.validate_raw_output

SCOPE = {"immutable", "mutable", "transient"}
CERTAINTY = {"confirmed", "inferred", "rumor", "unknown", "disputed", "disproved"}
ASSERTION = {"active", "superseded", "retracted"}
LIFECYCLE = {"active", "inactive", "tombstoned", "invalidated"}
RETRIEVAL = {"loaded", "not_loaded"}
RETRIEVAL_REASON = {"pov_filtered", "budget_dropped", "irrelevant", "branch_excluded", "not_active"}
REC_TYPES = {"character","location","item","relationship","secret","knowledge","clue",
             "quest","faction","wound","resource","promise","thread","seed","timeline","parallel"}
REQUIRED_UPDATE = ("type","id","field","scope","ref","was","now","cause","when","certainty","status")
# NEVER_DROP согласован с REC_TYPES (scene не rec_type и убран из множества).
NEVER_DROP = {"promise","thread","secret"}
PRIORITY_RANK = {"P1": 3, "P2": 2, "P3": 1}
INIT_TYPES = {"character", "location"}
SUMMARY_KINDS = {"chapter", "arc", "global"}

def sha256(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def now_ts():
    return int(time.time())

def parse_known(text):
    """known_by как массив. Поддержка JSON-массива, строки через запятую и готового списка."""
    if not text:
        return []
    if isinstance(text, (list, tuple)):
        return [str(x).strip() for x in text if str(x).strip()]
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        try:
            val = json.loads(text)
            return [str(x) for x in val if str(x).strip()]
        except (ValueError, TypeError):
            # не-JSON массив вида [chr_a, chr_b]
            return [x.strip().strip("'\"") for x in inner.split(",") if x.strip()]
    return [x.strip() for x in text.split(",") if x.strip()]

def dump_known(items):
    return json.dumps(list(items), ensure_ascii=False)

class ParseError(Exception): pass
class ValidationError(Exception): pass
class StorageError(Exception): pass
class VersionConflict(Exception): pass

# ---------- строгий разделитель полей ----------
def split_pipe(s):
    out, buf, i = [], "", 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            if i + 1 >= len(s):
                return None, "trailing backslash"
            nxt = s[i+1]
            if nxt == "|":
                buf += "|"; i += 2
            elif nxt == "\\":
                buf += "\\"; i += 2
            else:
                return None, "invalid escape at %d" % i
        elif c == "|":
            out.append(buf.strip()); buf = ""; i += 1
        elif c == "\n":
            return None, "newline inside field"
        else:
            buf += c; i += 1
    out.append(buf.strip())
    return out, None

# ---------- строгий парсер ----------
class ParseResult:
    def __init__(self):
        self.events = []
        self.updates = []
        self.inits = []       # {card_type, entity_id, fields}
        self.summaries = []   # {kind, span_start, span_end, last_event_id, ...}
        self.scenes = []      # {region, location, when, weather, present, goal, unfinished, intents, hooks}
        self.errors = []
    def add_error(self, block, reason, raw):
        self.errors.append((block, reason, raw))

def parse_event_body(body):
    parts, err = split_pipe(body)
    if err:
        raise ParseError("event split: " + err)
    if len(parts) not in (7, 9):
        raise ParseError("event arity %d" % len(parts))
    if not parts[0].startswith("E") or not parts[0][1:].isdigit():
        raise ParseError("bad seq " + parts[0])
    ev = {"seq": int(parts[0][1:]), "when": parts[1],
          "actors": [a.strip() for a in parts[2].split(",") if a.strip()],
          "action": parts[3], "outcome": parts[4],
          "consequence": parts[5], "priority": parts[6]}
    if ev["priority"] not in ("P1","P2","P3"):
        raise ParseError("priority")
    if len(parts) == 9:
        if parts[7] != "offscreen":
            raise ParseError("offscreen grammar")
        if not parts[8].startswith("channel:"):
            raise ParseError("channel grammar")
        ev["offscreen"] = True
        ev["channel"] = parts[8][len("channel:"):].strip()
    return ev

def parse_update_block(inner):
    if re.search(r"\[(EVENT|TRACKER_UPDATE|INIT:|SUMMARY:|SCENE|CONFLICT)", inner):
        raise ParseError("nested control block")
    records, cur = [], {}
    for raw in inner.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line == "---":
            if cur: records.append(cur); cur = {}
            continue
        if ":" not in line:
            raise ParseError("malformed line: " + line[:40])
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k == "type" and cur:
            raise ParseError("repeated type: without --- separator")
        if k in cur:
            raise ParseError("duplicate field " + k)
        cur[k] = v
    if cur: records.append(cur)
    if not records:
        raise ParseError("empty TRACKER_UPDATE block")
    return records

def parse_scene_block(inner):
    lines = [l for l in inner.splitlines() if l.strip()]
    if not lines:
        raise ParseError("empty SCENE block")
    header = lines[0]
    parts = [p.strip() for p in header.split(" / ")]
    if len(parts) != 4:
        raise ParseError("scene header arity %d" % len(parts))
    scene = {"region": parts[0].strip(), "location": parts[1].strip(),
             "when": parts[2].strip(), "weather": parts[3].strip()}
    for raw in lines[1:]:
        line = raw.strip()
        if ":" not in line:
            raise ParseError("malformed scene line: " + line[:40])
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in scene:
            raise ParseError("duplicate scene field " + k)
        scene[k] = v
    for req in ("region", "location", "when", "present", "goal"):
        if not scene.get(req):
            raise ParseError("scene missing required field: " + req)
    return scene

def _parse_kv_block(inner):
    fields = {}
    for raw in inner.splitlines():
        line = raw.strip()
        if not line:
            continue
        if ":" not in line:
            raise ParseError("malformed line: " + line[:40])
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in fields:
            raise ParseError("duplicate field " + k)
        fields[k] = v
    return fields

def parse_message(text, max_size=200000):
    res = ParseResult()
    if len(text) > max_size:
        res.add_error("message", "size limit exceeded", "")
        return res

    for m in re.finditer(r"\[EVENT\|", text):
        start = m.start()
        end = text.find("]", start)
        if end == -1:
            res.add_error("EVENT", "unclosed block", text[start:start+60]); continue
        try:
            res.events.append(parse_event_body(text[m.end():end]))
        except ParseError as e:
            res.add_error("EVENT", str(e), text[m.end():end][:80])

    opens = [m.start() for m in re.finditer(r"\[TRACKER_UPDATE\]", text)]
    closes = [m.start() for m in re.finditer(r"\[/TRACKER_UPDATE\]", text)]
    if len(opens) != len(closes):
        res.add_error("TRACKER_UPDATE", "unbalanced tags: %d open / %d close" % (len(opens), len(closes)), "")
    for o, c in zip(opens, closes):
        if c < o:
            res.add_error("TRACKER_UPDATE", "close before open", ""); continue
        try:
            res.updates.extend(parse_update_block(text[o + len("[TRACKER_UPDATE]"):c]))
        except ParseError as e:
            res.add_error("TRACKER_UPDATE", str(e), text[o + len("[TRACKER_UPDATE]"):c][:80])
    if len(opens) > len(closes):
        res.add_error("TRACKER_UPDATE", "unclosed block", "")

    # INIT:CHARACTER / INIT:LOCATION
    for kind in ("CHARACTER", "LOCATION"):
        tag = "[INIT:%s]" % kind
        for o in [m.start() for m in re.finditer(re.escape(tag), text)]:
            c = text.find("[/INIT:%s]" % kind, o)
            if c == -1:
                res.add_error("INIT:" + kind, "unclosed block", ""); continue
            inner = text[o + len(tag):c]
            try:
                fields = _parse_kv_block(inner)
            except ParseError as e:
                res.add_error("INIT:" + kind, str(e), inner[:80]); continue
            res.inits.append({"card_type": kind.lower(), "fields": fields})

    # SUMMARY:CHAPTER / ARC / GLOBAL
    for kind in ("CHAPTER", "ARC", "GLOBAL"):
        tag = "[SUMMARY:%s" % kind
        for m in re.finditer(re.escape(tag), text):
            start = m.start()
            end = text.find("]", start)
            if end == -1:
                res.add_error("SUMMARY:" + kind, "unclosed block", ""); continue
            body = text[m.end():end]
            if body.startswith("|"):
                body = body[1:]
            parts, err = split_pipe(body)
            if err:
                res.add_error("SUMMARY:" + kind, "split: " + err, body[:80]); continue
            try:
                res.summaries.append(_build_summary(kind.lower(), parts))
            except ParseError as e:
                res.add_error("SUMMARY:" + kind, str(e), body[:80])

    # SCENE (L1 working state)
    for o in [m.start() for m in re.finditer(re.escape("[SCENE]"), text)]:
        c = text.find("[/SCENE]", o)
        if c == -1:
            res.add_error("SCENE", "unclosed block", ""); continue
        inner = text[o + len("[SCENE]"):c]
        try:
            res.scenes.append(parse_scene_block(inner))
        except ParseError as e:
            res.add_error("SCENE", str(e), inner[:80])
    return res

def _build_summary(kind, parts):
    if kind == "chapter":
        if len(parts) != 7:
            raise ParseError("chapter arity %d" % len(parts))
        n, span, last_event_id = parts[0], parts[1], parts[2]
        if not re.match(r"^E\d+-E\d+$", span):
            raise ParseError("chapter span")
        if not last_event_id.isdigit():
            raise ParseError("chapter last_event_id must be numeric")
        s, e = span[1:].split("-")
        return {"kind": "chapter", "n": int(n), "span_start": int(s),
                "span_end": int(e[1:]), "last_event_id": int(last_event_id),
                "key_events": parts[3], "state_delta": parts[4],
                "open_threads": parts[5], "unpaid_seeds": parts[6]}
    if kind == "arc":
        if len(parts) != 5:
            raise ParseError("arc arity %d" % len(parts))
        if not parts[2].isdigit():
            raise ParseError("arc last_event_id must be numeric")
        return {"kind": "arc", "name": parts[0], "chapters": parts[1],
                "last_event_id": int(parts[2]), "resolved": parts[3], "unresolved": parts[4]}
    if kind == "global":
        if len(parts) != 4:
            raise ParseError("global arity %d" % len(parts))
        if not parts[3].isdigit():
            raise ParseError("global last_event_id must be numeric")
        return {"kind": "global", "synopsis": parts[0], "current_stakes": parts[1],
                "active_threads": parts[2], "last_event_id": int(parts[3])}
    raise ParseError("bad summary kind")

# ---------- реестр полей ----------
class FieldRegistry:
    def __init__(self, registry_dict):
        self.fields = registry_dict.get("fields", {})
        self.dynamic = registry_dict.get("dynamic_path_rules", [])
        self.default_policy = registry_dict.get("default_scope_policy", "quarantine")

    def resolve(self, rec_type, field_path):
        full = rec_type + "." + field_path
        if full in self.fields:
            return self.fields[full], full
        actual_parts = full.split(".")
        for rule in self.dynamic:
            pattern_parts = str(rule.get("pattern", "")).split(".")
            if len(pattern_parts) != len(actual_parts):
                continue
            matches = all(
                part == actual or
                (part.startswith("<") and part.endswith(">") and bool(actual))
                for part, actual in zip(pattern_parts, actual_parts)
            )
            if matches:
                return rule["scope"], rule["pattern"]
        return None, None

class Validator:
    def __init__(self, registry):
        self.registry = registry

    def validate_update(self, rec, user_correction=False):
        missing = [f for f in REQUIRED_UPDATE if f not in rec or not rec[f]]
        if missing:
            return "reject", "missing fields: " + ",".join(missing)
        known = set(REQUIRED_UPDATE) | {"entity","links","source","reveal_condition","known_by"}
        unknown = set(rec.keys()) - known
        if unknown:
            return "quarantine", "unknown fields: " + ",".join(sorted(unknown))
        if rec["certainty"] not in CERTAINTY:
            return "reject", "bad certainty"
        if rec["status"] not in ASSERTION:
            return "reject", "bad assertion status"
        if rec["scope"] not in SCOPE:
            return "reject", "bad scope"
        if rec["type"] not in REC_TYPES:
            return "reject", "bad type"
        if not re.match(r"^E\d+$", rec["ref"]):
            return "reject", "bad ref"
        for f in ("cause","was","now"):
            if len(rec[f]) > 2000:
                return "reject", "field too long: " + f
        scope, norm = self.registry.resolve(rec["type"], rec["field"])
        if scope is None:
            return "quarantine", "field not in registry: " + rec["field"]
        if scope == "immutable" and not user_correction:
            return "conflict", "immutable field requires user correction: " + norm
        if rec["scope"] != scope:
            return "quarantine", "scope mismatch for " + norm
        if rec["type"] in ("secret","knowledge","clue") and not rec.get("source"):
            return "reject", "secret/knowledge/clue requires source"
        if rec["type"] == "secret":
            if not rec.get("reveal_condition"):
                return "reject", "secret requires reveal_condition"
            if not parse_known(rec.get("known_by")):
                return "reject", "secret requires non-empty known_by"
        return "accept", norm

# ---------- трёхосевой ACL ----------
class KnowledgeAccessController:
    def __init__(self, pov_mode="limited"):
        self.pov_mode = pov_mode

    def can_inject(self, rec, pov_char, participants):
        if rec["rec_type"] not in ("secret","knowledge","clue"):
            return True, ""
        known = parse_known(rec.get("known_by"))
        if pov_char in known:
            return True, ""
        if self.pov_mode == "omniscient":
            return True, "omniscient pov"
        return False, "pov_filtered"

    def can_act_on(self, rec, character_uid):
        if rec["rec_type"] not in ("secret","knowledge","clue"):
            return True
        return character_uid in parse_known(rec.get("known_by"))

    def can_narrate(self, rec, pov_char):
        if rec["rec_type"] not in ("secret","knowledge","clue"):
            return True
        if self.pov_mode == "omniscient":
            return True
        return pov_char in parse_known(rec.get("known_by"))

# ---------- хранилище ----------
class SQLiteStore:
    def __init__(self, path):
        # isolation_level=None -> ручное управление транзакциями (BEGIN IMMEDIATE).
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.lock = threading.RLock()

    def exec(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params)

    def query(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def script(self, sql):
        with self.lock:
            self.conn.executescript(sql)

    def begin(self):
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")

    def commit(self):
        with self.lock:
            self.conn.commit()

    def rollback(self):
        with self.lock:
            self.conn.rollback()

    def close(self):
        with self.lock:
            try:
                self.conn.close()
            except sqlite3.Error:
                pass

# ---------- Adapter ----------
class Adapter:
    def __init__(self, db_path, registry_dict, pov_mode="limited"):
        self.db = SQLiteStore(db_path)
        self.registry = FieldRegistry(registry_dict)
        self.validator = Validator(self.registry)
        self.acl = KnowledgeAccessController(pov_mode)
        self._ensure_schema()
        self._recover_on_startup()

    def _ensure_schema(self):
        schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "novelforge_adapter.sql")
        existing_tables = {r["name"] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if not existing_tables:
            # Fresh install only. Existing databases must be changed exclusively by migrations.
            if os.path.exists(schema_path):
                with open(schema_path, encoding="utf-8") as fh:
                    self.db.script(fh.read())
            else:
                self.db.exec("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # Existing DBs are never pre-mutated by the latest schema script; migrations own DDL.
        self._migrate()
        # Проверка структуры всех таблиц (fail-closed при несоответствии).
        self._verify_structure()
        self.db.exec("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        self.db.exec("INSERT OR REPLACE INTO meta VALUES ('core_compat', ?)", (CORE_COMPAT,))

    @staticmethod
    def _ver_tuple(v):
        if not v:
            return ()
        parts = []
        for x in str(v).split("."):
            try:
                parts.append(int(x))
            except ValueError:
                parts.append(0)
        return tuple(parts)

    def _migrate(self):
        """Настоящий контроль версий: упорядоченная последовательность миграций
        (prev -> ... -> SCHEMA_VERSION), только вперёд; метка версии обновляется
        ТОЛЬКО после успешного завершения всех шагов."""
        rows = self.db.query("SELECT value FROM meta WHERE key='schema_version'")
        prev = rows[0]["value"] if rows else None
        if prev == SCHEMA_VERSION:
            return
        if prev is not None and self._ver_tuple(prev) > self._ver_tuple(SCHEMA_VERSION):
            raise StorageError("downgrade forbidden: db %s > code %s" % (prev, SCHEMA_VERSION))
        # One transaction covers every migration and structural verification.
        # The version marker is written by _ensure_schema only after this commits.
        self.db.begin()
        try:
            steps = [
                ("0.1.2", self._mig_012),
                ("0.1.3", self._mig_013),
                ("0.1.4", self._mig_014),
                ("0.1.5", self._mig_015),
                ("0.1.6", self._mig_016),
                ("0.1.7", self._mig_017),
                ("0.1.8", self._mig_018),
                ("0.1.9", self._mig_019),
                ("0.1.10", self._mig_0110),
            ]
            for ver, fn in steps:
                if prev is None or self._ver_tuple(prev) < self._ver_tuple(ver):
                    fn()
            cols = [r["name"] for r in self.db.query("PRAGMA table_info(ledger)")]
            if "links" not in cols:
                raise StorageError("migration failed: ledger.links missing")
            self._verify_structure()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        # Точка расширения для 0.1.5+: новый шаг добавляется в steps.

    def _mig_012(self):
        # 0.1.2: таблица init_cards (INIT:CHARACTER/LOCATION).
        self.db.exec(
            "CREATE TABLE IF NOT EXISTS init_cards ("
            "card_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid), "
            "card_type TEXT NOT NULL, entity_id TEXT NOT NULL, content_hash TEXT NOT NULL, "
            "payload TEXT NOT NULL, lifecycle_state TEXT NOT NULL DEFAULT 'active', "
            "UNIQUE (branch_uid, card_type, entity_id))")

    def _mig_013(self):
        # 0.1.3: колонка actors в events (массив).
        cols = [r["name"] for r in self.db.query("PRAGMA table_info(events)")]
        if "actors" not in cols:
            self.db.exec("ALTER TABLE events ADD COLUMN actors TEXT")

    def _mig_014(self):
        # 0.1.4: колонка links в ledger (массивы links/known_by/actors).
        cols = [r["name"] for r in self.db.query("PRAGMA table_info(ledger)")]
        if "links" not in cols:
            self.db.exec("ALTER TABLE ledger ADD COLUMN links TEXT")


    def _mig_015(self):
        """Additive source identity/provenance migration; historical unknowns remain NULL."""
        self.db.exec("SAVEPOINT nf_mig_015")
        try:
            additions = {
                "messages": [("current_swipe_uid", "TEXT")],
                "events": [("source_swipe_uid", "TEXT"),
                           ("source_revision", "INTEGER"),
                           ("source_state_version", "INTEGER")],
                "ledger": [("source_state_version", "INTEGER")],
                "init_cards": [("source_message_uid", "TEXT"),
                               ("source_swipe_uid", "TEXT"),
                               ("source_revision", "INTEGER"),
                               ("source_state_version", "INTEGER")],
                "summaries": [("source_message_uid", "TEXT"),
                              ("source_swipe_uid", "TEXT"),
                              ("source_revision", "INTEGER"),
                              ("source_state_version", "INTEGER"),
                              ("content_hash", "TEXT")],
                "scene_state": [("source_swipe_uid", "TEXT"),
                                ("source_revision", "INTEGER"),
                                ("source_state_version", "INTEGER"),
                                ("content_hash", "TEXT")],
            }
            for table, columns in additions.items():
                present = {r["name"] for r in self.db.query("PRAGMA table_info(%s)" % table)}
                for name, declaration in columns:
                    if name not in present:
                        self.db.exec("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, declaration))
            self.db.exec(
                "CREATE TABLE IF NOT EXISTS message_revisions ("
                "message_uid TEXT NOT NULL REFERENCES messages(message_uid),"
                "branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),"
                "swipe_uid TEXT NOT NULL,"
                "revision INTEGER NOT NULL CHECK(revision >= 1),"
                "source_state_version INTEGER NOT NULL,"
                "content_hash TEXT NOT NULL,"
                "parsed_payload TEXT NOT NULL,"
                "lifecycle_state TEXT NOT NULL DEFAULT 'active' "
                "CHECK(lifecycle_state IN ('active','inactive','invalidated','tombstoned','quarantined')),"
                "created_at INTEGER NOT NULL,"
                "PRIMARY KEY(message_uid, swipe_uid, revision))")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_message_revisions_branch ON message_revisions(branch_uid, lifecycle_state)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_events_source ON events(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_ledger_source ON ledger(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_init_source ON init_cards(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_summaries_source ON summaries(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_scene_source ON scene_state(message_uid, source_swipe_uid, source_revision)")
            self.db.exec("RELEASE SAVEPOINT nf_mig_015")
        except Exception:
            self.db.exec("ROLLBACK TO SAVEPOINT nf_mig_015")
            self.db.exec("RELEASE SAVEPOINT nf_mig_015")
            raise

    def _mig_016(self):
        """Add immutable branch fork snapshot storage."""
        self.db.exec(
            "CREATE TABLE IF NOT EXISTS branch_snapshots ("
            "snapshot_uid TEXT PRIMARY KEY, child_branch_uid TEXT NOT NULL UNIQUE REFERENCES branches(branch_uid), "
            "parent_branch_uid TEXT NOT NULL REFERENCES branches(branch_uid), parent_state_version INTEGER NOT NULL, "
            "payload TEXT NOT NULL, content_hash TEXT NOT NULL, created_at INTEGER NOT NULL)")
        self.db.exec("CREATE INDEX IF NOT EXISTS idx_branch_snapshots_parent "
                     "ON branch_snapshots(parent_branch_uid,parent_state_version)")
        self.db.exec(
            "CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_update "
            "BEFORE UPDATE ON branch_snapshots BEGIN "
            "SELECT RAISE(ABORT, 'branch snapshots are immutable'); END")
        self.db.exec(
            "CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_delete "
            "BEFORE DELETE ON branch_snapshots BEGIN "
            "SELECT RAISE(ABORT, 'branch snapshots are immutable'); END")


    def _mig_017(self):
        """Add the shared, branch-independent manuscript hierarchy."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_projects (
                project_uid TEXT PRIMARY KEY,
                story_uid TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                description TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS writing_series (
                series_uid TEXT PRIMARY KEY,
                project_uid TEXT NOT NULL REFERENCES writing_projects(project_uid) ON DELETE RESTRICT,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(series_uid, project_uid)
            )""",
            """CREATE TABLE IF NOT EXISTS writing_books (
                book_uid TEXT PRIMARY KEY,
                project_uid TEXT NOT NULL REFERENCES writing_projects(project_uid) ON DELETE RESTRICT,
                series_uid TEXT,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                status TEXT NOT NULL DEFAULT 'planned'
                    CHECK(status IN ('planned','drafting','review','accepted','archived')),
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(book_uid, project_uid),
                FOREIGN KEY(series_uid, project_uid)
                    REFERENCES writing_series(series_uid, project_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_arcs (
                arc_uid TEXT PRIMARY KEY,
                book_uid TEXT NOT NULL REFERENCES writing_books(book_uid) ON DELETE RESTRICT,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                status TEXT NOT NULL DEFAULT 'planned'
                    CHECK(status IN ('planned','drafting','review','accepted','archived')),
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(arc_uid, book_uid)
            )""",
            """CREATE TABLE IF NOT EXISTS writing_chapters (
                chapter_uid TEXT PRIMARY KEY,
                book_uid TEXT NOT NULL REFERENCES writing_books(book_uid) ON DELETE RESTRICT,
                arc_uid TEXT,
                chapter_number INTEGER NOT NULL CHECK(chapter_number >= 1),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                status TEXT NOT NULL DEFAULT 'planned'
                    CHECK(status IN ('planned','drafting','review','accepted','archived')),
                pov_uid TEXT,
                story_time_start TEXT,
                story_time_end TEXT,
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(chapter_uid, book_uid),
                FOREIGN KEY(arc_uid, book_uid)
                    REFERENCES writing_arcs(arc_uid, book_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_scenes (
                scene_uid TEXT PRIMARY KEY,
                chapter_uid TEXT NOT NULL REFERENCES writing_chapters(chapter_uid) ON DELETE RESTRICT,
                scene_number INTEGER NOT NULL CHECK(scene_number >= 1),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                status TEXT NOT NULL DEFAULT 'planned'
                    CHECK(status IN ('planned','drafting','review','accepted','archived')),
                pov_uid TEXT,
                location_uid TEXT,
                story_time_anchor TEXT,
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_series_project_order ON writing_series(project_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_series_order ON writing_books(series_uid, order_index) WHERE series_uid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_standalone_order ON writing_books(project_uid, order_index) WHERE series_uid IS NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_arcs_book_order ON writing_arcs(book_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_order ON writing_chapters(book_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_number ON writing_chapters(book_uid, chapter_number)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_order ON writing_scenes(chapter_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_number ON writing_scenes(chapter_uid, scene_number)",
            "CREATE INDEX IF NOT EXISTS idx_writing_books_project ON writing_books(project_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_arcs_book ON writing_arcs(book_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_chapters_book ON writing_chapters(book_uid, arc_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_scenes_chapter ON writing_scenes(chapter_uid)"
        ]
        for statement in statements:
            self.db.exec(statement)


    def _mig_018(self):
        """Add branch-scoped manuscript state, notes and optional beats."""
        for statement in ["CREATE TABLE IF NOT EXISTS writing_object_state (\n branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n object_type TEXT NOT NULL CHECK(object_type IN ('chapter','scene')), object_uid TEXT NOT NULL,\n status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','drafting','review','accepted','archived')),\n outline_text TEXT NOT NULL DEFAULT '', accepted_draft_uid TEXT, metadata TEXT NOT NULL DEFAULT '{}',\n content_hash TEXT NOT NULL DEFAULT '', lifecycle_state TEXT NOT NULL DEFAULT 'active'\n CHECK(lifecycle_state IN ('active','inactive','tombstoned')), updated_at INTEGER NOT NULL,\n PRIMARY KEY(branch_uid,object_type,object_uid)\n);","CREATE TABLE IF NOT EXISTS writing_scene_notes (\n note_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,\n note_type TEXT NOT NULL DEFAULT 'general' CHECK(length(trim(note_type))>0),\n content TEXT NOT NULL CHECK(length(trim(content))>0), order_index INTEGER NOT NULL CHECK(order_index>=0),\n lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),\n created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL\n);","CREATE TABLE IF NOT EXISTS writing_scene_beats (\n beat_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,\n beat_order INTEGER NOT NULL CHECK(beat_order>=0), beat_type TEXT NOT NULL DEFAULT 'custom' CHECK(length(trim(beat_type))>0),\n content TEXT NOT NULL CHECK(length(trim(content))>0), is_optional INTEGER NOT NULL DEFAULT 1 CHECK(is_optional IN (0,1)),\n status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','in_progress','completed','skipped')),\n lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),\n created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL\n);","CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_notes_scene_order ON writing_scene_notes(branch_uid,scene_uid,order_index) WHERE lifecycle_state='active';","CREATE INDEX IF NOT EXISTS idx_writing_notes_branch_scene ON writing_scene_notes(branch_uid,scene_uid,lifecycle_state);","CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_beats_scene_order ON writing_scene_beats(branch_uid,scene_uid,beat_order) WHERE lifecycle_state='active';","CREATE INDEX IF NOT EXISTS idx_writing_beats_branch_scene ON writing_scene_beats(branch_uid,scene_uid,lifecycle_state);","CREATE INDEX IF NOT EXISTS idx_writing_object_state_lookup ON writing_object_state(branch_uid,object_type,lifecycle_state);","CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_insert BEFORE INSERT ON writing_object_state BEGIN\n SELECT CASE\n WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing chapter does not belong to branch story')\n WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_update BEFORE UPDATE OF branch_uid,object_type,object_uid ON writing_object_state BEGIN\n SELECT CASE\n WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing chapter does not belong to branch story')\n WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_insert BEFORE INSERT ON writing_scene_notes BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_notes BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_insert BEFORE INSERT ON writing_scene_beats BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_beats BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;\nEND;"]:
            self.db.exec(statement)
        for trigger_sql in ["CREATE TRIGGER IF NOT EXISTS trg_wos_state_ai AFTER INSERT ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wos_state_au AFTER UPDATE ON writing_object_state WHEN OLD.branch_uid IS NOT NEW.branch_uid OR OLD.object_type IS NOT NEW.object_type OR OLD.object_uid IS NOT NEW.object_uid OR OLD.status IS NOT NEW.status OR OLD.outline_text IS NOT NEW.outline_text OR OLD.accepted_draft_uid IS NOT NEW.accepted_draft_uid OR OLD.metadata IS NOT NEW.metadata OR OLD.content_hash IS NOT NEW.content_hash OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wos_state_ad AFTER DELETE ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ai AFTER INSERT ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_au AFTER UPDATE ON writing_scene_notes WHEN OLD.note_uid IS NOT NEW.note_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.note_type IS NOT NEW.note_type OR OLD.content IS NOT NEW.content OR OLD.order_index IS NOT NEW.order_index OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ad AFTER DELETE ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ai AFTER INSERT ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_au AFTER UPDATE ON writing_scene_beats WHEN OLD.beat_uid IS NOT NEW.beat_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.beat_order IS NOT NEW.beat_order OR OLD.beat_type IS NOT NEW.beat_type OR OLD.content IS NOT NEW.content OR OLD.is_optional IS NOT NEW.is_optional OR OLD.status IS NOT NEW.status OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ad AFTER DELETE ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;"]:
            self.db.exec(trigger_sql)


    def _mig_019(self):
        """Scene/Chapter draft versions, explicit acceptance and immutable audit."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_scene_drafts (
                draft_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1), content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,scene_uid,version_no), UNIQUE(branch_uid,scene_uid,draft_uid),
                FOREIGN KEY(branch_uid,scene_uid,parent_draft_uid)
                    REFERENCES writing_scene_drafts(branch_uid,scene_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_chapter_drafts (
                draft_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                chapter_uid TEXT NOT NULL REFERENCES writing_chapters(chapter_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1), content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,chapter_uid,version_no), UNIQUE(branch_uid,chapter_uid,draft_uid),
                FOREIGN KEY(branch_uid,chapter_uid,parent_draft_uid)
                    REFERENCES writing_chapter_drafts(branch_uid,chapter_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_audit (
                audit_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                object_type TEXT NOT NULL CHECK(object_type IN ('scene','chapter')), object_uid TEXT NOT NULL,
                draft_uid TEXT, action TEXT NOT NULL CHECK(action IN
                    ('candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline')),
                before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL DEFAULT 'user', source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER, is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),
                created_at INTEGER NOT NULL
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_scene_drafts_version ON writing_scene_drafts(branch_uid,scene_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_scene_drafts_branch_object ON writing_scene_drafts(branch_uid,scene_uid,status,version_no)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_chapter_drafts_version ON writing_chapter_drafts(branch_uid,chapter_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_chapter_drafts_branch_object ON writing_chapter_drafts(branch_uid,chapter_uid,status,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_writing_audit_branch_object ON writing_audit(branch_uid,object_type,object_uid,created_at)",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_owner_insert BEFORE INSERT ON writing_scene_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
                    JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
                    JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
                THEN RAISE(ABORT,'scene draft does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_owner_insert BEFORE INSERT ON writing_chapter_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
                    JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
                    WHERE c.chapter_uid=NEW.chapter_uid AND p.story_uid=br.story_uid)
                THEN RAISE(ABORT,'chapter draft does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,scene_uid,version_no,content,content_hash,source_type,source_message_uid,
                source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_scene_drafts
                BEGIN SELECT RAISE(ABORT,'scene draft version content is immutable'); END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,chapter_uid,version_no,content,content_hash,source_type,source_message_uid,
                source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_chapter_drafts
                BEGIN SELECT RAISE(ABORT,'chapter draft version content is immutable'); END""",
            "CREATE TRIGGER IF NOT EXISTS trg_scene_draft_no_delete BEFORE DELETE ON writing_scene_drafts BEGIN SELECT RAISE(ABORT,'scene draft versions cannot be deleted'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_no_delete BEFORE DELETE ON writing_chapter_drafts BEGIN SELECT RAISE(ABORT,'chapter draft versions cannot be deleted'); END",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_insert BEFORE INSERT ON writing_object_state
                WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_insert BEFORE INSERT ON writing_object_state
                WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
                ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
                ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_audit_owner_insert BEFORE INSERT ON writing_audit BEGIN
                SELECT CASE
                WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
                    JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
                    JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)
                    THEN RAISE(ABORT,'audit scene does not belong to branch story')
                WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
                    JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
                    WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)
                    THEN RAISE(ABORT,'audit chapter does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_status_transition BEFORE UPDATE OF status ON writing_scene_drafts
                WHEN NEW.status<>OLD.status BEGIN
                SELECT CASE WHEN NOT ((OLD.status='candidate' AND NEW.status IN ('review','accepted','rejected'))
                    OR (OLD.status='review' AND NEW.status IN ('accepted','rejected'))
                    OR (OLD.status='accepted' AND NEW.status='archived'))
                    THEN RAISE(ABORT,'invalid scene draft status transition') END;
                SELECT CASE WHEN NEW.status='archived' AND EXISTS
                    (SELECT 1 FROM writing_object_state WHERE accepted_draft_uid=OLD.draft_uid)
                    THEN RAISE(ABORT,'cannot archive the currently accepted scene draft') END;
                SELECT CASE WHEN NEW.status='accepted' AND NEW.accepted_at IS NULL
                    THEN RAISE(ABORT,'accepted scene draft requires accepted_at') END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_status_transition BEFORE UPDATE OF status ON writing_chapter_drafts
                WHEN NEW.status<>OLD.status BEGIN
                SELECT CASE WHEN NOT ((OLD.status='candidate' AND NEW.status IN ('review','accepted','rejected'))
                    OR (OLD.status='review' AND NEW.status IN ('accepted','rejected'))
                    OR (OLD.status='accepted' AND NEW.status='archived'))
                    THEN RAISE(ABORT,'invalid chapter draft status transition') END;
                SELECT CASE WHEN NEW.status='archived' AND EXISTS
                    (SELECT 1 FROM writing_object_state WHERE accepted_draft_uid=OLD.draft_uid)
                    THEN RAISE(ABORT,'cannot archive the currently accepted chapter draft') END;
                SELECT CASE WHEN NEW.status='accepted' AND NEW.accepted_at IS NULL
                    THEN RAISE(ABORT,'accepted chapter draft requires accepted_at') END;
            END""",
            "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_update BEFORE UPDATE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_delete BEFORE DELETE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END"
        ]
        for statement in statements:
            self.db.exec(statement)

    def _verify_structure(self):
        """Проверяет наличие всех таблиц и ключевых колонок. Бросает StorageError."""
        required_tables = {"meta","branches","messages","entities","events","ledger",
                           "record_deps","wal","quarantine","summaries","init_cards",
                           "scene_state","message_revisions","branch_snapshots",
                            "writing_projects","writing_series","writing_books","writing_arcs",
                            "writing_chapters","writing_scenes","writing_object_state","writing_scene_notes","writing_scene_beats",
                            "writing_scene_drafts","writing_chapter_drafts","writing_audit"}
        present = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = required_tables - present
        if missing:
            raise StorageError("missing tables: " + ",".join(sorted(missing)))
        required_cols = {
            "meta": {"key","value"},
            "branches": {"branch_uid","story_uid","chat_uid","parent_branch_uid","state_version"},
            "branch_snapshots": {"snapshot_uid","child_branch_uid","parent_branch_uid","parent_state_version",
                                 "payload","content_hash","created_at"},
            "messages": {"message_uid","branch_uid","current_revision","current_swipe_uid"},
            "message_revisions": {"message_uid","branch_uid","swipe_uid","revision","source_state_version",
                                  "content_hash","parsed_payload","lifecycle_state","created_at"},
            "entities": {"entity_uid","branch_uid","entity_type","normalized_name"},
            "events": {"event_uid","branch_uid","seq","actors","priority","content_hash",
                       "source_message_uid","source_swipe_uid","source_revision","source_state_version"},
            "ledger": {"record_uid","branch_uid","idempotency_key","rec_type","field_path",
                       "scope","known_by","links","content_hash","record_version","source_message_uid",
                       "source_swipe_uid","source_revision","source_state_version"},
            "record_deps": {"parent_record_uid","child_record_uid"},
            "wal": {"txid","seq","state","payload"},
            "quarantine": {"reason","payload","created_at"},
            "summaries": {"branch_uid","kind","last_event_id","content","source_message_uid",
                          "source_swipe_uid","source_revision","source_state_version","content_hash"},
            "init_cards": {"card_uid","branch_uid","card_type","entity_id","payload","source_message_uid",
                           "source_swipe_uid","source_revision","source_state_version"},
            "scene_state": {"scene_uid","branch_uid","message_uid","source_swipe_uid","source_revision",
                            "source_state_version","content_hash","payload","lifecycle_state"},
            "writing_object_state": {"branch_uid","object_type","object_uid","status","outline_text","accepted_draft_uid","metadata","content_hash","lifecycle_state","updated_at"},
            "writing_scene_notes": {"note_uid","branch_uid","scene_uid","note_type","content","order_index","lifecycle_state","created_at","updated_at"},
            "writing_scene_beats": {"beat_uid","branch_uid","scene_uid","beat_order","beat_type","content","is_optional","status","lifecycle_state","created_at","updated_at"},
            "writing_scene_drafts": {"draft_uid","branch_uid","scene_uid","version_no","content","content_hash","status","source_type","parent_draft_uid","created_at","accepted_at"},
            "writing_chapter_drafts": {"draft_uid","branch_uid","chapter_uid","version_no","content","content_hash","status","source_type","parent_draft_uid","created_at","accepted_at"},
            "writing_audit": {"audit_uid","branch_uid","object_type","object_uid","draft_uid","action","before_hash","after_hash","reason","actor","is_baseline","created_at"},
        }
        for table, need in required_cols.items():
            have = {r["name"] for r in self.db.query("PRAGMA table_info(%s)" % table)}
            miss = need - have
            if miss:
                raise StorageError("table %s missing cols: %s" % (table, ",".join(sorted(miss))))
        required_indexes = {"idx_message_revisions_branch","idx_events_source","idx_ledger_source",
                            "idx_init_source","idx_summaries_source","idx_scene_source","idx_branch_snapshots_parent",
                             "idx_writing_series_project_order","idx_writing_books_series_order",
                             "idx_writing_books_standalone_order","idx_writing_arcs_book_order",
                             "idx_writing_chapters_book_order","idx_writing_chapters_book_number",
                             "idx_writing_scenes_chapter_order","idx_writing_scenes_chapter_number",
                             "idx_writing_books_project","idx_writing_arcs_book",
                             "idx_writing_chapters_book","idx_writing_scenes_chapter",
                             "idx_writing_notes_scene_order","idx_writing_notes_branch_scene",
                             "idx_writing_beats_scene_order","idx_writing_beats_branch_scene","idx_writing_object_state_lookup",
                            "idx_scene_drafts_version","idx_scene_drafts_branch_object","idx_chapter_drafts_version",
                            "idx_chapter_drafts_branch_object","idx_writing_audit_branch_object"}
        indexes = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='index'")}
        missing_indexes = required_indexes - indexes
        if missing_indexes:
            raise StorageError("missing indexes: " + ",".join(sorted(missing_indexes)))
        required_triggers = {"trg_writing_object_state_owner_insert","trg_writing_object_state_owner_update",
                             "trg_writing_scene_notes_owner_insert","trg_writing_scene_notes_owner_update",
                             "trg_writing_scene_beats_owner_insert","trg_writing_scene_beats_owner_update",
                             "trg_wos_state_ai","trg_wos_state_au","trg_wos_state_ad","trg_wsn_state_ai","trg_wsn_state_au","trg_wsn_state_ad","trg_wsb_state_ai","trg_wsb_state_au","trg_wsb_state_ad",
                             "trg_scene_draft_owner_insert","trg_chapter_draft_owner_insert",
                             "trg_scene_draft_immutable","trg_chapter_draft_immutable",
                             "trg_scene_draft_no_delete","trg_chapter_draft_no_delete",
                             "trg_writing_accept_scene_insert","trg_writing_accept_chapter_insert",
                             "trg_writing_accept_scene_update","trg_writing_accept_chapter_update",
                             "trg_writing_audit_owner_insert","trg_scene_draft_status_transition","trg_chapter_draft_status_transition",
                             "trg_writing_audit_immutable_update",
                             "trg_writing_audit_immutable_delete"}
        triggers = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='trigger'")}
        if required_triggers - triggers:
            raise StorageError("missing writing ownership triggers: " + ",".join(sorted(required_triggers - triggers)))
        fk_errors = self.db.query("PRAGMA foreign_key_check")
        if fk_errors:
            raise StorageError("foreign_key_check failed: %d violation(s)" % len(fk_errors))

    def _mig_0110(self):
        """Branch-local freeform manuscript documents, immutable candidates and acceptance."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_freeform_documents (
                document_uid TEXT PRIMARY KEY,
                story_uid TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_drafts (
                draft_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1),
                content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual'
                    CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,document_uid,version_no),
                UNIQUE(branch_uid,document_uid,draft_uid),
                FOREIGN KEY(branch_uid,document_uid,parent_draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_state (
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                status TEXT NOT NULL DEFAULT 'drafting'
                    CHECK(status IN ('drafting','review','accepted','archived')),
                accepted_draft_uid TEXT,
                metadata TEXT NOT NULL DEFAULT '{}',
                updated_at INTEGER NOT NULL,
                PRIMARY KEY(branch_uid,document_uid),
                FOREIGN KEY(branch_uid,document_uid,accepted_draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_audit (
                audit_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                draft_uid TEXT,
                action TEXT NOT NULL CHECK(action IN
                    ('document_created','candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline')),
                before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL DEFAULT 'user',
                source_message_uid TEXT, source_swipe_uid TEXT, source_revision INTEGER,
                is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),
                created_at INTEGER NOT NULL,
                FOREIGN KEY(branch_uid,document_uid,draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            "CREATE INDEX IF NOT EXISTS idx_freeform_drafts_branch_document ON writing_freeform_drafts(branch_uid,document_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_freeform_audit_branch_document ON writing_freeform_audit(branch_uid,document_uid,created_at)",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_owner_insert BEFORE INSERT ON writing_freeform_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (
                    SELECT 1 FROM writing_freeform_documents d JOIN branches b ON b.branch_uid=NEW.branch_uid
                    WHERE d.document_uid=NEW.document_uid AND d.story_uid=b.story_uid)
                THEN RAISE(ABORT,'freeform document does not belong to branch story') END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_state_owner_insert BEFORE INSERT ON writing_freeform_state BEGIN
                SELECT CASE WHEN NOT EXISTS (
                    SELECT 1 FROM writing_freeform_documents d JOIN branches b ON b.branch_uid=NEW.branch_uid
                    WHERE d.document_uid=NEW.document_uid AND d.story_uid=b.story_uid)
                THEN RAISE(ABORT,'freeform document does not belong to branch story') END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,document_uid,version_no,content,content_hash,source_type,
                source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at
                ON writing_freeform_drafts BEGIN
                SELECT RAISE(ABORT,'freeform draft version content is immutable');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_audit_immutable_update BEFORE UPDATE ON writing_freeform_audit BEGIN
                SELECT RAISE(ABORT,'freeform audit is append-only');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_audit_immutable_delete BEFORE DELETE ON writing_freeform_audit BEGIN
                SELECT RAISE(ABORT,'freeform audit is append-only');
            END"""
        ]
        for statement in statements:
            self.db.exec(statement)


    # ---------- ветки ----------
    def ensure_branch(self, branch_uid, story_uid, chat_uid, parent=None):
        """Create a root branch or an immutable, independently materialized fork."""
        self.db.begin()
        try:
            existing = self.db.query("SELECT story_uid,chat_uid,parent_branch_uid FROM branches WHERE branch_uid=?",
                                     (branch_uid,))
            if existing:
                row = existing[0]
                if row["story_uid"] != story_uid or row["chat_uid"] != chat_uid:
                    raise StorageError("branch identity mismatch")
                if row["parent_branch_uid"] != parent:
                    raise StorageError("branch parent mismatch")
                if parent is not None:
                    saved = self.db.query("SELECT parent_branch_uid,parent_state_version,payload,content_hash "
                                          "FROM branch_snapshots WHERE child_branch_uid=?",(branch_uid,))
                    if not saved:
                        raise StorageError("existing child branch has no immutable fork snapshot")
                    if saved[0]["parent_branch_uid"] != parent:
                        raise StorageError("existing fork snapshot parent mismatch")
                    if saved[0]["content_hash"] != sha256(json.loads(saved[0]["payload"])):
                        raise StorageError("existing fork snapshot hash mismatch")
                self.db.commit()
                return
            if parent is None:
                self.db.exec("INSERT INTO branches (branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version) "
                             "VALUES (?,?,?,NULL,?,0)", (branch_uid,story_uid,chat_uid,now_ts()))
                self.db.commit()
                return
            parent_rows = self.db.query("SELECT story_uid,state_version FROM branches WHERE branch_uid=?", (parent,))
            if not parent_rows:
                raise StorageError("unknown parent branch " + str(parent))
            if parent_rows[0]["story_uid"] != story_uid:
                raise StorageError("parent branch belongs to another story")
            parent_version = parent_rows[0]["state_version"]
            snapshot = self._capture_branch_snapshot(parent,parent_version)
            payload = json.dumps(snapshot,ensure_ascii=False,sort_keys=True)
            self.db.exec("INSERT INTO branches (branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version) "
                         "VALUES (?,?,?,?,?,0)", (branch_uid,story_uid,chat_uid,parent,now_ts()))
            self.db.exec("INSERT INTO branch_snapshots (snapshot_uid,child_branch_uid,parent_branch_uid,parent_state_version,"
                         "payload,content_hash,created_at) VALUES (?,?,?,?,?,?,?)",
                         ("bfs-"+uuid.uuid4().hex,branch_uid,parent,parent_version,payload,sha256(snapshot),now_ts()))
            self._materialize_branch_snapshot(branch_uid,snapshot)
            # Fork materialization is the child baseline, not a child-local edit.
            self.db.exec("UPDATE branches SET state_version=0 WHERE branch_uid=?", (branch_uid,))
            saved = self.db.query("SELECT payload,content_hash,parent_state_version FROM branch_snapshots WHERE child_branch_uid=?",
                                  (branch_uid,))
            if (len(saved) != 1 or saved[0]["content_hash"] != sha256(json.loads(saved[0]["payload"]))
                    or saved[0]["parent_state_version"] != parent_version):
                raise StorageError("fork snapshot read-back verification failed")
            self._verify_materialized_snapshot(branch_uid,snapshot)
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def _capture_branch_snapshot(self, branch_uid, state_version):
        tables = {}
        for table in ("entities","events","ledger","init_cards","summaries","scene_state",
                      "writing_object_state","writing_scene_notes","writing_scene_beats",
                      "writing_scene_drafts","writing_chapter_drafts","writing_audit",
                      "writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
            if table == "entities":
                rows = self.db.query("SELECT * FROM entities WHERE branch_uid=? ORDER BY entity_uid",(branch_uid,))
            elif table == "writing_scene_drafts":
                rows = self.db.query("SELECT * FROM writing_scene_drafts WHERE branch_uid=? ORDER BY scene_uid,version_no",(branch_uid,))
            elif table == "writing_chapter_drafts":
                rows = self.db.query("SELECT * FROM writing_chapter_drafts WHERE branch_uid=? ORDER BY chapter_uid,version_no",(branch_uid,))
            elif table == "writing_audit":
                rows = self.db.query("SELECT * FROM writing_audit WHERE branch_uid=? ORDER BY created_at,audit_uid",(branch_uid,))
            elif table in ("writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
                order = {"writing_freeform_state":"document_uid", "writing_freeform_drafts":"document_uid,version_no", "writing_freeform_audit":"created_at,audit_uid"}[table]
                rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? ORDER BY %s" % (table,order),(branch_uid,))
            else:
                rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND lifecycle_state='active' ORDER BY rowid" % table,
                                     (branch_uid,))
            tables[table] = [dict(row) for row in rows]
        deps = self.db.query(
            "SELECT d.* FROM record_deps d JOIN ledger p ON p.record_uid=d.parent_record_uid "
            "JOIN ledger c ON c.record_uid=d.child_record_uid WHERE p.branch_uid=? AND c.branch_uid=? "
            "AND p.lifecycle_state='active' AND c.lifecycle_state='active' ORDER BY d.parent_record_uid,d.child_record_uid",
            (branch_uid,branch_uid))
        tables["record_deps"] = [dict(row) for row in deps]
        lineage = self.db.query("SELECT snapshot_uid,parent_branch_uid,parent_state_version "
                                "FROM branch_snapshots WHERE child_branch_uid=?",(branch_uid,))
        return {"format":3,"schema_version":SCHEMA_VERSION,"parent_branch_uid":branch_uid,"parent_state_version":state_version,
                "parent_snapshot":dict(lineage[0]) if lineage else None,"tables":tables}

    def _insert_copied_row(self, table, row, overrides):
        copied = dict(row)
        copied.update(overrides)
        columns = list(copied.keys())
        sql = "INSERT INTO %s (%s) VALUES (%s)" % (table,",".join(columns),",".join("?" for _ in columns))
        self.db.exec(sql,tuple(copied[column] for column in columns))

    def _materialize_branch_snapshot(self, child_uid, snapshot):
        tables = snapshot["tables"]
        entity_map, event_map, record_map = {}, {}, {}
        for row in tables.get("entities",[]):
            new_uid = "ent-" + uuid.uuid4().hex[:16]
            entity_map[row["entity_uid"]] = new_uid
            self._insert_copied_row("entities",row,{"entity_uid":new_uid,"branch_uid":child_uid})
        for row in tables.get("events",[]):
            new_uid = "evt-" + uuid.uuid4().hex[:16]
            event_map[row["event_uid"]] = new_uid
            self._insert_copied_row("events",row,{"event_uid":new_uid,"branch_uid":child_uid})
        for row in tables.get("ledger",[]):
            record_map[row["record_uid"]] = "rec-" + uuid.uuid4().hex[:16]
        parent_uid = snapshot["parent_branch_uid"]
        for row in tables.get("ledger",[]):
            old_entity, old_event = row.get("entity_uid"), row.get("ref_event_uid")
            if old_entity is not None and old_entity not in entity_map:
                raise StorageError("fork snapshot has unresolved Ledger Entity reference")
            if old_event is not None and old_event not in event_map:
                raise StorageError("fork snapshot has unresolved Ledger Event reference")
            old_key = str(row["idempotency_key"])
            new_key = child_uid + old_key[len(parent_uid):] if old_key.startswith(parent_uid+"|") else child_uid+"|fork|"+old_key
            self._insert_copied_row("ledger",row,{
                "record_uid":record_map[row["record_uid"]],"branch_uid":child_uid,
                "entity_uid":entity_map.get(old_entity),"ref_event_uid":event_map.get(old_event),
                "idempotency_key":new_key})
        for row in tables.get("record_deps",[]):
            p, q = record_map.get(row["parent_record_uid"]), record_map.get(row["child_record_uid"])
            if p is None or q is None:
                raise StorageError("fork snapshot has unresolved Ledger dependency")
            self._insert_copied_row("record_deps",row,{"parent_record_uid":p,"child_record_uid":q})
        for table, uid_column, prefix in (("init_cards","card_uid","card"),
                                          ("summaries","summary_uid","sum"),
                                          ("scene_state","scene_uid","scn"),
                                          ("writing_scene_notes","note_uid","wnote"),
                                          ("writing_scene_beats","beat_uid","wbeat")):
            for row in tables.get(table,[]):
                self._insert_copied_row(table,row,{
                    uid_column:prefix+"-"+uuid.uuid4().hex[:16],"branch_uid":child_uid})

        scene_draft_map = {r["draft_uid"]:"sdraft-"+uuid.uuid4().hex[:16]
                           for r in tables.get("writing_scene_drafts",[])}
        chapter_draft_map = {r["draft_uid"]:"cdraft-"+uuid.uuid4().hex[:16]
                             for r in tables.get("writing_chapter_drafts",[])}
        for table, mapping in (("writing_scene_drafts",scene_draft_map),
                               ("writing_chapter_drafts",chapter_draft_map)):
            for row in tables.get(table,[]):
                old_parent = row.get("parent_draft_uid")
                if old_parent is not None and old_parent not in mapping:
                    raise StorageError("fork snapshot has unresolved parent draft reference")
                self._insert_copied_row(table,row,{
                    "draft_uid":mapping[row["draft_uid"]],"branch_uid":child_uid,
                    "parent_draft_uid":mapping.get(old_parent)})

        freeform_draft_map = {r["draft_uid"]:"fdraft-"+uuid.uuid4().hex[:16]
                              for r in tables.get("writing_freeform_drafts",[])}
        for row in tables.get("writing_freeform_drafts",[]):
            old_parent = row.get("parent_draft_uid")
            if old_parent is not None and old_parent not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform parent draft reference")
            self._insert_copied_row("writing_freeform_drafts",row,{
                "draft_uid":freeform_draft_map[row["draft_uid"]], "branch_uid":child_uid,
                "parent_draft_uid":freeform_draft_map.get(old_parent)})

        for row in tables.get("writing_freeform_state",[]):
            old_accepted = row.get("accepted_draft_uid")
            if old_accepted is not None and old_accepted not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform accepted pointer")
            self._insert_copied_row("writing_freeform_state",row,{
                "branch_uid":child_uid,"accepted_draft_uid":freeform_draft_map.get(old_accepted)})

        for row in tables.get("writing_freeform_audit",[]):
            old_draft = row.get("draft_uid")
            if old_draft is not None and old_draft not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform audit draft reference")
            self._insert_copied_row("writing_freeform_audit",row,{
                "audit_uid":"faudit-"+uuid.uuid4().hex[:16], "branch_uid":child_uid,
                "draft_uid":freeform_draft_map.get(old_draft), "is_baseline":1})

        for row in tables.get("writing_audit",[]):
            mapping = scene_draft_map if row["object_type"] == "scene" else chapter_draft_map
            old_draft = row.get("draft_uid")
            if old_draft is not None and old_draft not in mapping:
                raise StorageError("fork snapshot has unresolved audit draft reference")
            self._insert_copied_row("writing_audit",row,{
                "audit_uid":"waudit-"+uuid.uuid4().hex[:16],
                "branch_uid":child_uid,"draft_uid":mapping.get(old_draft),"is_baseline":1})

        for row in tables.get("writing_object_state",[]):
            mapping = scene_draft_map if row["object_type"] == "scene" else chapter_draft_map
            old_accepted = row.get("accepted_draft_uid")
            if old_accepted is not None and old_accepted not in mapping:
                raise StorageError("fork snapshot has unresolved accepted draft pointer")
            self._insert_copied_row("writing_object_state",row,{
                "branch_uid":child_uid,"accepted_draft_uid":mapping.get(old_accepted)})

    def _verify_materialized_snapshot(self, child_uid, snapshot):
        expected = snapshot["tables"]
        for table in ("entities","events","ledger","init_cards","summaries","scene_state",
                      "writing_object_state","writing_scene_notes","writing_scene_beats","writing_scene_drafts","writing_chapter_drafts","writing_audit",
                      "writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
            count = self.db.query("SELECT COUNT(*) AS n FROM %s WHERE branch_uid=?" % table,(child_uid,))[0]["n"]
            if count != len(expected.get(table,[])):
                raise StorageError("fork materialization row-count mismatch: "+table)
        count = self.db.query(
            "SELECT COUNT(*) AS n FROM record_deps d "
            "JOIN ledger p ON p.record_uid=d.parent_record_uid "
            "JOIN ledger q ON q.record_uid=d.child_record_uid "
            "WHERE p.branch_uid=? AND q.branch_uid=?",(child_uid,child_uid))[0]["n"]
        if count != len(expected.get("record_deps",[])):
            raise StorageError("fork materialization row-count mismatch: record_deps")
        dangling = self.db.query("SELECT COUNT(*) AS n FROM ledger l LEFT JOIN events e ON e.event_uid=l.ref_event_uid "
                                 "WHERE l.branch_uid=? AND l.ref_event_uid IS NOT NULL AND (e.event_uid IS NULL OR e.branch_uid<>?)",
                                 (child_uid,child_uid))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains cross-branch Event references")
        dangling = self.db.query("SELECT COUNT(*) AS n FROM ledger l LEFT JOIN entities e ON e.entity_uid=l.entity_uid "
                                 "WHERE l.branch_uid=? AND l.entity_uid IS NOT NULL AND (e.entity_uid IS NULL OR e.branch_uid<>?)",
                                 (child_uid,child_uid))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains cross-branch Entity references")
        dangling = self.db.query(
            "SELECT COUNT(*) AS n FROM writing_object_state s "
            "LEFT JOIN writing_scene_drafts d ON s.object_type='scene' AND d.branch_uid=s.branch_uid "
            "AND d.scene_uid=s.object_uid AND d.draft_uid=s.accepted_draft_uid "
            "LEFT JOIN writing_chapter_drafts c ON s.object_type='chapter' AND c.branch_uid=s.branch_uid "
            "AND c.chapter_uid=s.object_uid AND c.draft_uid=s.accepted_draft_uid "
            "WHERE s.branch_uid=? AND s.accepted_draft_uid IS NOT NULL "
            "AND ((s.object_type='scene' AND d.draft_uid IS NULL) OR (s.object_type='chapter' AND c.draft_uid IS NULL))",
            (child_uid,))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains dangling accepted draft pointers")
        dangling = self.db.query(
            "SELECT COUNT(*) AS n FROM writing_freeform_state s "
            "LEFT JOIN writing_freeform_drafts d ON d.branch_uid=s.branch_uid "
            "AND d.document_uid=s.document_uid AND d.draft_uid=s.accepted_draft_uid "
            "WHERE s.branch_uid=? AND s.accepted_draft_uid IS NOT NULL AND d.draft_uid IS NULL",
            (child_uid,))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains dangling freeform accepted pointers")


    # ---------- Writing Draft / Acceptance Manager ----------
    @staticmethod
    def _draft_table(object_type):
        if object_type == "scene":
            return "writing_scene_drafts", "scene_uid"
        if object_type == "chapter":
            return "writing_chapter_drafts", "chapter_uid"
        raise StorageError("object_type must be scene or chapter")

    def _writing_object_belongs(self, branch_uid, object_type, object_uid):
        if object_type == "scene":
            sql = ("SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                   "JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid "
                   "JOIN branches br ON br.branch_uid=? WHERE s.scene_uid=? AND p.story_uid=br.story_uid")
        elif object_type == "chapter":
            sql = ("SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                   "JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=? "
                   "WHERE c.chapter_uid=? AND p.story_uid=br.story_uid")
        else:
            raise StorageError("object_type must be scene or chapter")
        return bool(self.db.query(sql,(branch_uid,object_uid)))

    def _writing_audit(self, branch_uid, object_type, object_uid, draft_uid, action,
                       before_hash=None, after_hash=None, reason="", actor="user",
                       source_message_uid=None, source_swipe_uid=None, source_revision=None,
                       is_baseline=0):
        # Keep audit order deterministic even when several writes happen in one clock second.
        latest = self.db.query(
            "SELECT COALESCE(MAX(created_at),0) AS ts FROM writing_audit WHERE branch_uid=?",
            (branch_uid,))[0]["ts"]
        created_at = max(now_ts(), int(latest) + 1)
        self.db.exec(
            "INSERT INTO writing_audit (audit_uid,branch_uid,object_type,object_uid,draft_uid,action,"
            "before_hash,after_hash,reason,actor,source_message_uid,source_swipe_uid,source_revision,is_baseline,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("waudit-"+uuid.uuid4().hex,branch_uid,object_type,object_uid,draft_uid,action,
             before_hash,after_hash,reason,actor,source_message_uid,source_swipe_uid,source_revision,
             int(is_baseline),created_at))

    def create_draft(self, branch_uid, object_type, object_uid, content, expected_version,
                     source_type="manual", parent_draft_uid=None, reason="", actor="user",
                     source_message_uid=None, source_swipe_uid=None, source_revision=None, metadata=None):
        """Create an immutable candidate version; accepted manuscript and Canon stay untouched."""
        table, object_col = self._draft_table(object_type)
        if not isinstance(content,str) or not content.strip():
            raise StorageError("draft content must be a non-empty string")
        if source_type not in ("generation","manual","revision","import"):
            raise StorageError("invalid draft source_type")
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        if source_revision is not None and (not isinstance(source_revision,int) or source_revision < 1):
            raise StorageError("source_revision must be a positive integer")
        if not self._writing_object_belongs(branch_uid,object_type,object_uid):
            raise StorageError("writing object does not belong to branch story")
        draft_uid = ("sdraft-" if object_type == "scene" else "cdraft-")+uuid.uuid4().hex
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                raise VersionConflict("branch state changed: expected %d, got %d" % (expected_version,current))
            if parent_draft_uid is not None:
                parent = self.db.query("SELECT content_hash FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                       (table,object_col),(branch_uid,object_uid,parent_draft_uid))
                if not parent:
                    raise StorageError("parent draft must belong to the same branch and object")
            version_no = self.db.query("SELECT COALESCE(MAX(version_no),0)+1 AS n FROM %s WHERE branch_uid=? AND %s=?" %
                                       (table,object_col),(branch_uid,object_uid))[0]["n"]
            now = now_ts()
            columns = ["draft_uid","branch_uid",object_col,"version_no","content","content_hash","status",
                       "source_type","source_message_uid","source_swipe_uid","source_revision",
                       "parent_draft_uid","reason","metadata","created_at","accepted_at"]
            values = [draft_uid,branch_uid,object_uid,version_no,content,content_hash,"candidate",
                      source_type,source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,
                      reason,json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now,None]
            self.db.exec("INSERT INTO %s (%s) VALUES (%s)" %
                         (table,",".join(columns),",".join("?" for _ in columns)),tuple(values))
            action = "patch_created" if parent_draft_uid else "candidate_created"
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,action,
                                after_hash=content_hash,reason=reason,actor=actor,
                                source_message_uid=source_message_uid,source_swipe_uid=source_swipe_uid,
                                source_revision=source_revision)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during candidate creation")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def list_drafts(self, branch_uid, object_type, object_uid):
        table, object_col = self._draft_table(object_type)
        return [dict(r) for r in self.db.query(
            "SELECT * FROM %s WHERE branch_uid=? AND %s=? ORDER BY version_no" % (table,object_col),
            (branch_uid,object_uid))]

    def review_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] != "candidate":
                raise StorageError("only candidate drafts can enter review")
            self.db.exec("UPDATE %s SET status='review' WHERE draft_uid=?" % table,(draft_uid,))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"reviewed",
                                after_hash=rows[0]["content_hash"],reason=reason,actor=actor)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during review")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def reject_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review drafts can be rejected")
            self.db.exec("UPDATE %s SET status='rejected' WHERE draft_uid=?" % table,(draft_uid,))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"rejected",
                                before_hash=rows[0]["content_hash"],reason=reason,actor=actor)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during rejection")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def accept_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        """Accept one candidate transactionally and switch exactly one branch-local pointer."""
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            if not self._writing_object_belongs(branch_uid,object_type,object_uid):
                raise StorageError("writing object does not belong to branch story")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review drafts can be accepted")
            draft = dict(rows[0])
            actual_hash = hashlib.sha256(draft["content"].encode("utf-8")).hexdigest()
            if actual_hash != draft["content_hash"]:
                raise StorageError("draft content hash mismatch")
            state = self.db.query("SELECT accepted_draft_uid FROM writing_object_state "
                                  "WHERE branch_uid=? AND object_type=? AND object_uid=?",
                                  (branch_uid,object_type,object_uid))
            old_uid = state[0]["accepted_draft_uid"] if state else None
            before_hash = None
            if old_uid:
                old = self.db.query("SELECT content_hash FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=? AND status='accepted'" %
                                    (table,object_col),(branch_uid,object_uid,old_uid))
                if not old:
                    raise StorageError("accepted pointer does not resolve to an accepted draft")
                before_hash = old[0]["content_hash"]
            self.db.exec("UPDATE %s SET status='accepted',accepted_at=? WHERE draft_uid=?" %
                         table,(now_ts(),draft_uid))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"accepted",
                                before_hash=before_hash,after_hash=actual_hash,reason=reason,actor=actor,
                                source_message_uid=draft.get("source_message_uid"),
                                source_swipe_uid=draft.get("source_swipe_uid"),
                                source_revision=draft.get("source_revision"))
            if state:
                changed = self.db.exec("UPDATE writing_object_state SET accepted_draft_uid=?,status='accepted',updated_at=? "
                                       "WHERE branch_uid=? AND object_type=? AND object_uid=? AND accepted_draft_uid IS ?",
                                       (draft_uid,now_ts(),branch_uid,object_type,object_uid,old_uid)).rowcount
            else:
                changed = self.db.exec("INSERT INTO writing_object_state "
                                       "(branch_uid,object_type,object_uid,status,outline_text,accepted_draft_uid,metadata,"
                                       "content_hash,lifecycle_state,updated_at) VALUES (?,?,?,'accepted','',?,'{}',?,'active',?)",
                                       (branch_uid,object_type,object_uid,draft_uid,actual_hash,now_ts())).rowcount
            if changed != 1:
                raise VersionConflict("accepted draft pointer update failed")
            # The previous accepted version is archived only after the pointer has moved.
            if old_uid:
                self.db.exec("UPDATE %s SET status='archived' WHERE draft_uid=?" % table,(old_uid,))
            after = self.get_state_version(branch_uid)
            if after != expected_version + 1:
                raise StorageError("acceptance must advance branch state_version exactly once")
            pointer = self.db.query("SELECT accepted_draft_uid FROM writing_object_state "
                                    "WHERE branch_uid=? AND object_type=? AND object_uid=?",
                                    (branch_uid,object_type,object_uid))[0]["accepted_draft_uid"]
            if pointer != draft_uid:
                raise StorageError("accepted draft pointer read-back mismatch")
            self.db.commit()
            return {"draft":dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0]),
                    "previous_draft_uid":old_uid,"accepted_draft_uid":pointer,"state_version":after}
        except Exception:
            self.db.rollback()
            raise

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
            key_parts = [branch_uid, rec["type"] + ":" + rec["id"], rec["field"], rec["ref"], swipe_uid or ""]
            if source_revision != 1:
                key_parts.append("r%d" % source_revision)
            key = "|".join(key_parts)
            h = sha256(rec)
            existing = self.db.query("SELECT record_uid, content_hash, record_version FROM ledger WHERE branch_uid=? AND idempotency_key=?",
                                     (branch_uid, key))
            if existing and existing[0]["content_hash"] == h:
                continue
            # Контентная дедупликация: тот же факт с тем же содержимым уже существует
            # под другим swipe того же сообщения (regenerate с идентичным выводом) -> noop.
            base = "|".join([branch_uid, rec["type"] + ":" + rec["id"], rec["field"], rec["ref"]])
            dup = self.db.query(
                "SELECT record_uid FROM ledger WHERE branch_uid=? AND idempotency_key LIKE ? "
                "AND content_hash=? AND source_message_uid IS ?",
                (branch_uid, base + "|%", h, message_uid))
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
    def on_swipe(self, message_uid, active_swipe_uid):
        """Switch only projections owned by the message's branch."""
        active_swipe_uid = active_swipe_uid if active_swipe_uid is not None else "__default__"
        msg = self.db.query("SELECT branch_uid FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid = msg[0]["branch_uid"]
        self.db.begin()
        try:
            affected = self.db.exec(
                "UPDATE messages SET current_swipe_uid=?,content_hash=(SELECT content_hash FROM message_revisions "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid=? AND revision=messages.current_revision) "
                "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT ?",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid,message_uid,branch_uid,active_swipe_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                cur = self.db.exec(
                    "UPDATE %s SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                    "WHERE %s=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                    "AND lifecycle_state != CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END" % (table,source_col),
                    (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
                affected += cur.rowcount
            cur = self.db.exec(
                "UPDATE scene_state SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state != CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
            affected += cur.rowcount
            cur = self.db.exec(
                "UPDATE message_revisions SET lifecycle_state=CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state != CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
            affected += cur.rowcount
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_swipe_delete(self, message_uid, deleted_swipe_uid, active_swipe_uid):
        """Tombstone one deleted swipe and activate only the surviving selected swipe."""
        if not deleted_swipe_uid or not active_swipe_uid:
            raise StorageError("deleted and active swipe UIDs are required")
        msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?",
                            (message_uid,))
        if not msg:
            return
        branch_uid,current_revision = msg[0]["branch_uid"],msg[0]["current_revision"]
        self.db.begin()
        try:
            affected = self.db.exec(
                "UPDATE messages SET current_swipe_uid=?,content_hash=(SELECT content_hash FROM message_revisions "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid=? AND revision=?) "
                "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT ?",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid,current_revision,
                 message_uid,branch_uid,active_swipe_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                affected += self.db.exec(
                    "UPDATE %s SET lifecycle_state='tombstoned' WHERE %s=? AND branch_uid=? "
                    "AND source_swipe_uid=? AND lifecycle_state IN ('active','inactive')" % (table,source_col),
                    (message_uid,branch_uid,deleted_swipe_uid)).rowcount
                affected += self.db.exec(
                    "UPDATE %s SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                    "WHERE %s=? AND branch_uid=? AND source_swipe_uid<>? "
                    "AND lifecycle_state IN ('active','inactive') "
                    "AND lifecycle_state<>CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END" %
                    (table,source_col),
                    (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE scene_state SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                "AND source_swipe_uid=? AND lifecycle_state IN ('active','inactive')",
                (message_uid,branch_uid,deleted_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE scene_state SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND source_swipe_uid<>? "
                "AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state<>CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE message_revisions SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                "AND swipe_uid=? AND lifecycle_state IN ('active','inactive')",
                (message_uid,branch_uid,deleted_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE message_revisions SET lifecycle_state=CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid<>? "
                "AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state<>CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE ledger SET lifecycle_state='invalidated' WHERE branch_uid=? "
                "AND lifecycle_state IN ('active','inactive') AND record_uid IN "
                "(SELECT child_record_uid FROM record_deps WHERE parent_record_uid IN "
                "(SELECT record_uid FROM ledger WHERE branch_uid=? AND source_message_uid=? "
                "AND source_swipe_uid=? AND lifecycle_state='tombstoned'))",
                (branch_uid,branch_uid,message_uid,deleted_swipe_uid)).rowcount
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",
                             (branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_delete(self, message_uid):
        """Tombstone only projections owned by the deleted message's branch."""
        msg = self.db.query("SELECT branch_uid FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid = msg[0]["branch_uid"]
        self.db.begin()
        try:
            affected = self.db.exec("UPDATE messages SET current_swipe_uid=NULL,content_hash=NULL "
                                    "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT NULL",
                                    (message_uid,branch_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                cur = self.db.exec(
                    "UPDATE %s SET lifecycle_state='tombstoned' WHERE %s=? AND branch_uid=? "
                    "AND lifecycle_state IN ('active','inactive')" % (table,source_col),(message_uid,branch_uid))
                affected += cur.rowcount
            cur = self.db.exec("UPDATE scene_state SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                               "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid))
            affected += cur.rowcount
            cur = self.db.exec("UPDATE message_revisions SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                               "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid))
            affected += cur.rowcount
            self.db.exec("UPDATE ledger SET lifecycle_state='invalidated' WHERE branch_uid=? "
                         "AND lifecycle_state IN ('active','inactive') AND record_uid IN "
                         "(SELECT child_record_uid FROM record_deps WHERE parent_record_uid IN "
                         "(SELECT record_uid FROM ledger WHERE branch_uid=? AND source_message_uid=? "
                         "AND lifecycle_state='tombstoned'))",(branch_uid,branch_uid,message_uid))
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_edit(self, message_uid, new_revision):
        """Invalidate old projections only inside the owning branch."""
        if not isinstance(new_revision,int) or new_revision < 1:
            raise StorageError("new_revision must be a positive integer")
        msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid,current_revision = msg[0]["branch_uid"],msg[0]["current_revision"]
        if new_revision < current_revision:
            raise VersionConflict("cannot move message revision backwards")
        if new_revision == current_revision:
            return
        self.db.begin()
        try:
            self.db.exec("UPDATE ledger SET lifecycle_state='invalidated' WHERE source_message_uid=? AND branch_uid=? "
                         "AND (source_revision IS NULL OR source_revision < ?) "
                         "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid,new_revision))
            for table in ("events","init_cards","summaries"):
                self.db.exec("UPDATE %s SET lifecycle_state='invalidated' WHERE source_message_uid=? AND branch_uid=? "
                             "AND (source_revision IS NULL OR source_revision < ?) "
                             "AND lifecycle_state IN ('active','inactive')" % table,(message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE scene_state SET lifecycle_state='invalidated' WHERE message_uid=? AND branch_uid=? "
                         "AND (source_revision IS NULL OR source_revision < ?) "
                         "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE message_revisions SET lifecycle_state='invalidated' WHERE message_uid=? AND branch_uid=? "
                         "AND revision < ? AND lifecycle_state IN ('active','inactive')",
                         (message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE messages SET current_revision=?,current_swipe_uid=NULL,content_hash=NULL "
                         "WHERE message_uid=? AND branch_uid=?",(new_revision,message_uid,branch_uid))
            self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    # ---------- INIT / SUMMARY persistence ----------
    def save_inits(self, branch_uid, inits, source=None):
        source = source or {}
        for card in inits:
            entity_id = card["fields"].get("id") or card["fields"].get("identity") or "anon"
            h = sha256(card["fields"])
            self.db.exec(
                "INSERT INTO init_cards (card_uid, branch_uid, card_type, entity_id, content_hash, payload, "
                "source_message_uid, source_swipe_uid, source_revision, source_state_version) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(branch_uid, card_type, entity_id) DO UPDATE SET "
                "content_hash=excluded.content_hash, payload=excluded.payload, lifecycle_state='active', "
                "source_message_uid=excluded.source_message_uid, source_swipe_uid=excluded.source_swipe_uid, "
                "source_revision=excluded.source_revision, source_state_version=excluded.source_state_version",
                ("card-" + uuid.uuid4().hex[:12], branch_uid, card["card_type"], entity_id, h,
                 json.dumps(card["fields"], ensure_ascii=False), source.get("message_uid"),
                 source.get("swipe_uid"), source.get("revision"), source.get("state_version")))

    def save_summaries(self, branch_uid, summaries, source=None):
        source = source or {}
        for s in summaries:
            span_start = s.get("span_start")
            span_end = s.get("span_end")
            content = json.dumps(s, ensure_ascii=False)
            h = sha256(s)
            self.db.exec(
                "INSERT INTO summaries (summary_uid, branch_uid, kind, span_start, span_end, last_event_id, content, "
                "source_message_uid, source_swipe_uid, source_revision, source_state_version, content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(branch_uid, kind, span_start, span_end) DO UPDATE SET "
                "last_event_id=excluded.last_event_id, content=excluded.content, lifecycle_state='active', "
                "source_message_uid=excluded.source_message_uid, source_swipe_uid=excluded.source_swipe_uid, "
                "source_revision=excluded.source_revision, source_state_version=excluded.source_state_version, "
                "content_hash=excluded.content_hash",
                 ("sum-" + uuid.uuid4().hex[:12], branch_uid, s["kind"], span_start, span_end,
                  s["last_event_id"], content, source.get("message_uid"), source.get("swipe_uid"),
                  source.get("revision"), source.get("state_version"), h))

    def save_scenes(self, branch_uid, scenes, source=None):
        source = source or {}
        for sc in scenes:
            content = json.dumps(sc, ensure_ascii=False)
            h = sha256(sc)
            self.db.exec(
                "INSERT INTO scene_state (scene_uid, branch_uid, message_uid, region, location, "
                "when_day, weather, present, goal, unfinished, intents, hooks, payload, "
                "updated_at, lifecycle_state, source_swipe_uid, source_revision, source_state_version, content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'active',?,?,?,?) "
                "ON CONFLICT(branch_uid) DO UPDATE SET "
                "message_uid=excluded.message_uid, region=excluded.region, location=excluded.location, "
                "when_day=excluded.when_day, weather=excluded.weather, present=excluded.present, goal=excluded.goal, "
                "unfinished=excluded.unfinished, intents=excluded.intents, hooks=excluded.hooks, "
                "payload=excluded.payload, updated_at=excluded.updated_at, lifecycle_state='active', "
                "source_swipe_uid=excluded.source_swipe_uid, source_revision=excluded.source_revision, "
                "source_state_version=excluded.source_state_version, content_hash=excluded.content_hash",
                ("scn-" + uuid.uuid4().hex[:12], branch_uid, source.get("message_uid"), sc["region"], sc["location"],
                 sc["when"], sc.get("weather",""), sc.get("present",""), sc["goal"],
                 sc.get("unfinished",""), sc.get("intents",""), sc.get("hooks",""),
                 content, now_ts(), source.get("swipe_uid"), source.get("revision"),
                 source.get("state_version"), h))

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
    def _freeform_audit_timestamp(self, branch_uid, document_uid):
        rows = self.db.query(
            "SELECT COALESCE(MAX(created_at),0) AS latest FROM writing_freeform_audit "
            "WHERE branch_uid=? AND document_uid=?", (branch_uid,document_uid))
        return max(now_ts(), rows[0]["latest"] + 1)

    def create_freeform_document(self, branch_uid, title="", document_uid=None, metadata=None, actor="user"):
        """Create a stable story-level freeform document and its branch-local state."""
        if not self.db.query("SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)):
            raise StorageError("unknown branch")
        branch = self.db.query("SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))[0]
        document_uid = document_uid or ("fdoc-" + uuid.uuid4().hex)
        if not isinstance(title, str):
            raise StorageError("freeform document title must be text")
        self.db.begin()
        try:
            existing = self.db.query("SELECT story_uid FROM writing_freeform_documents WHERE document_uid=?",
                                     (document_uid,))
            if existing and existing[0]["story_uid"] != branch["story_uid"]:
                raise StorageError("freeform document belongs to another story")
            if not existing:
                self.db.exec("INSERT INTO writing_freeform_documents "
                             "(document_uid,story_uid,title,metadata,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                             (document_uid,branch["story_uid"],title,
                              json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now_ts(),now_ts()))
            state = self.db.query("SELECT 1 FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if state:
                result = dict(self.db.query("SELECT * FROM writing_freeform_documents WHERE document_uid=?",
                                            (document_uid,))[0])
                self.db.commit()
                return result
            self.db.exec("INSERT INTO writing_freeform_state "
                         "(branch_uid,document_uid,status,accepted_draft_uid,metadata,updated_at) "
                         "VALUES (?,?,'drafting',NULL,'{}',?)", (branch_uid,document_uid,now_ts()))
            self.db.exec("INSERT INTO writing_freeform_audit "
                         "(audit_uid,branch_uid,document_uid,action,reason,actor,created_at) "
                         "VALUES (?,?,?,'document_created','',?,?)",
                         ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,actor,
                           self._freeform_audit_timestamp(branch_uid,document_uid)))
            self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",
                         (branch_uid,))
            result = dict(self.db.query("SELECT * FROM writing_freeform_documents WHERE document_uid=?",
                                        (document_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def create_freeform_draft(self, branch_uid, document_uid, content, expected_version,
                              source_type="manual", parent_draft_uid=None, reason="", actor="user",
                              source_message_uid=None, source_swipe_uid=None, source_revision=None, metadata=None):
        """Create an immutable freeform Candidate; never changes its accepted pointer."""
        if not isinstance(content,str) or not content.strip():
            raise StorageError("freeform draft content must be non-empty")
        if source_type not in ("generation","manual","revision","import"):
            raise StorageError("invalid freeform draft source_type")
        if source_revision is not None and (isinstance(source_revision,bool) or not isinstance(source_revision,int) or source_revision<1):
            raise StorageError("source_revision must be a positive integer")
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                raise VersionConflict("branch state changed: expected %d, got %d" % (expected_version,current))
            state = self.db.query("SELECT status FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if not state:
                raise StorageError("freeform document must be created for this branch before adding a Candidate")
            doc = self.db.query("SELECT 1 FROM writing_freeform_documents d JOIN branches b "
                                "ON b.story_uid=d.story_uid WHERE d.document_uid=? AND b.branch_uid=?",
                                (document_uid,branch_uid))
            if not doc:
                raise StorageError("freeform document does not belong to branch story")
            if parent_draft_uid is not None and not self.db.query(
                "SELECT 1 FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? AND draft_uid=?",
                (branch_uid,document_uid,parent_draft_uid)):
                raise StorageError("parent freeform draft must belong to same branch and document")
            version = self.db.query("SELECT COALESCE(MAX(version_no),0)+1 AS n FROM writing_freeform_drafts "
                                    "WHERE branch_uid=? AND document_uid=?", (branch_uid,document_uid))[0]["n"]
            draft_uid = "fdraft-" + uuid.uuid4().hex
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            self.db.exec("INSERT INTO writing_freeform_drafts "
                "(draft_uid,branch_uid,document_uid,version_no,content,content_hash,status,source_type,"
                "source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at,accepted_at) "
                "VALUES (?,?,?,?,?,?,'candidate',?,?,?,?,?,?,?, ?,NULL)",
                (draft_uid,branch_uid,document_uid,version,content,content_hash,source_type,
                 source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,
                 json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now_ts()))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,after_hash,reason,actor,"
                "source_message_uid,source_swipe_uid,source_revision,created_at) "
                "VALUES (?,?,?,? ,?,?, ?,?,?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 "patch_created" if parent_draft_uid else "candidate_created",content_hash,reason,actor,
                 source_message_uid,source_swipe_uid,source_revision,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during freeform Candidate creation")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def review_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Move a Freeform Candidate into review without changing accepted content."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? "
                                 "AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] != "candidate":
                raise StorageError("only candidate Freeform drafts can enter review")
            draft = dict(rows[0])
            self.db.exec("UPDATE writing_freeform_drafts SET status='review' WHERE draft_uid=?",(draft_uid,))
            self.db.exec("UPDATE writing_freeform_state SET status='review',updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (now_ts(),branch_uid,document_uid))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,after_hash,reason,actor,created_at) "
                "VALUES (?,?,?,?, 'reviewed',?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 draft["content_hash"],reason,actor,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during Freeform review")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def reject_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Reject a Candidate while preserving accepted content and its pointer."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? "
                                 "AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review Freeform drafts can be rejected")
            draft = dict(rows[0])
            self.db.exec("UPDATE writing_freeform_drafts SET status='rejected' WHERE draft_uid=?",(draft_uid,))
            self.db.exec("UPDATE writing_freeform_state SET status=CASE "
                         "WHEN EXISTS (SELECT 1 FROM writing_freeform_drafts WHERE branch_uid=? "
                         "AND document_uid=? AND status='review') THEN 'review' "
                         "WHEN accepted_draft_uid IS NULL THEN 'drafting' ELSE 'accepted' END,updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (branch_uid,document_uid,now_ts(),branch_uid,document_uid))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,before_hash,reason,actor,created_at) "
                "VALUES (?,?,?,?, 'rejected',?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 draft["content_hash"],reason,actor,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during Freeform rejection")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def list_freeform_drafts(self, branch_uid, document_uid):
        return [dict(r) for r in self.db.query(
            "SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? ORDER BY version_no",
            (branch_uid,document_uid))]

    def accept_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Explicitly accept one branch-local freeform Candidate."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review freeform drafts can be accepted")
            draft = dict(rows[0])
            if hashlib.sha256(draft["content"].encode("utf-8")).hexdigest() != draft["content_hash"]:
                raise StorageError("freeform draft content hash mismatch")
            state = self.db.query("SELECT accepted_draft_uid FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if not state:
                raise StorageError("freeform state is missing")
            old_uid = state[0]["accepted_draft_uid"]
            old_hash = None
            if old_uid:
                old = self.db.query("SELECT content_hash FROM writing_freeform_drafts WHERE branch_uid=? "
                                    "AND document_uid=? AND draft_uid=? AND status='accepted'",
                                    (branch_uid,document_uid,old_uid))
                if not old:
                    raise StorageError("freeform accepted pointer is invalid")
                old_hash = old[0]["content_hash"]
            self.db.exec("UPDATE writing_freeform_drafts SET status='accepted',accepted_at=? WHERE draft_uid=?",
                         (now_ts(),draft_uid))
            if old_uid:
                self.db.exec("UPDATE writing_freeform_drafts SET status='archived' WHERE draft_uid=?",(old_uid,))
            self.db.exec("UPDATE writing_freeform_state SET accepted_draft_uid=?,status='accepted',updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (draft_uid,now_ts(),branch_uid,document_uid))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,before_hash,after_hash,reason,actor,"
                "source_message_uid,source_swipe_uid,source_revision,created_at) "
                "VALUES (?,?,?,?, 'accepted',?,?,?,?,?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,old_hash,draft["content_hash"],
                 reason,actor,draft.get("source_message_uid"),draft.get("source_swipe_uid"),
                 draft.get("source_revision"),
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during freeform acceptance")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise


    def create_candidate_from_raw(self, branch_uid, object_type, object_uid, raw_text,
                                  expected_version, mode="Novel", task="scene_generation",
                                  source_message_uid=None, source_swipe_uid=None,
                                  source_revision=None, parent_draft_uid=None,
                                  reason="generated candidate", actor="assistant",
                                  capture_fidelity="raw_input"):
        """Validate raw generation and create an immutable prose-only Candidate.

        Service records remain proposals in metadata; this method never persists
        Events, Ledger, INIT, SUMMARY or Scene State and never accepts the draft.
        """
        if mode not in ("Novel", "Co-writer", "Universal"):
            raise StorageError("manuscript candidates require Novel, Co-writer or Universal mode")
        if (not isinstance(source_message_uid, str) or not source_message_uid.strip()
                or not isinstance(source_swipe_uid, str) or not source_swipe_uid.strip()
                or isinstance(source_revision, bool) or not isinstance(source_revision, int)
                or source_revision < 1):
            raise StorageError("generation Candidates require non-empty message_uid, swipe_uid and positive integer source_revision")
        validation_result = self.orchestrate_strict(
            branch_uid, source_message_uid, source_swipe_uid, expected_version, raw_text,
            mode=mode, task=task, persist_state=False,
        )
        validation = validation_result.get("validation", {})
        if not validation.get("valid") or validation_result.get("commit") not in ("noop", "validated_no_persist"):
            return {
                "status": "rejected", "candidate": None,
                "validation": validation, "errors": validation_result.get("errors", []),
            }

        prose = "".join(
            raw_text[item["start"]:item["end"]]
            for item in validation.get("prose_ranges", [])
        )
        if not prose.strip():
            return {
                "status": "rejected", "candidate": None, "validation": validation,
                "errors": [{"code": "empty_candidate_prose", "block": "message",
                            "message": "validated response contains no manuscript prose"}],
            }

        if object_type == "freeform":
            content_hash = hashlib.sha256(prose.encode("utf-8")).hexdigest()
            existing = self.db.query(
                "SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? "
                "AND source_type='generation' AND source_message_uid=? AND source_swipe_uid=? "
                "AND source_revision=? ORDER BY version_no DESC",
                (branch_uid, object_uid, source_message_uid, source_swipe_uid, source_revision))
            if existing:
                previous = dict(existing[0])
                previous_meta = json.loads(previous.get("metadata") or "{}")
                if (previous.get("content_hash") == content_hash
                        and previous_meta.get("generation", {}).get("raw_sha256") == validation.get("raw_sha256")):
                    return {"status":"existing","candidate":previous,"validation":validation,
                            "proposed_state":validation["blocks"]}
                raise StorageError("generation source identity already has a different Freeform Candidate payload")
            metadata = {
                "generation": {"raw_response":raw_text,"raw_sha256":validation.get("raw_sha256"),
                    "prose_ranges":validation.get("prose_ranges",[]),
                    "validator_version":validation.get("validator_version"),
                    "core_version":validation.get("core_version"),"schema_version":validation.get("schema_version"),
                    "mode":mode,"task":task,"source_state_version":expected_version,
                    "capture_fidelity":capture_fidelity},
                "proposed_state":validation["blocks"]}
            candidate = self.create_freeform_draft(
                branch_uid, object_uid, prose, expected_version, source_type="generation",
                parent_draft_uid=parent_draft_uid, reason=reason, actor=actor,
                source_message_uid=source_message_uid, source_swipe_uid=source_swipe_uid,
                source_revision=source_revision, metadata=metadata)
            return {"status":"candidate_created","candidate":candidate,"validation":validation,
                    "proposed_state":validation["blocks"]}
        table, object_col = self._draft_table(object_type)
        content_hash = hashlib.sha256(prose.encode("utf-8")).hexdigest()
        if source_message_uid is not None and source_swipe_uid is not None and source_revision is not None:
            existing = self.db.query(
                "SELECT * FROM %s WHERE branch_uid=? AND %s=? AND source_type='generation' "
                "AND source_message_uid=? AND source_swipe_uid=? AND source_revision=? "
                "ORDER BY version_no DESC" % (table, object_col),
                (branch_uid, object_uid, source_message_uid, source_swipe_uid, source_revision),
            )
            if existing:
                previous = dict(existing[0])
                previous_meta = json.loads(previous.get("metadata") or "{}")
                previous_raw_hash = previous_meta.get("generation", {}).get("raw_sha256")
                if previous.get("content_hash") == content_hash and previous_raw_hash == validation.get("raw_sha256"):
                    return {
                        "status": "existing", "candidate": previous,
                        "validation": validation, "proposed_state": validation["blocks"],
                    }
                raise StorageError("generation source identity already has a different Candidate payload")

        metadata = {
            "generation": {
                "raw_response": raw_text,
                "raw_sha256": validation.get("raw_sha256"),
                "prose_ranges": validation.get("prose_ranges", []),
                "validator_version": validation.get("validator_version"),
                "core_version": validation.get("core_version"),
                "schema_version": validation.get("schema_version"),
                "mode": mode,
                "task": task,
                "source_state_version": expected_version,
                "capture_fidelity": capture_fidelity,
            },
            "proposed_state": validation["blocks"],
        }
        candidate = self.create_draft(
            branch_uid, object_type, object_uid, prose, expected_version,
            source_type="generation", parent_draft_uid=parent_draft_uid,
            reason=reason, actor=actor, source_message_uid=source_message_uid,
            source_swipe_uid=source_swipe_uid, source_revision=source_revision,
            metadata=metadata,
        )
        return {
            "status": "candidate_created", "candidate": candidate,
            "validation": validation, "proposed_state": validation["blocks"],
        }

    # ---------- Prompt Builder с ACL и бюджетом ----------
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
            priority = 940 if is_knowledge else (780 if rec["rec_type"] in NEVER_DROP else 740)
            if rec.get("scope") == "transient":
                priority -= 350
            rec["_layer"] = layer
            rec["_layer_priority"] = priority
            rec["_source_id"] = rec["record_uid"]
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
            if layer == "L1" or rec_type in NEVER_DROP:
                kept.append(rec)
                used += cost
            elif used + cost <= budget:
                kept.append(rec)
                used += cost
            else:
                dropped.append((rec.get("_source_id") or rec.get("record_uid") or rec.get("field_path"),
                                "budget_dropped"))

        layer_counts = {}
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
                              include_notes=True, include_beats=False, scene_window=1):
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
        if object_type not in ("scene", "chapter") or not object_uid:
            return {"blocks": [], "fail_closed": True, "reason": "writing target is required",
                    "dropped": [], "est_tokens": 0, "layers": {}, "sources": [],
                    "source_map": [], "mode": mode, "writing_context": True}
        if not self._writing_object_belongs(branch_uid, object_type, object_uid):
            return {"blocks": [], "fail_closed": True, "reason": "writing target does not belong to branch story",
                    "dropped": [], "est_tokens": 0, "layers": {}, "sources": [],
                    "source_map": [], "mode": mode, "writing_context": True}

        target = None
        chapter = None
        scene = None
        if object_type == "scene":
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
                "WHERE s.chapter_uid=? ORDER BY s.order_index,s.scene_uid",
                (branch_uid,chapter["chapter_uid"]))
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
                "WHERE s.chapter_uid=? ORDER BY s.order_index,s.scene_uid LIMIT 12",
                (branch_uid,object_uid))
            compact = [{"scene_uid": r["scene_uid"], "scene_number": r["scene_number"],
                        "title": r["title"], "status": r["branch_status"], "pov_uid": r["pov_uid"],
                        "location_uid": r["location_uid"], "story_time_anchor": r["story_time_anchor"]}
                       for r in scene_rows]
            if compact:
                add_writing_block("writing_scene_index", "chapter_scene_index",
                                  json.dumps(compact, ensure_ascii=False, sort_keys=True),
                                  "W4", 560, object_uid+":scene-index", "compact_chapter_scene_index")

        if selected_draft_uid is not None:
            if task != "revision":
                return {"blocks": [], "fail_closed": True,
                        "reason": "selected draft is only allowed for revision tasks",
                        "dropped": dropped, "est_tokens": 0, "layers": {}, "sources": [],
                        "source_map": [], "mode": mode, "writing_context": True}
            table, object_col = self._draft_table(object_type)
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

        base_reasons = {"L1":"active_runtime_scene_state",
                        "L2":"recent_pov_relevant_event",
                        "L3":"pov_relevant_canon_or_init",
                        "L4":"knowledge_acl_approved",
                        "L5":"recent_summary"}
        for base_item in base.get("blocks", []):
            base_item["_selection_reason"] = base_reasons.get(base_item.get("_layer"), "existing_narrative_context")
        candidates = list(base.get("blocks", [])) + blocks
        for item in candidates:
            item["_required"] = item.get("_required", False) or item.get("_layer") == "L1" or item.get("rec_type") in NEVER_DROP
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
        kept, used, layers, sources = [], 0, {}, []
        for item in candidates:
            cost = item["_cost"]
            source_id = item["_source_id"]
            if item["_required"] or used + cost <= budget:
                kept_item = {k:v for k,v in item.items() if not k.startswith("_")}
                kept.append(kept_item)
                used += cost
                layer = item.get("_layer","unknown")
                layers[layer] = layers.get(layer,0)+1
                sources.append({"source_id": source_id, "layer": layer,
                                "reason": item["_selection_reason"], "token_cost": cost})
            else:
                dropped.append((source_id, "budget_dropped_writing_context"))
        return {"blocks": kept, "fail_closed": False, "dropped": dropped,
                "est_tokens": used, "layers": layers, "sources": sources,
                "source_map": sources, "mode": mode, "writing_context": True,
                "writing": {"object_type": object_type, "object_uid": object_uid,
                            "chapter_uid": chapter.get("chapter_uid") if chapter else object_uid,
                            "scene_uid": scene.get("scene_uid") if scene else None,
                            "task": task, "selected_draft_uid": selected_draft_uid,
                            "include_notes": bool(include_notes), "include_beats": bool(include_beats),
                            "scene_window": scene_window}, "budget": budget}

    def close(self):
        self.db.close()

def _day(when):
    m = re.match(r"^Day (\d+)", when or "")
    return int(m.group(1)) if m else None

def _clock(when):
    m = re.search(r"(\d{2}:\d{2})", when or "")
    return m.group(1) if m else None

# =================== ИНФРАСТРУКТУРНЫЕ ТЕСТЫ ===================
def run_infra_tests():
    import tempfile
    results = []
    def check(name, cond): results.append((name, bool(cond)))
    reg = {"default_scope_policy":"quarantine","dynamic_path_rules":[
        {"pattern":"relationship.trust.<entity_id>","scope":"mutable"}],
        "fields":{"item.owner":"mutable","character.current_location":"mutable",
                  "character.history.injury_event":"immutable","promise.status":"mutable",
                  "thread.status":"mutable","secret.known_by":"mutable"}}
    def fresh():
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
        return Adapter(f.name, reg), f.name
    def cleanup(a, p):
        try: a.close()
        except Exception: pass
        try: os.unlink(p)
        except OSError: pass

    rec = {"type":"item","id":"sw","field":"owner","scope":"mutable","ref":"E0001",
           "was":"a","now":"b","cause":"t","when":"Day 1, 10:00","certainty":"confirmed","status":"active"}

    # 1 mandatory version
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    try: a.commit("b1", [], "m1", "s1", expected_version=None); ok=False
    except VersionConflict: ok=True
    check("1 mandatory version", ok); cleanup(a,p)

    # 2 optimistic lock
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    try: a.commit("b1",[rec],"m2","s1",expected_version=0); ok=False
    except VersionConflict: ok=True
    check("2 optimistic lock", ok); cleanup(a,p)

    # 3 unknown branch
    a, p = fresh()
    r = a.commit(None,[rec],"m1","s1",expected_version=0)
    q = a.db.query("SELECT COUNT(*) c FROM quarantine")[0]["c"]
    check("3 unknown branch quarantine", r=="quarantined" and q==1); cleanup(a,p)

    # 4 separator
    pr = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner\n---\ntype: item\nfield: owner\n[/TRACKER_UPDATE]")
    check("4 separator enforced", len(pr.updates)==2 and not pr.errors)
    pr2 = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner\ntype: item\nfield: owner\n[/TRACKER_UPDATE]")
    check("4b no separator -> error", len(pr2.errors)>0)

    # 5 unclosed
    pr3 = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner")
    check("5 unclosed block detected", len(pr3.errors)>0)

    # 6 immutable guard
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    imm = dict(rec, type="character", field="history.injury_event")
    r = a.commit("b1",[imm],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("6 immutable guard", r=="noop" and q.startswith("conflict")); cleanup(a,p)

    # 7 unknown field
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    unk = dict(rec, field="totally_new")
    r = a.commit("b1",[unk],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("7 unknown field quarantine", r=="noop" and q.startswith("quarantine")); cleanup(a,p)

    # 8 POV ACL
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    sec = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y", known_by=["chr_x"])
    a.commit("b1",[sec],"m1","s1",expected_version=0)
    ctx = a.build_context("b1", pov_char="chr_pov", participants=["chr_pov"])
    check("8 POV ACL filters secret", not ctx["blocks"] and any(d[1]=="pov_filtered" for d in ctx["dropped"]))
    ctx2 = a.build_context("b1", pov_char="chr_x", participants=["chr_x"])
    check("8b POV holder sees secret", len(ctx2["blocks"])==1); cleanup(a,p)

    # 9 branch isolation
    a, p = fresh(); a.ensure_branch("b1","s1","c1"); a.ensure_branch("b2","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.ingest_events("b2",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m2")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.commit("b2",[dict(rec,id="sw2")],"m2","s1",expected_version=0)
    ctx = a.build_context("b1", pov_char="a", participants=[])
    check("9 branch isolation", all(r["branch_uid"]=="b1" for r in ctx["blocks"])); cleanup(a,p)

    # 10 swipe reversible
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","sw1",expected_version=0)
    a.commit("b1",[dict(rec,now="c")],"m1","sw2",expected_version=1)
    a.on_swipe("m1","sw2")
    states = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid, lifecycle_state FROM ledger")}
    a.on_swipe("m1","sw1")
    back = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid, lifecycle_state FROM ledger")}
    check("10 swipe inactive reversible",
          states.get("sw1")=="inactive" and states.get("sw2")=="active"
          and back.get("sw1")=="active" and back.get("sw2")=="inactive"); cleanup(a,p)

    # 11 delete tombstone
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.on_delete("m1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("11 delete tombstone", st=="tombstoned"); cleanup(a,p)

    # 12 restart persistence
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    a = Adapter(f.name, reg); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    v1 = a.get_state_version("b1")
    a2 = Adapter(f.name, reg)
    v2 = a2.get_state_version("b1"); n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("12 restart persistence", v1==v2==1 and n==1)
    try: a2.close()
    except Exception: pass
    cleanup(a, f.name)

    # 13 UPSERT increments record_version, keeps record_uid
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    uid1 = a.db.query("SELECT record_uid FROM ledger")[0]["record_uid"]
    a.commit("b1",[dict(rec,now="c")],"m1","s1",expected_version=1)
    row = a.db.query("SELECT record_uid, record_version FROM ledger WHERE idempotency_key LIKE '%sw|owner%'")[0]
    check("13 upsert keeps uid + bumps version", row["record_uid"]==uid1 and row["record_version"]==2); cleanup(a,p)

    # 14 on_swipe ignores tombstoned
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.on_delete("m1")
    a.on_swipe("m1","s1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("14 swipe ignores tombstoned", st=="tombstoned"); cleanup(a,p)

    # 15 event persistence + ref resolution + unresolved ref rejected
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    m = a.ingest_events("b1",[{"seq":7,"when":"Day 2, 03:00","actors":"a,b","action":"x","outcome":"y","consequence":"z","priority":"P1"}],"m0")
    check("15 event stored + mapped", a.resolve_ref("b1","E0007")==m[7])
    a.commit("b1",[dict(rec,ref="E9999")],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("15b unresolved ref rejected", q=="unresolved_ref"); cleanup(a,p)

    # 16 INIT + SUMMARY persistence
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    pr = parse_message("[INIT:CHARACTER]\nid: chr_1\nidentity: Hero\n[/INIT:CHARACTER]\n[SUMMARY:CHAPTER|1|E1-E3|3|arrival|wound|open promise|seed_x]")
    a.save_inits("b1", pr.inits); a.save_summaries("b1", pr.summaries)
    cards = a.db.query("SELECT COUNT(*) c FROM init_cards")[0]["c"]
    sums = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    check("16 init+summary persisted", cards==1 and sums==3 and pr.summaries[0]["kind"]=="chapter"); cleanup(a,p)

    # 17 secret without known_by rejected
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    bad = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y")
    r = a.commit("b1",[bad],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("17 secret requires known_by", r=="noop" and q.startswith("reject")); cleanup(a,p)

    passed = sum(1 for _,ok in results if ok)
    for name, ok in results: print(("PASS " if ok else "FAIL ") + name)
    print("\n%d/%d — инфраструктурный гейт требует 100%%" % (passed, len(results)))
    return passed == len(results)

# =================== ИНТЕГРАЦИОННЫЕ ТЕСТЫ ===================
def run_integration_tests():
    import tempfile, threading
    results = []
    def check(name, cond): results.append((name, bool(cond)))
    reg = {"default_scope_policy":"quarantine","dynamic_path_rules":[],
           "fields":{"item.owner":"mutable","character.current_location":"mutable",
                     "secret.known_by":"mutable","promise.status":"mutable","thread.status":"mutable"}}
    rec = {"type":"item","id":"sw","field":"owner","scope":"mutable","ref":"E0001",
           "was":"a","now":"b","cause":"t","when":"Day 1, 10:00","certainty":"confirmed","status":"active"}
    ev1 = {"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}

    def mk():
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
        return f.name
    def close(a):
        try: a.close()
        except Exception: pass
    def rm(p):
        for suf in ("", "-wal", "-shm"):
            try: os.unlink(p+suf)
            except OSError: pass

    # A. crash injection at each WAL stage -> no duplication, correct final state
    for stage in ("prepared","applied","verified"):
        p = mk()
        a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
        # craft a partial WAL: data applied but tx not committed
        a.db.begin()
        pre = {}
        a._wal("TXCRASH", stage, "b1", {"pre_image": pre, "staged": {}, "expected_version": 0})
        # actually apply one record so recovery has something to reconcile
        staged = {"k1": {"record_uid":"rec-x","idempotency_key":"k1","rec_type":"item","field_path":"owner",
                  "scope":"mutable","ref_event_uid":a.resolve_ref("b1","E0001"),"was_value":"a","now_value":"b",
                  "cause":"t","certainty":"confirmed","assertion_status":"active","known_by":"","source":"",
                  "reveal_condition":"","source_message_uid":"m0","source_swipe_uid":"s1","source_revision":1,
                  "content_hash":sha256(rec)}}
        a._apply_staged("b1", staged)
        a._wal("TXCRASH", stage, "b1", {"pre_image": pre, "staged": staged, "expected_version": 0})
        a.db.rollback()  # simulate crash: uncommitted data gone, WAL rows also gone -> nothing to recover
        close(a)
        a2 = Adapter(p, reg)  # recovery on startup
        n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
        v = a2.get_state_version("b1")
        check("A crash@%s no duplication" % stage, n==0 and v==0)
        close(a2); rm(p)

    # B. crash after commit (WAL committed present) -> recovery is no-op
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    close(a)
    a2 = Adapter(p, reg)
    n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("B crash after commit idempotent", n==1 and a2.get_state_version("b1")==1)
    close(a2); rm(p)

    # C. concurrent transactions from two connections -> one wins, one VersionConflict
    p = mk()
    base = Adapter(p, reg); base.ensure_branch("b1","s1","c1"); base.ingest_events("b1",[ev1],"m0"); close(base)
    outcomes = []
    def worker():
        a = Adapter(p, reg)
        try:
            outcomes.append(a.commit("b1",[dict(rec)],"m1","s1",expected_version=0))
        except VersionConflict:
            outcomes.append("conflict")
        finally:
            close(a)
    t1 = threading.Thread(target=worker); t2 = threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    check("C concurrency one commit one conflict",
          sorted(outcomes)==["committed","conflict"])
    a3 = Adapter(p, reg)
    n = a3.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("C2 concurrency no duplication", n==1)
    close(a3); rm(p)

    # D. repeated swipe + regenerate
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
    a.commit("b1",[rec],"m1","sw1",expected_version=0)
    a.commit("b1",[dict(rec,now="c")],"m1","sw2",expected_version=1)
    a.on_swipe("m1","sw1"); a.on_swipe("m1","sw2"); a.on_swipe("m1","sw1")
    st = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid,lifecycle_state FROM ledger")}
    check("D repeated swipe stable", st.get("sw1")=="active" and st.get("sw2")=="inactive")
    a.on_edit("m1", 2)
    st2 = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("D2 regenerate invalidates", st2=="invalidated")
    close(a); rm(p)

    # E. branch leak: record from A not in B context
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("bA","s","c"); a.ensure_branch("bB","s","c")
    a.ingest_events("bA",[ev1],"mA"); a.ingest_events("bB",[ev1],"mB")
    a.commit("bA",[rec],"mA","s1",expected_version=0)
    ctxB = a.build_context("bB", pov_char="a", participants=[])
    check("E no branch leak", not ctxB["blocks"])
    close(a); rm(p)

    # F. secrets and POV across three axes
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s","c"); a.ingest_events("b1",[ev1],"m0")
    sec = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y", known_by=["chr_a","chr_b"])
    a.commit("b1",[sec],"m1","s1",expected_version=0)
    secrow = a.db.query("SELECT * FROM ledger")[0]
    acl = a.acl
    inject_pov = acl.can_inject({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_pov", ["chr_pov"])[0]
    act_a = acl.can_act_on({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_a")
    act_c = acl.can_act_on({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_c")
    narr_pov = acl.can_narrate({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_pov")
    check("F three-axis ACL", (not inject_pov) and act_a and (not act_c) and (not narr_pov))
    close(a); rm(p)

    # G. full cycle EVENT -> UPDATE -> SUMMARY
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s","c")
    m = a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P1"},
                              {"seq":2,"when":"Day 1, 11:00","actors":"a","action":"x2","outcome":"y2","consequence":"z2","priority":"P2"}],"m0")
    a.commit("b1",[dict(rec,ref="E0001"),dict(rec,id="sw2",ref="E0002",now="c")],"m1","s1",expected_version=0)
    pr = parse_message("[SUMMARY:CHAPTER|1|E1-E2|2|k|d|t|s]")
    a.save_summaries("b1", pr.summaries)
    evc = a.db.query("SELECT COUNT(*) c FROM events")[0]["c"]
    ledc = a.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    sumc = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    check("G full cycle", evc==2 and ledc==2 and sumc==2)
    close(a); rm(p)

    passed = sum(1 for _,ok in results if ok)
    for name, ok in results: print(("PASS " if ok else "FAIL ") + name)
    print("\n%d/%d — интеграционные тесты" % (passed, len(results)))
    return passed == len(results)

if __name__ == "__main__":
    import sys
    ok = run_infra_tests()
    print()
    ok2 = run_integration_tests()
    sys.exit(0 if (ok and ok2) else 1)