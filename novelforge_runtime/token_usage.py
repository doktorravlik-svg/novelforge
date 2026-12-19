"""Local token-usage telemetry (Phase 6 slice 9, Plan.md p. 301).

Append-only JSONL journal in ``data/token_usage.jsonl`` next to the
database (same privacy posture as ``runtime_diagnostics.jsonl``: bounded
operational metadata only — provider/profile/model names and token counts,
never prompts, completions or credentials). No network calls of any kind:
no balance/price lookups, by contract.

Provider ``usage`` is recorded only when the provider actually returns it
(OpenAI-compatible ``usage`` object). When it does not, the entry keeps
honest ``null`` fields — numbers are never invented. The prompt-cache hit
rate is computed only over entries that really reported ``cached_tokens``;
it is ``None`` (not shown) when no such entry exists.
"""

import json
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()


def usage_path(database_path):
    """Journal path: ``<db dir>/token_usage.jsonl``."""
    return Path(database_path).expanduser().resolve().parent / "token_usage.jsonl"


def _nonneg_int(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def normalize_usage(raw):
    """Normalize an OpenAI-compatible ``usage`` object, or ``None``.

    Accepts the standard shapes::

        {"prompt_tokens": N, "completion_tokens": N, "total_tokens": N,
         "prompt_tokens_details": {"cached_tokens": N}}

    and the Anthropic-style alias ``input_tokens``/``output_tokens``.
    Returns ``None`` for anything that is not a usage object with at least
    one recognized counter — callers then record honest nulls.
    """
    if not isinstance(raw, dict):
        return None
    prompt = _nonneg_int(raw.get("prompt_tokens"))
    if prompt is None:
        prompt = _nonneg_int(raw.get("input_tokens"))
    completion = _nonneg_int(raw.get("completion_tokens"))
    if completion is None:
        completion = _nonneg_int(raw.get("output_tokens"))
    total = _nonneg_int(raw.get("total_tokens"))
    if total is None and prompt is not None and completion is not None:
        total = prompt + completion
    cached = None
    details = raw.get("prompt_tokens_details")
    if isinstance(details, dict):
        cached = _nonneg_int(details.get("cached_tokens"))
    if cached is None:
        cached = _nonneg_int(raw.get("cached_tokens"))
    if prompt is None and completion is None and total is None:
        return None
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": total, "cached_tokens": cached}


def empty_usage():
    """Honest-null usage record (provider reported nothing)."""
    return {"prompt_tokens": None, "completion_tokens": None,
            "total_tokens": None, "cached_tokens": None}


def record_usage(path, provider, profile, model, usage, request_uid=None):
    """Append one bounded telemetry row; best-effort, never raises."""
    row_usage = usage if isinstance(usage, dict) else empty_usage()
    row = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "provider": str(provider or "custom")[:80],
        "profile": str(profile or "")[:80],
        "model": str(model or "")[:120],
        "prompt_tokens": row_usage.get("prompt_tokens"),
        "completion_tokens": row_usage.get("completion_tokens"),
        "total_tokens": row_usage.get("total_tokens"),
        "cached_tokens": row_usage.get("cached_tokens"),
        "request_uid": (str(request_uid)[:96]
                        if isinstance(request_uid, str) else None),
    }
    encoded = (json.dumps(row, ensure_ascii=False, separators=(",", ":"))
               + "\n").encode("utf-8")
    with _LOCK:
        try:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as stream:
                stream.write(encoded)
        except OSError:
            # Telemetry is best-effort and must never interrupt generation.
            return None
    return row


def _sum_field(rows, field):
    total = 0
    seen = False
    for row in rows:
        value = row.get(field)
        if isinstance(value, int) and not isinstance(value, bool):
            total += value
            seen = True
    return total if seen else None


def summarize_usage(rows):
    """Aggregate journal rows per provider+profile, with cache hit-rate.

    ``cache_hit_rate`` is ``cached / prompt`` over rows that reported
    ``cached_tokens`` only; ``None`` when no such row exists (the metric
    is then not shown, per contract).
    """
    groups = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("provider") or ""), str(row.get("profile") or ""))
        groups.setdefault(key, []).append(row)
    out = []
    for (provider, profile), group in sorted(groups.items()):
        cached_rows = [r for r in group
                       if isinstance(r.get("cached_tokens"), int)
                       and not isinstance(r.get("cached_tokens"), bool)]
        prompt_with_cache = _sum_field(cached_rows, "prompt_tokens")
        cached_sum = _sum_field(cached_rows, "cached_tokens")
        hit_rate = None
        if prompt_with_cache and cached_sum is not None:
            hit_rate = round(cached_sum / prompt_with_cache, 4)
        out.append({
            "provider": provider,
            "profile": profile,
            "calls": len(group),
            "prompt_tokens": _sum_field(group, "prompt_tokens"),
            "completion_tokens": _sum_field(group, "completion_tokens"),
            "total_tokens": _sum_field(group, "total_tokens"),
            "cached_tokens": cached_sum,
            "cache_hit_rate": hit_rate,
        })
    return out


def load_usage_summary(path):
    """Read the journal and return per-provider/profile aggregates."""
    path = Path(path)
    rows = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return {"path": str(path), "entries": len(rows),
            "providers": summarize_usage(rows)}
