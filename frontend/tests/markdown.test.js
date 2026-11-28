// The UI's Markdown: text in, a tree of elements and text out (markdown.js, ADR 0078 item 6). The page draws the tree with
// createElement and textContent only, so a body can never put markup in the page; the trees are written back as HTML-shaped
// strings to read them. Ported from the former tests/ui/test_markdown.py.
import { expect, test } from "vitest";
import * as m from "../markdown.js";

const VOID = new Set(["br", "hr", "input"]);
const escapeText = (s) => s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const escapeAttr = (s) => escapeText(s).replaceAll('"', "&quot;").replaceAll("'", "&#x27;");

function html(node) {
  if (typeof node === "string") return escapeText(node);
  const attrs = Object.entries(node.attrs ?? {})
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([k, v]) => (v === "" ? ` ${k}` : ` ${k}="${escapeAttr(String(v))}"`))
    .join("");
  if (VOID.has(node.tag)) return `<${node.tag}${attrs}>`;
  return `<${node.tag}${attrs}>${(node.kids ?? []).map(html).join("")}</${node.tag}>`;
}

// source -> the page it must make.
const CASES = [
  ["# T\n\nhello **bold** and *em* and `c` and ~~gone~~", "<h1>T</h1><p>hello <strong>bold</strong> and <em>em</em> and <code>c</code> and <s>gone</s></p>"],
  ["###### deep", "<h6>deep</h6>"],
  ["- a\n- b", "<ul><li>a</li><li>b</li></ul>"],
  ["1. a\n2. b", "<ol><li>a</li><li>b</li></ol>"],
  ["- a\n  - b", "<ul><li>a<ul><li>b</li></ul></li></ul>"],
  ["- [ ] do\n- [x] done", "<ul><li><input disabled type=\"checkbox\">do</li><li><input checked disabled type=\"checkbox\">done</li></ul>"],
  ["> q", "<blockquote><p>q</p></blockquote>"],
  ["---", "<hr>"],
  ["a  \nb", "<p>a<br>b</p>"],
  ["a\nb", "<p>a\nb</p>"],
  ["| a | b |\n|---|---|\n| 1 | 2 |", "<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>"],
  ["| who | link |\n|---|---|\n| a | [[person/7|Robin Vale]] |", "<table><thead><tr><th>who</th><th>link</th></tr></thead><tbody><tr><td>a</td><td><a href=\"#/e/person/7\">Robin Vale</a></td></tr></tbody></table>"],
  ["see [[task/7|Seven]] and [[project/3]] and [[plain]]", "<p>see <a href=\"#/e/task/7\">Seven</a> and <a href=\"#/e/project/3\">project/3</a> and [[plain]]</p>"],
  ["`[[task/7]]`", "<p><code>[[task/7]]</code></p>"],
  ["```\n[[task/7]]\n```", "<pre><code>[[task/7]]\n</code></pre>"],
  ["para\n\n    [[task/7]]", "<p>para</p><pre><code>[[task/7]]\n</code></pre>"],
  ["[ok](https://example.com/a?b=1&c=2)", "<p><a href=\"https://example.com/a?b=1&amp;c=2\" rel=\"noopener noreferrer\" target=\"_blank\">ok</a></p>"],
  ["[mail](mailto:a@example.com)", "<p><a href=\"mailto:a@example.com\" rel=\"noopener noreferrer\" target=\"_blank\">mail</a></p>"],
  ["[x](ftp://host/f)", "<p>x (ftp://host/f)</p>"],
  ["[bad](javascript:alert(1))", "<p>[bad](javascript:alert(1))</p>"],
  ["[bad](data:text/html;base64,AAAA)", "<p>[bad](data:text/html;base64,AAAA)</p>"],
  ["![alt](https://example.com/a.png)", "<p><a href=\"https://example.com/a.png\" rel=\"noopener noreferrer\" target=\"_blank\">alt</a></p>"],
  ["<img src=x onerror=alert(1)>", "<p>&lt;img src=x onerror=alert(1)&gt;</p>"],
  ["<script>alert(1)</script>", "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>"],
  ["a <b>b</b> c", "<p>a &lt;b&gt;b&lt;/b&gt; c</p>"],
  ["&lt;i&gt; &amp;", "<p>&lt;i&gt; &amp;</p>"],
  ["", ""],
];

test.each(CASES.map(([src, page]) => [src.replaceAll("\n", "\\n").slice(0, 40) || "empty", src, page]))(
  "a body becomes the page it says and nothing more: %s",
  (_name, source, page) => {
    expect(m.tree(source).map(html).join("")).toBe(page);
  },
);
