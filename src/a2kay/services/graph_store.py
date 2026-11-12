"""GraphStore — SQLite-backed graph index sidecar.

Per ADR 0006/0012, the graph is *derived*: the vault of `.md` files is the
source of truth, and ``graph.sqlite`` is a rebuildable index. If the file
disappears, ``admin.reindex`` recreates it. One connection, WAL mode, held by the process
that owns the vault.

Times are fixed-width ISO text in the file (``sqlite_sidecar.to_text``). Every bound
parameter goes through :meth:`GraphStore._exec`, which formats a ``datetime``; every time
read goes through ``from_text`` — the node's domain time and a time sort's value. Nothing
else in the store sees the text form (sqlite-graph-and-logs D3).

Schema v1:

- ``node(uri TEXT PRIMARY KEY, type TEXT, id TEXT, title TEXT, path TEXT)``
- ``node_key(node_uri TEXT, key TEXT)`` — generic resolution-key index (each
  alias + legal_name); keyed by string, not field name, so new identity strings
  never require a schema change (kernel-identity).
- ``edge(source_uri, edge_type, key, text, origin, target_uri NULL, source_span,
         UNIQUE (source_uri, edge_type, key))`` — one row per reference as written
  (edge-lifecycle; the DDL in ``graph_store_schema`` says what each column holds).

``edge_type`` names the kind of claim: a declared field or relation, ``contained_in``
for folder nesting, ``mention`` for a body link, ``references`` for a ``[[x]]`` in an
undeclared field. ``origin`` says how the edge was made and never changes. The only
thing binding does is set ``target_uri``; the only thing unbinding does is clear it.
What a reference binds to is a function of its ``key``, the kinds its field accepts and
the graph as it is now, so a node that appears, disappears or changes what it answers
to (:func:`a2kay.core.uri.node_keys`) unbinds every reference that could now bind
differently, and the pass's :meth:`GraphStore.bind_all_pending` binds them again.

This module owns the schema, the migration, and the read/write API consumed
by ``GraphIndexer`` and ``ValidationService.set_ref_resolver(graph_store)``.
"""

from __future__ import annotations

import functools
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Concatenate, Literal, NamedTuple, Protocol, Self, cast

from sqlite_sidecar import connect, from_text, to_text, transaction

from a2kay.core import scope as lexical
from a2kay.core.sensitivity import FULL, Level, level_of
from a2kay.core.uri import canonical_id, node_keys, resolution_key
from a2kay.services.graph_store_schema import NODE_FIELD_COLUMNS, SCHEMA_VERSION
from a2kay.services.graph_store_schema import migrate as _apply_schema

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Collection, Generator, Iterable, Mapping, Sequence
    from contextlib import AbstractContextManager

    from a2kay.core.sensitivity import Visibility


#: Structural node columns a ``query`` ``where`` filter targets directly on the column
#: (lean-mcp-surface D-1). ``content_hash``/``uri`` are deliberately excluded — ``uri``
#: is served by ``read`` and ``content_hash`` is not a useful filter. Each key is also the
#: physical node column name. Any ``where`` key NOT in this set filters generically via
#: ``node_prop`` (generic-node-properties D4) — new ontology fields never extend this set.
_QUERY_WHERE_FIELDS: frozenset[str] = NODE_FIELD_COLUMNS

#: The ``parent_uri`` that means "under no parent": the roots of the tree (``find(parent="/")``).
ROOTS = "/"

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


class Prop(NamedTuple):
    """One generic property row: the canonical text, and its typed value when it has one.

    ``num`` holds an ``int`` field's value or an ordered enum's rank; ``t_lo``/``t_hi`` the
    naive-UTC span a ``datetime`` value names (02-time-and-order). A bare ``(key, value)``
    pair is still a ``Prop`` — untyped — so callers that only filter by text are unchanged.
    """

    key: str
    value: str
    num: float | None = None
    t_lo: datetime | None = None
    t_hi: datetime | None = None


@dataclass(frozen=True)
class Node:
    uri: str
    type: str
    id: str
    title: str | None = None
    path: str | None = None
    content_hash: str | None = None
    # Whether an attachment of the entity waits for its projection (ADR 0054): the queue
    # the projection job's backstop sweeps, derived by the indexer from the manifest.
    projection_pending: bool = False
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
    props: tuple[Prop | tuple[str, str], ...] = ()
    # What the FILE declared, beside the resolved ``id``/``type`` above. The path is
    # authoritative for both (ADR 0032, okf-type-rename), so a disagreement is a
    # ``validate_vault`` finding — and finding it used to mean re-opening every indexed
    # file to recover a value extraction had already parsed. ``None`` means the file
    # declared none, which is not a mismatch.
    declared_id: str | None = None
    declared_type: str | None = None
    # Domain time (02-time-and-order): the span of the kind's first non-empty ``time:``
    # field, else of ``created``; ``when_source`` names which. ``None`` when neither exists.
    when_lo: datetime | None = None
    when_hi: datetime | None = None
    when_source: str | None = None
    # The create fingerprint (mcp-wire-v2 D15): type, parent, fields, body and attached
    # bytes, hashed. ``None`` for a derived node.
    create_fp: str | None = None
    # The digest of a non-trivial body (``content_checks.body_digest``); ``None`` for a short one.
    body_digest: str | None = None
    # Sensitivity ranks (entity-sensitivity D3): ``own`` is what the indexer wrote (the
    # entity's mark, else its kind's default); ``eff`` adds containment, derived by
    # :meth:`GraphStore.derive_sensitivity` after a pass. Read :attr:`sensitivity`.
    sensitivity_own: int = 0
    sensitivity_eff: int = 0

    @property
    def sensitivity(self) -> Level | None:
        """The effective level as the wire spells it; ``None`` for normal."""
        return level_of(self.sensitivity_eff)

    @property
    def anchor(self) -> str:
        """The ref the wire names this node by: ``type/id``."""
        return anchor_of(self.uri)


def anchor_of(uri: str) -> str:
    """A node uri as the ``type/id`` ref the wire names it by."""
    return uri.removeprefix(_URI_PREFIX)


def uri_of(anchor: str) -> str:
    """A ``type/id`` ref as the node uri it addresses."""
    return f"{_URI_PREFIX}{anchor}"


_URI_PREFIX = "kay://entity/"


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
    "projection_pending",
    "derived_from",
    "declared_id",
    "declared_type",
    "when_lo",
    "when_hi",
    "when_source",
    "create_fp",
    "body_digest",
    "sensitivity_own",
    "sensitivity_eff",
)
_NODE_COLUMNS = ", ".join(_NODE_COLUMN_NAMES)
#: What an upsert writes on conflict: every column but the derived effective level, which
#: keeps its value until the derive pass (a re-index never makes it momentarily lower).
_UPSERT_SET = ", ".join(f"{c} = excluded.{c}" for c in _NODE_COLUMN_NAMES if c not in {"uri", "sensitivity_eff"})
_NODE_COLUMNS_N = ", ".join(f"n.{c}" for c in _NODE_COLUMN_NAMES)


#: How an edge was made, set once (edge-lifecycle): written ``[[x]]``, a bare name in a
#: declared field, the folder path, or an owner's own inline item.
Origin = Literal["wikilink", "frontmatter_ref", "contained_in", "derived"]
#: The origins a person wrote. Only these wait for a target and get bound by name; the
#: other two are made already bound, from the path or the owner.
AUTHORED: tuple[Origin, ...] = ("wikilink", "frontmatter_ref")

#: Edge types the engine itself names. Every other edge type is a field or relation name
#: from the ontology (ADR 0038).
CONTAINED_IN = "contained_in"
MENTION = "mention"
REFERENCES = "references"


@dataclass(frozen=True)
class OverviewNode:
    """One file entity in the overview: its uri, a title to draw, and how many links it has in the whole vault."""

    uri: str
    title: str
    degree: int


@dataclass(frozen=True)
class Overview:
    """The most linked file entities that pass a filter, the ``(source, target, edge type)`` links among them, and whether
    more passed than the cap."""

    nodes: list[OverviewNode]
    edges: list[tuple[str, str, str]]
    truncated: bool


@dataclass(frozen=True)
class Activity:
    """What the vault holds and when: file entities per kind, and per kind what happened on each day and in each month
    (by each entity's own domain time, ``when_lo``). Kind-agnostic: the kinds are whatever the vault has."""

    kinds: dict[str, int]
    days: dict[str, dict[str, int]]
    months: dict[str, dict[str, int]]


@dataclass(frozen=True)
class Edge:
    """One reference as written, and what it is bound to (``None`` while it waits)."""

    source_uri: str
    edge_type: str
    key: str
    text: str
    origin: Origin
    target_uri: str | None = None
    source_span: str | None = None


@dataclass(frozen=True)
class LinkEnd:
    """One edge seen from one of its ends: which way it points, and who is at the other end.

    ``other`` is ``None`` while an ``out`` edge waits for its target. ``other_derived`` says
    the other end is an inline item, which a read does not list as a link.
    """

    dir: Literal["in", "out"]
    edge_type: str
    key: str
    text: str
    origin: Origin
    other: str | None
    other_type: str | None = None
    other_title: str | None = None
    other_derived: bool = False
    #: The other end's effective rank. Above the read's ceiling its title is withheld.
    other_level: int = 0


@dataclass(frozen=True)
class FacetOn:
    """What a facet counts by: a ``node`` column, a property, or a link field's targets."""

    field: str
    kind: Literal["column", "prop", "link"]


_EDGE_COLUMNS = "source_uri, edge_type, key, text, origin, target_uri, source_span"
#: `origin IN (...)` for the authored origins, spelled once for the SQL below.
_AUTHORED_SQL = "(" + ", ".join(f"'{o}'" for o in AUTHORED) + ")"


#: How a predicate or a sort reads its field: a ``node`` column, the node's domain time,
#: or a ``node_prop`` row by its text, its number or its time span (02-time-and-order).
ValueKind = Literal["column", "when", "text", "num", "time", "any", "link", "present"]
Operator = Literal["=", "!=", ">=", ">", "<=", "<"]

#: For a span ``[lo, hi)``: which bound each range operator compares the row's start with.
#: ``>`` is "after the whole span", ``<=`` "starts before the span ends".
_SPAN_RANGE: dict[str, tuple[str, int]] = {">=": (">=", 0), ">": (">=", 1), "<": ("<", 0), "<=": ("<", 1)}


@dataclass(frozen=True)
class Predicate:
    """One checked ``where`` condition. Built by the caller that knows the ontology; the
    store only compiles it. ``value`` is a span for ``when``/``time``, a float for ``num``,
    the target's uri for ``link``, text otherwise. A ``column`` field must be one of :data:`_QUERY_WHERE_FIELDS`."""

    field: str
    op: Operator
    kind: ValueKind
    value: str | float | tuple[datetime, datetime] | tuple[str, ...]

    def sql(self) -> tuple[str, list[object]]:
        if self.kind == "column":
            if self.field not in _QUERY_WHERE_FIELDS:
                msg = f"not a node column: {self.field}"
                raise ValueError(msg)
            return (f"n.{self.field} IS NOT ?" if self.op == "!=" else f"n.{self.field} = ?"), [self.value]
        if self.kind == "when":
            return _span_sql("n.when_lo", "n.when_hi", self.op, self._span())
        negate = self.op == "!="
        if self.kind == "present":
            # `=` the field has a value, `!=` it has none; ``value`` says where values live.
            if self.value == "link":
                held = "EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = ?)"
            else:
                held = "EXISTS (SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND p.key = ?)"
            return ("NOT " if negate else "") + held, [self.field]
        if self.kind == "link":
            # A link field's value is an edge named by the field: the target, not the
            # spelling the file holds (`[[person/105|Name]]`).
            linked = "EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = ? AND e.target_uri = ?)"
            return ("NOT " if negate else "") + linked, [self.field, self.value]
        exists = "EXISTS (SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND p.key = ? AND {})"
        if self.kind == "any":
            values = list(cast("tuple[str, ...]", self.value))
            cond, params = (f"p.value IN ({', '.join('?' for _ in values)})" if values else "FALSE"), list(values)
        elif self.kind == "time":
            cond, params = _span_sql("p.t_lo", "p.t_hi", "=" if negate else self.op, self._span())
        elif self.kind == "num":
            cond, params = f"p.num {'=' if negate else self.op} ?", [self.value]
        else:
            cond, params = "p.value = ?", [self.value]
        return ("NOT " if negate else "") + exists.format(cond), [self.field, *params]

    def _span(self) -> tuple[datetime, datetime]:
        if not isinstance(self.value, tuple) or len(self.value) != 2:
            msg = f"{self.field}: a time predicate needs a span"
            raise TypeError(msg)
        return cast("tuple[datetime, datetime]", self.value)


def _span_sql(lo_col: str, hi_col: str, op: str, span: tuple[datetime, datetime]) -> tuple[str, list[object]]:
    """Equality is overlap; ``!=`` is no overlap; a range compares the row's start."""
    lo, hi = span
    if op == "=":
        return f"({lo_col} < ? AND {hi_col} > ?)", [hi, lo]
    if op == "!=":
        return f"NOT ({lo_col} < ? AND {hi_col} > ?)", [hi, lo]
    cmp, bound = _SPAN_RANGE[op]
    return f"{lo_col} {cmp} ?", [span[bound]]


@dataclass(frozen=True)
class Sort:
    """The order of a page: one field, either way, ties broken by ``uri``. ``kind="column"``
    names a ``node`` column; ``field="uri"`` is the old order. A multi-valued property
    sorts by its least value."""

    field: str
    kind: ValueKind
    descending: bool = False

    def expression(self) -> tuple[str, list[object]]:
        if self.field == "ref":
            # The default order: by kind, then a numeric id as a number (assessment/2 before
            # assessment/10; as text it came after assessment/100), then any other id as text.
            numeric = "n.id <> '' AND n.id NOT GLOB '*[^0-9]*'"
            return f"n.type || '/' || CASE WHEN {numeric} THEN printf('%020d', CAST(n.id AS INTEGER)) ELSE '~' || n.id END", []
        if self.kind == "column":
            if self.field not in {*_QUERY_WHERE_FIELDS, "uri"}:
                msg = f"not a node column: {self.field}"
                raise ValueError(msg)
            return f"n.{self.field}", []
        if self.kind == "when":
            return "n.when_lo", []
        column = {"time": "p.t_lo", "num": "p.num", "text": "p.value"}[self.kind]
        return f"(SELECT min({column}) FROM node_prop p WHERE p.node_uri = n.uri AND p.key = ?)", [self.field]  # noqa: S608 — column is from the fixed map above

    def after(self, key: tuple[object, str] | None) -> tuple[str, list[object]]:
        """The keyset predicate resuming after ``key = (sort value, uri)``, NULLs last."""
        if key is None:
            return "", []
        value, uri = key
        if self.field == "uri":
            return "uri > ?", [uri]
        if value is None:
            return "(sort_key IS NULL AND uri > ?)", [uri]
        cmp = "<" if self.descending else ">"
        return f"(sort_key {cmp} ? OR (sort_key = ? AND uri > ?) OR sort_key IS NULL)", [value, value, uri]


@dataclass(frozen=True)
class _Filter:
    """The FROM/WHERE shared by a page and its count, so the two cannot disagree."""

    cte: str
    cte_params: tuple[object, ...]
    joins: str
    clauses: tuple[str, ...]
    params: tuple[object, ...]

    @classmethod
    def compile(
        cls,
        *,
        type_: str | Sequence[str] | None,
        parent_uri: str | None,
        backlinks_of: str | None,
        outgoing_of: str | None,
        where: Mapping[str, str] | None,
        predicates: Sequence[Predicate],
        transitive: bool,
        visibility: Visibility,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
    ) -> _Filter:
        cte = ""
        joins = ""
        clauses: list[str] = []
        cte_params: list[object] = []
        params: list[object] = []
        # Before anything is counted, ranked or cut (entity-sensitivity D7).
        clauses.append("n.sensitivity_eff <= ?")
        params.append(visibility.ceiling)
        # Exactly one of parent/backlinks_of/outgoing_of applies (mutually exclusive edge
        # shapes; first-set wins deterministically).
        if parent_uri == ROOTS:
            # The roots (graph-index): no parent edge, and not an inline item.
            clauses.append(
                "n.derived_from IS NULL AND NOT EXISTS (SELECT 1 FROM edge r WHERE r.source_uri = n.uri AND r.edge_type = 'contained_in')"
            )
        elif parent_uri is not None and transitive:
            cte = _DESCENDANTS_CTE
            cte_params = [parent_uri, _MAX_CONTAINMENT_DEPTH]
            joins = " JOIN (SELECT DISTINCT uri FROM descendants) desc_t ON n.uri = desc_t.uri"
        # IN rather than a JOIN: a node linked twice — two spellings of one target,
        # `[[Acme]]` and `[[Acme Co]]` — is still one node in the answer (edge-lifecycle). And IN rather than a
        # correlated EXISTS: that made SQLite test every node against the target's edges, nodes x links (a person
        # with 1,600 links in an 18,000-node vault took 30 s); IN reads the target's edges once and fetches by uri.
        elif parent_uri is not None:
            clauses.append("n.uri IN (SELECT e.source_uri FROM edge e WHERE e.target_uri = ? AND e.edge_type = 'contained_in')")
            params.append(parent_uri)
        elif backlinks_of is not None or outgoing_of is not None:
            # `edge` narrows the walk to one edge type (mcp-wire-v2 D14): every owner of a
            # person is `backlinks_of=person, edge=owner`.
            narrow = " AND e.edge_type = ?" if edge_type is not None else ""
            if backlinks_of is not None:
                clauses.append("n.uri IN (SELECT e.source_uri FROM edge e WHERE e.target_uri = ?" + narrow + ")")  # noqa: S608 — a fixed fragment; values bind
                params.append(backlinks_of)
            else:
                clauses.append("n.uri IN (SELECT e.target_uri FROM edge e WHERE e.source_uri = ?" + narrow + ")")  # noqa: S608 — a fixed fragment; values bind
                params.append(outgoing_of)
            if edge_type is not None:
                params.append(edge_type)
        if isinstance(type_, str):
            clauses.append("n.type = ?")
            params.append(type_)
        elif type_ is not None:
            clauses.append(f"n.type IN ({', '.join('?' for _ in type_)})" if type_ else "FALSE")
            params.extend(type_)
        if within is not None:
            clauses.append(f"n.uri IN {_JSON_LIST}")
            params.append(_json(within))
        # The untyped spelling internal callers use: a structural key filters its column,
        # any other key a property's text, with key and value both bound
        # (generic-node-properties D4).
        for field_name, value in (where or {}).items():
            kind: ValueKind = "column" if field_name in _QUERY_WHERE_FIELDS else "text"
            sql, bound = Predicate(field_name, "=", kind, value).sql()
            clauses.append(sql)
            params.extend(bound)
        for predicate in predicates:
            sql, bound = predicate.sql()
            clauses.append(sql)
            params.extend(bound)
        return cls(cte, tuple(cte_params), joins, tuple(clauses), tuple(params))


def _where(clauses: Sequence[str]) -> str:
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


#: ``x IN`` a list bound as ONE JSON-array parameter: no placeholder per value, so no
#: ceiling on how many (SQLite allows 32,766 variables; a full index unbinds more keys).
_JSON_LIST = "(SELECT value FROM json_each(?))"


def _json(values: Iterable[str]) -> str:
    return json.dumps(list(values))


def _param(value: object) -> object:
    """A bound value as the file holds it: a ``datetime`` is fixed-width ISO text."""
    return to_text(value) if isinstance(value, datetime) else value


def _fold(text: str) -> str:
    """The case-folded spelling ``node_key.fold`` holds and the name tier compares."""
    return text.lower()


def _whole[**P, R](read: Callable[Concatenate[GraphStore, P], R]) -> Callable[Concatenate[GraphStore, P], R]:
    """A read of several statements, held whole: a write on the loop cannot land between them (a2kay-6x01.48)."""

    @functools.wraps(read)
    def held(self: GraphStore, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._snapshot():
            return read(self, *args, **kwargs)

    return held


class GraphStore:
    """Thin wrapper around one SQLite connection with the schema applied on open.

    Use ``GraphStore.open(path)`` to obtain a store; pass ``":memory:"`` in tests. Writes go
    through one connection under one lock, one at a time. A file store has a second,
    read-only connection for reads: in WAL mode a reader never waits for the writer, so a
    page's reads no longer queue behind an index pass or a long check (the owner UI waited
    26-38 s for reads that take milliseconds). A memory store has one connection for both.
    """

    def __init__(self, conn: sqlite3.Connection, reader: sqlite3.Connection | None = None) -> None:
        self._conn = conn
        # The read-only connection (a file store), its own lock, and whether this thread is inside a write
        # transaction: it reads through the writer then, so it sees what it has not yet committed.
        self._reader = reader
        self._read_lock = threading.RLock()
        self._writing = threading.local()
        self._snapshotting = False
        # A find reads in a worker thread while a write runs on the loop (a2kay-6x01.48): a statement, with
        # its rows fetched, and a whole transaction each hold this, so a read never sees half of a write.
        # Re-entrant: a transaction nests, and a read runs inside one.
        self._lock = threading.RLock()
        # Nodes whose keys changed since the last bind, and every key they gained or
        # lost. Unbound in one statement at the start of `bind_all_pending` rather than
        # one per node: an index pass upserts every node it walks, and a statement per
        # node scanned the edge table that many times (a full index of a 1,900-note
        # vault went from 30 s to 84 s). Nothing reads bindings between the walk and the
        # bind that follows it.
        self._changed_nodes: set[str] = set()
        self._changed_keys: set[str] = set()
        # What the next bind and derive may have to look at beyond those: the nodes upserted,
        # the sources whose references were written or unbound, and the nodes whose
        # container may have changed. Cost scales with the change, not the graph
        # (a2kay-1mdi). A step's first run in a process, and a run under other inputs than
        # its last (the ontology moved), look at everything.
        self._upserted: set[str] = set()
        self._written: set[str] = set()
        self._moved: set[str] = set()
        self._bound_under: object = None
        self._derived_under: object = None
        self._contained_under: object = None
        self._asked_under: object = None
        # Effective levels that moved since the search index last took them (D4).
        self._level_changes: dict[str, int] = {}
        #: The file this store lives in; ``None`` in memory. What a damaged store is
        #: marked by (``derived_store``).
        self.path: Path | None = None

    @classmethod
    def open(cls, path: Path | str) -> GraphStore:
        """Open the graph at ``path`` (``":memory:"`` for none)."""
        conn = connect(path)
        conn.create_function("py_lower", 1, str.lower, deterministic=True)
        store = cls(conn)
        store.path = None if str(path) == ":memory:" else Path(path)
        store._migrate()
        if store.path is not None:  # after the schema, so the reader sees the tables
            store._reader = connect(store.path, read_only=True)
            store._reader.create_function("py_lower", 1, str.lower, deterministic=True)
        return store

    def exclusive(self) -> AbstractContextManager[object]:
        """Held for a write of several statements, so a read in a worker thread sees the graph before it or after it."""
        return self._lock

    @contextmanager
    def write_unit(self) -> Generator[None]:
        """Several writes seen whole by a reader: it sees the graph before them or after them, never between.

        Unlike :meth:`transaction` it commits what was done when the block raises: an index pass that fails midway
        leaves its writes in place and what it still owes in memory, for the next pass to finish.
        """
        with self._lock:
            if getattr(self._writing, "depth", 0):  # inside a transaction: the outer unit decides
                yield
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._writing.depth = 1
            try:
                yield
            finally:
                self._writing.depth = 0
                if self._conn.in_transaction:
                    self._conn.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            if self._reader is not None:
                with self._read_lock:
                    self._reader.close()
            self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- migrations --------------------------------------------------------

    def _migrate(self) -> None:
        """Create the schema, or empty a file of another version (``graph_store_schema``)."""
        _apply_schema(self._conn)

    def _exec(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        """Run ``sql`` with every ``datetime`` parameter in the file's text form."""
        with self._lock:
            return self._conn.execute(sql, [_param(p) for p in params])

    def _reads_aside(self, sql: str) -> bool:
        """Whether this statement may run on the read-only connection: a plain ``SELECT``, from a thread that is not
        inside a write transaction (that one reads its own unsaved writes through the writer)."""
        return self._reader is not None and not getattr(self._writing, "depth", 0) and sql.lstrip()[:6].upper() == "SELECT"

    def _one(self, sql: str, params: Sequence[object] = ()) -> tuple[Any, ...] | None:
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101 — narrows what `_reads_aside` checked
            with self._read_lock:
                return cast("tuple[Any, ...] | None", self._reader.execute(sql, [_param(p) for p in params]).fetchone())
        with self._lock:
            return cast("tuple[Any, ...] | None", self._exec(sql, params).fetchone())

    def _all(self, sql: str, params: Sequence[object] = ()) -> list[tuple[Any, ...]]:
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101 — narrows what `_reads_aside` checked
            with self._read_lock:
                return cast("list[tuple[Any, ...]]", self._reader.execute(sql, [_param(p) for p in params]).fetchall())
        with self._lock:
            return cast("list[tuple[Any, ...]]", self._exec(sql, params).fetchall())

    @contextmanager
    def _snapshot(self) -> Generator[None]:
        """Several reads as one: one snapshot of the file on the read connection (a write cannot land between them),
        or the write lock on a memory store and inside a write transaction (a2kay-6x01.48)."""
        if self._reader is None or getattr(self._writing, "depth", 0):
            with self._lock:
                yield
            return
        with self._read_lock:
            if self._snapshotting:  # a whole read inside a whole read: the outer one's snapshot holds
                yield
                return
            self._reader.execute("BEGIN")
            self._snapshotting = True
            try:
                yield
            finally:
                self._snapshotting = False
                self._reader.execute("COMMIT")

    @property
    def schema_version(self) -> int:
        row = self._one("SELECT schema_version FROM schema_meta")
        return int(row[0]) if row else 0

    # --- transaction context ----------------------------------------------

    @contextmanager
    def transaction(self) -> Generator[None]:
        """One unit, committed whole or not at all; nests as a savepoint inside another."""
        with self._lock, transaction(self._conn):
            before: int = getattr(self._writing, "depth", 0)
            self._writing.depth = before + 1
            try:
                yield
            finally:
                self._writing.depth = before

    # --- nodes -------------------------------------------------------------

    def sync_keys(self, node: Node) -> None:
        """Rewrite what ``node`` answers to when the rule that derives it gave a different set.

        Called by :meth:`upsert_node`, and by the indexer for a file whose content did not change:
        the keys come from code (:func:`a2kay.core.uri.node_keys`), so a file the walk skips as
        unchanged would otherwise keep the keys an older build gave it.
        """
        keys = frozenset() if node.derived_from else node_keys(node.type, node.id, node.title, node.aliases, node.legal_name)
        old = self._keys_of(node.uri)
        if keys != old:
            self._exec("DELETE FROM node_key WHERE node_uri = ?", [node.uri])
            for key in sorted(keys):
                self._exec("INSERT INTO node_key (node_uri, key, fold) VALUES (?, ?, ?)", [node.uri, key, _fold(key)])
            # A reference naming any key this node gained or lost may now bind
            # differently — to it, to nothing (a namesake makes it ambiguous), or to
            # something else. Unbound by the next bind step, which binds it again.
            self._changed_nodes.add(node.uri)
            self._changed_keys |= keys | old

    def upsert_node(self, node: Node) -> None:
        self._upserted.add(node.uri)
        self._exec(
            f"""
            INSERT INTO node ({_NODE_COLUMNS})
            VALUES ({", ".join("?" * len(_NODE_COLUMN_NAMES))})
            ON CONFLICT (uri) DO UPDATE SET {_UPSERT_SET},
                sensitivity_eff = max(excluded.sensitivity_own, node.sensitivity_eff)
            """,  # noqa: S608 — every interpolated name is from _NODE_COLUMN_NAMES; values bind
            [max(node.sensitivity_own, node.sensitivity_eff) if c == "sensitivity_eff" else getattr(node, c) for c in _NODE_COLUMN_NAMES],
        )

        # What this node answers to (edge-lifecycle). Rewritten only when it changed: the
        # keys are an ART index, and the unchanged case is every re-index of a file whose
        # body moved and whose names did not. A derived node answers to nothing — an
        # inline item is never a link target.
        self.sync_keys(node)
        # Rebuild this node's generic properties (generic-node-properties), same replace-all
        # lifecycle as node_key so filtering stays in lockstep with the frontmatter.
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [node.uri])
        typed = (raw if isinstance(raw, Prop) else Prop(raw[0], raw[1]) for raw in node.props)
        rows = {(p.key, p.value): p for p in typed}  # dedupe exact (key, value) pairs
        for prop in rows.values():
            self._exec("INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)", [node.uri, *prop])

    def set_prop(
        self, node_uri: str, key: str, value: str, *, num: float | None = None, t_lo: datetime | None = None, t_hi: datetime | None = None
    ) -> None:
        """Set a single generic property (generic-node-properties D5).

        Replaces the node's rows for ``key`` with one ``(key, value)`` — the write path
        for a value the entity did not author (a field's declared ``default``, ADR 0038),
        callable after the initial upsert.
        """
        self._exec("DELETE FROM node_prop WHERE node_uri = ? AND key = ?", [node_uri, key])
        self._exec(
            "INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)",
            [node_uri, key, value, num, t_lo, t_hi],
        )

    def props_for(self, uri: str) -> dict[str, list[str]]:
        """The properties indexed for ``uri``, each key with every value it holds.

        A list, not one value: a list field is stored as one row per element, and a flat
        ``{key: value}`` would keep whichever row came last. Keys and values are sorted.
        """
        rows = self._all("SELECT key, value FROM node_prop WHERE node_uri = ? ORDER BY key, value", [uri])
        props: dict[str, list[str]] = {}
        for key, value in rows:
            props.setdefault(key, []).append(value)
        return props

    def connection(self) -> sqlite3.Connection:
        """The graph database's connection, for a feature that keeps its own SQL.

        Evidence verification and schema suggestions query the graph's tables and, for
        proposals, keep one table of their own in the same file. That SQL belongs to the
        feature, not here — this store holds graph primitives and imports no feature. The
        connection is shared, so a feature's reads see this store's writes.
        """
        return self._conn

    def get_node(self, uri: str) -> Node | None:
        row = self._one(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE uri = ?",  # noqa: S608 — a fixed column list, no caller input
            [uri],
        )
        if row is None:
            return None
        return _row_to_node(row)

    def _keys_of(self, uri: str) -> frozenset[str]:
        return frozenset(r[0] for r in self._all("SELECT key FROM node_key WHERE node_uri = ?", [uri]))

    def _unbind(self, *, targets: Collection[str], keys: Collection[str], sources: Collection[str] = ()) -> None:
        """Clear the target of every written reference bound to one of ``targets``, naming
        one of ``keys`` or written by one of ``sources``. They wait again, and
        :meth:`bind_all_pending` decides."""
        if sources:
            # A statement of its own: with the OR below the planner stops using the source index.
            moved = self._all(
                f"""
                UPDATE edge SET target_uri = NULL
                WHERE source_uri IN {_JSON_LIST} AND origin IN {_AUTHORED_SQL} AND target_uri IS NOT NULL
                RETURNING source_uri
                """,  # noqa: S608 — constants only; every value binds
                [_json(sorted(sources))],
            )
            self._written.update(str(r[0]) for r in moved)
        if not targets and not keys:
            return
        rows = self._all(
            f"""
            UPDATE edge SET target_uri = NULL
            WHERE origin IN {_AUTHORED_SQL} AND target_uri IS NOT NULL
              AND (target_uri IN {_JSON_LIST} OR key IN {_JSON_LIST})
            RETURNING source_uri
            """,  # noqa: S608 — constants only; every value binds
            [_json(targets), _json(keys)],
        )
        self._written.update(str(r[0]) for r in rows)  # each waits again: the next bind tries it

    def delete_node(self, uri: str) -> None:
        """Delete a node, and leave nothing pointing at it (edge-lifecycle).

        A written reference to it waits again (and may bind to a namesake that is now
        the only match); a structural edge to it — a child's ``contained_in``, which a
        new parent re-derives from the path — is dropped.
        """
        keys = self._keys_of(uri)
        self._unbind(targets=[uri], keys=keys)
        self._changed_keys |= keys  # a reference it made ambiguous may bind now
        # What it contained loses its container: their scope and level are settled again.
        self._moved.update(
            str(r[0]) for r in self._all("SELECT source_uri FROM edge WHERE target_uri = ? AND edge_type = 'contained_in'", [uri])
        )
        self._exec("DELETE FROM edge WHERE target_uri = ?", [uri])
        self._exec("DELETE FROM node WHERE uri = ?", [uri])
        self._exec("DELETE FROM node_key WHERE node_uri = ?", [uri])
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [uri])

    def delete_derived_from(self, subject_uri: str) -> None:
        """Drop every node derived from ``subject_uri`` and those nodes' outgoing edges.

        Owner-scoped cleanup (reify-statements D3, ADR 0038): a subject's inline-item
        nodes are re-projected from its frontmatter each index, so before re-deriving we
        sweep the prior projection — the derived nodes AND the edges that originate at
        them (an item's own link fields), which the subject-scoped
        ``delete_edges_from`` cannot reach. This keeps an edited or removed item from
        leaving an orphan node or edge on a live index (the full-rebuild path is
        already clean).
        """
        self._exec(
            "DELETE FROM edge WHERE source_uri IN (SELECT uri FROM node WHERE derived_from = ?)",
            [subject_uri],
        )
        self._exec("DELETE FROM node_key WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node_prop WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node WHERE derived_from = ?", [subject_uri])

    def all_nodes(self, *, visibility: Visibility) -> list[Node]:
        """Every node ``visibility`` admits."""
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ?",  # noqa: S608 — a fixed column list, no caller input
            [visibility.ceiling],
        )
        return [_row_to_node(r) for r in rows]

    # --- sensitivity (entity-sensitivity D3) ----------------------------------

    def derive_sensitivity(self, kind_levels: Mapping[str, int], *, everything: bool = False) -> dict[str, int]:
        """Re-derive the effective levels this pass could have moved; return the ones that changed.

        Effective = max(own, its kind's default in ``kind_levels``, parent's effective,
        owner's effective): containment passes a level down, an inline item takes its
        owner's, a link passes nothing. The kind default is read here, not stored, so an
        ontology edit takes effect on the next pass without re-indexing a file.

        A level depends on the node's own mark and kind, and on its container and owner, so
        only the nodes upserted or re-parented since the last derive are recomputed, and a
        level is passed down only where it moved (a2kay-1mdi): reading every node on every
        write made a write cost the vault. ``everything`` (a whole-vault walk), the first
        derive in a process and a change of ``kind_levels`` recompute every node. A re-mark
        or a re-parent needs no cascade of its own. The changes accumulate until
        :meth:`take_level_changes`.
        """
        under = tuple(sorted(kind_levels.items()))
        if everything or under != self._derived_under:
            changed = self._derive_all(kind_levels)
        else:
            changed = self._derive_from(kind_levels, self._upserted, self._upserted | self._moved)
        if changed:
            with self._lock:
                self._conn.executemany(
                    "UPDATE node SET sensitivity_eff = ? WHERE uri = ?", [(level, uri) for uri, level in changed.items()]
                )
            self._level_changes.update(changed)
        self._derived_under = under
        self._contained_under = self._asked_under
        self._upserted = set()
        self._moved = set()
        return changed

    def _derive_all(self, kind_levels: Mapping[str, int]) -> dict[str, int]:
        """Every node's level: one read of the nodes and the bound ``contained_in`` edges."""
        own: dict[str, int] = {}
        stored: dict[str, int] = {}
        up: dict[str, list[str]] = {}
        for uri, type_, own_rank, eff_rank, owner in self._all(
            "SELECT uri, type, sensitivity_own, sensitivity_eff, derived_from FROM node"
        ):
            own[uri], stored[uri] = max(int(own_rank), kind_levels.get(type_, 0)), int(eff_rank)
            if owner:
                up.setdefault(uri, []).append(str(owner))
        for source, target in self._all(
            "SELECT source_uri, target_uri FROM edge WHERE edge_type = 'contained_in' AND target_uri IS NOT NULL"
        ):
            up.setdefault(str(source), []).append(str(target))
        derived: dict[str, int] = {}

        def eff(uri: str, depth: int = 0) -> int:
            if uri in derived:
                return derived[uri]
            level = own.get(uri, 0)
            if depth < _MAX_CONTAINMENT_DEPTH:
                for parent in up.get(uri, ()):
                    if parent in own and parent != uri:
                        level = max(level, eff(parent, depth + 1))
            derived[uri] = level
            return level

        return {uri: eff(uri) for uri in own if eff(uri) != stored[uri]}

    def _derive_from(self, kind_levels: Mapping[str, int], upserted: Collection[str], seeds: Collection[str]) -> dict[str, int]:
        """The levels of ``seeds``, then of what they pass a level to while a level moves.

        A level depends on the node's own mark, its container and its owner, so a seed is
        recomputed from those and its children are recomputed in turn: after every
        ``upserted`` node (an upsert already raised the stored level to the node's own
        mark, so comparing with it would hide a mark the children never saw), and after any
        other node whose level moved. One round reads a whole frontier in one query.
        """
        levels: dict[str, int] = {}  # this pass's answers, ahead of the stored column
        changed: dict[str, int] = {}
        frontier, always = set(seeds), set(upserted)
        for _round in range(_MAX_CONTAINMENT_DEPTH * 2):
            if not frontier:
                break
            rows = self._all(
                f"""
                SELECT n.uri, n.type, n.sensitivity_own, n.sensitivity_eff, n.derived_from, e.target_uri
                FROM node n LEFT JOIN edge e
                  ON e.source_uri = n.uri AND e.edge_type = 'contained_in' AND e.target_uri IS NOT NULL
                WHERE n.uri IN {_JSON_LIST}
                """,  # noqa: S608 — constants only; the uris bind
                [_json(sorted(frontier))],
            )
            above = {str(p) for r in rows for p in (r[4], r[5]) if p is not None} - levels.keys()
            stored_above: dict[str, int] = {}
            if above:
                lookup = f"SELECT uri, sensitivity_eff FROM node WHERE uri IN {_JSON_LIST}"  # noqa: S608 — constants only
                stored_above = {str(u): int(e) for u, e in self._all(lookup, [_json(sorted(above))])}
            fresh: dict[str, int] = {}
            stored: dict[str, int] = {}
            for uri, type_, own_rank, eff_rank, owner, parent in rows:
                level = max(fresh.get(uri, 0), int(own_rank), kind_levels.get(type_, 0))
                for up in (owner, parent):
                    if up is not None and up != uri:
                        level = max(level, levels.get(up, stored_above.get(up, 0)))
                fresh[uri], stored[uri] = level, int(eff_rank)
            moved: list[str] = []  # whose level moved: what they pass it to is next
            for uri, level in fresh.items():
                if level != stored[uri]:
                    changed[uri] = level
                elif uri in changed:  # recomputed back to what is stored
                    del changed[uri]
                if level != levels.get(uri, stored[uri]) or uri in always:
                    moved.append(uri)
                levels[uri] = level
            frontier = self._passes_level_to(moved)
            always = set()
        return changed

    def _passes_level_to(self, uris: Sequence[str]) -> set[str]:
        """What ``uris`` pass a level down to: the nodes contained in them and their inline items."""
        if not uris:
            return set()
        rows = self._all(
            f"""
            SELECT source_uri FROM edge WHERE edge_type = 'contained_in' AND target_uri IN {_JSON_LIST}
            UNION SELECT uri FROM node WHERE derived_from IN {_JSON_LIST}
            """,  # noqa: S608 — constants only; the uris bind
            [_json(uris), _json(uris)],
        )
        return {str(r[0]) for r in rows}

    def take_level_changes(self) -> dict[str, int]:
        """The effective levels that moved since the last call, by uri; clears them."""
        changes = self._level_changes
        self._level_changes = {}
        return changes

    def levels(self, uris: Sequence[str]) -> dict[str, int]:
        """Each indexed uri's effective rank — what the search index stamps a chunk with."""
        if not uris:
            return {}
        rows = self._all(f"SELECT uri, sensitivity_eff FROM node WHERE uri IN {_JSON_LIST}", [_json(uris)])  # noqa: S608 — constants only
        return {str(u): int(r) for u, r in rows}

    def nodes_named(self, text: str, *, visibility: Visibility) -> list[Node]:
        """The nodes that answer to ``text`` as a name, ignoring case: ref, id, title, alias.

        The search name tier. Link resolution stays literal (``resolve``); this is a read
        an agent types, and ``r189`` should find ``R189``. A node whose ``type/id`` is the
        text comes first, then by title.
        """
        key = resolution_key(text)
        if not key:
            return []
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ? AND uri IN (SELECT node_uri FROM node_key WHERE fold = ?)",  # noqa: S608 — a fixed column list, the text binds
            [visibility.ceiling, _fold(key)],
        )
        nodes = [_row_to_node(r) for r in rows]
        lowered = key.lower()
        return sorted(nodes, key=lambda n: (f"{n.type}/{n.id}".lower() != lowered, (n.title or "").lower(), n.uri))

    def recent_nodes(
        self, *, limit: int, visibility: Visibility, types: Sequence[str] | None = None
    ) -> list[tuple[Node, str | None, str | None]]:
        """File-backed nodes, newest ``updated`` first, each with its ``created`` and ``updated`` stamps.

        ``updated`` is the server's write stamp as the indexer recorded it, so the order
        survives a checkout that resets every file's mtime. A node without one sorts
        last; ties fall to the uri, so the answer is total. Derived inline nodes have no
        file and no stamp of their own, and are left out. ``types`` keeps only those kinds.
        """
        kinds = f" AND n.type IN {_JSON_LIST}" if types else ""
        rows = self._all(
            f"SELECT {_NODE_COLUMNS_N}, c.value, p.value FROM node n "  # noqa: S608 — a fixed column list, no caller input
            "LEFT JOIN node_prop p ON p.node_uri = n.uri AND p.key = 'updated' "
            "LEFT JOIN node_prop c ON c.node_uri = n.uri AND c.key = 'created' "
            f"WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?{kinds} ORDER BY p.value DESC NULLS LAST, n.uri LIMIT ?",
            [visibility.ceiling, *([_json(list(types))] if types else []), limit],
        )
        return [(_row_to_node(r[:-2]), r[-2], r[-1]) for r in rows]

    @_whole
    def activity(self, *, since: str, visibility: Visibility) -> Activity:
        """File entities counted per kind, and by ``when_lo`` per day from ``since`` ("2026-01-01") and per month throughout.

        Three grouped reads of one snapshot: the dashboard's tiles, heatmap and growth, from SQL rather than the rows.
        Derived inline nodes are left out, like the recent list.
        """
        base = "FROM node WHERE derived_from IS NULL AND sensitivity_eff <= ?"
        kinds = {str(t): int(c) for t, c in self._all(f"SELECT type, count(*) {base} GROUP BY type", [visibility.ceiling])}
        days: dict[str, dict[str, int]] = {}
        for day, kind, n in self._all(
            f"SELECT substr(when_lo, 1, 10), type, count(*) {base} AND when_lo >= ? GROUP BY 1, 2",
            [visibility.ceiling, f"{since}"],
        ):
            days.setdefault(str(day), {})[str(kind)] = int(n)
        months: dict[str, dict[str, int]] = {}
        for month, kind, n in self._all(
            f"SELECT substr(when_lo, 1, 7), type, count(*) {base} AND when_lo IS NOT NULL GROUP BY 1, 2",
            [visibility.ceiling],
        ):
            months.setdefault(str(month), {})[str(kind)] = int(n)
        return Activity(kinds=kinds, days=days, months=months)

    @_whole
    def overview(
        self,
        *,
        kinds: Sequence[str] | None,
        since: str | None,
        until: str | None,
        min_degree: int,
        limit: int,
        visibility: Visibility,
    ) -> Overview:
        """The ``limit`` most linked file entities among those of ``kinds`` whose own time falls in ``since``..``until``
        (days, both ends in) and that have at least ``min_degree`` links, with the links among them.

        A link runs between two file entities: an inline item counts as the file it sits in, structure
        (``contained_in``) and a reference with nothing at its far end are not links. Degree is counted over the whole
        vault, so a filter chooses what to show and never changes how linked a thing is.
        """
        links = f"""
            WITH link AS (
                SELECT DISTINCT COALESCE(s.derived_from, s.uri) AS a, COALESCE(t.derived_from, t.uri) AS b, e.edge_type AS kind
                FROM edge e
                JOIN node s ON s.uri = e.source_uri
                JOIN node t ON t.uri = e.target_uri
                WHERE e.edge_type <> '{CONTAINED_IN}' AND s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?
            )
        """  # noqa: S608 — a constant edge type; every value binds
        narrow = ""
        args: list[object] = [visibility.ceiling, visibility.ceiling, visibility.ceiling, min_degree]
        if kinds is not None:
            narrow += f" AND n.type IN {_JSON_LIST}"
            args.append(_json(kinds))
        if since is not None:
            narrow += " AND substr(n.when_lo, 1, 10) >= ?"
            args.append(since)
        if until is not None:
            narrow += " AND substr(n.when_lo, 1, 10) <= ?"
            args.append(until)
        rows = self._all(
            f"""{links}
            , deg AS (
                SELECT u, count(*) AS d
                FROM (SELECT a AS u FROM link WHERE a <> b UNION ALL SELECT b FROM link WHERE a <> b)
                GROUP BY u
            )
            SELECT n.uri, COALESCE(NULLIF(n.title, ''), n.id), deg.d
            FROM deg JOIN node n ON n.uri = deg.u
            WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ? AND deg.d >= ?{narrow}
            ORDER BY deg.d DESC, n.uri LIMIT ?
            """,  # noqa: S608 — constant fragments; every value binds
            [*args, limit + 1],
        )
        nodes = [OverviewNode(str(u), str(t), int(d)) for u, t, d in rows[:limit]]
        edges = self._all(
            f"{links} SELECT a, b, kind FROM link WHERE a <> b AND a IN {_JSON_LIST} AND b IN {_JSON_LIST}",  # noqa: S608
            [visibility.ceiling, visibility.ceiling, _json(n.uri for n in nodes), _json(n.uri for n in nodes)],
        )
        return Overview(nodes, [(str(a), str(b), str(k)) for a, b, k in edges], truncated=len(rows) > limit)

    @_whole
    def kind_links(self, *, visibility: Visibility, until: str | None = None) -> dict[tuple[str, str], int]:
        """How many bound references run from one kind to another, as ``(source kind, target kind) → count``.

        An inline item counts as the kind of the file it sits in. A reference with no node at its far end is no link.
        With ``until`` ("2026-07-06") only links between entities whose own time is on or before that day count: the
        vault as it was. One grouped read, for the owner's map of the vault.
        """
        as_of, args = self._as_of(until, "so", "s", "to_", "t")
        rows = self._all(
            f"""
            SELECT COALESCE(so.type, s.type), COALESCE(to_.type, t.type), count(*)
            FROM edge e
            JOIN node s ON s.uri = e.source_uri
            JOIN node t ON t.uri = e.target_uri
            LEFT JOIN node so ON so.uri = s.derived_from
            LEFT JOIN node to_ ON to_.uri = t.derived_from
            WHERE s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?{as_of}
            GROUP BY 1, 2
            """,  # noqa: S608 — constant fragments; every value binds
            [visibility.ceiling, visibility.ceiling, *args],
        )
        return {(str(a), str(b)): int(n) for a, b, n in rows}

    @_whole
    def kind_alone(self, *, visibility: Visibility, until: str | None = None) -> dict[str, int]:
        """Per kind, how many file entities have no link at all, in or out (an inline item counts for its file).

        Kinds with none are left out. With ``until`` only entities on or before that day are counted, against the links
        there were by then. One grouped read, beside :meth:`kind_links`.
        """
        as_of, args = self._as_of(until, "so", "s", "to_", "t")
        dated = ""
        dated_args: list[object] = []
        if until is not None:
            dated = " AND substr(n.when_lo, 1, 10) <= ?"
            dated_args = [until]
        rows = self._all(
            f"""
            WITH ends AS (
                SELECT COALESCE(s.derived_from, s.uri) AS a, COALESCE(t.derived_from, t.uri) AS b
                FROM edge e
                JOIN node s ON s.uri = e.source_uri
                JOIN node t ON t.uri = e.target_uri
                LEFT JOIN node so ON so.uri = s.derived_from
                LEFT JOIN node to_ ON to_.uri = t.derived_from
                WHERE s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?{as_of}
            )
            SELECT n.type, count(*) FROM node n
            WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?{dated}
              AND n.uri NOT IN (SELECT a FROM ends WHERE a <> b UNION SELECT b FROM ends WHERE a <> b)
            GROUP BY n.type
            """,  # noqa: S608 — constant fragments; every value binds
            [visibility.ceiling, visibility.ceiling, *args, visibility.ceiling, *dated_args],
        )
        return {str(kind): int(n) for kind, n in rows}

    @staticmethod
    def _as_of(until: str | None, so: str, s: str, to: str, t: str) -> tuple[str, list[object]]:
        """The condition that both ends of a link, each as its file, are dated on or before ``until``."""
        if until is None:
            return "", []
        day = "substr(COALESCE({o}.when_lo, {n}.when_lo), 1, 10) <= ?"
        return f" AND {day.format(o=so, n=s)} AND {day.format(o=to, n=t)}", [until, until]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]:
        """The nodes whose ``path`` is one of ``rels`` (vault-relative), in no order.

        A lookup rather than a scan: pruning a deleted file used to mean walking
        :meth:`all_nodes` and filtering in Python, which every delete on the write
        path would pay in full.
        """
        if not rels:
            return []
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE path IN {_JSON_LIST}",  # noqa: S608 — a fixed column list; the paths bind
            [_json(rels)],
        )
        return [_row_to_node(r) for r in rows]

    # --- file stamps (unblock-the-loop) -------------------------------------

    def file_stamps(self, rels: Sequence[str] | None = None) -> dict[str, tuple[int, int]]:
        """``path → (size, mtime_ns)`` as each file was last read, for ``rels`` or every file."""
        if rels is None:
            rows = self._all("SELECT path, size, mtime_ns FROM file_stamp")
        else:
            rows = self._all(f"SELECT path, size, mtime_ns FROM file_stamp WHERE path IN {_JSON_LIST}", [_json(rels)])  # noqa: S608 — a constant; the paths bind
        return {path: (size, mtime_ns) for path, size, mtime_ns in rows}

    def set_file_stamps(self, stamps: Mapping[str, tuple[int, int]]) -> None:
        """Record each file's stamp, replacing what was there."""
        if stamps:
            with self._lock:
                self._conn.executemany(
                    "INSERT INTO file_stamp (path, size, mtime_ns) VALUES (?, ?, ?) "
                    "ON CONFLICT (path) DO UPDATE SET size = excluded.size, mtime_ns = excluded.mtime_ns",
                    [(path, size, mtime_ns) for path, (size, mtime_ns) in stamps.items()],
                )

    def delete_file_stamps(self, rels: Sequence[str]) -> None:
        if rels:
            self._exec(f"DELETE FROM file_stamp WHERE path IN {_JSON_LIST}", [_json(rels)])  # noqa: S608 — a constant; the paths bind

    def keep_file_stamps(self, rels: Collection[str]) -> None:
        """Drop every stamp but those of ``rels``: a whole-vault walk met only these files."""
        self._exec(f"DELETE FROM file_stamp WHERE path NOT IN {_JSON_LIST}", [_json(rels)])  # noqa: S608 — a constant; the paths bind

    def nodes_at_uris(self, uris: Sequence[str], *, visibility: Visibility) -> list[Node]:
        """The nodes at ``uris`` that ``visibility`` admits, in no order; a uri with no node is left out."""
        if not uris:
            return []
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE uri IN {_JSON_LIST} AND sensitivity_eff <= ?",  # noqa: S608 — a fixed column list; the uris bind
            [_json(uris), visibility.ceiling],
        )
        return [_row_to_node(r) for r in rows]

    def nodes_under(self, rel_dir: str) -> list[Node]:
        """The nodes whose ``path`` lies under the vault-relative folder ``rel_dir``."""
        prefix = rel_dir.rstrip("/") + "/"
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE substr(path, 1, ?) = ?",  # noqa: S608 — a fixed column list, value bound
            [len(prefix), prefix],
        )
        return [_row_to_node(r) for r in rows]

    def max_numeric_id(self, type_: str) -> int:
        """The largest numeric ``id`` among this type's nodes, or ``0`` when there is none.

        What id-minting asks. The vault walk it replaces read and frontmatter-parsed every
        ``.md`` in the vault on every create, to compute one number the index already holds.

        Non-numeric ids (``morgan``, ``P095``) are not candidates: only an all-digit id is
        cast (a bare ``CAST`` would read ``P095`` as 0 and ``3a`` as 3). Ids are canonical
        here (ADR 0032), so a padded ``085`` is stored as ``85`` and no padding survives to
        confuse the maximum.
        """
        row = self._one(
            "SELECT MAX(CAST(id AS INTEGER)) FROM node WHERE type = ? AND id GLOB '[0-9]*' AND id NOT GLOB '*[^0-9]*'",
            [type_],
        )
        return int(row[0]) if row and row[0] is not None else 0

    def max_handle(self, parent_uri: str) -> int:
        """The largest ``handle`` among the entities directly under ``parent_uri``, or ``0``.

        What handle-minting asks (ADR 0050): a handle counts siblings under one parent, so
        decisions number from 1 in every project.
        """
        row = self._one(
            """
            SELECT MAX(p.num) FROM node_prop p JOIN edge e ON e.source_uri = p.node_uri
            WHERE p.key = 'handle' AND e.edge_type = 'contained_in' AND e.target_uri = ?
            """,
            [parent_uri],
        )
        return int(row[0]) if row and row[0] is not None else 0

    def pending(self) -> list[str]:
        """The uris of every entity holding an attachment whose projection is pending (ADR 0054).

        The projection queue: the job's scheduled backstop enumerates it. Ordered by uri for a
        stable sweep; re-derived from the index each call.
        """
        rows = self._all(
            "SELECT uri FROM node WHERE projection_pending = 1 ORDER BY uri",
        )
        return [r[0] for r in rows]

    @_whole
    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]:
        """Nodes nested inside ``parent_uri`` (the inverse of ``contained_in``).

        Defaults to a transitive rollup (graph-index D-D): a top container reaches
        grandchildren through nested containers. Pass ``transitive=False`` for direct
        children only (e.g. cardinality-per-parent enforcement, which must never count
        a same-typed grandchild against this parent). Delegates to :meth:`query_nodes`
        (no SQL duplication); ``_UNBOUNDED_LIMIT`` stands in for "no limit".
        """
        return self.query_nodes(parent_uri=parent_uri, transitive=transitive, limit=_UNBOUNDED_LIMIT)

    @_whole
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

        Compiles to PARAMETERIZED SQL — every value binds as a ``?`` placeholder.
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
        found = _Filter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=where,
            predicates=(),
            transitive=transitive,
            visibility=FULL,  # an internal enumeration (composition, cardinality); see GraphReads
        )
        clauses, params = list(found.clauses), list(found.params)
        if after_uri is not None:
            clauses.append("n.uri > ?")
            params.append(after_uri)
        sql = found.cte + f"SELECT {_NODE_COLUMNS_N} FROM node n{found.joins}{_where(clauses)} ORDER BY n.uri LIMIT ?"  # noqa: S608 — fixed SQL; values bind
        rows = self._all(sql, [*found.cte_params, *params, limit])
        return [_row_to_node(r) for r in rows]

    @_whole
    def query_page(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        sort: Sort,
        limit: int,
        after: tuple[object, str] | None = None,
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        visibility: Visibility,
    ) -> tuple[list[tuple[Node, object]], int]:
        """One ordered window of nodes, each with its sort value, and the total match count.

        The typed sibling of :meth:`query_nodes` (02-time-and-order). ``predicates`` are
        already checked against the ontology by the caller — this store knows SQL, not
        kinds. The order is ``sort`` then ``uri``, NULLs last both ways, so the window is
        total and ``after = (sort value, uri)`` resumes it by keyset: equal sort values page
        by uri, and a node with no value for the sort field comes after every one that has.
        ``total`` counts the same filter without the keyset. ``edge_type`` narrows a link
        walk; ``within`` keeps only those uris (the entities a text matched).
        """
        found = _Filter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            within=within,
            visibility=visibility,
        )
        base = f"FROM node n{found.joins}{_where(found.clauses)}"
        (total,) = self._one(f"{found.cte}SELECT count(*) {base}", [*found.cte_params, *found.params]) or (0,)
        sort_sql, sort_params = sort.expression()
        keyset, keyset_params = sort.after(after)
        direction = "DESC" if sort.descending else "ASC"
        sql = (
            f"{found.cte}SELECT * FROM (SELECT {_NODE_COLUMNS_N}, {sort_sql} AS sort_key {base}) q"  # noqa: S608 — fixed SQL; values bind
            f"{_where([keyset] if keyset else [])} ORDER BY sort_key {direction} NULLS LAST, uri LIMIT ?"
        )
        rows = self._all(sql, [*found.cte_params, *sort_params, *found.params, *keyset_params, limit])
        timed = sort.kind in {"time", "when"}
        return [(_row_to_node(r[:-1]), from_text(r[-1]) if timed and r[-1] is not None else r[-1]) for r in rows], int(total)

    @_whole
    def facet(
        self,
        facet: FacetOn,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        limit: int = 20,
        visibility: Visibility,
    ) -> list[tuple[str | None, int]]:
        """The match set of :meth:`query_page`'s filter counted by one field.

        Up to ``limit`` ``(value, count)``, count descending then value; an entity with no
        value counts under ``None``; a list field counts each element; a link field's value
        is its target uri (the text as written while it waits).
        """
        found = _Filter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            within=within,
            visibility=visibility,
        )
        join_params: list[object] = []
        if facet.kind == "column":
            if facet.field not in _QUERY_WHERE_FIELDS:
                msg = f"not a node column: {facet.field}"
                raise ValueError(msg)
            value, join = f"n.{facet.field}", ""
        elif facet.kind == "link":
            value = "coalesce(f.target_uri, f.text)"
            join = " LEFT JOIN edge f ON f.source_uri = n.uri AND f.edge_type = ?"
            join_params.append(facet.field)
        else:
            value = "f.value"
            join = " LEFT JOIN node_prop f ON f.node_uri = n.uri AND f.key = ?"
            join_params.append(facet.field)
        sql = (
            f"{found.cte}SELECT {value} AS v, count(DISTINCT n.uri) AS c FROM node n{found.joins}{join}"  # noqa: S608 — fixed SQL; values bind
            f"{_where(found.clauses)} GROUP BY v ORDER BY c DESC, v NULLS LAST LIMIT ?"
        )
        rows = self._all(sql, [*found.cte_params, *join_params, *found.params, limit])
        return [(None if v is None else str(v), int(c)) for v, c in rows]

    @_whole
    def match_uris(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        visibility: Visibility,
    ) -> set[str]:
        """Every uri :meth:`query_page`'s filter matches — the candidates a text is ranked over."""
        found = _Filter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            visibility=visibility,
        )
        sql = f"{found.cte}SELECT n.uri FROM node n{found.joins}{_where(found.clauses)}"  # noqa: S608 — fixed SQL; values bind
        return {str(r[0]) for r in self._all(sql, [*found.cte_params, *found.params])}

    @_whole
    def field_values(self, uris: Sequence[str], props: Sequence[str], links: Sequence[str]) -> dict[str, dict[str, list[str]]]:
        """Each node's values of ``props`` (its ``node_prop`` text) and of ``links`` (the
        target uri, or the text while the link waits) — what a row summary is built from,
        with no file opened."""
        out: dict[str, dict[str, list[str]]] = {}
        if not uris:
            return out
        if props:
            for uri, key, value in self._all(
                f"SELECT node_uri, key, value FROM node_prop WHERE node_uri IN {_JSON_LIST} AND key IN {_JSON_LIST} "  # noqa: S608 — constants only; values bind
                "ORDER BY node_uri, key, value",
                [_json(uris), _json(props)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(str(value))
        if links:
            for uri, key, value in self._all(
                "SELECT source_uri, edge_type, coalesce(target_uri, text) FROM edge "  # noqa: S608 — constants only; values bind
                f"WHERE source_uri IN {_JSON_LIST} AND edge_type IN {_JSON_LIST} ORDER BY source_uri, edge_type, key",
                [_json(uris), _json(links)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(str(value))
        return out

    @_whole
    def child_counts(self, uris: Sequence[str], *, visibility: Visibility) -> dict[str, int]:
        """How many entities ``visibility`` admits each of ``uris`` directly contains — one
        query for a whole response."""
        if not uris:
            return {}
        rows = self._all(
            "SELECT e.target_uri, count(DISTINCT e.source_uri) FROM edge e JOIN node c ON c.uri = e.source_uri "  # noqa: S608 — constants only; values bind
            f"WHERE e.edge_type = 'contained_in' AND e.target_uri IN {_JSON_LIST} AND c.sensitivity_eff <= ? GROUP BY e.target_uri",
            [_json(uris), visibility.ceiling],
        )
        return {str(u): int(n) for u, n in rows}

    @_whole
    def nodes_prefixed(self, text: str, *, visibility: Visibility, limit: int | None = 20) -> list[Node]:
        """Nodes whose title or an alias starts with ``text``, ignoring case, and is not
        ``text`` itself — the name tier's prefix half, served from ``node_key``. ``None``
        is every one: a tier that is counted is never cut before its filters run.

        A key that goes on from ``text`` with ``:`` or ``/`` is a code under it
        (``P160:S102`` under ``P160``), not a name for it (a2kay-p0h0.16)."""
        key = _fold(text.strip())
        if not key:
            return []
        rows = self._all(
            f"SELECT {_NODE_COLUMNS} FROM node WHERE derived_from IS NULL AND sensitivity_eff <= ? AND uri IN "  # noqa: S608 — a fixed column list, the text binds
            "(SELECT node_uri FROM node_key WHERE substr(fold, 1, ?) = ? AND fold <> ? AND substr(fold, ?, 1) NOT IN (':', '/')) "
            "ORDER BY py_lower(coalesce(title, id)), uri LIMIT ?",
            [visibility.ceiling, len(key), key, key, len(key) + 1, -1 if limit is None else limit],
        )
        return [_row_to_node(r) for r in rows]

    @_whole
    def aliases_matching(self, uris: Sequence[str], text: str) -> dict[str, str]:
        """Per node, the alias that ``text`` names exactly, else one it is a prefix of.

        A key that is the node's ref, id or title is not an alias: a row the title found
        names none. Alias spelling as the file wrote it (``P168``), first by spelling.
        """
        key = _fold(resolution_key(text))
        if not uris or not key:
            return {}
        marks = ",".join("?" * len(uris))
        rows = self._all(
            f"SELECT k.node_uri, k.key, k.fold, n.type, n.id, n.title FROM node_key k JOIN node n ON n.uri = k.node_uri "  # noqa: S608 — placeholders only
            f"WHERE k.node_uri IN ({marks}) AND substr(k.fold, 1, ?) = ? ORDER BY k.fold <> ?, k.key",
            [*uris, len(key), key, key],
        )
        out: dict[str, str] = {}
        by_own: set[str] = set()
        for uri, alias, fold, type_, id_, title in rows:
            if fold in {_fold(resolution_key(x)) for x in (f"{type_}/{id_}", id_, title) if x}:
                by_own.add(uri)
            elif uri not in out:
                out[uri] = alias
        return {uri: alias for uri, alias in out.items() if uri not in by_own}

    @_whole
    def link_ends(self, uri: str, *, visibility: Visibility) -> list[LinkEnd]:
        """Every edge into and out of ``uri`` with the node at its other end — one query,
        titles joined from the nodes, so a read lists its links without a read per row.

        An end ``visibility`` does not admit keeps its ref and level and loses its title: the
        caller shows it as a stub (entity-sensitivity D9)."""
        rows = self._all(
            """
            SELECT 'out', e.edge_type, e.key, e.text, e.origin, e.target_uri, n.type, n.title, n.derived_from IS NOT NULL,
                   coalesce(n.sensitivity_eff, 0)
            FROM edge e LEFT JOIN node n ON n.uri = e.target_uri WHERE e.source_uri = ?
            UNION ALL
            SELECT 'in', e.edge_type, e.key, e.text, e.origin, e.source_uri, n.type, n.title, n.derived_from IS NOT NULL,
                   coalesce(n.sensitivity_eff, 0)
            FROM edge e LEFT JOIN node n ON n.uri = e.source_uri WHERE e.target_uri = ?
            """,
            [uri, uri],
        )
        return [
            LinkEnd(
                dir=cast("Literal['in', 'out']", d),
                edge_type=t,
                key=k,
                text=x,
                origin=cast("Origin", o),
                other=other,
                other_type=other_kind,
                other_title=title if visibility.admits(int(level)) else None,
                other_derived=bool(derived),
                other_level=int(level),
            )
            for d, t, k, x, o, other, other_kind, title, derived, level in rows
        ]

    @_whole
    def ancestors(self, uri: str, *, visibility: Visibility) -> list[Node]:
        """The containment chain of ``uri``, root first, its parent last.

        A cycle or a chain past the containment depth bound ends the walk; it never fails. An
        ancestor ``visibility`` does not admit comes back with no title (a stub).
        """
        chain: list[Node] = []
        seen = {uri}
        current = uri
        for _ in range(_MAX_CONTAINMENT_DEPTH):
            row = self._one(
                "SELECT target_uri FROM edge WHERE source_uri = ? AND edge_type = 'contained_in' AND target_uri IS NOT NULL "
                "ORDER BY target_uri LIMIT 1",
                [current],
            )
            if row is None or row[0] in seen:
                break
            node = self.get_node(row[0])
            if node is None:
                break
            chain.append(node if visibility.admits(node.sensitivity_eff) else replace(node, title=None))
            seen.add(node.uri)
            current = node.uri
        return list(reversed(chain))

    def created_with(self, type_: str, fingerprint: str, *, since: datetime) -> list[str]:
        """Uris of ``type_`` whose create fingerprint is ``fingerprint``, created at or after
        ``since`` — naive UTC, as the store's ``created`` stamp is held."""
        rows = self._all(
            "SELECT n.uri FROM node n WHERE n.type = ? AND n.create_fp = ? AND EXISTS "
            "(SELECT 1 FROM node_prop p WHERE p.node_uri = n.uri AND p.key = 'created' AND p.t_lo >= ?) ORDER BY n.uri",
            [type_, fingerprint, since],
        )
        return [str(r[0]) for r in rows]

    # --- edges -------------------------------------------------------------

    def same_body(self, type_: str, digest: str) -> list[str]:
        """The uris of the entities of ``type_`` whose body digests to ``digest``."""
        return [r[0] for r in self._all("SELECT uri FROM node WHERE type = ? AND body_digest = ? ORDER BY uri", [type_, digest])]

    def upsert_edge(self, edge: Edge) -> None:
        """Insert ``edge``, or keep the row that already has its identity.

        Identity is ``(source_uri, edge_type, key)``, every part set, so ``ON CONFLICT``
        finds it exactly (edge-lifecycle). The same name written twice in one body is one
        row, and the first place it was written stays its span; a target already bound
        is kept unless this emit carries one.
        """
        self._exec(
            f"""
            INSERT INTO edge ({_EDGE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (source_uri, edge_type, key) DO UPDATE SET
                target_uri = COALESCE(excluded.target_uri, target_uri),
                source_span = COALESCE(source_span, excluded.source_span)
            """,  # noqa: S608 — a fixed column list; every value binds
            [edge.source_uri, edge.edge_type, edge.key, edge.text, edge.origin, edge.target_uri, edge.source_span],
        )
        self._written.add(edge.source_uri)
        if edge.edge_type == CONTAINED_IN:
            self._moved.add(edge.source_uri)

    def edge_count(self) -> int:
        """How many edges the graph holds."""
        row = self._one("SELECT count(*) FROM edge")
        return int(row[0]) if row else 0

    def delete_edges_from(self, source_uri: str) -> None:
        """Remove every edge originating from ``source_uri`` — used before
        re-indexing a single entity to drop stale links."""
        if self._one("SELECT 1 FROM edge WHERE source_uri = ? AND edge_type = 'contained_in'", [source_uri]):
            self._moved.add(source_uri)
        self._exec("DELETE FROM edge WHERE source_uri = ?", [source_uri])

    def _edges(self, where: str, params: Sequence[object] = ()) -> list[Edge]:
        rows = self._all(
            f"SELECT {_EDGE_COLUMNS} FROM edge WHERE {where} ORDER BY source_uri, edge_type, key",  # noqa: S608 — callers pass fixed predicates; values bind
            list(params),
        )
        return [_row_to_edge(r) for r in rows]

    def backlinks(self, target_uri: str) -> list[Edge]:
        return self._edges("target_uri = ?", [target_uri])

    def outgoing(self, source_uri: str) -> list[Edge]:
        return self._edges("source_uri = ?", [source_uri])

    def edges_of_type(
        self,
        edge_type: str,
        *,
        source_type: str | None = None,
        limit: int,
        after: tuple[str, str] | None = None,
        visibility: Visibility,
    ) -> list[Edge]:
        """One keyset page of edges of ``edge_type``, ordered by ``(source_uri, key)``.

        ``source_type`` keeps only edges whose source node is of that kind. ``after`` is
        the ``(source_uri, key)`` of the last edge of the previous page. An edge with an end
        ``visibility`` does not admit is left out before ``limit`` cuts, so a page and its
        cursor come from the same rows.
        """
        where = [
            "e.edge_type = ?",
            "coalesce((SELECT s.sensitivity_eff FROM node s WHERE s.uri = e.source_uri), 0) <= ?",
            "(e.target_uri IS NULL OR coalesce((SELECT t.sensitivity_eff FROM node t WHERE t.uri = e.target_uri), 0) <= ?)",
        ]
        params: list[object] = [edge_type, visibility.ceiling, visibility.ceiling]
        if source_type is not None:
            where.append("EXISTS (SELECT 1 FROM node n WHERE n.uri = e.source_uri AND n.type = ?)")
            params.append(source_type)
        if after is not None:
            where.append("(e.source_uri, e.key) > (?, ?)")
            params.extend(after)
        cols = ", ".join(f"e.{c.strip()}" for c in _EDGE_COLUMNS.split(","))
        rows = self._all(
            f"SELECT {cols} FROM edge e WHERE {' AND '.join(where)} ORDER BY e.source_uri, e.key LIMIT ?",  # noqa: S608 — fixed predicates; values bind
            [*params, limit],
        )
        return [_row_to_edge(r) for r in rows]

    def pending_edges(self) -> list[Edge]:
        """Every written reference still waiting for a target, however it was spelled.

        A bare name in a declared field waits here too — it binds when its target is
        created — though it is never reported as broken; :meth:`broken_refs` is the
        reportable subset.
        """
        return self._edges(f"target_uri IS NULL AND origin IN {_AUTHORED_SQL}")

    def broken_refs(self) -> list[Edge]:
        """Waiting references written as ``[[wikilinks]]`` (generic-edge-extraction,
        MODIFIED "Broken refs"). A bare name waiting for its target is a forward
        reference, not a broken link, so it is left out."""
        return self._edges("target_uri IS NULL AND origin = 'wikilink'")

    def waiting_refs(self) -> list[Edge]:
        """Link fields naming no entity yet: kept as text at write, bound when one appears
        (a2kay-p0h0.70). Not broken by design, but reported, or they wait unseen forever."""
        return self._edges("target_uri IS NULL AND origin = 'frontmatter_ref'")

    def broken_refs_seen(self, *, visibility: Visibility) -> list[Edge]:
        """:meth:`broken_refs` written by entities ``visibility`` admits — what an agent may
        list and count (entity-sensitivity D7). The listing and the ``intro`` count share it."""
        return self._edges(
            "target_uri IS NULL AND origin = 'wikilink' AND source_uri IN (SELECT uri FROM node WHERE sensitivity_eff <= ?)",
            [visibility.ceiling],
        )

    # --- RefResolver protocol (consumed by ValidationService) -------------

    @_whole
    def resolve(
        self,
        link_text: str,
        source_type: str,
        *,
        kinds: Collection[str] | None = None,
        scope: str | None = None,
    ) -> tuple[str | None, list[tuple[str, float]]]:
        """Resolve ``link_text`` to a node URI.

        The text is normalized by :func:`~a2kay.core.uri.resolution_key` and matched
        against ``node_key``, which holds every key a node answers to, normalized by the
        same function (``type/id``, id, title, aliases, legal name, handle — ADR 0030, 0050).
        A ``type/id`` anchor is exact and unambiguous across types, and ``[[085]]`` binds
        id 85. ``kinds`` narrows the candidates to those types (a ``link[org]``
        field looks only among orgs).

        Any other text is a *name*, read lexically (:mod:`a2kay.core.scope`): ``scope`` is
        the ref of the entity writing (what sits under it is the first level) or of the
        parent a new entity will sit under, and the first level outward with exactly one
        match binds; a level with several is ambiguous and stays waiting (ADR 0006).
        ``None``: nobody is writing, so the vault root first, then a unique match anywhere.
        Derived nodes answer to no key, so an inline item is never a match.

        Returns ``(uri, candidates)``; ``candidates`` is non-empty only on ambiguity.
        """
        del source_type  # the scope arrives as `kinds`; kept for the RefResolver protocol
        key = resolution_key(link_text)
        bound, several = self._choose(key, self._candidates(key, kinds), scope, {})
        if bound is None and not several:
            # Nothing answers to the text as a name: it may be a placement path (``person/robin/docs/rota``).
            along = [u for u in self.along_path(key) if not kinds or u.split("/")[-2] in kinds]
            return (along[0], []) if len(along) == 1 else (None, [(u, 1.0) for u in along])
        return bound, several

    @_whole
    def along_path(self, text: str) -> list[str]:
        """The uris a placement path spells: ``type/parent/…/id``, the entity ``id`` that sits under ``type/parent``.

        A child is addressed by its own ``type/id``; the path its file sits at names the same entity by
        the ancestor it hangs from (``person/robin/docs/rota`` is ``doc/rota`` under ``person/robin``) and
        its id. The folders between are placement, not identity, and are ignored. Fewer than three
        segments is no path: ``type/id`` is exact and a lone name is a name. Sorted; empty for no match.
        """
        parts = text.strip().split("/")
        if len(parts) < 3 or not all(parts):
            return []
        head = resolution_key(f"{parts[0]}/{parts[1]}")
        rows = self._all("SELECT uri FROM node WHERE id = ? AND derived_from IS NULL ORDER BY uri", [canonical_id(parts[-1])])
        parents: dict[str, str] = {}
        found: list[str] = []
        for (uri,) in rows:
            ref = anchor_of(uri)
            seen = {ref}
            while ref:
                self._learn_parents([ref], parents)
                ref = parents.get(ref, "")
                if ref in seen:
                    break
                seen.add(ref)
                if ref == head:
                    found.append(uri)
                    break
        return found

    def _candidates(self, key: str, kinds: Collection[str] | None) -> list[str]:
        sql = "SELECT DISTINCT k.node_uri FROM node_key k"
        params: list[str] = []
        if kinds:
            sql += f" JOIN node n ON n.uri = k.node_uri AND n.type IN ({', '.join('?' for _ in kinds)})"
            params.extend(kinds)
        sql += " WHERE k.key = ? ORDER BY k.node_uri"
        return [r[0] for r in self._all(sql, [*params, key])]

    def _choose(
        self, key: str, uris: Sequence[str], scope: str | None, parents: dict[str, str]
    ) -> tuple[str | None, list[tuple[str, float]]]:
        """The match among ``uris`` for ``key``: an exact ``type/id`` binds, a name is read from ``scope`` outward.

        ``parents`` caches each ref's parent ref across one binding pass.
        """
        exact = [u for u in uris if anchor_of(u) == key]
        if exact:
            return exact[0], []
        if len(uris) == 1 and scope is None:
            return uris[0], []
        refs = [anchor_of(u) for u in uris]
        self._learn_parents(refs, parents)
        bound, several = lexical.choose(
            {ref: parents.get(ref, "") for ref in refs}, levels=None if scope is None else self._levels(scope, parents)
        )
        return (uri_of(bound) if bound is not None else None), [(uri_of(r), 1.0) for r in several]

    @_whole
    def pick(self, uris: Sequence[str], scope: str | None) -> tuple[str | None, list[str]]:
        """The one of ``uris`` a name means from ``scope`` (see :meth:`resolve`), else the ambiguous ones."""
        refs = [anchor_of(u) for u in uris]
        parents: dict[str, str] = {}
        self._learn_parents(refs, parents)
        bound, several = lexical.choose(
            {ref: parents.get(ref, "") for ref in refs}, levels=None if scope is None else self._levels(scope, parents)
        )
        return (uri_of(bound) if bound is not None else None), [uri_of(r) for r in several]

    def _learn_parents(self, refs: Sequence[str], parents: dict[str, str]) -> None:
        """Fill ``parents`` (ref → the ref of what contains it, ``""`` for none) for ``refs``."""
        unknown = [r for r in refs if r not in parents]
        if not unknown:
            return
        rows = self._all(
            f"SELECT source_uri, target_uri FROM edge WHERE edge_type = 'contained_in' AND source_uri IN {_JSON_LIST}",  # noqa: S608 — constants only
            [_json(uri_of(r) for r in unknown)],
        )
        parents.update(dict.fromkeys(unknown, ""))
        parents.update({anchor_of(s): anchor_of(t) for s, t in rows if t is not None})

    def _levels(self, scope: str, parents: dict[str, str]) -> list[str]:
        """``scope`` and every scope around it, innermost first, ending with the vault root."""
        levels: list[str] = []
        ref = scope
        while ref and ref not in levels:
            levels.append(ref)
            self._learn_parents([ref], parents)
            ref = parents.get(ref, "")
        return [*levels, ""]

    def _container_at_path(self, rel_path_prefix: str, container_types: Collection[str]) -> str | None:
        """The container entity that OWNS the directory ``rel_path_prefix``, if indexed.

        The parent of a child whose ``file_pattern`` carries a ``{parent_path}``
        capture. Two conditions, and both were missing from the "path under the prefix,
        ``LIMIT 1``" lookup this replaces:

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
        (``EntityType.shape``) — asked, rather than inferred from a filename
        convention. Ordered, so the answer does not depend on scan order.
        """
        if not container_types:
            return None
        placeholders = ", ".join("?" for _ in container_types)
        rows = self._all(
            f"""
            SELECT uri FROM node
            WHERE substr(path, 1, ?) = ?
              AND instr(substr(path, ?), '/') = 0
              AND type IN ({placeholders})
            ORDER BY path LIMIT 1
            """,  # noqa: S608 — placeholders only; every value binds
            [len(rel_path_prefix) + 1, f"{rel_path_prefix}/", len(rel_path_prefix) + 2, *container_types],
        )
        return str(rows[0][0]) if rows else None

    def bind_all_pending(self, scopes: Mapping[tuple[str, str], Collection[str]] | None = None, *, everything: bool = False) -> int:
        """Bind every waiting reference that now has exactly one match. Returns the count.

        The whole resolution step, owned by the store. Extraction emits rows keyed on the
        text as written and this runs once after the walk, so a unit's output is a
        function of its own file and nothing else.

        ``scopes`` maps ``(source kind, edge_type)`` to the kinds that field accepts —
        built from the ontology by the indexer, so the store imports none. A pair with no
        scope (a body mention, an undeclared field, ``link[any]``) looks in every kind.
        A name is read from where it is written (:meth:`resolve`), so a waiting reference is
        resolved per source entity; the entities that answer to a key are looked up once.

        Only the references whose answer this pass could have changed are tried (a2kay-1mdi).
        A reference is answered from its text, its writer's place in the containment tree and
        the entities that answer to that text, so the ones tried are those written or
        unbound this pass, those naming a key that a node gained or lost, and those whose
        writer or candidates sit under a container that moved. A reference to a page nobody
        wrote waits forever, and trying every one on every write made a write cost the
        vault. ``everything`` (a whole-vault walk), the first bind in a process and a change
        of ``scopes`` try every waiting reference.
        """
        under = tuple(sorted((pair, tuple(sorted(kinds))) for pair, kinds in (scopes or {}).items()))
        whole = everything or under != self._bound_under
        # A name is read from where it is written, so a node that changed container is seen
        # from elsewhere than before, and reads from elsewhere: a reference bound to it, or
        # past it to a namesake that was out of sight, and the ones it writes, bind differently
        # now. Its subtree moved with it.
        below = self._below(self._moved)
        self._unbind(targets=sorted(self._changed_nodes), keys=sorted(self._changed_keys | self._keys_of_many(below)), sources=below)
        waiting = f"""
            SELECT DISTINCT e.source_uri, n.type, e.edge_type, e.key
            FROM {{rows}} JOIN node n ON n.uri = e.source_uri
            WHERE e.target_uri IS NULL AND e.origin IN {_AUTHORED_SQL}
            """  # noqa: S608 — a constant predicate only
        if whole:
            groups = self._all(waiting.format(rows="edge e"))
        else:
            keys = self._changed_keys | self._keys_of_many(below)
            # Driven from the lists (CROSS JOIN fixes the order): left to itself the planner
            # reads every waiting row and filters, which is the cost this removes.
            groups = self._all(
                waiting.format(rows="json_each(?) j CROSS JOIN edge e ON e.source_uri = j.value")
                + " UNION "
                + waiting.format(rows="json_each(?) j CROSS JOIN edge e ON e.key = j.value"),
                [_json(sorted(self._written | below)), _json(sorted(keys))],
            )
        bindings: list[tuple[str, str, str, str]] = []
        found: dict[tuple[str, tuple[str, ...]], list[str]] = {}
        parents: dict[str, str] = {}
        for source_uri, source_type, edge_type, key in groups:
            accepted = (scopes or {}).get((source_type, edge_type))
            candidates = found.setdefault((key, tuple(sorted(accepted or ()))), self._candidates(key, accepted))
            uri, _several = self._choose(key, candidates, anchor_of(source_uri), parents)
            if uri:
                bindings.append((source_uri, edge_type, key, uri))
        bound = self._bind(bindings)
        # Only now is what this pass touched settled: a pass that raised above leaves it owed to the next.
        self._changed_nodes.clear()
        self._changed_keys.clear()
        self._written.clear()
        self._bound_under = under
        return bound

    def _keys_of_many(self, uris: Collection[str]) -> set[str]:
        if not uris:
            return set()
        return {str(r[0]) for r in self._all(f"SELECT key FROM node_key WHERE node_uri IN {_JSON_LIST}", [_json(uris)])}  # noqa: S608 — constants only

    def _below(self, uris: Collection[str]) -> set[str]:
        """``uris`` and everything contained in them, at any depth (bounded like every descent)."""
        if not uris:
            return set()
        rows = self._all(
            f"""
            WITH RECURSIVE below(uri, depth) AS (
                SELECT value, 0 FROM json_each(?)
                UNION
                SELECT e.source_uri, b.depth + 1 FROM edge e JOIN below b ON e.target_uri = b.uri
                WHERE e.edge_type = 'contained_in' AND b.depth < {_MAX_CONTAINMENT_DEPTH}
            )
            SELECT DISTINCT uri FROM below
            """,  # noqa: S608 — a constant depth only; the uris bind
            [_json(sorted(uris))],
        )
        return {str(r[0]) for r in rows}

    def nodes_missing_containment(
        self, nestable_types: Collection[str], container_types: Collection[str] = (), *, everything: bool = False
    ) -> list[tuple[str, str, str]]:
        """``(uri, type, path)`` for each file-backed node of a NESTABLE type with no
        ``contained_in`` edge that this pass may have given one.

        A child is indexed once and then skipped forever by the content-hash check, so
        the moment its parent appears is a moment the child is NOT being walked. The
        walk alone can therefore never bind it, which is why this asks beyond the walk:
        the nodes upserted since the last bind, the nodes whose edges were cleared to be
        derived again (an unchanged file walked by a pass that skips nothing), and the nodes in the folder of each
        container upserted since — the only two ways a node gains a container
        (a2kay-1mdi: asking every node cost the vault on every write). ``everything``
        (a whole-vault walk), the first ask in a process and a change of the types ask every node.

        ``nestable_types`` are the types whose ``file_pattern`` carries a
        ``{parent_path}`` — without that filter a flat vault returns EVERY node on
        every write, since a top-level entity has no container and never will.
        """
        if not nestable_types:
            return []
        placeholders = ", ".join("?" for _ in nestable_types)
        missing = f"""
            SELECT n.uri, n.type, n.path FROM {{rows}}
            WHERE n.path IS NOT NULL AND n.derived_from IS NULL
              AND +n.type IN ({placeholders}) AND {{within}}
              AND NOT EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = 'contained_in')
            """  # noqa: S608 — placeholders only; every value binds
        under = (tuple(sorted(nestable_types)), tuple(sorted(container_types)))
        whole = everything or under != self._contained_under
        self._asked_under = under  # taken as asked once the pass derives, not before it has bound anything
        if whole:
            rows = self._all(missing.format(rows="node n", within="1"), list(nestable_types))
            return [(r[0], r[1], r[2]) for r in rows]
        found: dict[str, tuple[str, str, str]] = {}
        # `+n.type` keeps the planner off the type index, which reads every node of the kind.
        for r in self._all(
            missing.format(rows="json_each(?) j CROSS JOIN node n ON n.uri = j.value", within="1"),
            # A node whose edges were cleared to be derived again lost its container with them, upserted or not.
            [_json(sorted(self._upserted | self._moved)), *nestable_types],
        ):
            found[r[0]] = (r[0], r[1], r[2])
        paths: list[tuple[Any, ...]] = (
            self._all(
                f"SELECT path FROM node WHERE uri IN {_JSON_LIST} AND path IS NOT NULL AND type IN ({', '.join('?' for _ in container_types)})",  # noqa: S608, E501 — constants and placeholders only
                [_json(sorted(self._upserted)), *container_types],
            )
            if container_types
            else []
        )
        for row in paths:
            folder = str(row[0]).rpartition("/")[0]
            low, high = (f"{folder}/", f"{folder}0") if folder else ("", "\U0010ffff")  # "0" is the character after "/"
            for r in self._all(missing.format(rows="node n", within="n.path >= ? AND n.path < ?"), [*nestable_types, low, high]):
                found[r[0]] = (r[0], r[1], r[2])
        return list(found.values())

    def bind_containment(self, pairs: Iterable[tuple[str, str]], container_types: Collection[str]) -> int:
        """Emit a ``contained_in`` edge for each ``(child_uri, parent_path)``. Returns the count.

        Containment resolves by PATH, not by name, so it is not a waiting reference: the
        row is written already bound, with the parent's path as its key. It is still a
        lookup against other entities' rows, so it runs here, after the walk, rather than
        inside extraction. Distinct paths are looked up once: a project's twenty children
        all name the same parent.

        A child whose parent is not indexed yet gets NO edge, rather than a wrong one.
        """
        bound = 0
        cache: dict[str, str | None] = {}
        for child_uri, parent_path in pairs:
            if parent_path not in cache:
                cache[parent_path] = self._container_at_path(parent_path, container_types)
            parent_uri = cache[parent_path]
            if parent_uri is not None and parent_uri != child_uri:
                self.upsert_edge(
                    Edge(
                        source_uri=child_uri,
                        edge_type=CONTAINED_IN,
                        key=parent_path,
                        text=parent_path,
                        origin="contained_in",
                        target_uri=parent_uri,
                    ),
                )
                bound += 1
        return bound

    def _bind(self, bindings: Sequence[tuple[str, str, str, str]]) -> int:
        """Set the target of every waiting ``(source, edge_type, key)`` row — one
        statement. Only ``target_uri`` changes; how the reference was written stays."""
        if not bindings:
            return 0
        # One keyed update per binding, on the edge's key: a join against the list let the
        # planner read every waiting row to find them (a2kay-1mdi).
        with self._lock:
            cursor = self._conn.executemany(
                f"""
                UPDATE edge SET target_uri = ?
                WHERE source_uri = ? AND edge_type = ? AND key = ? AND target_uri IS NULL AND origin IN {_AUTHORED_SQL}
                """,  # noqa: S608 — constants only; every value binds
                [(uri, source, edge_type, key) for source, edge_type, key, uri in bindings],
            )
            return cursor.rowcount


#: The node columns that hold a time, as text in the file and a ``datetime`` on a Node.
_NODE_TIME_COLUMNS = frozenset({"when_lo", "when_hi"})


def _row_to_node(row: tuple[Any, ...]) -> Node:
    """A ``node`` row, selected as :data:`_NODE_COLUMN_NAMES`, back into a :class:`Node`.

    Positional, so every SELECT here goes through that one column list. It used to be
    spelled out at each of the five call sites, which is four chances for a new column to
    reach the table and never the model. A time column is parsed back here, once.
    """
    values = dict(zip(_NODE_COLUMN_NAMES, row, strict=True))
    for column in _NODE_TIME_COLUMNS:
        if values[column] is not None:
            values[column] = from_text(values[column])
    values["projection_pending"] = bool(values["projection_pending"])
    return Node(**values)


def _row_to_edge(row: tuple[Any, ...]) -> Edge:
    source_uri, edge_type, key, text, origin, target_uri, source_span = row
    return Edge(
        source_uri=source_uri,
        edge_type=edge_type,
        key=key,
        text=text,
        origin=cast("Origin", origin),
        target_uri=target_uri,
        source_span=source_span,
    )


class GraphReads(Protocol):
    """What a caller that only reads the graph may ask (architecture review candidate 4).

    The graph router, the meta and search routers, the discovery presenters, ``Retrieval``
    and the evidence matcher hold the store as this. None of them writes, and holding
    the narrower type makes a write from one of them a type error rather than a habit.
    Maintenance verbs (``admin``) and the indexer hold the concrete store.

    Every read that enumerates, ranks, counts or titles takes a ``visibility`` with no
    default (entity-sensitivity D5): the type checker names each caller, and each chooses.
    Point lookups (``get_node``, ``resolve``) and edge lists (``backlinks``, ``outgoing``)
    do not; their nodes carry ``sensitivity`` and an agent-facing caller joins through a
    read that filters.
    """

    def get_node(self, uri: str) -> Node | None: ...
    def all_nodes(self, *, visibility: Visibility) -> list[Node]: ...
    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]: ...
    def nodes_at_uris(self, uris: Sequence[str], *, visibility: Visibility) -> list[Node]: ...
    def nodes_named(self, text: str, *, visibility: Visibility) -> list[Node]: ...
    def along_path(self, text: str) -> list[str]: ...
    def recent_nodes(
        self, *, limit: int, visibility: Visibility, types: Sequence[str] | None = None
    ) -> list[tuple[Node, str | None, str | None]]: ...
    def levels(self, uris: Sequence[str]) -> dict[str, int]: ...
    def activity(self, *, since: str, visibility: Visibility) -> Activity: ...
    def kind_links(self, *, visibility: Visibility, until: str | None = None) -> dict[tuple[str, str], int]: ...
    def kind_alone(self, *, visibility: Visibility, until: str | None = None) -> dict[str, int]: ...
    def overview(
        self, *, kinds: Sequence[str] | None, since: str | None, until: str | None, min_degree: int, limit: int, visibility: Visibility
    ) -> Overview: ...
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
    ) -> list[Node]: ...
    def query_page(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        sort: Sort,
        limit: int,
        after: tuple[object, str] | None = None,
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        visibility: Visibility,
    ) -> tuple[list[tuple[Node, object]], int]: ...
    def facet(
        self,
        facet: FacetOn,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        limit: int = 20,
        visibility: Visibility,
    ) -> list[tuple[str | None, int]]: ...
    def field_values(self, uris: Sequence[str], props: Sequence[str], links: Sequence[str]) -> dict[str, dict[str, list[str]]]: ...
    def match_uris(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        visibility: Visibility,
    ) -> set[str]: ...
    def link_ends(self, uri: str, *, visibility: Visibility) -> list[LinkEnd]: ...
    def child_counts(self, uris: Sequence[str], *, visibility: Visibility) -> dict[str, int]: ...
    def nodes_prefixed(self, text: str, *, visibility: Visibility, limit: int | None = ...) -> list[Node]: ...
    def aliases_matching(self, uris: Sequence[str], text: str) -> dict[str, str]: ...
    def ancestors(self, uri: str, *, visibility: Visibility) -> list[Node]: ...
    def created_with(self, type_: str, fingerprint: str, *, since: datetime) -> list[str]: ...
    def same_body(self, type_: str, digest: str) -> list[str]: ...
    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]: ...
    def backlinks(self, target_uri: str) -> list[Edge]: ...
    def outgoing(self, source_uri: str) -> list[Edge]: ...
    def pending(self) -> list[str]: ...
    def pending_edges(self) -> list[Edge]: ...
    def edges_of_type(
        self, edge_type: str, *, source_type: str | None = None, limit: int, after: tuple[str, str] | None = None, visibility: Visibility
    ) -> list[Edge]: ...
    def broken_refs(self) -> list[Edge]: ...
    def broken_refs_seen(self, *, visibility: Visibility) -> list[Edge]: ...
    def waiting_refs(self) -> list[Edge]: ...
    def resolve(
        self, link_text: str, source_type: str, *, kinds: Collection[str] | None = None, scope: str | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]: ...
    def props_for(self, uri: str) -> dict[str, list[str]]: ...
    def edge_count(self) -> int: ...
    def max_numeric_id(self, type_: str) -> int: ...
    def max_handle(self, parent_uri: str) -> int: ...
    def pick(self, uris: Sequence[str], scope: str | None) -> tuple[str | None, list[str]]: ...


class GraphWrites(Protocol):
    """What the extraction pass may do to the graph: emit rows, never read.

    ``_index_edges_for`` and the edge rules it calls see one entity's file and emit its
    edges pending; binding happens once after the walk (a2kay-i7v). Holding the store as
    this makes a read during extraction a type error; the refusing-store test in
    ``test_extraction_never_resolves.py`` still catches one reached some other way.
    """

    def upsert_edge(self, edge: Edge) -> None: ...
    def set_prop(
        self, node_uri: str, key: str, value: str, *, num: float | None = None, t_lo: datetime | None = None, t_hi: datetime | None = None
    ) -> None: ...


__all__ = [
    "AUTHORED",
    "CONTAINED_IN",
    "MENTION",
    "REFERENCES",
    "ROOTS",
    "SCHEMA_VERSION",
    "Edge",
    "FacetOn",
    "GraphReads",
    "GraphStore",
    "GraphWrites",
    "LinkEnd",
    "Node",
    "Operator",
    "Origin",
    "Predicate",
    "Prop",
    "Sort",
    "ValueKind",
]
