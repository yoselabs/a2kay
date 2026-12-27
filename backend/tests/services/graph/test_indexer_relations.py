from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path

from tests.services.graph._indexer_helpers import _relation_schemas, _write


@pytest.mark.parametrize(
    ("employer", "origin"),
    [
        pytest.param("acme", "frontmatter_ref", id="declared_relation_bare_value_becomes_typed_edge"),
        # explicit wikilink form is origin='wikilink' even for a declared relation.
        pytest.param("'[[acme]]'", "wikilink", id="declared_relation_authored_as_wikilink_keeps_relation_edge_type"),
    ],
)
def test_declared_relation_becomes_a_typed_edge(tmp_path: Path, employer: str, origin: str) -> None:
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "People" / "robin.md", f"id: robin\ntype: person\nemployer: {employer}\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        employer_edges = [e for e in out if e.edge_type == "employer"]
        assert len(employer_edges) == 1
        assert employer_edges[0].target_uri == "kay://entity/org/acme"
        assert employer_edges[0].origin == origin


def test_undeclared_bare_value_is_a_property_not_an_edge(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nmood: cautious\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        assert not any(e.edge_type == "mood" for e in out)
        assert out == []  # no relations declared, no org to resolve against
        rows = store.query_nodes(where={"mood": "cautious"}, limit=50)
        assert {n.id for n in rows} == {"robin"}


def test_explicit_wikilink_in_an_undeclared_field_becomes_a_references_edge(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "target.md", "id: target\nkind: note\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nsee_also: '[[target]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        refs = [e for e in out if e.edge_type == "references"]
        assert len(refs) == 1
        assert refs[0].target_uri == "kay://entity/note/target"
        assert refs[0].origin == "wikilink"


def test_declared_relation_bare_unresolved_waits_as_a_frontmatter_ref(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "employer"]
        assert len(pending) == 1
        assert pending[0].origin == "frontmatter_ref"
        assert pending[0].target_uri is None
        assert pending[0].text == "acme"
        # never reported as a broken ref (promotes on target creation instead).
        assert store.broken_refs() == []

        _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
        index_vault(tmp_path, _relation_schemas(), store)
        bound = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/org/acme"


def test_unresolved_wikilink_in_frontmatter_waits_as_a_wikilink(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nsee_also: '[[ghost]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "references"]
        assert len(pending) == 1
        assert pending[0].origin == "wikilink"
        assert pending[0].target_uri is None
        assert pending[0].text == "ghost"
        # IS reported as a broken ref.
        assert any(e.text == "ghost" for e in store.broken_refs())


def test_declared_relation_field_is_still_projected_as_a_property(tmp_path: Path) -> None:
    """generic-edge-extraction 2.4: a declared-relation field's dual node_prop
    projection is unchanged by the edge-rule rewrite."""
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        assert "acme" in store.props_for("kay://entity/person/robin").get("employer", [])


def test_list_field_declared_relation_emits_one_edge_per_wikilink_element(tmp_path: Path) -> None:
    schemas = _relation_schemas()
    schemas["person"] = EntityType(
        id=IdSpec(type="slug"),
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="list[link[org]]"),),
    )
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "Orgs" / "globex.md", "id: globex\ntype: org\n")
    _write(
        tmp_path / "People" / "robin.md",
        "id: robin\ntype: person\nemployer:\n  - '[[acme]]'\n  - globex\n",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        out = {(e.target_uri, e.origin) for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"}
        assert out == {
            ("kay://entity/org/acme", "wikilink"),
            ("kay://entity/org/globex", "frontmatter_ref"),
        }
