from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn

import pytest

from a2kay.core.link import parse_link_fields
from a2kay.core.schema import IdSpec
from a2kay.services.graph.indexer import _index_edges_for
from a2kay.services.graph.inline_index import inline_items
from tests._helpers import statements_field

if TYPE_CHECKING:
    from a2kay.services.graph.store import Edge

_READS = (
    "resolve",
    "get_node",
    "all_nodes",
    "props_for",
    "backlinks",
    "outgoing",
    "pending_edges",
    "broken_refs",
    "query_nodes",
    "contains",
    "pending",
    "nodes_at_paths",
)


class _ReadRefusedError(AssertionError):
    pass


class _WriteOnlyStore:
    def __init__(self) -> None:
        self.edges: list[Edge] = []
        self.props: list[tuple[str, str, str]] = []

    def upsert_edge(self, edge: Edge) -> None:
        self.edges.append(edge)

    def set_prop(self, node_uri: str, key: str, value: str, **_typed: object) -> None:
        self.props.append((node_uri, key, value))

    def __getattr__(self, name: str) -> NoReturn:
        if name in _READS:
            msg = f"extraction called GraphStore.{name}() — it must read nothing about other entities"
            raise _ReadRefusedError(msg)
        msg = f"unexpected GraphStore.{name}() during extraction"
        raise _ReadRefusedError(msg)


_FRONTMATTER: dict[str, object] = {
    "id": "acme",
    "type": "org",
    "title": "Acme Corp",
    "employer": "robin",
    "website": "[[some-source]]",
    "statements": [{"content": "Acme employs Robin.", "link": "[[robin]]", "evidence": ["[[scan]]"]}],
}
_BODY = "Body names [[robin]] and [[a-ghost]].\n"


def test_extraction_emits_without_reading_the_graph() -> None:
    from a2kay.core.schema import EntityType, FieldSpec  # noqa: PLC0415

    store = _WriteOnlyStore()
    uri = "kay://entity/org/acme"
    schema = EntityType(
        id=IdSpec(type="slug"),
        name="org",
        file_pattern="Orgs/{slug}/README.md",
        shape="container",
        fields=(statements_field(), FieldSpec(name="employer", type="link[person]")),
    )
    fields = parse_link_fields(schema.fields, _FRONTMATTER, {"org", "person"})
    items = inline_items(uri, schema, fields)
    assert items, "precondition: the fixture has a statement to index"

    emitted = _index_edges_for(uri, fields, _BODY, items, schema, store=store)

    assert emitted == len(store.edges)
    refs = [e for e in store.edges if e.edge_type != "statements"]
    assert refs, "precondition: the fixture emits reference edges"
    assert all(e.target_uri is None and e.origin in ("wikilink", "frontmatter_ref") and e.text for e in refs), refs
    assert {e.text for e in refs} == {"robin", "some-source", "scan", "a-ghost"}


def test_the_guard_itself_catches_a_read() -> None:
    store = _WriteOnlyStore()
    with pytest.raises(_ReadRefusedError):
        store.resolve("robin", source_type="unknown")
