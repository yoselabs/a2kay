"""One declaration of which frontmatter keys are node COLUMNS, and three users of it.

A column key (once ``projection_status``) was spelled out in three places at once — the ``node`` DDL,
``_QUERY_WHERE_FIELDS`` (what ``graph.query(where=…)`` may filter on structurally)
and ``_PROP_SKIP_FIELDS`` (what is NOT re-projected into ``node_prop``) — and the
last one carried an extra member nobody could see the reason for.

The guard that matters is the second test. The set of keys reaching ``node_prop``
is a WIRE contract: ``graph.query(where={"created": …})`` matches because ``created``
is projected as a generic property. If a tidy-up folded ``created`` into a
"system fields" set and stopped projecting it, that query would silently stop
matching — no error, no test, just nothing found. So the exact key set is pinned
against a fixture that carries one of everything.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services.graph_indexer import _PROP_SKIP_FIELDS, index_vault
from a2kay.services.graph_store import _QUERY_WHERE_FIELDS, GraphStore
from a2kay.services.graph_store_schema import NODE_FIELD_COLUMNS
from tests._helpers import statements_field

if TYPE_CHECKING:
    from pathlib import Path

# Exactly the keys the fixture's frontmatter reaches `node_prop` with today.
# Changing this set is a wire change, not a refactor.
#
# `attachments` is absent and belongs absent: it is nested (a list of mappings, each with
# its projection), and `_frontmatter_props` projects only scalars and
# lists of scalars. They are system-managed all the same, which is why "system-managed"
# is the wrong axis to build the skip list on — the axis is "already a node column".
_EXPECTED_PROPS = frozenset({"created", "updated", "status", "tags", "strength"})


def test_both_field_lists_derive_from_the_node_columns() -> None:
    assert _QUERY_WHERE_FIELDS == NODE_FIELD_COLUMNS
    # Computed values must also ignore authored copies; inline items are nested objects,
    # which the projection leaves out anyway, and each item is a node with its own props.
    assert NODE_FIELD_COLUMNS | {"unmatched_speakers", "attachment_sha256"} == _PROP_SKIP_FIELDS


def test_every_declared_column_is_a_real_node_column() -> None:
    with GraphStore.open(":memory:") as store:
        cols = {r[1] for r in store._conn.execute("PRAGMA table_info('node')").fetchall()}
    assert cols >= NODE_FIELD_COLUMNS, NODE_FIELD_COLUMNS - cols


def test_the_keys_reaching_node_prop_are_exactly_these(tmp_path: Path) -> None:
    """The wire contract. `created`/`updated` in particular must keep arriving, or
    `graph.query(where={"created": ...})` stops matching with no error anywhere."""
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
