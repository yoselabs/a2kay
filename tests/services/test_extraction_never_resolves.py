"""Extraction reads nothing about any other entity.

The rule `a2kay-i7v` establishes, held mechanically rather than by review:
``_index_edges_for`` sees one entity's frontmatter and body and emits rows. Every
reference goes out pending, keyed on the text as authored; binding happens once
after the whole walk. That is what makes an incremental pass equal a full rebuild —
a unit that reads other units' derived state produces a different answer depending
on the order the vault was walked in.

The issue proposed a fourth import-linter contract. A contract cannot express this:
``graph_indexer`` legitimately imports ``graph_store`` for ``Edge`` and ``Node``, and
what must not happen is a CALL, not an import. So the guard is a store that refuses
to be read — which is strictly stronger, because it also catches a read reached
through a helper in another module.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.link import parse_link_fields
from a2kay.core.schema import IdSpec
from a2kay.services.graph_indexer import _index_edges_for
from a2kay.services.graph_inline_index import inline_items
from tests._helpers import statements_field

if TYPE_CHECKING:
    from a2kay.services.graph_store import Edge

# Everything on GraphStore that answers a question about the graph. Extraction may
# WRITE (upsert_edge, set_prop) and must not read.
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
    """Raised the moment extraction asks the graph a question."""


class _WriteOnlyStore:
    """A store that accepts writes and refuses every read."""

    def __init__(self) -> None:
        self.edges: list[Edge] = []
        self.props: list[tuple[str, str, str]] = []

    def upsert_edge(self, edge: Edge) -> None:
        self.edges.append(edge)

    def set_prop(self, node_uri: str, key: str, value: str, **_typed: object) -> None:
        self.props.append((node_uri, key, value))

    def __getattr__(self, name: str) -> Any:
        if name in _READS:
            msg = f"extraction called GraphStore.{name}() — it must read nothing about other entities"
            raise _ReadRefusedError(msg)
        msg = f"unexpected GraphStore.{name}() during extraction"
        raise _ReadRefusedError(msg)


_FRONTMATTER: dict[str, Any] = {
    "id": "acme",
    "type": "company",
    "title": "Acme Corp",
    "employer": "robin",  # a bare declared-relation value
    "website": "[[some-source]]",  # an undeclared field authored as a wikilink
    "statements": [{"content": "Acme employs Robin.", "link": "[[robin]]", "evidence": ["[[scan]]"]}],
}
_BODY = "Body names [[robin]] and [[a-ghost]].\n"


def test_extraction_emits_without_reading_the_graph() -> None:
    from a2kay.core.schema import EntityType, FieldSpec  # noqa: PLC0415, IdSpec

    store = _WriteOnlyStore()
    uri = "kay://entity/company/acme"
    schema = EntityType(
        id=IdSpec(type="slug"),
        name="company",
        file_pattern="Companies/{slug}/README.md",
        shape="container",
        fields=(statements_field(), FieldSpec(name="employer", type="link[person]")),
    )
    # What the file storage hands the indexer: link fields already read as links.
    fields = parse_link_fields(schema.fields, _FRONTMATTER, {"company", "person"})
    items = inline_items(uri, schema, fields)
    assert items, "precondition: the fixture has a statement to index"

    emitted = _index_edges_for(uri, fields, _BODY, items, schema, store=store)

    assert emitted == len(store.edges)
    # Every reference left pending, keyed on the text as authored — nothing bound.
    refs = [e for e in store.edges if e.edge_type != "statements"]
    assert refs, "precondition: the fixture emits reference edges"
    assert all(e.target_uri is None and e.origin in ("wikilink", "frontmatter_ref") and e.text for e in refs), refs
    assert {e.text for e in refs} == {"robin", "some-source", "scan", "a-ghost"}


def test_the_guard_itself_catches_a_read() -> None:
    """Without this the test above passes just as well against a store double whose
    read methods silently return None."""
    store = _WriteOnlyStore()
    with pytest.raises(_ReadRefusedError):
        store.resolve("robin", source_type="unknown")
