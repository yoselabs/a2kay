"""The UI's Markdown: text in, a tree of elements and text out (``ui/markdown.js``, ADR 0078 item 6).

The page draws the tree with ``createElement`` and ``textContent`` only, so a body can never put markup in the
page. This drives the module under node (pinned in ``mise.toml``, which the gate's dclint step needs too) with
no DOM: every source goes in one call, and the trees are written back as HTML-shaped strings to read them.
"""

from __future__ import annotations

from html import escape
from typing import Any

import pytest

from tests.ui._node import js_map

_VOID = {"br", "hr", "input"}
_LINK = 'rel="noopener noreferrer" target="_blank"'

# source -> the page it must make.
CASES: dict[str, str] = {
    "# T\n\nhello **bold** and *em* and `c` and ~~gone~~": (
        "<h1>T</h1><p>hello <strong>bold</strong> and <em>em</em> and <code>c</code> and <s>gone</s></p>"
    ),
    "###### deep": "<h6>deep</h6>",
    "- a\n- b": "<ul><li>a</li><li>b</li></ul>",
    "1. a\n2. b": "<ol><li>a</li><li>b</li></ol>",
    "- a\n  - b": "<ul><li>a<ul><li>b</li></ul></li></ul>",
    "- [ ] do\n- [x] done": '<ul><li><input disabled type="checkbox">do</li><li><input checked disabled type="checkbox">done</li></ul>',
    "> q": "<blockquote><p>q</p></blockquote>",
    "---": "<hr>",
    "a  \nb": "<p>a<br>b</p>",
    "a\nb": "<p>a\nb</p>",
    "| a | b |\n|---|---|\n| 1 | 2 |": (
        "<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>"
    ),
    # A named wikilink in a table cell keeps its pipe: the cell is not split in two by it.
    "| who | link |\n|---|---|\n| a | [[person/7|Robin Vale]] |": (
        "<table><thead><tr><th>who</th><th>link</th></tr></thead>"
        '<tbody><tr><td>a</td><td><a href="#/e/person/7">Robin Vale</a></td></tr></tbody></table>'
    ),
    # Wikilinks: a real target is a link to its page; anything else is the text it was written as.
    "see [[task/7|Seven]] and [[project/3]] and [[plain]]": (
        '<p>see <a href="#/e/task/7">Seven</a> and <a href="#/e/project/3">project/3</a> and [[plain]]</p>'
    ),
    # Code is never a link: inline, fenced and indented.
    "`[[task/7]]`": "<p><code>[[task/7]]</code></p>",
    "```\n[[task/7]]\n```": "<pre><code>[[task/7]]\n</code></pre>",
    "para\n\n    [[task/7]]": "<p>para</p><pre><code>[[task/7]]\n</code></pre>",
    # Links: only http, https, mailto and in-page; the rest shows the address as text.
    "[ok](https://example.com/a?b=1&c=2)": f'<p><a href="https://example.com/a?b=1&amp;c=2" {_LINK}>ok</a></p>',
    "[mail](mailto:a@example.com)": f'<p><a href="mailto:a@example.com" {_LINK}>mail</a></p>',
    "[x](ftp://host/f)": "<p>x (ftp://host/f)</p>",
    "[bad](javascript:alert(1))": "<p>[bad](javascript:alert(1))</p>",
    "[bad](data:text/html;base64,AAAA)": "<p>[bad](data:text/html;base64,AAAA)</p>",
    "![alt](https://example.com/a.png)": f'<p><a href="https://example.com/a.png" {_LINK}>alt</a></p>',
    # Markup is text.
    "<img src=x onerror=alert(1)>": "<p>&lt;img src=x onerror=alert(1)&gt;</p>",
    "<script>alert(1)</script>": "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>",
    "a <b>b</b> c": "<p>a &lt;b&gt;b&lt;/b&gt; c</p>",
    "&lt;i&gt; &amp;": "<p>&lt;i&gt; &amp;</p>",
    "": "",
}


def _html(node: Any) -> str:
    if isinstance(node, str):
        return escape(node, quote=False)
    attrs = "".join(f" {k}" if v == "" else f' {k}="{escape(str(v))}"' for k, v in sorted((node.get("attrs") or {}).items()))
    tag = node["tag"]
    if tag in _VOID:
        return f"<{tag}{attrs}>"
    return f"<{tag}{attrs}>{''.join(_html(k) for k in node.get('kids') or [])}</{tag}>"


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    trees = js_map("markdown.js", "m.tree(x)", list(CASES))
    return {src: "".join(_html(n) for n in tree) for src, tree in zip(CASES, trees, strict=True)}


@pytest.mark.parametrize("source", list(CASES), ids=lambda s: s.replace("\n", "\\n")[:40] or "empty")
def test_a_body_becomes_the_page_it_says_and_nothing_more(pages: dict[str, str], source: str) -> None:
    assert pages[source] == CASES[source]
