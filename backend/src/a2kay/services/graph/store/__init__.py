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
  (edge-lifecycle; the DDL in ``graph.store_schema`` says what each column holds).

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

from a2kay.services.graph.store.graph_store import GraphStore
from a2kay.services.graph.store.model import (
    AUTHORED,
    CONTAINED_IN,
    MENTION,
    REFERENCES,
    Activity,
    Edge,
    FacetOn,
    LinkEnd,
    Node,
    Origin,
    Overview,
    OverviewNode,
    Prop,
    anchor_of,
    uri_of,
)
from a2kay.services.graph.store.protocols import GraphReads, GraphWrites
from a2kay.services.graph.store.query import ROOTS, Operator, Predicate, Sort, ValueKind
from a2kay.services.graph.store_schema import NODE_FIELD_COLUMNS, SCHEMA_VERSION

#: What a ``where`` filter may target on the node column itself (``query.QUERY_WHERE_FIELDS``); a test pins it to the schema's list.
_QUERY_WHERE_FIELDS: frozenset[str] = NODE_FIELD_COLUMNS

__all__ = [
    "AUTHORED",
    "CONTAINED_IN",
    "MENTION",
    "REFERENCES",
    "ROOTS",
    "SCHEMA_VERSION",
    "Activity",
    "Edge",
    "FacetOn",
    "GraphReads",
    "GraphStore",
    "GraphWrites",
    "LinkEnd",
    "Node",
    "Operator",
    "Origin",
    "Overview",
    "OverviewNode",
    "Predicate",
    "Prop",
    "Sort",
    "ValueKind",
    "anchor_of",
    "uri_of",
]
