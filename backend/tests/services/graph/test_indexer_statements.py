from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph.indexer import ids_written_twice, index_vault, type_mismatches
from a2kay.services.graph.store import GraphStore
from tests._helpers import assessment_uri

if TYPE_CHECKING:
    from pathlib import Path

from tests.services.graph._indexer_helpers import _reify_schemas, _write

_ORG_SUBJECT = "kay://entity/org/1"


def _stmt_uri(content: str, subject: str = _ORG_SUBJECT) -> str:
    return assessment_uri(subject, content)


def _org(id_: str = "1", slug: str = "acme", *, statements: str, title: str = "Acme") -> str:
    return f"id: '{id_}'\ntype: org\ntitle: {title}\n{statements}"


def test_statement_reifies_all_three_edge_kinds(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(tmp_path / "Notes" / "scan.md", "id: scan\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: employer\n    link: '[[robin]]'\n    evidence:\n      - '[[scan]]'\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        node = store.get_node(stmt)
        assert node is not None
        assert node.type == "statement"
        assert node.title == "employer"
        assert node.path is None
        assert node.derived_from == _ORG_SUBJECT
        # statements: subject → stmt, origin derived
        hs = [e for e in store.outgoing(_ORG_SUBJECT) if e.edge_type == "statements"]
        assert len(hs) == 1
        assert hs[0].target_uri == stmt
        assert hs[0].origin == "derived"
        # link: stmt → robin, evidence: stmt → scan
        out = {(e.edge_type, e.target_uri) for e in store.outgoing(stmt)}
        assert ("link", "kay://entity/note/robin") in out
        assert ("evidence", "kay://entity/note/scan") in out


def test_statement_missing_evidence_is_pending_then_promotes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: paid monthly\n    evidence:\n      - '[[future-invoice]]'\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("paid monthly")
        pending = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert len(pending) == 1
        assert pending[0].origin == "wikilink"
        assert pending[0].target_uri is None
        assert pending[0].text == "future-invoice"

        # The evidence entity later lands; a re-index resolves the evidence edge.
        _write(tmp_path / "Notes" / "future-invoice.md", "id: future-invoice\nkind: note\n")
        index_vault(tmp_path, _reify_schemas(), store)
        bound = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/note/future-invoice"


def test_bare_statement_emits_only_the_owner_edge(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: a lone claim\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("a lone claim")
        assert store.get_node(stmt) is not None
        assert store.outgoing(stmt) == []  # no link / evidence
        incoming = store.backlinks(stmt)
        assert len(incoming) == 1
        assert incoming[0].edge_type == "statements"


def test_bare_evidence_in_an_old_file_is_a_ref_never_a_broken_ref(tmp_path: Path) -> None:
    """A bare link value is refused on write (ADR 0038), but an old file may hold one.

    The reader accepts it: it is an edge authored as a ref, which binds when a target
    appears and is never reported as broken — the false-positive class
    generic-edge-extraction deleted stays deleted."""
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: employer\n    evidence:\n      - quarterly report p.4\n    attributed_to: Robin Vale\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        out = {(e.edge_type, e.origin, e.text) for e in store.outgoing(stmt)}
        assert out == {("evidence", "frontmatter_ref", "quarterly report p.4"), ("attributed_to", "frontmatter_ref", "Robin Vale")}
        assert store.broken_refs() == []


def test_an_authored_id_keeps_a_statement_through_a_reword(tmp_path: Path) -> None:
    path = tmp_path / "Orgs" / "1-acme" / "README.md"
    _write(path, _org(statements="statements:\n  - id: s-turkish\n    content: Robin speaks Turkish\n"))
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        before = _statement_nodes_of(store, _ORG_SUBJECT)
        _write(path, _org(statements="statements:\n  - id: s-turkish\n    content: Robin speaks fluent Turkish\n"))
        index_vault(tmp_path, _reify_schemas(), store)
        after = _statement_nodes_of(store, _ORG_SUBJECT)
        assert after == before
        node = store.get_node(after[0])
        assert node is not None and node.title == "Robin speaks fluent Turkish"


def test_the_graph_stores_no_basis(tmp_path: Path) -> None:
    """How well an assessment is backed is its reader's to work out (ADR 0038)."""
    _write(tmp_path / "Docs" / "scan.md", "id: scan\ntype: doc\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    evidence:\n      - '[[scan]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        assert "basis" not in store.props_for(stmt)
        # What a reader needs is one hop away: the evidence and its strength.
        (edge,) = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert store.props_for(edge.target_uri or "")["strength"] == ["documented"]


def test_a_declared_link_field_is_an_edge_named_after_the_field(tmp_path: Path) -> None:
    schemas = _reify_schemas()
    schemas["note"] = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="list[link[org]]"),),
    )
    _write(tmp_path / "Orgs" / "1-acme" / "README.md", _org(statements=""))
    _write(tmp_path / "Notes" / "robin.md", "id: robin\ntype: note\nemployer:\n  - '[[Acme]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        out = {(e.edge_type, e.target_uri, e.origin) for e in store.outgoing("kay://entity/note/robin")}
        assert ("employer", _ORG_SUBJECT, "wikilink") in out


def _statement_nodes_of(store: GraphStore, subject: str) -> list[str]:
    return [n.uri for n in store.all_nodes(visibility=FULL) if n.type == "statement" and n.derived_from == subject]


def test_removing_a_statement_sweeps_its_node_and_edges(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    two = "statements:\n  - content: first\n    link: '[[robin]]'\n  - content: second\n"
    path = tmp_path / "Orgs" / "1-acme" / "README.md"
    _write(path, _org(statements=two))
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert len(_statement_nodes_of(store, _ORG_SUBJECT)) == 2
        removed = _stmt_uri("first")
        assert store.get_node(removed) is not None

        # Drop the first statement, keep the second.
        _write(path, _org(statements="statements:\n  - content: second\n"))
        index_vault(tmp_path, _reify_schemas(), store)
        remaining = _statement_nodes_of(store, _ORG_SUBJECT)
        assert remaining == [_stmt_uri("second")]
        assert store.get_node(removed) is None
        # The removed statement's link edge is gone (no orphan edge).
        assert store.outgoing(removed) == []


def test_reindex_is_idempotent_for_statements(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )

    def _snapshot(store: GraphStore) -> tuple[set, set]:
        nodes = {n.uri for n in store.all_nodes(visibility=FULL)}
        stmt = _stmt_uri("employer")
        edges = {(e.source_uri, e.edge_type, e.target_uri) for e in store.outgoing(_ORG_SUBJECT) + store.outgoing(stmt)}
        return nodes, edges

    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        first = _snapshot(store)
        index_vault(tmp_path, _reify_schemas(), store)
        assert _snapshot(store) == first


def test_identical_content_collapses_to_one_node(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: same\n  - content: same\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _statement_nodes_of(store, _ORG_SUBJECT) == [_stmt_uri("same")]


def test_id_and_type_mismatches_skip_statement_nodes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: a claim\n"),
    )
    schemas = _reify_schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        nodes = store.all_nodes(visibility=FULL)
        assert any(n.type == "statement" for n in nodes)  # a statement node exists
        # Neither mismatch check pulls in statement nodes (no registered schema).
        assert all(n.type != "statement" for n, _, _ in ids_written_twice(nodes, schemas.get))
        assert all(n.type != "statement" for n, _, _ in type_mismatches(nodes, schemas))


def test_statement_is_reachable_by_backlinks_of_its_link_target(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # query folds backlinks: the link edge makes the statement a backlink of robin.
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50)
        assert _stmt_uri("employer") in {n.uri for n in rows}


def test_statement_attributed_to_emits_an_edge_distinct_from_evidence(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    attributed_to: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # attributed_to resolves to a real edge (backlinks_of surfaces the statement)...
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50)
        assert _stmt_uri("employer") in {n.uri for n in rows}
        # ...but is attribution, not evidence.
        assert {e.edge_type for e in store.outgoing(_stmt_uri("employer"))} == {"attributed_to"}
