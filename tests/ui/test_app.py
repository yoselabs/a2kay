"""The UI's own scripts keep ADR 0078 item 6 (a page's text is built as text nodes, never as HTML) and ADR 0082 (no
script names a kind: what the UI knows about a kind comes from the ontology)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from tests._helpers import run
from tests._vault import init_and_build
from tests.ui._node import UI as _UI

if TYPE_CHECKING:
    from pathlib import Path

_VENDORED = {"markdown-it.js", "d3-force.js"}
_HTML_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser", "createContextualFragment", "srcdoc")


@pytest.mark.parametrize("script", sorted(p.name for p in _UI.glob("*.js") if p.name not in _VENDORED))
def test_a_script_has_no_way_to_put_markup_in_the_page(script: str) -> None:
    text = (_UI / script).read_text(encoding="utf-8")
    assert [s for s in _HTML_SINKS if s in text] == []


@pytest.mark.parametrize(("script", "pin"), [("markdown-it.js", "markdown-it 14.1.0"), ("d3-force.js", "d3-force 3.0.0")])
def test_a_vendored_library_says_how_it_was_built(script: str, pin: str) -> None:
    head = (_UI / script).read_text(encoding="utf-8")[:700]
    assert pin in head
    assert "esbuild" in head


_COMMENTS = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)
_STRINGS = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`")
_MEMBERS = re.compile(r"(?:\?\.|\.)\s*([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:(?!:)")


def _names(code: str, kinds: set[str]) -> set[str]:
    """The kinds a script names: a string that is a kind, or a property or key spelled as one (``fields?.task``,
    ``{ task: 1 }``). A local variable that happens to be an English word (``list``) is not naming a kind."""
    bare = _COMMENTS.sub("", code)
    strings = {a or b or c for a, b, c in _STRINGS.findall(bare)}
    members = {a or b for a, b in _MEMBERS.findall(_STRINGS.sub('""', bare))}
    return (strings | members) & kinds


def _installed_kinds(tmp_path: Path) -> set[str]:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return {k.name for k in run(c.ontology_router.ui()).kinds}


def test_the_guard_catches_a_script_that_names_a_kind() -> None:
    kinds = {"task", "person", "conversation", "list"}
    naming = 'const t = await api("graph_query", { type: "task" }); const who = x.person; const c = fields?.conversation;'
    assert _names(naming, kinds) == {"task", "person", "conversation"}
    assert _names("const list = []; // a task, a person\n/* conversation */", kinds) == set()


def test_no_ui_script_names_an_installed_kind(tmp_path: Path) -> None:
    kinds = _installed_kinds(tmp_path)
    assert {"task", "person", "conversation", "action_item"} <= kinds
    # `stage` is also a readiness field of /healthz (which startup stage the server waits for), not the kind (ADR 0083).
    kinds = kinds - {"stage"}
    named = {p.name: sorted(_names(p.read_text(encoding="utf-8"), kinds)) for p in _UI.glob("*.js") if p.name not in _VENDORED}
    assert {name: kinds_ for name, kinds_ in named.items() if kinds_} == {}
