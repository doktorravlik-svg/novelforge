"""Preset PNG cards (Phase 6 slice 8, Plan.md p. 302).

Optional transport wrapper over the existing ``PresetStore``: a user
preset's JSON is written into PNG ``iTXt``/``tEXt`` chunks (standard
library ``zlib`` + ``struct`` only, no Pillow) and read back with full
validation — PNG signature, CRC of every chunk, input size limit, and the
preset structure — before anything is written. The PNG pixel payload is a
minimal valid 1x1 image; the ``.json`` file in ``data/presets/`` stays the
source of truth and PNG is only an exchange container (by analogy with
SillyTavern character cards).

Read-only baselines (``NovelForge_v2.2.4.json``, ``presets_catalog.json``)
are never exported or written: export accepts user presets only, and
import always creates a new user preset through
``PresetStore.save_user_preset`` (which itself rejects builtin UIDs and
overwrites nothing).
"""

import copy
import json
import struct
import zlib
from pathlib import Path

from .presets import (
    PRESET_PNG_KEY, PresetError, PresetNotFoundError, PresetReadOnlyError)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PNG_BYTES = 2 * 1024 * 1024
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024

_IHDR_DATA = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
_IDAT_DATA = zlib.compress(b"\x00\x00\x00\x00")


def _chunk(chunk_type, data):
    body = chunk_type + data
    return (struct.pack(">I", len(data)) + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))


def build_png_card(payload):
    """Serialize a preset dict into a minimal valid PNG with one iTXt chunk.

    The payload is stored as compressed iTXt (keyword = ``PRESET_PNG_KEY``)
    so arbitrary UTF-8 JSON round-trips losslessly. ``payload`` may be a
    dict (preset JSON) — anything else raises :class:`PresetError`.
    """
    if not isinstance(payload, dict):
        raise PresetError("preset payload must be a JSON object")
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise PresetError("preset payload exceeds 2 MB limit")
    compressed = zlib.compress(raw, level=9)
    itxt = (PRESET_PNG_KEY.encode("latin-1") + b"\x00"
            + bytes([1, 0])                      # compressed, language ""
            + b"\x00"                            # translated keyword ""
            + compressed)
    return (PNG_SIGNATURE
            + _chunk(b"IHDR", _IHDR_DATA)
            + _chunk(b"iTXt", itxt)
            + _chunk(b"IDAT", _IDAT_DATA)
            + _chunk(b"IEND", b""))


def _decode_itxt(data):
    nul = data.find(b"\x00")
    if nul < 0 or nul + 3 > len(data):
        raise PresetError("malformed iTXt chunk")
    keyword = data[:nul].decode("latin-1")
    compression_flag = data[nul + 1]
    text_offset = nul + 3
    second_nul = data.find(b"\x00", text_offset)
    if second_nul < 0:
        raise PresetError("malformed iTXt chunk")
    text_bytes = data[second_nul + 1:]
    if compression_flag:
        try:
            text_bytes = zlib.decompress(text_bytes)
        except zlib.error as exc:
            raise PresetError("iTXt payload decompression failed") from exc
    return keyword, text_bytes.decode("utf-8")


def _decode_text(data):
    nul = data.find(b"\x00")
    if nul < 0:
        raise PresetError("malformed tEXt chunk")
    return data[:nul].decode("latin-1"), data[nul + 1:].decode("latin-1")


def parse_png_card(raw):
    """Validate PNG bytes and return the stored preset dict.

    Checks the 8-byte signature, walks every chunk verifying its CRC, and
    requires exactly the payload chunk to decode as a JSON object. Any
    structural problem raises :class:`PresetError` — nothing is returned
    partially.
    """
    if not isinstance(raw, (bytes, bytearray)):
        raise PresetError("PNG card must be bytes")
    raw = bytes(raw)
    if len(raw) > MAX_PNG_BYTES:
        raise PresetError("PNG card exceeds 2 MB limit")
    if len(raw) < len(PNG_SIGNATURE) or raw[:8] != PNG_SIGNATURE:
        raise PresetError("not a PNG file")
    offset = 8
    payload_text = None
    seen_iend = False
    while offset < len(raw):
        if offset + 8 > len(raw):
            raise PresetError("truncated PNG chunk header")
        (length,) = struct.unpack(">I", raw[offset:offset + 4])
        chunk_type = raw[offset + 4:offset + 8]
        data_start = offset + 8
        data_end = data_start + length
        crc_end = data_end + 4
        if crc_end > len(raw):
            raise PresetError("truncated PNG chunk")
        data = raw[data_start:data_end]
        (stored_crc,) = struct.unpack(">I", raw[data_end:crc_end])
        if zlib.crc32(chunk_type + data) & 0xFFFFFFFF != stored_crc:
            raise PresetError(
                "PNG chunk %s CRC mismatch" % chunk_type.decode("latin-1"))
        if chunk_type == b"iTXt":
            keyword, text = _decode_itxt(data)
            if keyword == PRESET_PNG_KEY:
                payload_text = text
        elif chunk_type == b"tEXt":
            keyword, text = _decode_text(data)
            if keyword == PRESET_PNG_KEY:
                payload_text = text
        elif chunk_type == b"IEND":
            seen_iend = True
            offset = crc_end
            break
        offset = crc_end
    if not seen_iend:
        raise PresetError("PNG card is missing IEND")
    if payload_text is None:
        raise PresetError("PNG card carries no NovelForge preset chunk")
    if len(payload_text.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise PresetError("preset payload exceeds 2 MB limit")
    try:
        payload = json.loads(payload_text)
    except (TypeError, ValueError) as exc:
        raise PresetError("preset payload is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise PresetError("preset payload must be a JSON object")
    return payload


def load_stored_preset(store, uid):
    """Return the raw stored user-preset JSON for ``uid`` (never a baseline).

    Builtin/catalog UIDs raise :class:`PresetReadOnlyError`; unknown UIDs
    raise :class:`PresetNotFoundError`. The read-only baseline files are
    never opened for export.
    """
    if not isinstance(uid, str) or not uid.strip():
        raise PresetError("preset uid is required")
    uid = uid.strip()
    # Builtin check first: the baseline uid contains dots, which UID_RE
    # rejects — it must still report read-only, not "invalid uid".
    if store._is_builtin_uid(uid):
        raise PresetReadOnlyError(
            "builtin and catalog presets cannot be exported as PNG cards")
    store._validate_uid(uid)
    path = Path(store.user_presets_dir) / ("%s.json" % uid)
    if not path.is_file():
        raise PresetNotFoundError("Preset not found: %s" % uid)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PresetError("stored preset is not readable JSON") from exc
    if not isinstance(data, dict):
        raise PresetError("stored preset must be a JSON object")
    return data


def export_preset_png(store, uid):
    """Build a PNG card (bytes) for a stored user preset."""
    return build_png_card(load_stored_preset(store, uid))


def _preset_preview(payload):
    """Structure-only preview; never leaks prompt content."""
    meta = payload.get("novelforge_meta")
    if not isinstance(meta, dict):
        meta = {}
    prompts = payload.get("prompts")
    order = payload.get("prompt_order")
    return {
        "name": str(payload.get("name") or "")[:200],
        "storage_format": meta.get("storage_format"),
        "builtin": bool(meta.get("builtin", False)),
        "prompt_count": len(prompts) if isinstance(prompts, list) else 0,
        "has_prompt_order": isinstance(order, list) and bool(order),
        "settings_override_keys": sorted(
            (payload.get("settings_overrides") or {}).keys())
        if isinstance(payload.get("settings_overrides"), dict) else [],
    }


def preview_preset_png(raw):
    """Validate PNG bytes and return a structure-only preview (no content)."""
    return _preset_preview(parse_png_card(raw))


def import_preset_png(store, raw, name_override=None, storage_format=None):
    """Import a PNG card as a new user preset via ``save_user_preset``.

    The payload's own ``novelforge_meta.uid``/``builtin`` marks are dropped:
    the import always receives a fresh uid from the store, so a card can
    never overwrite an existing preset or pose as a builtin. The storage
    format follows the payload's recorded format unless overridden.
    """
    payload = parse_png_card(raw)
    if not isinstance(payload.get("prompts"), list) and "settings_overrides" not in payload \
            and "prompt_order_override" not in payload:
        raise PresetError("preset payload has no prompts or delta overrides")
    working = copy.deepcopy(payload)
    meta = working.get("novelforge_meta")
    if not isinstance(meta, dict):
        meta = {}
    working["novelforge_meta"] = {
        key: value for key, value in meta.items()
        if key not in ("uid", "builtin", "created_at", "updated_at")
    }
    fmt = storage_format or meta.get("storage_format") or "delta"
    if fmt not in ("delta", "full"):
        fmt = "delta"
    name = (name_override or working.get("name") or "Imported Preset").strip()
    return store.save_user_preset(name=name, preset_data=working,
                                  storage_format=fmt)
