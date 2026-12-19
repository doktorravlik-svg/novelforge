"""Server-side manuscript export (Phase 6 Compile/Export).

Renders the structured model from ``AnalyticsMixin.compile_branch()`` into
Markdown, plain text, standalone HTML (mistune, already a core dependency)
and EPUB (stdlib ``zipfile`` — no EbookLib). Raw HTML in manuscript prose is
escaped before mistune so exported files cannot carry script/style payloads;
EPUB chapters are normalized to well-formed XHTML and every document is
parsed with ElementTree before packaging (a malformed EPUB opens nowhere).
Export is read-only: it never mutates manuscript, Canon or branch state.
"""
import io
import re
import uuid
import zipfile
from html import escape as _html_escape
from xml.etree import ElementTree as ET

import mistune

EXPORT_FORMATS = ("md", "txt", "html", "epub")
EXPORT_PRESETS = {
    "beta_readers": {
        "label": "Для бета-ридеров",
        "description": ("Accepted manuscript in Markdown with draft placeholders "
                        "for missing scenes; no provenance summary."),
        "format": "md",
        "mode": "accepted",
        "include_titles": True,
        "mark_missing": True,
        "expand_mentions": False,
        "scene_separator": "\n\n***\n\n",
        "include_provenance": False,
    },
    "manuscript": {
        "label": "Рукопись",
        "description": ("Clean accepted manuscript in HTML for print/review; "
                        "scene titles only, missing scenes stay silent."),
        "format": "html",
        "mode": "accepted",
        "include_titles": True,
        "mark_missing": False,
        "expand_mentions": False,
        "scene_separator": "\n\n***\n\n",
        "include_provenance": False,
    },
    "epub_reader": {
        "label": "Читалка EPUB",
        "description": ("Accepted manuscript as EPUB 3 for e-readers and reading "
                        "apps, with @mentions expanded to display names."),
        "format": "epub",
        "mode": "accepted",
        "include_titles": True,
        "mark_missing": False,
        "expand_mentions": True,
        "scene_separator": "\n\n***\n\n",
        "include_provenance": False,
    },
    "full_story_bible": {
        "label": "Full Story Bible",
        "description": ("Latest Candidates (accepted included) as Markdown with "
                        "draft placeholders and a companion provenance summary."),
        "format": "md",
        "mode": "latest",
        "include_titles": True,
        "mark_missing": True,
        "expand_mentions": True,
        "scene_separator": "\n\n***\n\n",
        "include_provenance": True,
    },
}

# Explicit profile name required by the Phase 6 plan wording ("Clean
# Manuscript" vs "Full Story Bible"). "manuscript" above is the Clean
# Manuscript profile under its UI-facing preset key.
EXPORT_PRESET_ALIASES = {"clean_manuscript": "manuscript"}

_CONTENT_TYPES = {
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "epub": "application/epub+zip",
    "zip": "application/zip",
}

_FILENAME_SAFE_RE = re.compile(r"[^0-9A-Za-zА-Яа-яЁё_-]+")
_CODE_FENCE_RE = re.compile(r"(```.*?```)", re.DOTALL)


def list_export_presets():
    """Catalog of one-click export presets."""
    return [
        {"key": key, "label": value["label"],
         "description": value["description"], "format": value["format"],
         "mode": value["mode"], "include_titles": value["include_titles"],
         "mark_missing": value["mark_missing"],
         "expand_mentions": value["expand_mentions"],
         "scene_separator": value["scene_separator"],
         "include_provenance": value["include_provenance"]}
        for key, value in EXPORT_PRESETS.items()
    ]


def resolve_export_preset(preset):
    """Return ``(canonical_key, preset_dict)``; aliases resolve first."""
    if not isinstance(preset, str) or not preset.strip():
        raise ValueError("preset is required")
    key = EXPORT_PRESET_ALIASES.get(preset.strip(), preset.strip())
    if key not in EXPORT_PRESETS:
        raise ValueError("unknown export preset: " + preset.strip())
    return key, dict(EXPORT_PRESETS[key])


def safe_export_filename(title, fmt):
    """Stable, traversal-safe download filename from the manuscript title."""
    base = _FILENAME_SAFE_RE.sub("-", str(title or "manuscript")).strip("-_. ")
    base = base[:80].strip("-_. ") or "manuscript"
    return base + "." + fmt


def _missing_marker(item):
    title = (item.get("title") or "Untitled").strip()
    return ("<!-- NovelForge: no accepted text yet for \"" + title + "\" -->"
            if item.get("target_type") == "scene"
            else "[NovelForge: no text yet for \"" + title + "\"]")


def _scene_blocks(model, chapter):
    """Return ``(kind, heading, content)`` blocks for one chapter."""
    separator = (model.get("scene_separator") or "\n\n***\n\n").strip()
    blocks = []
    if chapter.get("content"):
        return [("chapter", chapter.get("title", ""), chapter["content"])]
    wrote = False
    for scene in chapter.get("scenes", []):
        content = scene.get("content")
        if not content:
            if model.get("mark_missing"):
                blocks.append(("missing", scene.get("title", ""),
                               _missing_marker({
                                   "target_type": "scene",
                                   "title": scene.get("title", "")})))
            continue
        if wrote and separator:
            blocks.append(("separator", "", separator))
        blocks.append(("scene", scene.get("title", ""), content))
        wrote = True
    if not blocks and model.get("mark_missing"):
        blocks.append(("chapter_missing", chapter.get("title", ""),
                       "[NovelForge: no text yet for chapter \""
                       + (chapter.get("title") or "Chapter").strip() + "\"]"))
    return blocks


def _freeform_blocks(model):
    blocks = []
    for document in model.get("documents", []):
        if document.get("content"):
            blocks.append(("document", document.get("title", ""),
                           document["content"]))
        elif model.get("mark_missing"):
            blocks.append(("missing", document.get("title", ""),
                           _missing_marker({
                               "target_type": "document",
                               "title": document.get("title", "")})))
    return blocks


def build_markdown(model):
    """Render the compile model as Markdown (accepted/latest/freeform)."""
    parts = []
    titles = bool(model.get("include_titles", True))
    if model.get("mode") == "freeform":
        if titles and model.get("title"):
            parts.append("# " + model["title"])
        for _kind, heading, content in _freeform_blocks(model):
            if titles and heading:
                parts.append("## " + heading)
            parts.append(content)
        return "\n\n".join(parts) + "\n"
    if titles and model.get("title"):
        parts.append("# " + model["title"])
    for book in model.get("books", []):
        if titles:
            parts.append("## " + (book.get("title") or "Book"))
        for chapter in book.get("chapters", []):
            if titles:
                parts.append("### " + (chapter.get("title") or "Chapter"))
            for kind, heading, content in _scene_blocks(model, chapter):
                if kind == "scene" and titles and heading:
                    parts.append("#### " + heading)
                parts.append(content)
    return "\n\n".join(parts) + "\n"


def _strip_markdown_segment(segment):
    segment = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", segment)
    segment = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", segment)
    segment = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", segment)
    segment = re.sub(r"(?m)^\s*> ?(.*)$", r"\1", segment)
    segment = re.sub(r"(?m)^\s*(?:[-*+]|\d+\.)\s+", "", segment)
    segment = segment.replace("**", "").replace("__", "")
    segment = segment.replace("*", "").replace("_", "").replace("`", "")
    segment = re.sub(r"(?m)^\s*(?:---|\*\*\*|___)\s*$", "", segment)
    segment = re.sub(r"<[^>]+>", "", segment)
    return segment


def markdown_to_plain_text(markdown):
    """Strip Markdown syntax for ``.txt`` export (code fences kept verbatim)."""
    chunks = _CODE_FENCE_RE.split(markdown or "")
    out = []
    for index, chunk in enumerate(chunks):
        if index % 2 == 1:
            body = chunk[3:]
            newline = body.find("\n")
            out.append(body[newline + 1:-3] if newline >= 0 else body[:-3])
        else:
            out.append(_strip_markdown_segment(chunk))
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


_RUBY_PLAIN_TEXT = r"(?:(?!</?(?:ruby|rt|rp)>)[^<])*"
_RUBY_SEQUENCE_RE = re.compile(
    r"<ruby>(?:%s|<rp>%s</rp>|<rt>%s</rt>)*?</ruby>"
    % (_RUBY_PLAIN_TEXT, _RUBY_PLAIN_TEXT, _RUBY_PLAIN_TEXT),
    re.IGNORECASE,
)
_RUBY_UNSAFE_RE = re.compile(
    r"\bon\w+\s*=|\bstyle\s*=|\bhref\s*=|\bsrc\s*=|javascript:", re.IGNORECASE)


def _validated_ruby_sequences(text):
    sequences = []
    for match in _RUBY_SEQUENCE_RE.finditer(text or ""):
        sequence = match.group(0)
        if not re.search(r"<rt>(?:(?!</?(?:ruby|rt|rp)>)[^<])*?</rt>",
                         sequence, re.IGNORECASE):
            continue
        if _RUBY_UNSAFE_RE.search(sequence):
            continue
        sequences.append(sequence)
    return sequences


def _escape_raw_html_outside_code(markdown):
    """Escape raw HTML in prose so mistune cannot emit script/style/embed.

    Fenced code blocks pass through untouched (their content is literal).
    Phase 7 furigana/pinyin: a strict ruby sequence (balanced rt/rp,
    plain-text segments, no attributes/handlers) is the single narrow
    exception — it is restored to real markup after escaping so HTML and
    EPUB exports carry the reading annotation; every other raw tag stays
    escaped text.
    """
    chunks = _CODE_FENCE_RE.split(markdown or "")
    for index in range(0, len(chunks), 2):
        chunk = chunks[index]
        placeholders = []
        for sequence in _validated_ruby_sequences(chunk):
            placeholder = "\uE000NF_RUBY_%d\uE001" % len(placeholders)
            placeholders.append((placeholder, sequence))
            chunk = chunk.replace(sequence, placeholder)
        chunk = _html_escape(chunk, quote=False)
        for placeholder, sequence in placeholders:
            chunk = chunk.replace(placeholder, sequence)
        chunks[index] = chunk
    return "".join(chunks)


def markdown_to_html_body(markdown):
    """Render Markdown to an HTML body fragment with raw HTML escaped."""
    return mistune.html(_escape_raw_html_outside_code(markdown or ""))


_HTML_CSS = """body { font-family: Georgia, serif; line-height: 1.7; max-width: 42em; margin: 2em auto; padding: 0 1em; color: #111; }
h1, h2, h3, h4 { line-height: 1.3; }
pre { overflow-x: auto; white-space: pre-wrap; }
code { font-family: Consolas, monospace; font-size: 0.92em; }
blockquote { border-left: 3px solid #999; margin-left: 0; padding-left: 1em; color: #444; }
table { border-collapse: collapse; }
th, td { border: 1px solid #bbb; padding: 0.3em 0.6em; text-align: left; vertical-align: top; }
"""


def build_html(model):
    """Render the compile model as a standalone printable HTML document."""
    title = _html_escape(model.get("title") or "Untitled manuscript")
    body = markdown_to_html_body(build_markdown(model))
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n"
            "<meta charset=\"utf-8\">\n<title>" + title + "</title>\n"
            "<style>\n" + _HTML_CSS + "</style>\n</head>\n<body>\n"
            + body + "\n</body>\n</html>\n")


def provenance_summary_markdown(model):
    """Companion authorship map (never injected into manuscript text)."""
    lines = ["# Provenance summary", "",
             "Chain-aware origin of every exported draft "
             "(server mirror of the UI provenance badges).", ""]
    provenance = model.get("provenance") or {}
    total = 0
    for target_type in ("scene", "chapter", "freeform"):
        entries = provenance.get(target_type) or {}
        if not entries:
            continue
        lines.append("## " + target_type)
        lines.append("")
        for _uid, entry in sorted(entries.items()):
            total += 1
            heading = entry.get("title") or entry.get("draft_uid") or "?"
            lines.append("- " + heading + " — " + entry.get("tag", "[?]")
                         + " " + entry.get("description", "")
                         + " · source_type: " + (entry.get("source_type") or "—")
                         + " · draft: " + (entry.get("draft_uid") or "?")
                         + " · v" + str(entry.get("version_no") or "?"))
        lines.append("")
    if not total:
        lines.append("No exported drafts recorded.")
        lines.append("")
    counts = {}
    for entries in provenance.values():
        for entry in (entries or {}).values():
            counts[entry.get("kind", "unknown")] = \
                counts.get(entry.get("kind", "unknown"), 0) + 1
    lines.append("## Summary")
    lines.append("")
    for kind in ("mixed", "ai", "import", "human", "unknown"):
        if counts.get(kind):
            lines.append("- " + kind + ": " + str(counts[kind]))
    lines.append("")
    return "\n".join(lines)


_XHTML_DOCTYPE = ('<?xml version="1.0" encoding="utf-8"?>\n'
                  '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
                  '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n')
_VOID_CLOSE_RE = re.compile(
    r"<(br|hr|img|meta|link|input|col|area|base|wbr)\b(?![^>]*\/>)([^>]*)>",
    re.IGNORECASE)
# Bare & in text/attributes that is not already an entity reference.
_BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)")


def _to_xhtml_fragment(html_fragment):
    """Normalize mistune HTML to well-formed XHTML.

    mistune output is already tag-balanced; the remaining XHTML hazards are
    void elements without self-closing slashes (``<br>``/``<hr>``) and bare
    ampersands. Raw ``<`` in text cannot occur: prose raw HTML is escaped
    before rendering and mistune escapes text nodes itself.
    """
    text = html_fragment or ""
    text = _VOID_CLOSE_RE.sub(r"<\1\2 />", text)
    text = _BARE_AMP_RE.sub("&amp;", text)
    return text


def _xhtml_document(title_text, body_html):
    return (_XHTML_DOCTYPE
            + '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>'
            + _html_escape(title_text or "") + "</title>"
            + '<link rel="stylesheet" type="text/css" href="style.css" />'
            + "</head><body>" + body_html + "</body></html>\n")


_EPUB_CSS = """body { font-family: Georgia, serif; line-height: 1.7; }
h1, h2, h3, h4 { line-height: 1.3; }
pre { white-space: pre-wrap; }
code { font-family: monospace; font-size: 0.92em; }
blockquote { border-left: 3px solid #999; margin-left: 0; padding-left: 1em; }
table { border-collapse: collapse; }
th, td { border: 1px solid #bbb; padding: 0.3em 0.6em; text-align: left; vertical-align: top; }
"""


def _epub_chapters(model, include_titles):
    """Split the model into per-chapter XHTML-body documents for EPUB."""
    chapters = []
    counter = [0]

    def _next_id():
        counter[0] += 1
        return "ch" + str(counter[0])

    def _chapter_md(book_title, chapter):
        parts = []
        if include_titles:
            if book_title:
                parts.append("# " + book_title)
            parts.append("## " + (chapter.get("title") or "Chapter"))
        for kind, heading, content in _scene_blocks(model, chapter):
            if kind == "scene" and include_titles and heading:
                parts.append("### " + heading)
            parts.append(content)
        return "\n\n".join(parts)

    if model.get("mode") == "freeform":
        for document in model.get("documents", []):
            if not document.get("content") and not model.get("mark_missing"):
                continue
            parts = []
            if include_titles:
                parts.append("# " + (document.get("title") or "Document"))
            if document.get("content"):
                parts.append(document["content"])
            elif model.get("mark_missing"):
                parts.append(_missing_marker({
                    "target_type": "document",
                    "title": document.get("title", "")}))
            chapters.append({
                "id": _next_id(),
                "title": document.get("title") or "Document",
                "body": _to_xhtml_fragment(
                    markdown_to_html_body("\n\n".join(parts))),
            })
    else:
        for book in model.get("books", []):
            for chapter in book.get("chapters", []):
                if not _scene_blocks(model, chapter):
                    continue
                chapters.append({
                    "id": _next_id(),
                    "title": chapter.get("title") or "Chapter",
                    "body": _to_xhtml_fragment(markdown_to_html_body(
                        _chapter_md(book.get("title"), chapter))),
                })
    if not chapters:
        # A reader needs at least one content document; export the marker
        # (or an empty-state note) instead of a broken empty package.
        chapters.append({
            "id": _next_id(),
            "title": model.get("title") or "Untitled manuscript",
            "body": _to_xhtml_fragment(
                markdown_to_html_body(build_markdown(model))),
        })
    return chapters


def _epub_meta(model, chapters):
    title = model.get("title") or "Untitled manuscript"
    book_id = "urn:novelforge:export:" + uuid.uuid4().hex
    identifier = "novelforge-export-" + uuid.uuid4().hex
    creator = "NovelForge"
    if model.get("include_provenance"):
        provenance = model.get("provenance") or {}
        kinds = sorted({entry.get("kind", "unknown")
                        for entries in provenance.values()
                        for entry in (entries or {}).values()})
        if kinds:
            creator = "NovelForge authorship: " + ", ".join(kinds)
    manifest = [
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="css" href="style.css" media-type="text/css"/>',
    ]
    spine = []
    nav_entries = []
    ncx_entries = []
    for chapter in chapters:
        href = chapter["id"] + ".xhtml"
        manifest.append(
            '<item id="' + chapter["id"] + '" href="' + href
            + '" media-type="application/xhtml+xml"/>')
        spine.append('<itemref idref="' + chapter["id"] + '"/>')
        nav_entries.append(
            '<li><a href="' + href + '">' + _html_escape(chapter["title"])
            + "</a></li>")
        ncx_entries.append(
            '<navPoint id="' + chapter["id"] + '" playOrder="'
            + str(len(ncx_entries) + 1) + '"><navLabel><text>'
            + _html_escape(chapter["title"]) + "</text></navLabel>"
            + '<content src="' + href + '"/></navPoint>')
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookID" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="BookID">' + _html_escape(identifier) + "</dc:identifier>"
        '<dc:title>' + _html_escape(title) + "</dc:title>"
        '<dc:creator>' + _html_escape(creator) + "</dc:creator>"
        '<dc:language>en</dc:language>'
        "<meta property=\"dcterms:modified\">2024-01-01T00:00:00Z</meta>"
        "</metadata>"
        "<manifest>" + "".join(manifest) + "</manifest>"
        "<spine toc=\"ncx\">" + "".join(spine) + "</spine>"
        '<guide><reference type="toc" title="Table of Contents" href="nav.xhtml"/></guide>'
        "</package>\n"
    )
    nav_doc = (
        _XHTML_DOCTYPE
        + '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Table of Contents</title></head><body><nav epub:type="toc"><ol>'
        + "".join(nav_entries) + "</ol></nav></body></html>\n"
    )
    ncx = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        "<head>"
        '<meta name="dtb:uid" content="' + _html_escape(book_id) + '"/>'
        '<meta name="dtb:depth" content="1"/>'
        '<meta name="dtb:totalPageCount" content="0"/>'
        '<meta name="dtb:maxPageNumber" content="0"/>'
        "</head>"
        "<docTitle><text>" + _html_escape(title) + "</text></docTitle>"
        "<navMap>" + "".join(ncx_entries) + "</navMap>"
        "</ncx>\n"
    )
    return opf, nav_doc, ncx


def build_epub(model):
    """Build a minimal valid EPUB 3 package (mimetype, OPF, nav, NCX).

    The ``mimetype`` entry is stored uncompressed and first, per the EPUB
    spec. Every XHTML/OPF/nav/NCX document is parsed with ElementTree
    before packaging; a parse failure raises ``ValueError`` (fail closed)
    instead of emitting an unreadable book.
    """
    include_titles = bool(model.get("include_titles", True))
    chapters = _epub_chapters(model, include_titles)
    documents = {}
    for chapter in chapters:
        documents["OEBPS/" + chapter["id"] + ".xhtml"] = _xhtml_document(
            chapter["title"], chapter["body"])
    opf, nav_doc, ncx = _epub_meta(model, chapters)
    documents["OEBPS/content.opf"] = opf
    documents["OEBPS/nav.xhtml"] = nav_doc
    documents["OEBPS/toc.ncx"] = ncx
    documents["OEBPS/style.css"] = _EPUB_CSS
    documents["META-INF/container.xml"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        "<rootfiles>"
        '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles></container>\n"
    )
    for arcname, payload in documents.items():
        if arcname.endswith((".xhtml", ".opf", ".ncx", ".xml")):
            try:
                ET.fromstring(payload)
            except ET.ParseError as exc:
                raise ValueError(
                    "EPUB document is not well-formed XHTML: " + arcname
                    + " (" + str(exc) + ")") from exc
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip",
                         compress_type=zipfile.ZIP_STORED)
        for arcname in sorted(documents):
            archive.writestr(arcname, documents[arcname],
                             compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def _provenance_counts(model):
    counts = {}
    provenance = model.get("provenance") or {}
    for entries in provenance.values():
        for entry in (entries or {}).values():
            kind = entry.get("kind", "unknown")
            counts[kind] = counts.get(kind, 0) + 1
    return counts


def render_export(model, fmt, include_provenance=False):
    """Render ``model`` to ``(payload_bytes, filename, content_type, meta)``.

    ``include_provenance`` (companion ``provenance-summary.md``) is delivered
    as a ZIP package with the manuscript file; for EPUB single-file requests
    the counts are folded into ``dc:creator`` instead (see ``build_epub``).
    """
    if fmt not in EXPORT_FORMATS:
        raise ValueError("format must be one of: " + ", ".join(EXPORT_FORMATS))
    title = model.get("title") or "Untitled manuscript"
    meta = {
        "title": title,
        "format": fmt,
        "mode": model.get("mode"),
        "branch_uid": model.get("branch_uid"),
        "story_uid": model.get("story_uid"),
        "missing_count": len(model.get("missing") or []),
        "provenance": _provenance_counts(model) if include_provenance else {},
        "include_provenance": bool(include_provenance),
    }
    if fmt == "epub":
        epub_model = dict(model)
        epub_model["include_provenance"] = bool(include_provenance)
        payload = build_epub(epub_model)
        meta["provenance"] = _provenance_counts(model)
        return payload, safe_export_filename(title, "epub"), \
            _CONTENT_TYPES["epub"], meta
    if fmt == "md":
        text = build_markdown(model)
    elif fmt == "txt":
        text = markdown_to_plain_text(build_markdown(model))
    else:  # html
        text = build_html(model)
    filename = safe_export_filename(title, fmt)
    payload = text.encode("utf-8")
    if not include_provenance:
        return payload, filename, _CONTENT_TYPES[fmt], meta
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(filename, payload)
        archive.writestr("provenance-summary.md",
                         provenance_summary_markdown(model).encode("utf-8"))
    return buffer.getvalue(), safe_export_filename(title, "zip"), \
        _CONTENT_TYPES["zip"], meta
