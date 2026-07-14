"""GraphStore — DuckDB-backed graph index sidecar.

Per ADR 0006/0012, the graph is *derived*: the vault of `.md` files is the
source of truth, and ``graph.duckdb`` is a rebuildable index. If the file
disappears, ``admin.reindex`` recreates it.

Schema v1 (see openspec/.../graph-index/spec.md):

- ``node(uri TEXT PRIMARY KEY, type TEXT, id TEXT, title TEXT, path TEXT)``
- ``node_key(node_uri TEXT, key TEXT)`` — generic resolution-key index (each
  alias + legal_name); keyed by string, not field name, so new identity strings
  never require a schema change (kernel-identity).
- ``edge(source_uri TEXT, target_uri TEXT NULL, edge_type TEXT,
         origin TEXT, source_span TEXT, confidence REAL,
         target_name_text TEXT NULL,
         PRIMARY KEY (source_uri, edge_type, COALESCE(target_uri, ''), COALESCE(target_name_text, '')))``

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
from duckdb_sidecar import connect

from a2kay.core import uri as kay_uri
from a2kay.core.links import canonical_id

if TYPE_CHECKING:
    from collections.abc import Iterator


def _type_id_anchor_uri(link_text: str) -> str | None:
    """Return the ``kay://`` URI for a ``type/id`` anchor, or ``None``.

    ``"research/152"`` → ``"kay://entity/research/152"``. Returns ``None`` when
    ``link_text`` is not a valid ``type/id`` shape (no slash, an uppercase/invalid
    type, or an id containing a slash), so bare ids and slash-bearing titles never
    get misread as anchors — the ``kay://`` grammar (lowercase type, slash-free id)
    does the validating. The id part is canonicalized, so ``research/0152`` and
    ``research/152`` both bind to the same node (numeric ids are padding-insensitive).
    """
    if "/" not in link_text:
        return None
    type_, _, id_ = link_text.partition("/")
    try:
        return str(kay_uri.build(type_, canonical_id(id_)))
    except kay_uri.URIError:
        return None


SCHEMA_VERSION = 9

#: Structural node columns a ``query`` ``where`` filter targets directly on the column
#: (lean-mcp-surface D-1). ``content_hash``/``uri`` are deliberately excluded — ``uri``
#: is served by ``read`` and ``content_hash`` is not a useful filter. ``projection_status``
#: (attachment-projection D-2) is here so the ``pending`` queue is enumerable via
#: ``graph.query(where={projection_status: "pending"})``. Each key is also the physical
#: node column name. Any ``where`` key NOT in this set filters generically via
#: ``node_prop`` (generic-node-properties D4) — new ontology fields never extend this set.
_QUERY_WHERE_FIELDS: frozenset[str] = frozenset({"type", "id", "title", "path", "projection_status"})

#: Depth bound for the transitive ``contained_in`` descent (graph-index D-D): real
#: containment is shallow (project → stage → register → item = 3); this is a safety
#: cap against a pathological/cyclic edge set, not a real limit.
_MAX_CONTAINMENT_DEPTH = 8

#: Stands in for "no limit" in :meth:`GraphStore.contains`, which has no pagination
#: contract of its own but delegates to :meth:`GraphStore.query_nodes`.
_UNBOUNDED_LIMIT = 1_000_000

# Recursive CTE: every descendant uri of ``?`` (the parent), bounded by ``?`` (the
# depth cap). Shared by ``contains`` and ``query_nodes``'s parent join (graph-index D-D).
_DESCENDANTS_CTE = """
WITH RECURSIVE descendants(uri, depth) AS (
    SELECT source_uri, 1
    FROM edge
    WHERE target_uri = ? AND edge_type = 'contained_in'
    UNION ALL
    SELECT e.source_uri, d.depth + 1
    FROM edge e JOIN descendants d ON e.target_uri = d.uri
    WHERE e.edge_type = 'contained_in' AND d.depth < ?
)
"""

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    schema_version INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS node (
    uri               TEXT PRIMARY KEY,
    type              TEXT NOT NULL,
    id                TEXT NOT NULL,
    title             TEXT,
    path              TEXT,
    content_hash      TEXT,
    projection_status TEXT,
    derived_from      TEXT
);

-- Resolution keys (kernel-identity): one row per non-structural string that
-- resolves to a node — each alias and the legal_name. NOT a per-field column:
-- the field's canonical home is the entity frontmatter; this is only the
-- equality index that link resolution consults. Rebuilt with its node on every
-- upsert. Generic (key, not field-named) by design — new identity strings never
-- require a schema change.
CREATE TABLE IF NOT EXISTS node_key (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    UNIQUE (node_uri, key)
);
CREATE INDEX IF NOT EXISTS node_key_by_key ON node_key(key);

-- Generic node properties (generic-node-properties): one row per scalar frontmatter
-- field (and one per element of a list field) that is NOT a structural column. Keyed
-- by (key, value) so ``query where`` filters any ontology field without a schema
-- change — the same generalization node_key gave resolution. Rebuilt with its node on
-- every upsert; both key and value bind as parameters on the query path.
CREATE TABLE IF NOT EXISTS node_prop (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    value    TEXT NOT NULL,
    UNIQUE (node_uri, key, value)
);
CREATE INDEX IF NOT EXISTS node_prop_by_kv ON node_prop(key, value);

-- edge keyed by (source, type, target-or-pending-name) so pending and
-- resolved variants of the same logical edge can coexist briefly during
-- promotion. Duplicates of (source, type, target) are deduped.
CREATE TABLE IF NOT EXISTS edge (
    source_uri        TEXT NOT NULL,
    target_uri        TEXT,
    edge_type         TEXT NOT NULL,
    origin            TEXT NOT NULL,
    source_span       TEXT,
    confidence        REAL DEFAULT 1.0,
    target_name_text  TEXT,
    UNIQUE (source_uri, edge_type, target_uri, target_name_text)
);

CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri);
CREATE INDEX IF NOT EXISTS edge_by_pending ON edge(target_name_text);
"""


@dataclass(frozen=True)
class Node:
    uri: str
    type: str
    id: str
    title: str | None = None
    path: str | None = None
    content_hash: str | None = None
    # Projection queue state (attachment-projection D-2), derived by the indexer
    # from the entity's frontmatter ``projection_status``. ``None`` for entities of
    # a non-projecting kind (the common case).
    projection_status: str | None = None
    # Identity resolution inputs (kernel-identity), derived by the indexer from
    # frontmatter. ``legal_name`` is the single official name; ``aliases`` are the
    # alternate strings. They are NOT node columns — ``upsert_node`` folds them into
    # the generic ``node_key`` resolution index so they resolve alongside id/title;
    # their canonical home stays the entity frontmatter. Not round-tripped on read.
    legal_name: str | None = None
    aliases: tuple[str, ...] = ()
    # Owner URI for a *derived* node (reify-statements D3) — the subject entity a
    # fileless statement node was projected from. ``None`` for ordinary file-backed
    # nodes. Persisted as a column (unlike aliases) so a subject's derived nodes are
    # deletable in one indexed sweep on re-index, and so derived nodes can be excluded
    # from link resolution.
    derived_from: str | None = None
    # Generic queryable properties (generic-node-properties), derived by the indexer
    # from the entity's scalar/list frontmatter fields (structural fields excluded).
    # A ``(key, value)`` pair per scalar; a list field is pre-expanded to one pair per
    # element. Folded into ``node_prop`` on upsert like ``aliases`` into ``node_key``;
    # NOT round-tripped on read.
    props: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Edge:
    source_uri: str
    target_uri: str | None
    edge_type: str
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
        store = cls(connect(path))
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
        # v5 → v6 (attachment-projection D-2): add the nullable projection_status
        # column in place. Guarded ADD COLUMN, mirroring the content_hash guard —
        # existing rows get NULL (not projecting) and the graph is rebuildable, so
        # no full re-scan is needed. The column is the durable projection queue.
        if "projection_status" not in cols:
            self._conn.execute("ALTER TABLE node ADD COLUMN projection_status TEXT")
        # v6 → v7 (kernel-identity): the node_key resolution index is created by
        # _SCHEMA_SQL (IF NOT EXISTS). It is rebuildable from files, so existing
        # vaults populate it on the next reindex — no in-place data migration.
        # v2 → v5: the node classifier column has had three spellings across
        # history — ``kind`` (pre-okf), the okf-type-rename spelling, and now
        # ``type`` (type-identifier-convention). Both historical guards land the
        # column directly on ``type`` so any already-indexed rows survive without a
        # full re-scan. The node table has no secondary index on this column, so
        # (unlike the edge rename below) no index drop/recreate is needed.
        if "kind" in cols and "type" not in cols:
            self._conn.execute("ALTER TABLE node RENAME COLUMN kind TO type")
        if "entity_type" in cols and "type" not in cols:
            self._conn.execute("ALTER TABLE node RENAME COLUMN entity_type TO type")
        # v3 → v4 (okf-type-rename): the edge classifier column ``edge_kind`` →
        # ``edge_type``. Guarded in-place RENAME, mirroring the node rename above:
        # preserves any already-indexed edge rows without a full re-scan. DuckDB
        # refuses to rename a column while secondary indexes exist on the table, so
        # the two edge indexes are dropped first and re-created (IF NOT EXISTS,
        # identical to ``_SCHEMA_SQL``) after the rename.
        edge_cols = {r[1] for r in self._conn.execute("PRAGMA table_info('edge')").fetchall()}
        if "edge_kind" in edge_cols and "edge_type" not in edge_cols:
            self._conn.execute("DROP INDEX IF EXISTS edge_by_target")
            self._conn.execute("DROP INDEX IF EXISTS edge_by_pending")
            self._conn.execute("ALTER TABLE edge RENAME COLUMN edge_kind TO edge_type")
            self._conn.execute("CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS edge_by_pending ON edge(target_name_text)")
        # v7 → v8 (reify-statements D3): add the nullable derived_from column — the
        # owner URI a derived (fileless statement) node was projected from; NULL for
        # file-backed nodes. Guarded ADD COLUMN mirrors the content_hash/projection_status
        # precedent; rebuildable, so no re-scan. Done AFTER the node column RENAMEs above:
        # DuckDB refuses to rename a column while any index exists on the table, so the
        # derived_from index must be created only once those renames are complete.
        if "derived_from" not in cols:
            self._conn.execute("ALTER TABLE node ADD COLUMN derived_from TEXT")
        self._conn.execute("CREATE INDEX IF NOT EXISTS node_by_derived_from ON node(derived_from)")
        # NB: deliberately NO secondary index on node(id)/node(title). Investigated
        # 2026-07-11 as a fix for reindex CPU: DuckDB's optimizer seq-scans a
        # few-thousand-row table regardless (it won't use them at this scale), AND an
        # ART index on node(title) — which for reified statement nodes holds the full
        # statement text — trips the "Failed to delete all rows from index" fatal under
        # the upsert DELETE+INSERT churn. The real fix for the O(n^2) reindex was making
        # per-write / boot / reconcile all use index_vault(changed_only=True); indexing
        # was both useless and unsafe here.
        # v8 → v9 (generic-node-properties): the node_prop table is created by _SCHEMA_SQL
        # (IF NOT EXISTS). It is rebuildable from files, so an existing index gains the
        # empty table and repopulates on the next reindex — no in-place data migration,
        # mirroring node_key's introduction. Only the version bump records it.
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
            INSERT INTO node (uri, type, id, title, path, content_hash, projection_status, derived_from)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (uri) DO UPDATE SET
                type = excluded.type,
                id = excluded.id,
                title = excluded.title,
                path = excluded.path,
                content_hash = excluded.content_hash,
                projection_status = excluded.projection_status,
                derived_from = excluded.derived_from
            """,
            [node.uri, node.type, node.id, node.title, node.path, node.content_hash, node.projection_status, node.derived_from],
        )
        # Rebuild this node's resolution keys (replace-all keeps the index in lockstep
        # with the frontmatter on every reindex). aliases + legal_name are equal
        # citizens here — both resolve; their canonical home stays the frontmatter.
        self._conn.execute("DELETE FROM node_key WHERE node_uri = ?", [node.uri])
        keys = [*node.aliases, *([node.legal_name] if node.legal_name else [])]
        for key in dict.fromkeys(k for k in keys if k):  # dedupe, drop empties
            self._conn.execute("INSERT INTO node_key (node_uri, key) VALUES (?, ?)", [node.uri, key])
        # Rebuild this node's generic properties (generic-node-properties), same replace-all
        # lifecycle as node_key so filtering stays in lockstep with the frontmatter.
        self._conn.execute("DELETE FROM node_prop WHERE node_uri = ?", [node.uri])
        for key, value in dict.fromkeys(node.props):  # dedupe exact (key, value) pairs
            self._conn.execute("INSERT INTO node_prop (node_uri, key, value) VALUES (?, ?, ?)", [node.uri, key, value])

    def set_prop(self, node_uri: str, key: str, value: str) -> None:
        """Set a single generic property (generic-node-properties D5).

        Replaces the node's rows for ``key`` with one ``(key, value)`` — the write path
        for a derived value that is not an authored frontmatter field (e.g. a computed
        ``basis``), callable after the initial upsert.
        """
        self._conn.execute("DELETE FROM node_prop WHERE node_uri = ? AND key = ?", [node_uri, key])
        self._conn.execute("INSERT INTO node_prop (node_uri, key, value) VALUES (?, ?, ?)", [node_uri, key, value])

    def props_for(self, uri: str) -> list[tuple[str, str]]:
        """The ``(key, value)`` properties indexed for ``uri`` (for tests/introspection)."""
        rows = self._conn.execute("SELECT key, value FROM node_prop WHERE node_uri = ? ORDER BY key, value", [uri]).fetchall()
        return [(r[0], r[1]) for r in rows]

    def resolution_keys_for(self, uri: str) -> list[str]:
        """The resolution keys indexed for ``uri`` (kernel-identity), for tests/introspection."""
        rows = self._conn.execute("SELECT key FROM node_key WHERE node_uri = ? ORDER BY key", [uri]).fetchall()
        return [r[0] for r in rows]

    def get_node(self, uri: str) -> Node | None:
        row = self._conn.execute(
            "SELECT uri, type, id, title, path, content_hash, projection_status, derived_from FROM node WHERE uri = ?",
            [uri],
        ).fetchone()
        if row is None:
            return None
        return _row_to_node(row)

    def delete_node(self, uri: str) -> None:
        self._conn.execute("DELETE FROM node WHERE uri = ?", [uri])
        self._conn.execute("DELETE FROM node_key WHERE node_uri = ?", [uri])
        self._conn.execute("DELETE FROM node_prop WHERE node_uri = ?", [uri])

    def delete_derived_from(self, subject_uri: str) -> None:
        """Drop every node derived from ``subject_uri`` and those nodes' outgoing edges.

        Owner-scoped cleanup (reify-statements D3): a subject's reified statement nodes
        are re-projected from its frontmatter each index, so before re-deriving we sweep
        the prior projection — the derived nodes AND the edges that originate at them
        (``about``/``supported_by``), which the subject-scoped ``delete_edges_from`` cannot
        reach. This keeps an edited or removed statement from leaving an orphan node or
        edge on a live index (the full-rebuild path is already clean).
        """
        self._conn.execute(
            "DELETE FROM edge WHERE source_uri IN (SELECT uri FROM node WHERE derived_from = ?)",
            [subject_uri],
        )
        self._conn.execute("DELETE FROM node_key WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._conn.execute("DELETE FROM node_prop WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._conn.execute("DELETE FROM node WHERE derived_from = ?", [subject_uri])

    def all_nodes(self) -> list[Node]:
        rows = self._conn.execute(
            "SELECT uri, type, id, title, path, content_hash, projection_status, derived_from FROM node",
        ).fetchall()
        return [_row_to_node(r) for r in rows]

    def pending(self) -> list[str]:
        """The uris of every entity currently ``projection_status = 'pending'``.

        The projection queue (attachment-projection D-4): the scheduled backstop
        enumerates stuck-pending entities from here. Ordered by uri for a stable
        sweep. ``pending`` is a query — running is in-memory, only pending→done/
        failed persists — so this re-derives cheaply from the index each call.
        """
        rows = self._conn.execute(
            "SELECT uri FROM node WHERE projection_status = 'pending' ORDER BY uri",
        ).fetchall()
        return [r[0] for r in rows]

    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]:
        """Nodes nested inside ``parent_uri`` (the inverse of ``contained_in``).

        Defaults to a transitive rollup (graph-index D-D): a top container reaches
        grandchildren through nested containers. Pass ``transitive=False`` for direct
        children only (e.g. cardinality-per-parent enforcement, which must never count
        a same-typed grandchild against this parent). Delegates to :meth:`query_nodes`
        (no SQL duplication); ``_UNBOUNDED_LIMIT`` stands in for "no limit".
        """
        return self.query_nodes(parent_uri=parent_uri, transitive=transitive, limit=_UNBOUNDED_LIMIT, offset=0)

    def query_nodes(
        self,
        *,
        type_: str | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        limit: int,
        offset: int,
        transitive: bool = True,
    ) -> list[Node]:
        """Structured node query folding ``list_``/``contains``/``backlinks``/``outgoing``.

        Compiles to PARAMETERIZED DuckDB — every value binds as a ``?`` placeholder.
        A structural ``where`` key (:data:`_QUERY_WHERE_FIELDS`) filters on its physical
        node column (the whitelisted name is safe to inline; the value binds). Any other
        key filters generically via ``node_prop`` (generic-node-properties D4), with BOTH
        the key and the value bound as parameters — no identifier is interpolated on that
        path, and an unknown key simply matches the nodes that carry that property (none,
        when no node does). All filters combine with logical ``AND``. The join shapes
        mirror :meth:`contains` (parent), :meth:`backlinks` (backlinks_of), and
        :meth:`outgoing` (outgoing_of).

        ``parent_uri`` defaults to the same transitive rollup as :meth:`contains` (D-D);
        pass ``transitive=False`` for direct children only. Ignored without ``parent_uri``.
        """
        select = "SELECT n.uri, n.type, n.id, n.title, n.path, n.content_hash, n.projection_status, n.derived_from FROM node n"
        cte = ""
        joins: list[str] = []
        clauses: list[str] = []
        cte_params: list[str | int] = []
        params: list[str] = []

        # Exactly one of parent/backlinks_of/outgoing_of drives a JOIN (mutually
        # exclusive edge shapes; first-set wins deterministically).
        if parent_uri is not None and transitive:
            cte = _DESCENDANTS_CTE
            cte_params = [parent_uri, _MAX_CONTAINMENT_DEPTH]
            joins.append("JOIN (SELECT DISTINCT uri FROM descendants) desc_t ON n.uri = desc_t.uri")
        elif parent_uri is not None:
            joins.append("JOIN edge e ON n.uri = e.source_uri")
            clauses.append("e.target_uri = ? AND e.edge_type = 'contained_in'")
            params.append(parent_uri)
        elif backlinks_of is not None:
            joins.append("JOIN edge e ON n.uri = e.source_uri")
            clauses.append("e.target_uri = ?")
            params.append(backlinks_of)
        elif outgoing_of is not None:
            joins.append("JOIN edge e ON n.uri = e.target_uri")
            clauses.append("e.source_uri = ?")
            params.append(outgoing_of)

        if type_ is not None:
            clauses.append("n.type = ?")
            params.append(type_)
        for field_name, value in (where or {}).items():
            if field_name in _QUERY_WHERE_FIELDS:
                # A structural key: the whitelisted name is a physical column, safe to
                # inline; the value still binds as a parameter.
                clauses.append(f"n.{field_name} = ?")
                params.append(value)
            else:
                # A generic ontology property: filter via node_prop with BOTH key and
                # value bound — no identifier is interpolated (generic-node-properties D4).
                clauses.append("EXISTS (SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND p.key = ? AND p.value = ?)")
                params.append(field_name)
                params.append(value)

        sql = cte + select
        if joins:
            sql += " " + " ".join(joins)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY n.uri LIMIT ? OFFSET ?"
        rows = self._conn.execute(sql, [*cte_params, *params, limit, offset]).fetchall()
        return [_row_to_node(r) for r in rows]

    # --- edges -------------------------------------------------------------

    def upsert_edge(self, edge: Edge) -> None:
        self._conn.execute(
            """
            INSERT INTO edge (source_uri, target_uri, edge_type, origin,
                              source_span, confidence, target_name_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (source_uri, edge_type, target_uri, target_name_text) DO UPDATE SET
                origin = excluded.origin,
                source_span = excluded.source_span,
                confidence = excluded.confidence
            """,
            [
                edge.source_uri,
                edge.target_uri,
                edge.edge_type,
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
            SELECT source_uri, target_uri, edge_type, origin,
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
            SELECT source_uri, target_uri, edge_type, origin,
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
            SELECT source_uri, target_uri, edge_type, origin,
                   source_span, confidence, target_name_text
            FROM edge
            WHERE origin = 'pending'
            """,
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    # --- RefResolver protocol (consumed by ValidationService) -------------

    def resolve(self, link_text: str, source_type: str) -> tuple[str | None, list[tuple[str, float]]]:
        """Resolve ``link_text`` to a node URI.

        Two forms (ADR 0030):

        1. **Canonical ``type/id`` anchor** — when ``link_text`` parses as a valid
           ``type/id`` (the tail of a ``kay://entity/{type}/{id}`` URI), bind
           directly to that node when it exists. This is unambiguous by
           construction even when a bare id collides across types (project 152 vs
           research 152). A ``type/id``-shaped ref whose node does not exist falls
           through to the bare match (so an unregistered-type prefix behaves like a
           plain ref).
        2. **Bare ``id``/``title``** — the id match is on the canonical numeric
           form (so ``[[085]]`` binds a node whose id is ``85``); the title match
           stays literal. Resolves only when exactly one node matches. More than
           one → ambiguous → caller leaves it pending (never auto-bound, per ADR 0006).

        Returns ``(uri, candidates)``; ``candidates`` is non-empty only on ambiguity.
        """
        del source_type  # reserved for type-scoped resolution in v0.2+
        anchor_uri = _type_id_anchor_uri(link_text)
        if anchor_uri is not None:
            row = self._conn.execute("SELECT uri FROM node WHERE uri = ?", [anchor_uri]).fetchone()
            if row is not None:
                return row[0], []
            # Valid-shaped anchor with no such node: fall through to the bare match
            # (covers an unregistered-type prefix that is really a plain ref/title).
        # Resolution keys (kernel-identity): id (canonical numeric form), title, and
        # any node_key (each alias + legal_name). A node matched by more than one key
        # still counts once (UNION dedupes); more than one distinct node → ambiguous.
        # Derived nodes (reify-statements D4) are excluded: a statement node whose title
        # is its content must never satisfy a [[wikilink]] — it is a target of authored
        # edges, never a resolution destination.
        rows = self._conn.execute(
            """
            SELECT uri FROM node WHERE derived_from IS NULL AND (id = ? OR title = ?)
            UNION
            SELECT node_uri FROM node_key WHERE key = ?
            """,
            [canonical_id(link_text), link_text, link_text],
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
                origin = CASE WHEN edge_type = 'frontmatter_ref' THEN 'frontmatter_ref' ELSE 'wikilink' END
            WHERE source_uri = ? AND target_uri IS NULL AND target_name_text = ?
            """,
            [target_uri, source_uri, link_text],
        )


def _row_to_node(row: tuple) -> Node:
    return Node(
        uri=row[0],
        type=row[1],
        id=row[2],
        title=row[3],
        path=row[4],
        content_hash=row[5] if len(row) > 5 else None,
        projection_status=row[6] if len(row) > 6 else None,
        derived_from=row[7] if len(row) > 7 else None,
    )


def _row_to_edge(row: tuple) -> Edge:
    return Edge(
        source_uri=row[0],
        target_uri=row[1],
        edge_type=row[2],
        origin=row[3],
        source_span=row[4],
        confidence=float(row[5]) if row[5] is not None else 1.0,
        target_name_text=row[6],
    )


__all__ = ["SCHEMA_VERSION", "Edge", "GraphStore", "Node"]
