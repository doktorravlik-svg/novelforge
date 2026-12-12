const MAX_MARKDOWN_CHARS = 64 * 1024;

const ALLOWED_TAGS = Object.freeze([
  "p", "h1", "h2", "h3", "h4", "h5", "h6",
  "em", "strong", "del", "ul", "ol", "li",
  "blockquote", "pre", "code", "hr", "br",
  "table", "thead", "tbody", "tr", "th", "td", "a"
]);
const ALLOWED_ATTR = Object.freeze(["href", "title"]);
const FORBID_TAGS = Object.freeze([
  "script", "style", "img", "svg", "math", "iframe", "object", "embed",
  "form", "input", "button", "video", "audio", "source", "link", "meta", "template"
]);
const FORBID_ATTR = Object.freeze([
  "style", "id", "name", "target", "src", "srcset", "srcdoc", "formaction"
]);

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[character]);
}

function isSafeHref(rawValue) {
  const value = String(rawValue ?? "").trim();
  if (!value || /[\u0000-\u0020\u007f\\\s]/.test(value) || value.startsWith("//")) return false;
  const scheme = /^([a-z][a-z\d+.-]*):/i.exec(value);
  if (!scheme) return true;
  return ["http", "https", "mailto"].includes(scheme[1].toLowerCase());
}

/**
 * Parse untrusted Agent Report Markdown into a sanitized DocumentFragment.
 * Raw HTML is rendered as text before DOMPurify; unsupported environments fail closed.
 */
export function renderMarkdownFragment(source) {
  if (typeof source !== "string") throw new TypeError("Markdown source must be a string");
  if (source.length > MAX_MARKDOWN_CHARS) throw new RangeError("Report is too large for Markdown preview");

  const markedApi = globalThis.marked;
  const purifier = globalThis.DOMPurify;
  const doc = globalThis.document;
  if (!markedApi || typeof markedApi.parse !== "function" || typeof markedApi.Renderer !== "function") {
    throw new Error("Marked is unavailable");
  }
  if (!purifier || typeof purifier.sanitize !== "function") throw new Error("DOMPurify is unavailable");
  if (!doc || typeof doc.createDocumentFragment !== "function") throw new Error("A DOM document is unavailable");

  const renderer = new markedApi.Renderer();
  renderer.html = ({ text }) => escapeHtml(text ?? "");
  const parsed = markedApi.parse(source, { gfm: true, breaks: false, renderer });
  if (typeof parsed !== "string") throw new Error("Markdown parser returned an unsupported result");

  const fragment = purifier.sanitize(parsed, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    FORBID_TAGS,
    FORBID_ATTR,
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    ALLOW_UNKNOWN_PROTOCOLS: false,
    KEEP_CONTENT: true,
    RETURN_DOM_FRAGMENT: true
  });
  if (!fragment || fragment.nodeType !== 11 || typeof fragment.querySelectorAll !== "function") {
    throw new Error("DOMPurify did not return a DocumentFragment");
  }

  // DOMPurify removes dangerous schemes; this narrows surviving links to HTTP(S), mailto and relative/hash URLs.
  for (const anchor of fragment.querySelectorAll("a[href]")) {
    const href = anchor.getAttribute("href");
    if (!isSafeHref(href)) { anchor.removeAttribute("href"); continue; }
    // Open external links in a new tab so a click cannot unload the editor and lose unsaved text.
    if (/^https?:/i.test(href)) {
      anchor.setAttribute("target", "_blank");
      anchor.setAttribute("rel", "noopener noreferrer nofollow");
    }
  }
  return fragment;
}

export const MARKDOWN_PREVIEW_MAX_CHARS = MAX_MARKDOWN_CHARS;
