"""SillyTavern World Info (Lorebook) exchange format (Phase 6 slice 5).

Pure mapping between an ST lorebook JSON file and the normalized form stored
in the existing project ``metadata.world_info`` (no new table, no schema
migration). Unknown ST fields are never dropped silently: they are preserved
under ``extensions`` (``_novelforge_unknown``) and reported in the preview,
and the export merges them back so a round-trip is lossless for fields this
runtime does not interpret. Fields that NovelForge activation does not use
(probability, sticky/cooldown/delay, recursion controls, insertion position)
are likewise preserved and listed as ignored semantics in the preview.

This module never touches the DB. Storage goes through
Adapter.update_project_metadata(); activation lives in the Adapter context
builder.
"""
import json

MAX_WORLD_INFO_ENTRIES = 1000
MAX_WORLD_INFO_CONTENT_CHARS = 20000
MAX_WORLD_INFO_KEY_CHARS = 200
MAX_WORLD_INFO_KEYS = 100
MAX_WORLD_INFO_COMMENT_CHARS = 500
MAX_WORLD_INFO_NAME_CHARS = 200
MAX_WORLD_INFO_DESCRIPTION_CHARS = 2000

# Entry fields understood by the ST 1.19.x engine (public/scripts/world-info.js:
# world_info_logic AND_ANY=0, NOT_ALL=1, NOT_ANY=2, AND_ALL=3) and by the
# long-standing lorebook JSON shape (entries keyed by uid).
ENTRY_DEFAULTS = {
    "key": [], "keysecondary": [], "comment": "", "content": "",
    "constant": False, "selective": False, "selectiveLogic": 0,
    "order": 100, "position": 0, "disable": False,
    "excludeRecursion": False, "preventRecursion": False,
    "delayUntilRecursion": False, "probability": 100, "useProbability": False,
    "depth": 4, "group": "", "groupOverride": False, "useGroupScoring": False,
    "scanDepth": None, "caseSensitive": False, "matchWholeWords": False,
    "automationId": "", "role": 0, "sticky": 0, "cooldown": 0, "delay": 0,
    "vectorized": False,
}
KNOWN_ENTRY_FIELDS = frozenset(ENTRY_DEFAULTS) | {"uid", "extensions"}
_BOOL_FIELDS = (
    "constant", "selective", "disable", "excludeRecursion",
    "preventRecursion", "delayUntilRecursion", "useProbability",
    "groupOverride", "useGroupScoring", "caseSensitive", "matchWholeWords",
    "vectorized",
)
_INT_FIELDS = {
    "selectiveLogic": (0, 0, 3), "order": (100, -100000, 100000),
    "position": (0, 0, 10), "depth": (4, 0, 100), "probability": (100, 0, 100),
    "role": (0, 0, 2), "sticky": (0, 0, 10000), "cooldown": (0, 0, 10000),
    "delay": (0, 0, 10000),
}
_STR_FIELDS = ("comment", "group", "automationId")
# Preserved on round-trip but not interpreted by NovelForge activation.
IGNORED_SEMANTICS_FIELDS = (
    "probability", "useProbability", "sticky", "cooldown", "delay",
    "vectorized", "excludeRecursion", "preventRecursion",
    "delayUntilRecursion", "position", "groupOverride", "useGroupScoring",
    "automationId",
)
_TOP_LEVEL_FIELDS = {
    "entries", "name", "description", "scanDepth", "tokenBudget",
    "recursiveScanning", "extensions",
}


def _warn(warnings, message):
    if message not in warnings and len(warnings) < 100:
        warnings.append(message)


def _as_bool(value, default, warnings, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    if value is None:
        return default
    _warn(warnings, "%s: expected a boolean, using default" % label)
    return default


def _as_int(value, default, minimum, maximum, warnings, label):
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        _warn(warnings, "%s: expected an integer, using default" % label)
        return default
    if value < minimum or value > maximum:
        _warn(warnings, "%s: value out of range, clamped" % label)
        return max(minimum, min(value, maximum))
    return value


def _as_str_list(value, warnings, label):
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        _warn(warnings, "%s: expected a string or array, ignored" % label)
        return []
    if len(items) > MAX_WORLD_INFO_KEYS:
        raise ValueError("%s: more than %d keys" % (label, MAX_WORLD_INFO_KEYS))
    out = []
    for item in items:
        if not isinstance(item, str):
            _warn(warnings, "%s: non-string key ignored" % label)
            continue
        text = item.strip()
        if not text:
            continue
        if len(text) > MAX_WORLD_INFO_KEY_CHARS:
            raise ValueError("%s: key exceeds %d characters"
                             % (label, MAX_WORLD_INFO_KEY_CHARS))
        if text not in out:
            out.append(text)
    return out


def _normalize_entry(raw, dict_key, fallback_uid, warnings):
    if not isinstance(raw, dict):
        raise ValueError("world info entry must be an object")
    uid = raw.get("uid")
    if isinstance(uid, bool) or not isinstance(uid, int) or uid < 0:
        try:
            uid = int(str(dict_key))
            if uid < 0:
                raise ValueError
        except (TypeError, ValueError):
            uid = fallback_uid
            _warn(warnings, "entry without a valid uid was renumbered")
    label = "entry uid %s" % uid
    content = raw.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("%s: content is required" % label)
    if len(content) > MAX_WORLD_INFO_CONTENT_CHARS:
        raise ValueError("%s: content exceeds %d characters"
                         % (label, MAX_WORLD_INFO_CONTENT_CHARS))
    entry = {"uid": uid, "content": content}
    entry["key"] = _as_str_list(raw.get("key"), warnings, label + " key")
    entry["keysecondary"] = _as_str_list(
        raw.get("keysecondary"), warnings, label + " keysecondary")
    for field in _BOOL_FIELDS:
        entry[field] = _as_bool(raw.get(field), ENTRY_DEFAULTS[field],
                                warnings, "%s %s" % (label, field))
    for field, (default, minimum, maximum) in _INT_FIELDS.items():
        entry[field] = _as_int(raw.get(field), default, minimum, maximum,
                               warnings, "%s %s" % (label, field))
    entry["scanDepth"] = _as_int(raw.get("scanDepth"), None, 0, 100,
                                 warnings, label + " scanDepth")
    for field in _STR_FIELDS:
        value = raw.get(field)
        if value is None:
            entry[field] = ""
        elif isinstance(value, str):
            limit = (MAX_WORLD_INFO_COMMENT_CHARS if field == "comment"
                     else MAX_WORLD_INFO_KEY_CHARS)
            if len(value) > limit:
                raise ValueError("%s: %s exceeds %d characters"
                                 % (label, field, limit))
            entry[field] = value
        else:
            _warn(warnings, "%s %s: expected text, ignored" % (label, field))
            entry[field] = ""
    extensions = raw.get("extensions")
    if extensions is None:
        extensions = {}
    elif not isinstance(extensions, dict):
        _warn(warnings, "%s extensions: expected an object, ignored" % label)
        extensions = {}
    else:
        extensions = dict(extensions)
    unknown = {k: v for k, v in raw.items() if k not in KNOWN_ENTRY_FIELDS}
    if unknown:
        extensions["_novelforge_unknown"] = unknown
    entry["extensions"] = extensions
    ignored = [f for f in IGNORED_SEMANTICS_FIELDS
               if entry.get(f) != ENTRY_DEFAULTS[f]]
    return entry, sorted(unknown), ignored


def parse_world_info(data, source_name=""):
    """Parse an ST lorebook into (normalized, report); never touches the DB.

    ``data`` may be the decoded JSON object, a JSON string, or a bare list of
    entries. The report describes what was recognized, which unknown fields
    were preserved, and which semantics NovelForge does not interpret; it
    never contains entry bodies.
    """
    warnings = []
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as exc:
            raise ValueError("lorebook is not valid JSON: %s" % exc) from exc
    top_extensions = {}
    if isinstance(data, list):
        raw_entries = list(enumerate(data))
        book = {}
    elif isinstance(data, dict):
        book = data
        raw_entries = None
    else:
        raise ValueError("lorebook must be a JSON object with entries")
    ext = book.get("extensions")
    if isinstance(ext, dict):
        top_extensions = dict(ext)
    elif ext is not None:
        _warn(warnings, "lorebook extensions: expected an object, ignored")
    top_unknown = {k: v for k, v in book.items() if k not in _TOP_LEVEL_FIELDS}
    if top_unknown:
        top_extensions["_novelforge_unknown_top_level"] = top_unknown
    if raw_entries is None:
        entries_raw = book.get("entries")
        if isinstance(entries_raw, dict):
            def _sort_key(item):
                try:
                    return (0, int(str(item[0])))
                except (TypeError, ValueError):
                    return (1, str(item[0]))
            raw_entries = sorted(entries_raw.items(), key=_sort_key)
        elif isinstance(entries_raw, list):
            raw_entries = list(enumerate(entries_raw))
        else:
            raise ValueError("lorebook must contain an entries object")
    if len(raw_entries) > MAX_WORLD_INFO_ENTRIES:
        raise ValueError("lorebook exceeds %d entries" % MAX_WORLD_INFO_ENTRIES)
    entries = []
    report_entries = []
    used_uids = set()
    for position, (dict_key, raw) in enumerate(raw_entries):
        entry, unknown_fields, ignored = _normalize_entry(
            raw, dict_key, position, warnings)
        if entry["uid"] in used_uids:
            renumbered = max(used_uids) + 1 if used_uids else position
            _warn(warnings, "duplicate entry uid %d renumbered to %d"
                  % (entry["uid"], renumbered))
            entry["uid"] = renumbered
        used_uids.add(entry["uid"])
        entries.append(entry)
        report_entries.append({
            "uid": entry["uid"], "comment": entry["comment"],
            "keys": entry["key"][:5], "key_count": len(entry["key"]),
            "secondary_count": len(entry["keysecondary"]),
            "constant": entry["constant"], "disable": entry["disable"],
            "selectiveLogic": entry["selectiveLogic"], "order": entry["order"],
            "scanDepth": entry["scanDepth"],
            "content_chars": len(entry["content"]),
            "unknown_fields": unknown_fields, "ignored_fields": ignored,
        })
    name = book.get("name")
    if not isinstance(name, str) or not name.strip():
        base = str(source_name or "").replace("\\", "/").rsplit("/", 1)[-1]
        if "." in base:
            base = base.rsplit(".", 1)[0]
        name = base.strip() or "Imported lorebook"
    if len(name) > MAX_WORLD_INFO_NAME_CHARS:
        raise ValueError("lorebook name exceeds %d characters"
                         % MAX_WORLD_INFO_NAME_CHARS)
    description = book.get("description")
    if not isinstance(description, str):
        description = ""
    if len(description) > MAX_WORLD_INFO_DESCRIPTION_CHARS:
        raise ValueError("lorebook description exceeds %d characters"
                         % MAX_WORLD_INFO_DESCRIPTION_CHARS)
    normalized = {
        "version": 1, "name": name.strip(), "description": description.strip(),
        "scanDepth": _as_int(book.get("scanDepth"), None, 0, 100,
                             warnings, "lorebook scanDepth"),
        "tokenBudget": _as_int(book.get("tokenBudget"), None, 0, 100000,
                               warnings, "lorebook tokenBudget"),
        "recursiveScanning": _as_bool(book.get("recursiveScanning"), False,
                                      warnings, "lorebook recursiveScanning"),
        "extensions": top_extensions, "entries": entries,
    }
    report = {
        "name": normalized["name"], "entry_count": len(entries),
        "total_content_chars": sum(e["content_chars"] for e in report_entries),
        "entries": report_entries,
        "unknown_top_level_fields": sorted(top_unknown), "warnings": warnings,
    }
    return normalized, report


def normalize_world_info(data, source_name=""):
    """Return only the normalized lorebook (see parse_world_info)."""
    normalized, _report = parse_world_info(data, source_name=source_name)
    return normalized


def preview_world_info(data, source_name=""):
    """Structure-only preview report (no entry bodies)."""
    _normalized, report = parse_world_info(data, source_name=source_name)
    return report


def build_world_info_export(normalized):
    """Rebuild an ST lorebook JSON object from the normalized stored form.

    Unknown fields preserved under ``extensions`` are merged back onto the
    entry / top level; every standard field is emitted with its default so
    SillyTavern accepts the file as-is.
    """
    if not isinstance(normalized, dict):
        raise ValueError("stored world info must be an object")
    entries = {}
    for entry in normalized.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        uid = entry.get("uid")
        if isinstance(uid, bool) or not isinstance(uid, int) or uid < 0:
            uid = len(entries)
        exported = dict(ENTRY_DEFAULTS)
        exported["key"] = list(entry.get("key") or [])
        exported["keysecondary"] = list(entry.get("keysecondary") or [])
        for field in ENTRY_DEFAULTS:
            if field in ("key", "keysecondary"):
                continue
            if entry.get(field) is not None:
                exported[field] = entry[field]
        ext = entry.get("extensions")
        ext = dict(ext) if isinstance(ext, dict) else {}
        unknown = ext.pop("_novelforge_unknown", {})
        if isinstance(unknown, dict):
            for key, value in unknown.items():
                if key not in exported:
                    exported[key] = value
        exported = {"uid": uid, **exported, "extensions": ext}
        entries[str(uid)] = exported
    top_ext = normalized.get("extensions")
    top_ext = dict(top_ext) if isinstance(top_ext, dict) else {}
    top_unknown = top_ext.pop("_novelforge_unknown_top_level", {})
    scan_depth = normalized.get("scanDepth")
    if isinstance(scan_depth, bool) or not isinstance(scan_depth, int):
        scan_depth = 4
    token_budget = normalized.get("tokenBudget")
    if isinstance(token_budget, bool) or not isinstance(token_budget, int):
        token_budget = 512
    result = {
        "entries": entries,
        "name": str(normalized.get("name") or "NovelForge lorebook"),
        "description": str(normalized.get("description") or ""),
        "scanDepth": scan_depth,
        "tokenBudget": token_budget,
        "recursiveScanning": bool(normalized.get("recursiveScanning", False)),
        "extensions": top_ext,
    }
    if isinstance(top_unknown, dict):
        for key, value in top_unknown.items():
            if key not in result:
                result[key] = value
    return result
