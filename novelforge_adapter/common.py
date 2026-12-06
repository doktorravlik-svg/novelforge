"""NovelForge Runtime Adapter (modular package: novelforge_adapter/).

Детерминированное ядро целостности: sha256-проверки, триггеры БД, оптимистичная
блокировка (state_version), строгий валидатор вывода. Актуальные версии — в
SCHEMA_VERSION / ADAPTER_RELEASE ниже. Тесты: python -m unittest discover -s tests -p "test_*.py"."""
import re, os, json, hashlib, sqlite3, time, uuid, threading, importlib.util

SCHEMA_VERSION = "0.1.15"
ADAPTER_RELEASE = "0.1.16.0-rc1"
CORE_COMPAT = ">=2.2.4,<2.3"
ROLLBACK_MAX_RETRIES = 3

# Load the strict raw-output validator relative to this canonical adapter file.
try:
    from novelforge_output_contract import validate_raw_output as _validate_raw_output
except ImportError:
    _contract_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "novelforge_output_contract.py")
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
class NotFoundError(StorageError): pass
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
        # SQLite docs recommend synchronous=NORMAL with WAL: durable across
        # application crashes, and across power loss the database stays
        # consistent (only the most recent transaction may be lost), while
        # avoiding an fsync on every commit.
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.lock = threading.RLock()
        self._transaction_state = threading.local()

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
        # Hold the re-entrant lock for the full transaction, not only BEGIN.
        # Adapter methods issue multiple exec/query calls between begin/commit;
        # per-call locking alone lets another HTTP/background thread interleave
        # statements on this shared SQLite connection.
        self.lock.acquire()
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            self._transaction_state.active = True
        except Exception:
            self.lock.release()
            raise

    def commit(self):
        if getattr(self._transaction_state, "active", False):
            try:
                self.conn.commit()
            except Exception:
                # A failed COMMIT (e.g. SQLITE_BUSY after busy_timeout) leaves the
                # transaction open on the shared connection. Roll it back before
                # releasing the lock so the next begin() does not fail with
                # "cannot start a transaction within a transaction".
                try:
                    self.conn.rollback()
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._transaction_state.active = False
                self.lock.release()
        else:
            # Preserve compatibility with callers that commit an autocommit
            # statement without having opened an explicit transaction.
            with self.lock:
                self.conn.commit()

    def rollback(self):
        if getattr(self._transaction_state, "active", False):
            try:
                self.conn.rollback()
            except sqlite3.Error:
                # A failed ROLLBACK (e.g. no active transaction after a prior
                # error) must not mask the caller's original exception.
                pass
            finally:
                self._transaction_state.active = False
                self.lock.release()
        else:
            with self.lock:
                self.conn.rollback()

    def close(self):
        with self.lock:
            try:
                self.conn.close()
            except sqlite3.Error:
                pass

# ---------- Adapter ----------
def _day(when):
    m = re.match(r"^Day (\d+)", when or "")
    return int(m.group(1)) if m else None

def _clock(when):
    m = re.search(r"(\d{2}:\d{2})", when or "")
    return m.group(1) if m else None

# =================== ИНФРАСТРУКТУРНЫЕ ТЕСТЫ ===================

__all__ = [name for name in globals() if not name.startswith('__')]
