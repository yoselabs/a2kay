from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path

from tests.services.graph._indexer_helpers import _reify_schemas, _schemas, _write


@pytest.mark.parametrize(
    ("frontmatter", "where"),
    [
        pytest.param(
            "id: n\nkind: note\ncountry: Kazakhstan\n", {"country": "Kazakhstan"}, id="scalar_frontmatter_field_becomes_queryable_property"
        ),
        pytest.param("id: n\nkind: note\ntags:\n  - alpha\n  - beta\n", {"tags": "beta"}, id="list_frontmatter_field_matches_any_member"),
    ],
)
def test_a_frontmatter_field_becomes_a_queryable_property(tmp_path: Path, frontmatter: str, where: dict[str, str]) -> None:
    _write(tmp_path / "Notes" / "n.md", frontmatter)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where=where, limit=50)} == {"n"}


def test_unquoted_yaml_dates_are_queryable_as_iso_strings(tmp_path: Path) -> None:
    """YAML loads `2026-09-01` as a date and a timestamp as a datetime; neither is dropped."""
    fm = "id: n\nkind: note\ndue: 2026-09-01\nseen: 2026-09-01T10:00:00Z\nmet: 2026-09-01T10:00:00+03:00\nhappened:\n  - 2026-01-02\n"
    _write(tmp_path / "Notes" / "n.md", fm)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where={"due": "2026-09-01"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"seen": "2026-09-01T10:00:00Z"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"met": "2026-09-01T10:00:00+03:00"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"happened": "2026-01-02"}, limit=50)} == {"n"}


def test_booleans_are_stored_lowercase_as_yaml_spells_them(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ndone: true\narchived: false\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where={"done": "true"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"archived": "false"}, limit=50)} == {"n"}


def test_a_bool_default_is_recorded_in_the_same_spelling_as_an_authored_bool(tmp_path: Path) -> None:
    schemas = _schemas()
    schemas["note"] = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="pinned", type="bool", default=False),),
    )
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert {n.id for n in store.query_nodes(where={"pinned": "false"}, limit=50)} == {"n"}


def test_structural_fields_are_not_stored_as_properties(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ntitle: Hello\ncountry: Turkey\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        keys = set(store.props_for("kay://entity/note/n"))
        assert "country" in keys
        assert keys.isdisjoint({"id", "type", "title", "path"})


@pytest.mark.parametrize(
    ("rel", "frontmatter", "strength", "id_"),
    [
        pytest.param("Docs/scan.md", "id: scan\ntype: doc\n", "documented", "scan", id="kind_default_strength_is_queryable"),
        pytest.param(
            "Sources/paper.md", "id: paper\ntype: source\n", "corroborated", "paper", id="source_kind_default_strength_is_corroborated"
        ),
    ],
)
def test_kind_default_strength_is_queryable(tmp_path: Path, rel: str, frontmatter: str, strength: str, id_: str) -> None:
    _write(tmp_path / rel, frontmatter)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        rows = store.query_nodes(where={"strength": strength}, limit=50)
        assert {n.id for n in rows} == {id_}


def test_authored_strength_overrides_default(tmp_path: Path) -> None:
    _write(tmp_path / "Docs" / "scan.md", "id: scan\ntype: doc\nstrength: corroborated\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert {n.id for n in store.query_nodes(where={"strength": "corroborated"}, limit=50)} == {"scan"}
        assert store.query_nodes(where={"strength": "documented"}, limit=50) == []
