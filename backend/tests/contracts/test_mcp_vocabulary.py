"""No storage word on the MCP wire, in any schema or any result (mcp-wire-v2 D12.1).

mcp-surface: "The MCP wire carries no storage vocabulary" and "No result carries a kay://
URI". Walked over the live ``list_tools()`` input schemas, nested definitions included, and
over one seeded call of each of the eight tools, so a field added to any nested model is
caught where an agent would meet it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.contracts._surface import TOOLS, components, seeded_calls, tool_list

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

#: The eleven storage words (design D12.1).
FORBIDDEN = frozenset(
    {"path", "frontmatter", "file", "file_path", "old_path", "new_path", "args", "slug", "conflict_path", "node_uri", "score"}
)


def _schema_names(node: object, where: str = "") -> Iterator[tuple[str, str]]:
    """Every property name at any depth of a JSON schema, with where it sits."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                for name, sub in value.items():
                    yield f"{where}.{name}", name
                    yield from _schema_names(sub, f"{where}.{name}")
            else:
                yield from _schema_names(value, f"{where}.{key}" if key in {"$defs", "items", "anyOf"} else where)
    elif isinstance(node, list):
        for item in node:
            yield from _schema_names(item, where)


def _result_names(node: object, where: str = "") -> Iterator[tuple[str, str]]:
    """Every key at any depth of a result, with where it sits."""
    if isinstance(node, dict):
        for key, value in node.items():
            # A typed continuation call exposes tool arguments, not internal router storage.
            call_arguments = key == "args" and set(node) == {"tool", "args"} and node.get("tool") == "intro"
            if not call_arguments:
                yield f"{where}.{key}", key
            yield from _result_names(value, f"{where}.{key}")
    elif isinstance(node, list):
        for item in node:
            yield from _result_names(item, where)


def _strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def test_no_input_schema_names_a_storage_word(tmp_path: Path) -> None:
    found = [
        (tool["name"], where)
        for tool in tool_list(components(tmp_path))
        for where, name in _schema_names(tool["inputSchema"])
        if name in FORBIDDEN
    ]
    assert found == []


@pytest.fixture
def results(tmp_path: Path) -> dict[str, dict[str, object]]:
    return seeded_calls(components(tmp_path), tmp_path)


def test_one_seeded_call_of_every_tool_ran(results: dict[str, dict[str, object]]) -> None:
    assert {name.split("_", 1)[0] for name in results} == TOOLS


def test_no_result_names_a_storage_word(results: dict[str, dict[str, object]]) -> None:
    found = [(tool, where) for tool, result in results.items() for where, name in _result_names(result) if name in FORBIDDEN]
    assert found == []


def test_no_result_carries_a_kay_uri(results: dict[str, dict[str, object]]) -> None:
    found = [(tool, text) for tool, result in results.items() for text in _strings(result) if text.startswith("kay://")]
    assert found == []


def test_a_reintroduced_path_field_fails_the_check() -> None:
    """The check itself: a nested `path` is found wherever it sits."""
    assert ("read", ".links.path") in [("read", where) for where, name in _result_names({"links": [{"path": "x"}]}) if name in FORBIDDEN]
    call = {"tool": "intro", "args": {"path": "x"}}
    assert [name for _where, name in _result_names(call) if name in FORBIDDEN] == ["path"]
    assert [name for _where, name in _result_names({"args": {}}) if name in FORBIDDEN] == ["args"]
    schema = {"properties": {"attach": {"$ref": "#/$defs/A"}}, "$defs": {"A": {"properties": {"file_path": {}}}}}
    assert [name for _where, name in _schema_names(schema) if name in FORBIDDEN] == ["file_path"]
