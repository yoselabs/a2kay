"""Every name an agent is told resolves to something it can use (mcp-wire-v2 D12.4).

mcp-surface: "A tool description names only tools an agent can call". Scanned: the tool
descriptions, the connect-time instructions, ``intro().user.fix``, the first screen's ``find_first`` and ``next``,
every kind's rendered ``routes[].call``, and every catalogue hint — the class hints of the error
catalogue and every literal ``hint=`` in the source. In each, an identifier in backticks or
followed by ``(`` must be one of the eight tools, a parameter of one, or a registered kind
or field (a field includes the names every kind answers to in a filter: ``when``, ``id``,
``created``, ``updated``). No string may name a verb by its dotted audit or CLI spelling
(``entity.read``) or its spoke spelling (``entity_read``).

Two spellings are not names an agent calls and are skipped: a dotted path into an error's
``details`` (``details.allowed``), and an operator's shell command (```a2kay init```).
"""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.core.vault.routes import mcp_call
from a2kay.services.discovery.sections import connect_pitch
from tests._helpers import as_map, as_str
from tests.contracts._surface import components, tool_list

if TYPE_CHECKING:
    from collections.abc import Iterator

    from a2kay.app import Components

_SRC = Path(__file__).parent.parent.parent / "src" / "a2kay"
_BACKTICK = re.compile(r"`([^`]+)`")
_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\(")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_KEYWORD = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)=")
_DOTTED_VERB = re.compile(r"\b(?:admin|entity|graph|meta|ontology|search)\.[a-z_]+\b")
#: Names every kind answers to in a filter or an order, beside its declared fields.
_STRUCTURAL = frozenset({"type", "id", "title", "when", "created", "updated"})
#: The served surface: the components, the tools, every name that resolves, each tool's parameters.
type Surface = tuple[Components, frozenset[str], frozenset[str], dict[str, frozenset[str]]]


def _keys_within(properties: dict[str, object]) -> Iterator[str]:
    """The property names of every object nested in ``properties``' schemas."""
    stack: list[object] = list(properties.values())
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            yield from as_map(node.get("properties", {}))
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def _properties(tool: dict[str, object]) -> dict[str, object]:
    """The parameters a tool's input schema declares."""
    return as_map(as_map(tool["inputSchema"]).get("properties", {}))


def _vocabulary(c: Components) -> tuple[frozenset[str], frozenset[str], dict[str, frozenset[str]]]:
    """(the tools, every name that resolves, each tool's parameters)."""
    listed = tool_list(c)
    tools = {as_str(t["name"]): frozenset(_properties(t)) for t in listed}
    # A key inside an object a parameter takes (an `edits` item's `old_string`) is sent too.
    nested = {key for t in listed for key in _keys_within(_properties(t))}
    schemas = c.ontology.schemas
    kinds = {*schemas, *c.ontology.inline_kinds}
    fields = {f.name for s in schemas.values() for f in s.fields} | {f.name for k in c.ontology.inline_kinds.values() for f in k.fields}
    names = frozenset(tools) | frozenset().union(*tools.values()) | frozenset(nested) | kinds | fields | _STRUCTURAL
    return frozenset(tools), names, tools


def unresolved(text: str, tools: frozenset[str], names: frozenset[str], params: dict[str, frozenset[str]]) -> list[str]:
    """The identifiers in ``text`` that name nothing an agent can use."""
    bad = [m.group(0) for m in _DOTTED_VERB.finditer(text)]
    for span in _BACKTICK.findall(text):
        if span.startswith("a2kay ") or "\x00" in span:
            continue  # an operator's shell command, or a span an f-string fills in
        if _IDENT.fullmatch(span) and span not in names:
            bad.append(span)
    for match in _CALL.finditer(text):
        name = match.group(1)
        if name not in tools:
            bad.append(f"{name}(")
            continue
        inner = text[match.end() : text.find(")", match.end()) if ")" in text[match.end() :] else None]
        bad.extend(f"{name}({key}=" for key in _KEYWORD.findall(inner) if key not in params[name])
    return bad


def _literal_hints() -> Iterator[tuple[str, str]]:
    """Every ``hint=`` string literal in the source, f-string holes as NUL."""
    for path in sorted(_SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.keyword) or node.arg != "hint":
                continue
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                yield f"{path.name}:{node.lineno}", value.value
            elif isinstance(value, ast.JoinedStr):
                parts = [p.value if isinstance(p, ast.Constant) and isinstance(p.value, str) else "\x00" for p in value.values]
                yield f"{path.name}:{node.lineno}", "".join(parts)


def _class_hints() -> Iterator[tuple[str, str]]:
    stack: list[type[A2KayError]] = [A2KayError]
    while stack:
        cls = stack.pop()
        stack.extend(cls.__subclasses__())
        hint = cls.__dict__.get("hint")
        if isinstance(hint, str):
            yield cls.__name__, hint


@pytest.fixture
def surface(tmp_path: Path) -> Surface:
    c = components(tmp_path)  # the bundled kinds, no profile kernel
    return (c, *_vocabulary(c))


def _strings(c: Components) -> Iterator[tuple[str, str]]:
    for tool in tool_list(c):
        yield f"description of {tool['name']}", as_str(tool.get("description") or "")
    yield "instructions", connect_pitch()
    intro = asyncio.run(c.meta_router.intro())
    user = asyncio.run(c.meta_router.intro(view="user")).user
    assert user is not None
    yield "intro.user.fix", user.fix or ""
    yield "intro.find_first", intro.find_first or ""
    yield "intro.next", intro.next or ""
    for kind, schema in sorted(c.ontology.schemas.items()):
        for route in schema.routes:
            yield f"route {kind}: {route.ask!r}", mcp_call(route)
    yield from (("hint " + where, text) for where, text in _class_hints())
    yield from (("hint " + where, text) for where, text in _literal_hints())


def test_every_named_identifier_resolves(surface: Surface) -> None:
    c, tools, names, params = surface
    found = {where: bad for where, text in _strings(c) if (bad := unresolved(text, tools, names, params))}
    assert found == {}


def test_a_stale_name_fails_the_scan(surface: Surface) -> None:
    _c, tools, names, params = surface
    assert unresolved("Follow up with `query(type=...)`.", tools, names, params) == ["query("]
    assert unresolved("call entity.read or `entity_read`", tools, names, params) == ["entity.read", "entity_read"]
    assert unresolved('then `find(kind="x")`', tools, names, params) == ["find(kind="]
