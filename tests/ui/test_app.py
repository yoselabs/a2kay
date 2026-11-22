"""ADR 0082: no UI script names a kind (what the UI knows about a kind comes from the ontology). The other source guards
(ADR 0078 item 6) are in ``ui/tests/guards.test.js``; this one stays until it moves there with the kinds contract guard (a2kay-bde0.8)."""

from __future__ import annotations

import re
from pathlib import Path

from tests._helpers import run
from tests._vault import init_and_build

_UI = Path(__file__).resolve().parents[2] / "ui"

_VENDORED = {"markdown-it.js", "d3-force.js", "vitest.config.js"}  # vendored libraries and the test config name no kind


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
