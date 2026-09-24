"""A body link is a mention; a declared relation keeps its relation name.

`wikilink` used to be both an `edge_type` (this edge came from the body) and an
`origin`/`authored` value (this reference was SPELLED as `[[...]]`). Those are
different facts — a frontmatter `about` authored as `[[project/136]]` is a
declared relation that happens to be written as a link — so the word meant two
things at once. `edge_type` now names the kind of claim and only that.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph_store import Edge, GraphStore
from a2kay.services.graph_store_schema import migrate
from tests._helpers import one_row
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

_NOTE = "---\ntype: note\ntitle: N\n---\n"


def _note(v: Vault, body: str) -> None:
    v.write("Notes/n1.md", _NOTE + body)
    v.reindex()


def _edges(v: Vault) -> list[tuple[str, str, str]]:
    rows = v.graph._conn.execute(
        "SELECT edge_type, origin, authored FROM edge WHERE source_uri LIKE '%note/n1' ORDER BY edge_type",
    ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def test_a_resolved_body_link_is_a_bound_mention(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    v.write("Notes/n2.md", "---\ntype: note\ntitle: Target\n---\n")
    _note(v, "See [[n2]].\n")
    assert ("mention", "wikilink", "wikilink") in _edges(v)


def test_an_unresolved_body_link_is_a_pending_mention(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    _note(v, "See [[nobody-here]].\n")
    assert ("mention", "pending", "wikilink") in _edges(v)


def test_nothing_is_stored_with_the_wikilink_edge_type(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    _note(v, "See [[nobody-here]] and [[also-gone]].\n")
    count = one_row(v.graph._conn, "SELECT count(*) FROM edge WHERE edge_type = 'wikilink'")
    assert count[0] == 0


def test_the_migration_rewrites_a_legacy_row_and_is_idempotent(tmp_path: Path) -> None:
    store = GraphStore.open(tmp_path / "g.duckdb")
    store.upsert_edge(Edge(source_uri="kay://entity/note/n1", target_uri="kay://entity/note/n2", edge_type="mention", origin="wikilink"))
    store._conn.execute("UPDATE edge SET edge_type = 'wikilink'")
    migrate(store._conn)
    assert store._conn.execute("SELECT edge_type FROM edge").fetchall() == [("mention",)]
    migrate(store._conn)
    assert store._conn.execute("SELECT edge_type FROM edge").fetchall() == [("mention",)]
    store.close()


def test_the_migration_rebuilds_rather_than_updating_in_place(tmp_path: Path) -> None:
    """The v12 rewrite must not UPDATE `edge_type`.

    `edge_type` belongs to edge's UNIQUE constraint, which DuckDB backs with an ART
    index, so an UPDATE deletes and reinserts every touched index entry. On a real
    vault whose index had accumulated churn that raised a FATAL — which poisons the
    connection rather than raising something a caller can handle. This asserts the
    whole table survives the rewrite: same row count, same non-mention types.
    """
    store = GraphStore.open(tmp_path / "g.duckdb")
    target = "kay://entity/note/t"
    for n in range(40):
        src = f"kay://entity/note/n{n}"
        store.upsert_edge(Edge(source_uri=src, target_uri=target, edge_type="mention", origin="wikilink"))
        store.upsert_edge(Edge(source_uri=src, target_uri=target, edge_type="about", origin="frontmatter_ref"))
    store._conn.execute("UPDATE edge SET edge_type = 'wikilink' WHERE edge_type = 'mention'")
    migrate(store._conn)
    rows = dict(store._conn.execute("SELECT edge_type, count(*) FROM edge GROUP BY 1").fetchall())
    assert rows == {"mention": 40, "about": 40}  # every row survives; only the label moved
    constraints = store._conn.execute(
        "SELECT constraint_text FROM duckdb_constraints() WHERE table_name = 'edge'",
    ).fetchall()
    # The rebuild recreates the table from _EDGE_DDL, so its constraint comes back too.
    assert ("UNIQUE(source_uri, edge_type, target_uri, target_name_text)",) in constraints
    store.close()
