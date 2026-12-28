from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services.graph.indexer import _PROP_SKIP_FIELDS, index_vault
from a2kay.services.graph.store import _QUERY_WHERE_FIELDS, GraphStore
from a2kay.services.graph.store_schema import NODE_FIELD_COLUMNS
from tests._helpers import statements_field

if TYPE_CHECKING:
    from pathlib import Path

_EXPECTED_PROPS = frozenset({"created", "updated", "status", "tags", "strength"})


def test_both_field_lists_derive_from_the_node_columns() -> None:
    assert _QUERY_WHERE_FIELDS == NODE_FIELD_COLUMNS
    assert NODE_FIELD_COLUMNS | {"unmatched_speakers", "attachment_sha256"} == _PROP_SKIP_FIELDS


def test_every_declared_column_is_a_real_node_column() -> None:
    with GraphStore.open(":memory:") as store:
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
    assert cols >= NODE_FIELD_COLUMNS, NODE_FIELD_COLUMNS - cols


def test_the_keys_reaching_node_prop_are_exactly_these(tmp_path: Path) -> None:
    schemas = {
        "note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf", fields=(statements_field(),))
    }
    note = tmp_path / "Notes" / "n1.md"
    note.parent.mkdir(parents=True)
    note.write_text(
        "---\n"
        "id: n1\n"
        "type: note\n"
        "title: One\n"
        "path: ignored\n"
        "created: '2026-04-27T00:00:00Z'\n"
        "updated: '2026-04-27T00:00:00Z'\n"
        "status: active\n"
        "tags: [a, b]\n"
        "attachments: [{name: scan.pdf, role: source, projection: {status: done, file: scan.pdf.md}}]\n"
        "strength: documented\n"
        "statements:\n"
        "  - content: A claim.\n"
        "---\nbody\n",
        encoding="utf-8",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        keys = set(store.props_for("kay://entity/note/n1"))
    assert keys == _EXPECTED_PROPS, f"added {keys - _EXPECTED_PROPS}, lost {_EXPECTED_PROPS - keys}"
