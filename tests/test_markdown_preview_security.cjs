"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { JSDOM } = require("jsdom");

(async () => {
  const root = path.resolve(__dirname, "..");
  const web = path.join(root, "novelforge_runtime", "web");
  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    runScripts: "outside-only",
    url: "https://novelforge.local/"
  });
  const { window } = dom;
  window.eval(fs.readFileSync(path.join(web, "vendor", "marked-18.4.0.umd.js"), "utf8"));
  window.eval(fs.readFileSync(path.join(web, "vendor", "purify-3.5.1.min.js"), "utf8"));
  assert.equal(typeof window.marked?.parse, "function", "Marked UMD must expose its browser API");
  assert.equal(typeof window.DOMPurify?.sanitize, "function", "DOMPurify UMD must expose its browser API");

  globalThis.marked = window.marked;
  globalThis.DOMPurify = window.DOMPurify;
  globalThis.document = window.document;
  const modulePath = path.join(os.tmpdir(), "novelforge-markdown-security-" + process.pid + ".mjs");
  fs.copyFileSync(path.join(web, "modules", "markdown.js"), modulePath);
  try {
    const { renderMarkdownFragment, MARKDOWN_PREVIEW_MAX_CHARS } = await import(pathToFileURL(modulePath).href);
    const render = source => {
      const fragment = renderMarkdownFragment(source);
      assert.equal(fragment.nodeType, 11, "renderer must return a DocumentFragment");
      const container = window.document.createElement("div");
      container.append(fragment);
      return container;
    };

    const positive = render("# Heading\n\nA **bold** paragraph.\n\n- first\n- second\n\n> quoted text\n\n\`\`\`js\nconst value = 1;\n\`\`\`\n\n| Name | Value |\n| --- | --- |\n| chapter | 3 |");
    assert.equal(positive.querySelector("h1")?.textContent, "Heading");
    assert.equal(positive.querySelector("strong")?.textContent, "bold");
    assert.equal(positive.querySelectorAll("ul li").length, 2);
    assert.equal(positive.querySelector("blockquote")?.textContent.trim(), "quoted text");
    assert.match(positive.querySelector("pre code")?.textContent || "", /const value = 1/);
    assert.equal(positive.querySelector("table td")?.textContent, "chapter");

    const rawHtml = render(
      '<script>alert(1)</script>\n\n<svg onload="alert(2)"><foreignObject><img src=x onerror="alert(3)"></foreignObject></svg>\n\n<div onclick="alert(4)">raw html</div>\n\n<iframe srcdoc="<script>alert(5)</script>"></iframe>'
    );
    assert.equal(rawHtml.querySelectorAll("script,svg,math,img,iframe,div[onclick]").length, 0);
    assert.match(rawHtml.textContent, /<script>alert\(1\)<\/script>/, "raw HTML must be rendered as text");

    const linksAndImages = render(
      "[bad](javascript:alert%281%29)\n\n[bad mixed](JaVaScRiPt:alert%281%29)\n\n[bad vb](vbscript:alert%281%29)\n\n[good](https://example.com/path)\n\n[mail](mailto:writer@example.com)\n\n[relative](./chapter.md)\n\n[anchor](#section)\n\n![remote](https://tracker.example/pixel.png)\n\n![data](data:image/svg+xml,%3Csvg%3E)"
    );
    assert.equal(linksAndImages.querySelectorAll("img").length, 0, "Markdown images must not render");
    const links = [...linksAndImages.querySelectorAll("a")];
    const hrefs = links.map(link => link.getAttribute("href")).filter(Boolean);
    assert.deepEqual(hrefs, [
      "https://example.com/path",
      "mailto:writer@example.com",
      "./chapter.md",
      "#section"
    ]);
    assert.equal(linksAndImages.querySelectorAll("[onclick],[onerror],[onload],[style],[id],[name],[src],[srcset]").length, 0);
    // markdown.js deliberately opens external http(s) links in a new tab
    // (target=_blank + rel="noopener noreferrer nofollow") so a click cannot
    // unload the editor; every other surviving link must stay target-less.
    const external = links.filter(link => /^https?:/i.test(link.getAttribute("href") || ""));
    assert.equal(external.length, 1, "exactly the https link is external");
    assert.equal(external[0].getAttribute("target"), "_blank");
    assert.equal(external[0].getAttribute("rel"), "noopener noreferrer nofollow");
    for (const link of links) {
      if (link !== external[0]) {
        assert.equal(link.getAttribute("target"), null, "non-external links must not carry target");
      }
    }

    const malformed = render("<svg><math><mtext><img src=x onerror=alert(1)></mtext></math></svg><table><tr><td><script>x</script>");
    assert.equal(malformed.querySelectorAll("svg,math,img,script").length, 0);

    assert.equal(MARKDOWN_PREVIEW_MAX_CHARS, 65536);
    assert.throws(() => renderMarkdownFragment("x".repeat(MARKDOWN_PREVIEW_MAX_CHARS + 1)), /too large/i);
    const sanitizer = globalThis.DOMPurify;
    globalThis.DOMPurify = undefined;
    assert.throws(() => renderMarkdownFragment("plain text"), /DOMPurify is unavailable/);
    globalThis.DOMPurify = sanitizer;

    console.log("Markdown preview DOM/XSS security tests passed");
  } finally {
    fs.rmSync(modulePath, { force: true });
    dom.window.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
