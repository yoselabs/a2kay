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
         target_name_text TEXT NULL, authored TEXT NULL,
         UNIQUE (source_uri, edge_type, target_uri, target_name_text))``

An edge's IDENTITY is those four columns with an absent target counted as equal to
another absent target, and :meth:`GraphStore.upsert_edge` is what enforces it. The
table's ``UNIQUE`` does not: SQL counts NULLs as distinct, so it catches only a row
that carries BOTH a ``target_uri`` and a ``target_name_text`` — a resolved-from-
pending edge. This docstring used to describe a ``COALESCE``d primary key, which is
the right identity and was never what the DDL said; the rule now lives in the one
method every writer goes through.

``origin`` ∈ {``frontmatter_ref``, ``wikilink``, ``pending``, ``contained_in``, ``derived``}
— how a reference was SPELLED. ``edge_type`` is the orthogonal axis, naming the
KIND of claim: a declared relation's name, a structural relation, or ``mention``
for a body link. ``wikilink`` is never an ``edge_type`` (schema v12).
``target_uri`` is NULL while ``origin == 'pending'`` and ``target_name_text``
holds the unresolved link text. When ``resolve_pending`` matches, the row is
updated to ``origin='wikilink'`` (or ``frontmatter_ref``) with ``target_uri``
populated. ``authored`` (generic-edge-extraction D-C) ∈ {``wikilink``, ``ref``,
``NULL``} records whether the source text was an explicit ``[[wikilink]]`` or a
bare declared-relation value; :meth:`GraphStore.broken_refs` reports only
``origin='pending' AND authored='wikilink'`` rows.

This module owns the schema, the migration, and the read/write API consumed
by ``GraphIndexer`` and ``ValidationService.set_ref_resolver(graph_store)``.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

from duckdb_sidecar import connect

from a2kay.core import uri as kay_uri
from a2kay.core.uri import canonical_id
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.graph_store_schema import NODE_FIELD_COLUMNS, SCHEMA_VERSION
from a2kay.services.graph_store_schema import migrate as _apply_schema

if TYPE_CHECKING:
    from collections.abc import Collection, Generator, Iterable, Mapping, Sequence
    from pathlib import Path

    import duckdb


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


#: Structural node columns a ``query`` ``where`` filter targets directly on the column
#: (lean-mcp-surface D-1). ``content_hash``/``uri`` are deliberately excluded — ``uri``
#: is served by ``read`` and ``content_hash`` is not a useful filter. ``projection_status``
#: (attachment-projection D-2) is here so the ``pending`` queue is enumerable via
#: ``graph.query(where={projection_status: "pending"})``. Each key is also the physical
#: node column name. Any ``where`` key NOT in this set filters generically via
#: ``node_prop`` (generic-node-properties D4) — new ontology fields never extend this set.
_QUERY_WHERE_FIELDS: frozenset[str] = NODE_FIELD_COLUMNS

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
    # What the FILE declared, beside the resolved ``id``/``type`` above. The path is
    # authoritative for both (ADR 0032, okf-type-rename), so a disagreement is a
    # ``validate_vault`` finding — and finding it used to mean re-opening every indexed
    # file to recover a value extraction had already parsed. ``None`` means the file
    # declared none, which is not a mismatch.
    declared_id: str | None = None
    declared_type: str | None = None


#: The ``node`` table's columns, in table order, named exactly as :class:`Node`'s fields.
#: One list, because every SELECT and the upsert derive their SQL from it: it used to be
#: written out at five call sites, which is four places a new column can reach the table
#: and never the model. ``Node``'s remaining fields (``legal_name``, ``aliases``,
#: ``props``) are deliberately absent — they fold into ``node_key``/``node_prop`` rather
#: than becoming columns, and are not round-tripped on read.
_NODE_COLUMN_NAMES: tuple[str, ...] = (
    "uri",
    "type",
    "id",
    "title",
    "path",
    "content_hash",
    "projection_status",
    "derived_from",
    "declared_id",
    "declared_type",
)
_NODE_COLUMNS = ", ".join(_NODE_COLUMN_NAMES)
_NODE_COLUMNS_N = ", ".join(f"n.{c}" for c in _NODE_COLUMN_NAMES)


@dataclass(frozen=True)
class Edge:
    source_uri: str
    target_uri: str | None
    edge_type: str
    origin: str
    source_span: str | None = None
    confidence: float = 1.0
    target_name_text: str | None = None
    # Authorship marker (generic-edge-extraction D-C): ``'wikilink'`` when the source
    # text was an explicit ``[[wikilink]]``, ``'ref'`` when it was a bare declared-
    # relation value. ``None`` for edges predating the marker (pre-migration rows) or
    # constructed without it. Only ``authored='wikilink'`` pending edges are reported
    # by :meth:`GraphStore.broken_refs`.
    authored: str | None = None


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

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- migrations --------------------------------------------------------

    def _migrate(self) -> None:
        """Apply the DDL + in-place migration ladder (``graph_store_schema.migrate``,
        split out for AK014 500-SLOC) to this connection."""
        _apply_schema(self._conn)

    @property
    def schema_version(self) -> int:
        row = self._conn.execute("SELECT schema_version FROM schema_meta").fetchone()
        return int(row[0]) if row else 0

    # --- transaction context ----------------------------------------------

    @contextmanager
    def transaction(self) -> Generator[None]:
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
            f"""
            INSERT INTO node ({_NODE_COLUMNS})
            VALUES ({", ".join("?" * len(_NODE_COLUMN_NAMES))})
            ON CONFLICT (uri) DO UPDATE SET
                {", ".join(f"{c} = excluded.{c}" for c in _NODE_COLUMN_NAMES if c != "uri")}
            """,  # noqa: S608 — every interpolated name is from _NODE_COLUMN_NAMES; values bind
            [getattr(node, c) for c in _NODE_COLUMN_NAMES],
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
            f"SELECT {_NODE_COLUMNS} FROM node WHERE uri = ?",  # noqa: S608 — a fixed column list, no caller input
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

    @property
    def proposals(self) -> EvidenceProposalStore:
        """Evidence-verification substrate over this connection (evidence-verification D1).

        Open statements + the ``evidence_proposal`` queue. A separate module because
        this module is already over the AK014 SLOC budget and that table, uniquely, is
        not derived — reindex must never sweep it.
        """
        return EvidenceProposalStore(self._conn)

    def all_nodes(self) -> list[Node]:
        rows = self._conn.execute(
            f"SELECT {_NODE_COLUMNS} FROM node",  # noqa: S608 — a fixed column list, no caller input
        ).fetchall()
        return [_row_to_node(r) for r in rows]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]:
        """The nodes whose ``path`` is one of ``rels`` (vault-relative), in no order.

        A lookup rather than a scan: pruning a deleted file used to mean walking
        :meth:`all_nodes` and filtering in Python, which every delete on the write
        path would pay in full.
        """
        if not rels:
            return []
        placeholders = ", ".join("?" for _ in rels)
        rows = self._conn.execute(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE path IN ({placeholders})",  # noqa: S608 — placeholders only, values are bound
            list(rels),
        ).fetchall()
        return [_row_to_node(r) for r in rows]

    def max_numeric_id(self, type_: str) -> int:
        """The largest numeric ``id`` among this type's nodes, or ``0`` when there is none.

        What id-minting asks. The vault walk it replaces read and frontmatter-parsed every
        ``.md`` in the vault on every create, to compute one number the index already holds.

        Non-numeric ids (``morgan``, ``P095``) are not candidates and ``TRY_CAST`` drops
        them to NULL rather than raising — ids are canonical here (ADR 0032), so a padded
        ``085`` is stored as ``85`` and no padding survives to confuse the maximum.
        """
        row = self._conn.execute(
            "SELECT MAX(TRY_CAST(id AS BIGINT)) FROM node WHERE type = ?",
            [type_],
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else 0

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
        return self.query_nodes(parent_uri=parent_uri, transitive=transitive, limit=_UNBOUNDED_LIMIT)

    def query_nodes(
        self,
        *,
        type_: str | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        limit: int,
        after_uri: str | None = None,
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

        Pagination is KEYSET, not offset: ``after_uri`` resumes after the last uri the
        previous page returned, which the ``ORDER BY`` makes total. An offset shifts under
        any concurrent write — a row inserted before the window makes the next page repeat
        one row and drop another — and this store is written by the verbs, the jobs and the
        fs-watcher while a reader pages through it.
        """
        select = f"SELECT {_NODE_COLUMNS_N} FROM node n"  # noqa: S608 — a fixed column list, no caller input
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

        if after_uri is not None:
            clauses.append("n.uri > ?")
            params.append(after_uri)

        sql = cte + select
        if joins:
            sql += " " + " ".join(joins)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY n.uri LIMIT ?"
        rows = self._conn.execute(sql, [*cte_params, *params, limit]).fetchall()
        return [_row_to_node(r) for r in rows]

    # --- edges -------------------------------------------------------------

    def upsert_edge(self, edge: Edge) -> None:
        """Insert ``edge``, or refresh the row that already carries its identity.

        Identity is ``(source_uri, edge_type, target_uri, target_name_text)`` with an
        absent target counted as EQUAL to another absent target. That is the whole
        reason this is an explicit update-then-insert rather than ``ON CONFLICT``: SQL
        counts NULLs as distinct in a UNIQUE constraint, so an ``ON CONFLICT`` naming
        those four columns never fired for a bound edge (``target_name_text`` NULL) or
        a pending one (``target_uri`` NULL) — only for a row that had been resolved and
        so carried both. Calling this twice with the same edge inserted two rows.

        It was never a live bug because ``graph_indexer.index_vault`` deletes a node's
        edges before re-emitting them, so idempotency came from the DELETE. Any caller
        that upserts without deleting first — which is where the indexer is going —
        would have silently duplicated.

        The obvious fix is not available: DuckDB enforces a ``UNIQUE`` index over
        ``COALESCE`` expressions but cannot infer ``ON CONFLICT`` from one ("Non-column
        index element not supported yet"), and widening the real constraint means
        rebuilding this table, which the v12 experience says its ART index will not
        take. Writes are serialized on one connection (ADR 0029), so update-then-insert
        has no race to lose.
        """
        mutable = [edge.origin, edge.source_span, edge.confidence, edge.authored]
        identity = [edge.source_uri, edge.edge_type, edge.target_uri, edge.target_name_text]
        updated = self._conn.execute(
            """
            UPDATE edge SET origin = ?, source_span = ?, confidence = ?, authored = ?
            WHERE source_uri = ? AND edge_type = ?
              AND COALESCE(target_uri, '') = COALESCE(?, '')
              AND COALESCE(target_name_text, '') = COALESCE(?, '')
            """,
            [*mutable, *identity],
        ).fetchone()
        if updated is not None and updated[0]:
            return
        self._conn.execute(
            """
            INSERT INTO edge (source_uri, target_uri, edge_type, origin,
                              source_span, confidence, target_name_text, authored)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                edge.source_uri,
                edge.target_uri,
                edge.edge_type,
                edge.origin,
                edge.source_span,
                edge.confidence,
                edge.target_name_text,
                edge.authored,
            ],
        )

    def edge_count(self) -> int:
        """How many edges the graph holds."""
        return int(self._conn.execute("SELECT count(*) FROM edge").fetchone()[0])  # type: ignore[index]

    def delete_edges_from(self, source_uri: str) -> None:
        """Remove every edge originating from ``source_uri`` — used before
        re-indexing a single entity to drop stale links."""
        self._conn.execute("DELETE FROM edge WHERE source_uri = ?", [source_uri])

    def backlinks(self, target_uri: str) -> list[Edge]:
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_type, origin,
                   source_span, confidence, target_name_text, authored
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
                   source_span, confidence, target_name_text, authored
            FROM edge
            WHERE source_uri = ?
            """,
            [source_uri],
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def pending_edges(self) -> list[Edge]:
        """Every pending edge, unfiltered by authorship.

        Internal promotion machinery (:meth:`bind_all_pending`, the
        incremental-reindex inbound-pending sweep) needs the full pending set — a bare
        declared-relation pending edge (``authored='ref'``) must still auto-promote when
        its target is later created, even though it is never reported as a broken ref.
        Callers that want the reportable subset use :meth:`broken_refs`.
        """
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_type, origin,
                   source_span, confidence, target_name_text, authored
            FROM edge
            WHERE origin = 'pending'
            """,
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def broken_refs(self) -> list[Edge]:
        """Pending edges that were authored as explicit ``[[wikilinks]]`` (generic-
        edge-extraction, MODIFIED "Broken refs"). A bare declared-relation pending
        edge (``authored='ref'``) is a not-yet-created target, not a broken link —
        excluded here so it never renders as one."""
        rows = self._conn.execute(
            """
            SELECT source_uri, target_uri, edge_type, origin,
                   source_span, confidence, target_name_text, authored
            FROM edge
            WHERE origin = 'pending' AND authored = 'wikilink'
            """,
        ).fetchall()
        return [_row_to_edge(r) for r in rows]

    def mention_clusters(self, min_sources: int = 5) -> list[dict[str, Any]]:
        """Body mentions grouped by node type pair, minus what is already modelled.

        Finds the relations the schema has no field for. An author with nowhere to
        put a fact writes it in a sentence, so a `(source type, target type)` pair
        that recurs across many entities — each naming exactly ONE target — is a
        `1`/`0..1` relation in disguise. Ordinary prose cross-referencing has the
        same frequency but names several targets per source, which is why both
        ratios are returned and neither is collapsed into a score: telling those
        apart is a schema judgement, and this only says where to look.

        A pair that already has a typed edge between the same two entities is
        excluded — it IS modelled, and the body link is just restating it.
        `contained_in` and `has_statement` do not count as modelled: both are
        derived (from the path, and from reification), never authored, so a child
        mentioning its own parent is still a candidate.
        """
        rows = self._conn.execute(
            """
            WITH population AS (
                SELECT type, count(*) AS n FROM node GROUP BY type
            ),
            per_source AS (
                SELECT s.type AS source_type, t.type AS target_type,
                       m.source_uri, count(*) AS mentions
                FROM edge m
                JOIN node s ON s.uri = m.source_uri
                JOIN node t ON t.uri = m.target_uri
                WHERE m.edge_type = 'mention' AND m.target_uri IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM edge typed
                      WHERE typed.source_uri = m.source_uri
                        AND typed.target_uri = m.target_uri
                        AND typed.edge_type NOT IN ('mention', 'contained_in', 'has_statement')
                  )
                GROUP BY s.type, t.type, m.source_uri
            )
            SELECT p.source_type, p.target_type,
                   count(*) AS sources, population.n AS of_type,
                   round(count(*) * 1.0 / population.n, 2) AS coverage,
                   sum(p.mentions) AS mentions,
                   round(sum(p.mentions) * 1.0 / count(*), 2) AS per_source
            FROM per_source p
            JOIN population ON population.type = p.source_type
            GROUP BY p.source_type, p.target_type, population.n
            HAVING count(*) >= ?
            ORDER BY coverage DESC, per_source ASC, p.source_type, p.target_type
            """,
            [min_sources],
        ).fetchall()
        return [
            {
                "source_type": r[0],
                "target_type": r[1],
                "sources": int(r[2]),
                "of_type": int(r[3]),
                "coverage": float(r[4]),
                "mentions": int(r[5]),
                "per_source": float(r[6]),
            }
            for r in rows
        ]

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

    def container_at_path(self, rel_path_prefix: str, container_types: Collection[str]) -> str | None:
        """The container entity that OWNS the directory ``rel_path_prefix``, if indexed.

        The parent of a child whose ``file_pattern`` carries a ``{parent_path}``
        capture. Two conditions, and both were missing from the ``path LIKE
        '<prefix>/%' LIMIT 1`` this replaces:

        - **Directly inside.** The old pattern matched at any depth, so a child at
          ``Projects/alpha/decisions/pick.md`` matched its own parent prefix and was
          bound ``contained_in`` ITSELF whenever its parent had not been indexed yet —
          and stayed that way, because its content hash never changes and no later
          pass re-derives it.
        - **A container.** Every entity directly inside the directory was a candidate,
          including the leaf companions the kernel auto-emits (a ``timeline`` sits
          beside every project's ``README.md``). ``README.md`` won on ASCII order, and
          ``LIMIT 1`` has no ``ORDER BY`` to make even that a rule.

        ``container_types`` comes from the ontology, where shape is declared
        (``EntityType.effective_shape``) — asked, rather than inferred from a filename
        convention. Ordered, so the answer does not depend on scan order.
        """
        if not container_types:
            return None
        placeholders = ", ".join("?" for _ in container_types)
        rows = self._conn.execute(
            f"""
            SELECT uri FROM node
            WHERE path LIKE ?
              AND strpos(substr(path, ?), '/') = 0
              AND type IN ({placeholders})
            ORDER BY path LIMIT 1
            """,  # noqa: S608 — placeholders only; every value binds
            [f"{rel_path_prefix}/%", len(rel_path_prefix) + 2, *container_types],
        ).fetchall()
        return str(rows[0][0]) if rows else None

    def pending_link_texts(self) -> list[str]:
        """Every DISTINCT unresolved link text currently waiting for a target.

        Distinct, and that is the point: resolution is per TEXT, not per row, so a
        name written in forty places is resolved once. The loops this replaced ran
        :meth:`resolve` per pending ROW, twice per write.
        """
        rows = self._conn.execute(
            "SELECT DISTINCT target_name_text FROM edge WHERE target_uri IS NULL AND target_name_text IS NOT NULL",
        ).fetchall()
        return [r[0] for r in rows]

    def bind_all_pending(self) -> int:
        """Resolve every pending edge that can be resolved, and bind it. Returns the count.

        The whole resolution step, owned by the store. Extraction emits rows keyed on
        raw text and calls this once after the walk, so it never reaches for
        :meth:`resolve` itself — which is the rule that makes a unit's output a
        function of its own file and nothing else.

        Per distinct TEXT, not per row: a name written in forty places resolves once.
        :meth:`resolve` stays the single implementation of what a match is (the
        type/id anchor, then the canonical-id / title / node_key union, binding only
        on exactly one — ADR 0030), so the rule is not respelled in SQL.
        """
        bindings = {}
        for text in self.pending_link_texts():
            uri, _candidates = self.resolve(text, source_type="unknown")
            if uri:
                bindings[text] = uri
        return self.bind_pending(bindings)

    def nodes_missing_containment(self, nestable_types: Collection[str]) -> list[tuple[str, str, str]]:
        """``(uri, type, path)`` for every file-backed node of a NESTABLE type with no
        ``contained_in`` edge.

        A child is indexed once and then skipped forever by the content-hash check, so
        the moment its parent appears is a moment the child is NOT being walked. The
        walk alone can therefore never bind it. This is asked after every walk instead.

        ``nestable_types`` are the types whose ``file_pattern`` carries a
        ``{parent_path}`` — without that filter a flat vault returns EVERY node on
        every write, since a top-level entity has no container and never will, and the
        per-write cost grows with the vault again. With it the answer is normally
        empty: a nestable node binds on its first index and drops out.
        """
        if not nestable_types:
            return []
        placeholders = ", ".join("?" for _ in nestable_types)
        rows = self._conn.execute(
            f"""
            SELECT n.uri, n.type, n.path FROM node n
            WHERE n.path IS NOT NULL AND n.derived_from IS NULL
              AND n.type IN ({placeholders})
              AND NOT EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = 'contained_in')
            """,  # noqa: S608 — placeholders only; every value binds
            list(nestable_types),
        ).fetchall()
        return [(r[0], r[1], r[2]) for r in rows]

    def bind_containment(self, pairs: Iterable[tuple[str, str]], container_types: Collection[str]) -> int:
        """Emit a ``contained_in`` edge for each ``(child_uri, parent_path)``. Returns the count.

        Containment resolves by PATH, not by link text, so it cannot ride the pending
        table — a ``target_name_text`` holding a path would be a second meaning for one
        column. It is still a lookup against other entities' rows, so it runs here,
        after the walk, rather than inside extraction. Distinct paths are looked up
        once: a project's twenty children all name the same parent.

        A child whose parent is not indexed yet gets NO edge, rather than a wrong one.
        """
        bound = 0
        cache: dict[str, str | None] = {}
        for child_uri, parent_path in pairs:
            if parent_path not in cache:
                cache[parent_path] = self.container_at_path(parent_path, container_types)
            parent_uri = cache[parent_path]
            if parent_uri is not None and parent_uri != child_uri:
                self.upsert_edge(Edge(source_uri=child_uri, target_uri=parent_uri, edge_type="contained_in", origin="contained_in"))
                bound += 1
        return bound

    def bind_pending(self, bindings: Mapping[str, str]) -> int:
        """Bind every pending edge whose text is a key of ``bindings`` — one statement.

        The bound ``origin`` is keyed off ``authored`` exactly as
        :meth:`promote_pending` does, for one edge or for all of them.
        """
        if not bindings:
            return 0
        pairs = list(bindings.items())
        values = ", ".join("(?, ?)" for _ in pairs)
        params = [p for pair in pairs for p in pair]
        row = self._conn.execute(
            f"""
            UPDATE edge
            SET target_uri = v.uri,
                target_name_text = NULL,
                origin = CASE WHEN edge.authored = 'ref' THEN 'frontmatter_ref' ELSE 'wikilink' END
            FROM (VALUES {values}) AS v(txt, uri)
            WHERE edge.target_uri IS NULL AND edge.target_name_text = v.txt
            """,  # noqa: S608 — `values` is only ?-placeholders; every value binds
            params,
        ).fetchone()
        return int(row[0]) if row else 0

    def evidence_strengths_by_statement(self) -> dict[str, list[str | None]]:
        """For every statement node, the ``strength`` of each BOUND ``supported_by`` target.

        One query in place of a ``props_for`` call per evidence target during the walk.
        A statement with no bound evidence is present with an empty list, so the caller
        can floor its basis rather than leaving a stale one behind.
        """
        rows = self._conn.execute(
            """
            SELECT n.uri, p.value
            FROM node n
            LEFT JOIN edge e ON e.source_uri = n.uri AND e.edge_type = 'supported_by' AND e.target_uri IS NOT NULL
            LEFT JOIN node_prop p ON p.node_uri = e.target_uri AND p.key = 'strength'
            WHERE n.type = ? AND n.derived_from IS NOT NULL
            """,
            [kay_uri.STATEMENT_TYPE],
        ).fetchall()
        out: dict[str, list[str | None]] = {}
        for uri, strength in rows:
            out.setdefault(uri, [])
            if strength is not None:
                out[uri].append(strength)
        return out

    def promote_pending(self, source_uri: str, link_text: str, target_uri: str) -> None:
        """Bind a pending edge to a just-resolved ``target_uri``.

        The bound ``origin`` is keyed off ``authored`` (generic-edge-extraction D-C),
        not ``edge_type``: edge_type is now the relation name for a declared relation
        (e.g. ``employer``), so it no longer distinguishes a wikilink-authored edge
        from a bare declared-relation one. ``authored='ref'`` → ``frontmatter_ref``
        (the declared-relation bound shape); anything else (``'wikilink'`` or legacy
        ``NULL`` rows predating the marker) → ``wikilink``. ``authored`` itself is left
        untouched, so it survives the promotion.
        """
        self._conn.execute(
            """
            UPDATE edge
            SET target_uri = ?,
                target_name_text = NULL,
                origin = CASE WHEN authored = 'ref' THEN 'frontmatter_ref' ELSE 'wikilink' END
            WHERE source_uri = ? AND target_uri IS NULL AND target_name_text = ?
            """,
            [target_uri, source_uri, link_text],
        )


def _row_to_node(row: tuple[Any, ...]) -> Node:
    """A ``node`` row, selected as :data:`_NODE_COLUMN_NAMES`, back into a :class:`Node`.

    Positional, so every SELECT here goes through that one column list. It used to be
    spelled out at each of the five call sites, which is four chances for a new column to
    reach the table and never the model.
    """
    return Node(**dict(zip(_NODE_COLUMN_NAMES, row, strict=True)))


def _row_to_edge(row: tuple[Any, ...]) -> Edge:
    return Edge(
        source_uri=row[0],
        target_uri=row[1],
        edge_type=row[2],
        origin=row[3],
        source_span=row[4],
        confidence=float(row[5]) if row[5] is not None else 1.0,
        target_name_text=row[6],
        authored=row[7] if len(row) > 7 else None,
    )


__all__ = ["SCHEMA_VERSION", "Edge", "GraphStore", "Node"]
