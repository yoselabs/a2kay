"""GraphStore — DuckDB-backed graph index sidecar.

Per ADR 0006/0012, the graph is *derived*: the vault of `.md` files is the
source of truth, and ``graph.duckdb`` is a rebuildable index. If the file
disappears, ``admin.reindex`` recreates it.

Schema v1 (see openspec/.../graph-index/spec.md):

- ``node(uri TEXT PRIMARY KEY, kind TEXT, id TEXT, title TEXT, path TEXT)``
- ``edge(source_uri TEXT, target_uri TEXT NULL, edge_kind TEXT,
         origin TEXT, source_span TEXT, confidence REAL,
         target_name_text TEXT NULL,
         PRIMARY KEY (source_uri, edge_kind, COALESCE(target_uri, ''), COALESCE(target_name_text, '')))``

``origin`` ∈ {``frontmatter_ref``, ``wikilink``, ``pending``, ``contained_in``}.
``target_uri`` is NULL while ``origin == 'pending'`` and ``target_name_text``
holds the unresolved link text. When ``resolve_pending`` matches, the row is
updated to ``origin='wikilink'`` (or ``frontmatter_ref``) with ``target_uri``
populated.

This module owns the schema, the migration, and the read/write API consumed
by ``GraphIndexer`` and ``ValidationService.set_ref_resolver(graph_store)``.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb

if TYPE_CHECKING:
    from collections.abc import Iterator

SCHEMA_VERSION = 2

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    schema_version INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS node (
    uri          TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,
    id           TEXT NOT NULL,
    title        TEXT,
    path         TEXT,
    content_hash TEXT
);

-- edge keyed by (source, kind, target-or-pending-name) so pending and
-- resolved variants of the same logical edge can coexist briefly during
-- promotion. Duplicates of (source, kind, target) are deduped.
CREATE TABLE IF NOT EXISTS edge (
    source_uri        TEXT NOT NULL,
    target_uri        TEXT,
    edge_kind         TEXT NOT NULL,
    origin            TEXT NOT NULL,
    source_span       TEXT,
    confidence        REAL DEFAULT 1.0,
    target_name_text  TEXT,
    UNIQUE (source_uri, edge_kind, target_uri, target_name_text)
);

CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri);
CREATE INDEX IF NOT EXISTS edge_by_pending ON edge(target_name_text);
"""


@dataclass(frozen=True)
class Node:
    uri: str
    kind: str
    id: str
    title: str | None = None
    path: str | None = None
    content_hash: str | None = None


@dataclass(frozen=True)
class Edge:
    source_uri: str
    target_uri: str | None
    edge_kind: str
    origin: str
    source_span: str | None = None
    confidence: float = 1.0
    target_name_text: str | None = None


class GraphStore:
    """Thin wrapper around a DuckDB file with the schema applied lazily.

    Use ``GraphStore.open(path)`` to obtain a store; pass ``":memory:"`` in
    tests. The store is single-threaded by design (DuckDB connection is not
    thread-safe across processes); the server is async + single-process so
    this is sufficient for v0.1.
    """

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> GraphStore:
        target = ":memory:" if str(path) == ":memory:" else str(Path(path))
        if target != ":memory:":
            Path(target).parent.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(target)
        store = cls(conn)
        store._migrate()
        return store

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> GraphStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- migrations --------------------------------------------------------

    def _migrate(self) -> None:
        self._conn.execute(_SCHEMA_SQL)
        # v1 → v2: add content_hash to pre-existing node tables.
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info('node')").fetchall()}
        if "content_hash" not in cols:
            self._conn.execute("ALTER TABLE node ADD COLUMN content_hash TEXT")
        row = self._conn.execute("SELECT schema_version FROM schema_meta").fetchone()
        if row is None:
            self._conn.execute("INSERT INTO schema_meta (schema_version) VALUES (?)", [SCHEMA_VERSION])
        elif int(row[0]) < SCHEMA_VERSION:
            self._conn.execute("UPDATE schema_meta SET schema_version = ?", [SCHEMA_VERSION])

    @property
    def schema_version(self) -> int:
        row = self._conn.execute("SELECT schema_version FROM schema_meta").fetchone()
        return int(row[0]) if row else 0

    # --- transaction context ----------------------------------------------

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self._conn.execute("BEGIN")
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    # --- nodes -------------------------------------------------------------

    def upsert_node(self, node: Node) -> None:
        self._conn.execute(
            """
            INSERT INTO node (uri, kind, id, title, path, content_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (uri) DO UPDATE SET
                kind = excluded.kind,
                id = excluded.id,
                title = excluded.title,
                path = excluded.path,
                content_hash = excluded.content_hash
            """,
            [node.uri, node.kind, node.id, node.title, node.path, node.content_hash],
        )

    def get_node(self, uri: str) -> Node | None:
        row = self._conn.execute(
            "SELECT uri, kind, id, title, path, content_hash FROM node WHERE uri = ?",
            [uri],
        ).fetchone()
        if row is None:
            return None
        return _row_to_node(row)

    def delete_node(self, uri: str) -> None:
        self._conn.execute("DELETE FROM node WHERE uri = ?", [uri])

    def all_nodes(self) -> list[Node]:
        rows = self._conn.execute("SELECT uri, kind, id, title, path, content_hash FROM node").fetchall()
        return [_row_to_node(r) for r in rows]

    def contains(self, parent_uri: str) -> list[Node]:
        """Nodes nested inside ``parent_uri`` (the inverse of ``contained_in``)."""
        rows = self._conn.execute(
            """
            SELECT n.uri, n.kind, n.id, n.title, n.path, n.content_hash
            FROM edge e JOIN node n ON n.uri = e.source_uri
            WHERE e.target_uri = ? AND e.edge_kind = 'contained_in'
            """,
            [parent_uri],
        ).fetchall()
        return [_row_to_node(r) for r in rows]

    # --- edges -------------------------------------------------------------

    def upsert_edge(self, edge: Edge) -> None:
        self._conn.execute(
            """
            INSERT INTO edge (source_uri, target_uri, edge_kind, origin,
                              source_span, confidence, target_name_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (source_uri, edge_kind, target_uri, target_name_text) DO UPDATE SET
                origin = excluded.origin,
                source_span = excluded.source_span,
                confidence = excluded.confidence
            """,
            [
                edge.source_uri,
                edge.target_uri,
                edge.edge_kind,
                edge.origin,
                edge.source_span,
                edge.confidence,
                edge.target_name_text,
            ],
        )

    def delete_edges_from(self, source_uri: str) -> None:
        """Remove every edge originating from ``source_uri`` — used before
        re-indexing a single entity to drop stale links."""
        self._conn.execute("DELETE FROM edge WHERE source_uri = ?", [source_uri])

    def backlinks(self, target_uri: str) -> list[Edge]:
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_kind, origin,
                   source_span, confidence, target_name_text
            FROM edge
            WHERE target_uri = ?
            """,
            [target_uri],
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def outgoing(self, source_uri: str) -> list[Edge]:
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_kind, origin,
                   source_span, confidence, target_name_text
            FROM edge
            WHERE source_uri = ?
            """,
            [source_uri],
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def broken_refs(self) -> list[Edge]:
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_kind, origin,
                   source_span, confidence, target_name_text
            FROM edge
            WHERE origin = 'pending'
            """,
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    # --- RefResolver protocol (consumed by ValidationService) -------------

    def resolve(self, link_text: str, source_kind: str) -> tuple[str | None, list[tuple[str, float]]]:
        """Resolve ``link_text`` against node ids (exact-id only, per ADR 0006).

        Returns ``(uri, candidates)``. ``candidates`` is non-empty only when
        ambiguity exists — caller MUST NOT auto-resolve in that case (spec).
        Fuzzy `suggested_targets` enrichment lives in graph router
        (Group 11.2 via RapidFuzz); this layer keeps the protocol pure.
        """
        del source_kind  # reserved for kind-scoped resolution in v0.2+
        rows = self._conn.execute(
            "SELECT uri FROM node WHERE id = ? OR title = ?",
            [link_text, link_text],
        ).fetchall()
        uris = [r[0] for r in rows]
        if len(uris) == 1:
            return uris[0], []
        if len(uris) > 1:
            return None, [(u, 1.0) for u in uris]  # ambiguous → caller leaves pending
        return None, []

    def list_pending_for(self, target_name_text: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT source_uri FROM edge WHERE target_uri IS NULL AND target_name_text = ?",
            [target_name_text],
        ).fetchall()
        return [r[0] for r in rows]

    def find_node_under_path(self, rel_path_prefix: str) -> str | None:
        """Return the URI of any node whose ``path`` is under ``rel_path_prefix/`` (best-effort, first match).

        Used by GraphIndexer to resolve ``contained_in`` edges from a child to
        its parent when the child's file_pattern carries a ``{parent_path}``
        capture (e.g., ADRs under a project).
        """
        rows = self._conn.execute(
            "SELECT uri FROM node WHERE path LIKE ? LIMIT 1",
            [f"{rel_path_prefix}/%"],
        ).fetchall()
        return str(rows[0][0]) if rows else None

    def promote_pending(self, source_uri: str, link_text: str, target_uri: str) -> None:
        self._conn.execute(
            """
            UPDATE edge
            SET target_uri = ?,
                target_name_text = NULL,
                origin = CASE WHEN edge_kind = 'frontmatter_ref' THEN 'frontmatter_ref' ELSE 'wikilink' END
            WHERE source_uri = ? AND target_uri IS NULL AND target_name_text = ?
            """,
            [target_uri, source_uri, link_text],
        )


def _row_to_node(row: tuple) -> Node:
    return Node(uri=row[0], kind=row[1], id=row[2], title=row[3], path=row[4], content_hash=row[5] if len(row) > 5 else None)


def _row_to_edge(row: tuple) -> Edge:
    return Edge(
        source_uri=row[0],
        target_uri=row[1],
        edge_kind=row[2],
        origin=row[3],
        source_span=row[4],
        confidence=float(row[5]) if row[5] is not None else 1.0,
        target_name_text=row[6],
    )


__all__ = ["SCHEMA_VERSION", "Edge", "GraphStore", "Node"]
