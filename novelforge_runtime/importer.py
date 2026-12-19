"""Server-side manuscript import parsing (Phase 6 slice 4).

Pure text splitting for .md/.txt manuscripts. The preview endpoint shows
this structure to the author before anything is written; the confirm
endpoint re-splits the same text and writes each part as a new Freeform
document with a root Candidate (source_type="import") through
Adapter.import_freeform_manuscript(). This module never touches the DB.
"""
import re

MAX_IMPORT_CHARS = 2 * 1024 * 1024          # mirror web.py _MAX_BODY (bytes ~= chars cap)
MAX_IMPORT_PARTS = 500
MAX_IMPORT_TITLE_CHARS = 200
IMPORT_MODES = ("whole", "headings")

_HEADING1 = re.compile(r"^#{1,6}\s+(\S.*?)\s*$")
_HEADING2 = re.compile(r"^##\s+(\S.*?)\s*$")
_SEPARATOR = re.compile(r"^(?:\*{3,}|-{3,}|_{3,})\s*$")


def _clean_title(text):
    title = re.sub(r"\s+", " ", (text or "").strip()).strip(" #")
    return title[:MAX_IMPORT_TITLE_CHARS]


def parse_manuscript(text, mode="headings", fallback_title=""):
    """Split manuscript text into ordered parts.

    Modes:
      whole    -> one part (the entire text), titled from the first
                  heading when present, else fallback_title.
      headings -> a new part starts at every H1/H2 heading line and at a
                  standalone scene separator (*** / --- / ___). Heading
                  lines stay inside the part body (the exported markdown
                  keeps its structure). Text before the first heading or
                  separator becomes its own untitled part when non-empty.

    Returns [{"title": str, "content": str, "heading_level": 0|1|2}].
    Blank/whitespace-only parts are dropped.
    """
    if not isinstance(text, str):
        raise ValueError("import text must be a string")
    if len(text) > MAX_IMPORT_CHARS:
        raise ValueError("import text exceeds the size limit")
    if mode == "whole":
        content = text.strip("\n")
        if not content.strip():
            return []
        title = ""
        for line in content.splitlines():
            m = _HEADING1.match(line.strip())
            if m:
                title = _clean_title(m.group(1))
                break
        return [{"title": title or _clean_title(fallback_title),
                 "content": content, "heading_level": 1 if title else 0}]
    if mode != "headings":
        raise ValueError("mode must be whole or headings")

    parts = []
    current = {"title": "", "lines": [], "heading_level": 0}

    def flush():
        content = "\n".join(current["lines"]).strip("\n")
        if content.strip():
            parts.append({
                "title": current["title"],
                "content": content,
                "heading_level": current["heading_level"],
            })

    for line in text.splitlines():
        stripped = line.strip()
        m1 = _HEADING1.match(stripped)
        m2 = _HEADING2.match(stripped)
        if m1 or m2:
            flush()
            level = 1 if (m1 and not stripped.startswith("##")) else 2
            current = {"title": _clean_title((m1 or m2).group(1)),
                       "lines": [line], "heading_level": level}
        elif _SEPARATOR.match(stripped):
            body = "\n".join(current["lines"]).strip()
            if body:
                flush()
                # A new document starts after the separator; it inherits
                # the finished part's heading context as an untitled part.
                current = {"title": "", "lines": [],
                           "heading_level": current["heading_level"]}
            # A separator before any real content is simply decoration.
        else:
            current["lines"].append(line)
    flush()
    return parts


def preview_manuscript(text, mode="headings", fallback_title="",
                       max_preview_chars=200):
    """Structure-only preview (no bodies): titles, sizes, first lines."""
    parts = parse_manuscript(text, mode=mode, fallback_title=fallback_title)
    outlined = []
    for part in parts:
        first = ""
        for line in part["content"].splitlines():
            if line.strip():
                first = line.strip()
                break
        outlined.append({
            "title": part["title"],
            "heading_level": part["heading_level"],
            "chars": len(part["content"]),
            "first_line": first[:max_preview_chars],
        })
    return {
        "mode": mode,
        "part_count": len(outlined),
        "total_chars": sum(item["chars"] for item in outlined),
        "parts": outlined,
    }
