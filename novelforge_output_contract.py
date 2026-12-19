"""Strict, side-effect-free validator for NovelForge Core 2.2.4 raw output.

This module deliberately validates the untouched model response. It never repairs,
normalizes, sanitizes, or persists source text. The caller decides whether a valid
no-state-change response is permitted for the current task/mode.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VALIDATOR_VERSION = "0.1.0"
CORE_VERSION = "2.2.4"
SCHEMA_VERSION = "0.1.9"
CONTRACT_VERSION = CORE_VERSION
MAX_RAW_CHARS = 200_000
TIME_RE = re.compile(r"^Day \d+, \d{2}:\d{2}$")
FIELD_RE = re.compile(r"^[a-z_]+(?:\.[a-z0-9_]+)*$")
EVENT_ID_RE = re.compile(r"^E\d+$")

REC_TYPES = {
    "character", "location", "item", "relationship", "secret", "knowledge",
    "clue", "quest", "faction", "wound", "resource", "promise", "thread",
    "seed", "timeline", "parallel",
}
SCOPES = {"immutable", "mutable", "transient"}
CERTAINTIES = {"confirmed", "inferred", "rumor", "unknown", "disputed", "disproved"}
STATUSES = {"active", "superseded", "retracted"}

INIT_FIELDS = {
    "character": {
        "identity", "appearance", "personality", "voice", "motives", "goals",
        "relationships", "knowledge", "skills_and_limits", "history", "current_state",
    },
    "location": {
        "identity", "appearance", "atmosphere", "connections", "history", "current_state",
    },
}
SCENE_FIELDS = {
    "region", "location", "when", "weather", "present", "goal",
    "unfinished", "intents", "hooks",
}
UPDATE_FIELDS = {
    "type", "id", "entity", "field", "scope", "ref", "was", "now", "cause",
    "when", "certainty", "status", "links", "source", "reveal_condition", "known_by",
}
SUMMARY_ARITY = {"CHAPTER": 7, "ARC": 5, "GLOBAL": 4}

def _issue(code: str, block: str, message: str, offset: Optional[int] = None,
           end_offset: Optional[int] = None) -> dict:
    item = {"code": code, "block": block, "message": message}
    if offset is not None:
        item["offset"] = offset
    if end_offset is not None:
        item["end_offset"] = end_offset
    return item

def _split_pipe(value: str) -> List[str]:
    out, buf, i = [], [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\":
            if i + 1 >= len(value) or value[i + 1] not in ("\\", "|"):
                raise ValueError("invalid pipe escape")
            buf.append(value[i + 1])
            i += 2
        elif ch == "|":
            out.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    out.append("".join(buf).strip())
    return out

def _parse_array(value: str, field: str) -> List[str]:
    """Core's bracketed entity-id list; supports [a, b] and JSON ["a", "b"]."""
    raw = value.strip()
    if not (raw.startswith("[") and raw.endswith("]")):
        raise ValueError(f"{field} must use bracketed array syntax")
    inner = raw[1:-1].strip()
    if not inner:
        return []
    if inner.startswith('"') or inner.startswith("'"):
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            raise ValueError(f"{field} quoted array must be valid JSON")
        if not isinstance(parsed, list) or any(not isinstance(x, str) for x in parsed):
            raise ValueError(f"{field} must be an array of strings")
        values = [x.strip() for x in parsed]
    else:
        values = [x.strip() for x in inner.split(",")]
    if any(not x for x in values):
        raise ValueError(f"{field} contains an empty item")
    if len(values) != len(set(values)):
        raise ValueError(f"{field} contains duplicate items")
    return values

def _parse_kv_lines(body: str, allowed: set, required: set, block: str,
                    issues: list, offset: int) -> dict:
    fields = {}
    for line_no, raw in enumerate(body.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if ":" not in line:
            issues.append(_issue("syntax", block, f"line {line_no}: expected key: value", offset))
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if not key or not re.fullmatch(r"[a-z_]+", key):
            issues.append(_issue("syntax", block, f"line {line_no}: invalid field name {key!r}", offset))
            continue
        if key in fields:
            issues.append(_issue("duplicate_field", block, f"duplicate field {key}", offset))
            continue
        if key not in allowed:
            issues.append(_issue("unknown_field", block, f"unknown field {key}", offset))
            continue
        fields[key] = value
    for key in sorted(required - set(fields)):
        issues.append(_issue("required_field", block, f"missing required field {key}", offset))
    for key, value in fields.items():
        if not value:
            issues.append(_issue("empty_value", block, f"field {key} must not be empty", offset))
    return fields

def _parse_update(body: str, issues: list, offset: int) -> List[dict]:
    records, current = [], {}
    for line_no, raw in enumerate(body.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line == "---":
            if not current:
                issues.append(_issue("empty_record", "TRACKER_UPDATE", f"empty record before separator at line {line_no}", offset))
            else:
                records.append(current)
                current = {}
            continue
        if ":" not in line:
            issues.append(_issue("syntax", "TRACKER_UPDATE", f"line {line_no}: expected key: value", offset))
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if not re.fullmatch(r"[a-z_]+", key):
            issues.append(_issue("syntax", "TRACKER_UPDATE", f"line {line_no}: invalid key {key!r}", offset))
            continue
        if key not in UPDATE_FIELDS:
            issues.append(_issue("unknown_field", "TRACKER_UPDATE", f"unknown field {key}", offset))
            continue
        if key in current:
            issues.append(_issue("duplicate_field", "TRACKER_UPDATE", f"duplicate field {key}", offset))
            continue
        current[key] = value
    if current:
        records.append(current)
    elif body.strip().endswith("---"):
        issues.append(_issue("empty_record", "TRACKER_UPDATE", "empty final record", offset))
    if not records:
        issues.append(_issue("empty_block", "TRACKER_UPDATE", "block contains no records", offset))
    return records

def _validate_update(rec: dict, registry: dict, issues: list, offset: int, user_correction: bool = False) -> None:
    required = {
        "type", "id", "field", "scope", "ref", "was", "now",
        "cause", "when", "certainty", "status",
    }
    for key in sorted(required - set(rec)):
        issues.append(_issue("required_field", "TRACKER_UPDATE", f"missing required field {key}", offset))
    for key in required & set(rec):
        if not rec[key]:
            issues.append(_issue("empty_value", "TRACKER_UPDATE", f"field {key} must not be empty", offset))
    if rec.get("type") and rec["type"] not in REC_TYPES:
        issues.append(_issue("enum", "TRACKER_UPDATE", f"invalid type {rec['type']}", offset))
    if rec.get("scope") and rec["scope"] not in SCOPES:
        issues.append(_issue("enum", "TRACKER_UPDATE", f"invalid scope {rec['scope']}", offset))
    if rec.get("certainty") and rec["certainty"] not in CERTAINTIES:
        issues.append(_issue("enum", "TRACKER_UPDATE", f"invalid certainty {rec['certainty']}", offset))
    if rec.get("status") and rec["status"] not in STATUSES:
        issues.append(_issue("enum", "TRACKER_UPDATE", f"invalid status {rec['status']}", offset))
    if rec.get("ref") and not EVENT_ID_RE.fullmatch(rec["ref"]):
        issues.append(_issue("pattern", "TRACKER_UPDATE", "ref must match E followed by digits", offset))
    if rec.get("when") and not TIME_RE.fullmatch(rec["when"]):
        issues.append(_issue("pattern", "TRACKER_UPDATE", "when must match Day N, HH:MM", offset))
    if rec.get("field") and not FIELD_RE.fullmatch(rec["field"]):
        issues.append(_issue("pattern", "TRACKER_UPDATE", "field path does not match Core schema", offset))
    for key in ("was", "now", "cause"):
        if key in rec and len(rec[key]) > 2000:
            issues.append(_issue("length", "TRACKER_UPDATE", f"{key} exceeds 2000 characters", offset))
    for key in ("links", "known_by"):
        if key in rec:
            try:
                rec[key] = _parse_array(rec[key], key)
            except ValueError as exc:
                issues.append(_issue("array", "TRACKER_UPDATE", str(exc), offset))
    rec_type = rec.get("type")
    if rec_type in {"secret", "knowledge", "clue"} and not rec.get("source"):
        issues.append(_issue("required_field", "TRACKER_UPDATE", f"{rec_type} requires source", offset))
    if rec_type == "secret":
        if not rec.get("reveal_condition"):
            issues.append(_issue("required_field", "TRACKER_UPDATE", "secret requires reveal_condition", offset))
        if not rec.get("known_by"):
            issues.append(_issue("required_field", "TRACKER_UPDATE", "secret requires non-empty known_by", offset))
    field_path = rec.get("field", "")
    if rec_type and field_path:
        fields = registry.get("fields", {})
        full = rec_type + "." + field_path
        scope = fields.get(full)
        if scope is None:
            actual_parts = full.split(".")
            for rule in registry.get("dynamic_path_rules", []):
                pattern_parts = str(rule.get("pattern", "")).split(".")
                if len(pattern_parts) != len(actual_parts):
                    continue
                matches = all(
                    (part == actual or
                     (part.startswith("<") and part.endswith(">") and bool(actual)))
                    for part, actual in zip(pattern_parts, actual_parts)
                )
                if matches:
                    scope = rule.get("scope")
                    break
        if scope is None:
            issues.append(_issue("registry", "TRACKER_UPDATE", f"field path not registered: {full}", offset))
        elif rec.get("scope") and scope != rec["scope"]:
            issues.append(_issue("registry_scope", "TRACKER_UPDATE", f"scope {rec['scope']} conflicts with registry scope {scope} for {full}", offset))
        elif scope == "immutable" and not user_correction:
            issues.append(_issue("immutable_conflict", "TRACKER_UPDATE", f"{full} requires an explicit user correction", offset))

def _parse_event(payload: str, issues: list, offset: int) -> Optional[dict]:
    try:
        parts = _split_pipe(payload)
    except ValueError as exc:
        issues.append(_issue("syntax", "EVENT", str(exc), offset))
        return None
    if len(parts) not in (7, 9):
        issues.append(_issue("arity", "EVENT", f"expected 7 or 9 fields, got {len(parts)}", offset))
        return None
    seq, when, actors, action, outcome, consequence, priority = parts[:7]
    if not re.fullmatch(r"E\d+", seq) or int(seq[1:]) < 1:
        issues.append(_issue("pattern", "EVENT", "event id must be E followed by a positive integer", offset))
    if not TIME_RE.fullmatch(when):
        issues.append(_issue("pattern", "EVENT", "when must match Day N, HH:MM", offset))
    actor_parts = [x.strip() for x in actors.split(",")]
    actor_list = [x for x in actor_parts if x]
    if not actor_list or len(actor_list) != len(actor_parts):
        issues.append(_issue("required_field", "EVENT", "actors must be a comma-separated list without empty entries", offset))
    for name, value in (("action", action), ("outcome", outcome), ("consequence", consequence)):
        if not value:
            issues.append(_issue("required_field", "EVENT", f"{name} must not be empty", offset))
    if priority not in {"P1", "P2", "P3"}:
        issues.append(_issue("enum", "EVENT", f"invalid priority {priority}", offset))
    event = {
        "seq": int(seq[1:]) if re.fullmatch(r"E\d+", seq) else None,
        "event_id": seq, "when": when, "actors": actor_list, "action": action,
        "outcome": outcome, "consequence": consequence, "priority": priority,
    }
    if len(parts) == 9:
        if parts[7] != "offscreen":
            issues.append(_issue("syntax", "EVENT", "off-screen variant requires literal offscreen marker", offset))
        if not parts[8].startswith("channel:") or not parts[8][len("channel:"):].strip():
            issues.append(_issue("required_field", "EVENT", "off-screen variant requires non-empty channel", offset))
        event["offscreen"] = True
        event["channel"] = parts[8][len("channel:"):].strip() if parts[8].startswith("channel:") else ""
    return event

def validate_raw_output(
    raw_text: str,
    registry: Optional[dict] = None,
    known_event_ids: Optional[Iterable[str]] = None,
    last_event_seq: Optional[int] = None,
    user_correction: bool = False,
    mode: Optional[str] = None,
    task: Optional[str] = None,
    allow_no_state_change: bool = True,
    max_chars: int = MAX_RAW_CHARS,
) -> dict:
    """Return status=valid|valid_no_state_change|invalid and structured diagnostics."""
    registry = registry or {}
    result = {
        "validator_version": VALIDATOR_VERSION,
        "core_version": CORE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "contract_version": CONTRACT_VERSION,
        "context": {"mode": mode, "task": task, "allow_no_state_change": allow_no_state_change},
        "raw_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest() if isinstance(raw_text, str) else None,
        "prose_ranges": [],
        "status": "invalid",
        "valid": False,
        "raw_text": raw_text if isinstance(raw_text, str) else None,
        "blocks": {"events": [], "updates": [], "inits": [], "summaries": [], "scenes": []},
        "diagnostics": [],
    }
    issues = result["diagnostics"]
    if not isinstance(raw_text, str):
        issues.append(_issue("input_type", "message", "raw output must be a string"))
        return result
    if len(raw_text) > max_chars:
        issues.append(_issue("size_limit", "message", f"raw output exceeds {max_chars} characters"))
        return result

    # Catch control-like tags including malformed whitespace/casing before the legacy parser sees them.
    token_re = re.compile(r"\[(/?)(EVENT|TRACKER(?:[_ -]?UPDATE)|INIT|SUMMARY|SCENE)\b([^\]]*)(?:\]|$)", re.I)
    tokens = list(token_re.finditer(raw_text))
    spans = []
    parsed_blocks = []
    counts = {"TRACKER_UPDATE": 0, "SCENE": 0}
    summary_counts = {}
    for match in tokens:
        closing, name, tail = match.group(1), re.sub(r"[\s-]+", "_", match.group(2).upper()), match.group(3)
        offset = match.start()
        token = match.group(0)
        if not token.endswith("]"):
            issues.append(_issue("unclosed_tag", name, "control tag is missing closing ]", offset, match.end()))
            continue
        if name == "EVENT":
            if closing or not tail.startswith("|") or token != "[EVENT" + tail + "]":
                issues.append(_issue("tag_grammar", "EVENT", "expected exact [EVENT|... ] opening record", offset, match.end()))
                continue
            event = _parse_event(tail[1:], issues, offset)
            if event:
                result["blocks"]["events"].append(event)
            spans.append((match.start(), match.end()))
            continue
        if name == "TRACKER_UPDATE":
            expected = "[/TRACKER_UPDATE]" if closing else "[TRACKER_UPDATE]"
            if token != expected:
                issues.append(_issue("tag_grammar", name, f"expected exact {expected}", offset, match.end()))
            if not closing:
                counts[name] += 1
            spans.append((match.start(), match.end()))
        elif name in {"INIT", "SUMMARY", "SCENE"}:
            allowed = (
                (name == "INIT" and tail in {":CHARACTER", ":LOCATION"}) or
                (name == "SUMMARY" and not closing and any(tail.startswith(x + "|") for x in (":CHAPTER", ":ARC", ":GLOBAL"))) or
                (name == "SCENE" and tail == "")
            )
            expected_open = "[" + name + tail + "]"
            expected_close = "[/" + name + tail + "]"
            exact = (token == expected_open if name == "SUMMARY" else token in {expected_open, expected_close})
            if not allowed or not exact:
                issues.append(_issue("tag_grammar", name, "unsupported or malformed control tag", offset, match.end()))
            elif name == "SUMMARY":
                summary_kind = tail.split("|", 1)[0][1:]
                summary_counts[summary_kind] = summary_counts.get(summary_kind, 0) + 1
                if summary_counts[summary_kind] > 1:
                    issues.append(_issue("block_count", "SUMMARY:" + summary_kind,
                                         "Core permits at most one summary of each kind", offset, match.end()))
                summary_body = tail.split("|", 1)[1] if "|" in tail else ""
                parsed_blocks.append(("SUMMARY:" + summary_kind, summary_body, offset))
            spans.append((match.start(), match.end()))

    if counts["TRACKER_UPDATE"] > 1:
        issues.append(_issue("block_count", "TRACKER_UPDATE", "Core permits at most one TRACKER_UPDATE block"))

    # Pair and parse all paired block families with a single ordered stack.
    paired = re.compile(r"\[(/)?(TRACKER_UPDATE|INIT:(?:CHARACTER|LOCATION)|SUMMARY:(?:CHAPTER|ARC|GLOBAL)|SCENE)\]", re.I)
    stack = []
    block_ranges = []
    for match in paired.finditer(raw_text):
        is_close, tag = bool(match.group(1)), match.group(2).upper()
        if not is_close:
            if tag == "SCENE":
                counts["SCENE"] += 1
                if counts["SCENE"] > 1:
                    issues.append(_issue("block_count", "SCENE",
                                         "Core permits at most one current SCENE block", match.start(), match.end()))
            stack.append((tag, match.start(), match.end()))
        else:
            if not stack:
                issues.append(_issue("unexpected_close", tag, "closing tag without matching opening tag", match.start()))
                continue
            open_tag, start, body_start = stack.pop()
            if open_tag != tag:
                issues.append(_issue("misnested_tag", tag, f"closing {tag} while {open_tag} is open", match.start()))
                continue
            parsed_blocks.append((tag, raw_text[body_start:match.start()], start))
            block_ranges.append((start, match.start(), match.end(), tag))
    for tag, start, _ in stack:
        issues.append(_issue("unclosed_block", tag, "opening tag has no matching close", start))

    for block_start, block_end, block_close_end, block_tag in block_ranges:
        for token_match in tokens:
            if block_start < token_match.start() < block_end:
                nested_name = token_match.group(2).upper()
                issues.append(_issue(
                    "nested_control_block", block_tag,
                    f"{nested_name} control tag cannot be nested inside {block_tag}",
                    token_match.start(),
                ))

    for tag, body, offset in parsed_blocks:
        if tag == "TRACKER_UPDATE":
            records = _parse_update(body, issues, offset)
            for rec in records:
                _validate_update(rec, registry, issues, offset, user_correction=user_correction)
            result["blocks"]["updates"].extend(records)
        elif tag.startswith("INIT:"):
            kind = tag.split(":", 1)[1].lower()
            fields = _parse_kv_lines(body, INIT_FIELDS[kind], {"identity"}, tag, issues, offset)
            if fields:
                result["blocks"]["inits"].append({"card_type": kind, "fields": fields})
        elif tag == "SCENE":
            lines = [line for line in body.splitlines() if line.strip()]
            if not lines:
                issues.append(_issue("empty_block", tag, "scene block is empty", offset))
                continue
            head = [part.strip() for part in lines[0].split(" / ")]
            if len(head) != 4:
                issues.append(_issue("scene_header", tag, "expected region / location / Day N, HH:MM / weather", offset))
                continue
            scene = dict(zip(("region", "location", "when", "weather"), head))
            tail = "\n".join(lines[1:])
            extra = _parse_kv_lines(tail, SCENE_FIELDS, {"present", "goal"}, tag, issues, offset)
            for key in scene:
                if not scene[key]:
                    issues.append(_issue("empty_value", tag, f"header field {key} must not be empty", offset))
            if not TIME_RE.fullmatch(scene["when"]):
                issues.append(_issue("pattern", tag, "when must match Day N, HH:MM", offset))
            if "present" in extra:
                scene["present"] = extra["present"]
            if "goal" in extra:
                scene["goal"] = extra["goal"]
            scene.update({k: v for k, v in extra.items() if k not in {"present", "goal"}})
            result["blocks"]["scenes"].append(scene)
        elif tag.startswith("SUMMARY:"):
            kind = tag.split(":", 1)[1]
            try:
                summary_body = body.strip()
                if summary_body.startswith("|"):
                    summary_body = summary_body[1:]
                parts = _split_pipe(summary_body)
                if len(parts) != SUMMARY_ARITY[kind]:
                    raise ValueError(f"expected {SUMMARY_ARITY[kind]} fields, got {len(parts)}")
                if kind == "CHAPTER":
                    n, span, last, *rest = parts
                    if not n.isdigit() or int(n) < 1 or not re.fullmatch(r"E\d+-E\d+", span) or not last.isdigit():
                        raise ValueError("invalid chapter number, event span, or last_event_id")
                    start_seq, end_seq = [int(x[1:]) for x in span.split("-")]
                    if start_seq < 1 or end_seq < start_seq:
                        raise ValueError("chapter event span must be ascending and positive")
                    if any(not x for x in rest):
                        raise ValueError("chapter summary fields must not be empty")
                    summary = {"kind": "chapter", "n": int(n), "span": span,
                               "last_event_id": int(last), "key_events": rest[0],
                               "state_delta": rest[1], "open_threads": rest[2], "unpaid_seeds": rest[3]}
                elif kind == "ARC":
                    if not parts[0] or not parts[1] or not parts[2].isdigit() or any(not x for x in parts[3:]):
                        raise ValueError("arc fields must be non-empty and last_event_id numeric")
                    summary = {"kind": "arc", "name": parts[0], "chapters": parts[1],
                               "last_event_id": int(parts[2]), "resolved": parts[3], "unresolved": parts[4]}
                else:
                    if any(not x for x in parts[:3]) or not parts[3].isdigit():
                        raise ValueError("global fields must be non-empty and last_event_id numeric")
                    summary = {"kind": "global", "synopsis": parts[0], "current_stakes": parts[1],
                               "active_threads": parts[2], "last_event_id": int(parts[3])}
                result["blocks"]["summaries"].append(summary)
            except ValueError as exc:
                issues.append(_issue("summary_schema", tag, str(exc), offset))

    # Expose exact prose ranges as the complement of recognized service-block ranges.
    service_ranges = []
    for token_match in tokens:
        token_name = re.sub(r"[\s-]+", "_", token_match.group(2).upper())
        if token_name in {"EVENT", "SUMMARY"} and token_match.group(0).endswith("]"):
            service_ranges.append((token_match.start(), token_match.end()))
    service_ranges.extend((start, close_end) for start, _close_start, close_end, _tag in block_ranges)
    merged = []
    for start, end in sorted(service_ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    cursor = 0
    for start, end in merged:
        if cursor < start:
            result["prose_ranges"].append({"start": cursor, "end": start})
        cursor = max(cursor, end)
    if cursor < len(raw_text):
        result["prose_ranges"].append({"start": cursor, "end": len(raw_text)})

    # Duplicate event IDs and monotonicity. Existing IDs are allowed here only so
    # persistence can apply its same-source/content idempotency check.
    event_ids = [e["event_id"] for e in result["blocks"]["events"] if e.get("event_id")]
    if len(event_ids) != len(set(event_ids)):
        issues.append(_issue("duplicate_event", "EVENT", "duplicate event id in one response"))
    known = set(known_event_ids or [])
    if last_event_seq is not None:
        previous = last_event_seq
        for event in result["blocks"]["events"]:
            seq = event.get("seq")
            if seq is not None:
                if seq <= previous and ("E%d" % seq) not in known:
                    issues.append(_issue("event_sequence", "EVENT", "E%d is not newer than current E%d" % (seq, previous)))
                previous = max(previous, seq)
    update_keys = [(r.get("type"), r.get("id"), r.get("field"), r.get("ref"))
                   for r in result["blocks"]["updates"]]
    if len(update_keys) != len(set(update_keys)):
        issues.append(_issue("duplicate_update", "TRACKER_UPDATE",
                             "duplicate state-delta identity (type/id/field/ref) in one response"))
    if known_event_ids is not None:
        known.update(event_ids)
        for rec in result["blocks"]["updates"]:
            ref = rec.get("ref")
            if ref and ref not in known:
                issues.append(_issue("unresolved_event_ref", "TRACKER_UPDATE", f"ref {ref} does not exist in this branch"))
    all_event_seq = {e["seq"] for e in result["blocks"]["events"] if e.get("seq") is not None}
    for summary in result["blocks"]["summaries"]:
        last = summary.get("last_event_id")
        branch_max = max([last_event_seq or 0, *all_event_seq])
        if known_event_ids is not None and last is not None and last != branch_max:
            issues.append(_issue("summary_event_ref", "SUMMARY",
                                 f"last_event_id must equal the latest branch event sequence E{branch_max}"))
        if last_event_seq is not None and last is not None and last > branch_max:
            issues.append(_issue("summary_event_ref", "SUMMARY", f"last_event_id {last} exceeds known branch event sequence"))
        if summary.get("kind") == "chapter":
            lo, hi = [int(x[1:]) for x in summary["span"].split("-")]
            if last is not None and last < hi:
                issues.append(_issue("summary_event_span", "SUMMARY:CHAPTER", "last_event_id precedes chapter span end"))
            if known_event_ids is not None:
                for seq in (lo, hi):
                    if ("E%d" % seq) not in known_event_ids and ("E%d" % seq) not in event_ids:
                        issues.append(_issue("summary_event_span", "SUMMARY:CHAPTER",
                                             f"chapter span endpoint E{seq} is absent from this branch"))

    if issues:
        result["status"] = "invalid"
        result["valid"] = False
    else:
        has_blocks = any(result["blocks"].values())
        if not has_blocks and not allow_no_state_change:
            issues.append(_issue("no_state_change_disallowed", "message",
                                 "this task requires a state-changing service record"))
            result["status"] = "invalid"
            result["valid"] = False
        else:
            result["status"] = "valid" if has_blocks else "valid_no_state_change"
            result["valid"] = True
    return result
