"""The values the graph store holds and returns: nodes, edges, and the answers a read gives."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NamedTuple, cast

from sqlite_sidecar import from_text

from a2kay.core.sensitivity import Level, level_of

if TYPE_CHECKING:
    from datetime import datetime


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
    return uri.removeprefix(URI_PREFIX)


def uri_of(anchor: str) -> str:
    """A ``type/id`` ref as the node uri it addresses."""
    return f"{URI_PREFIX}{anchor}"


URI_PREFIX = "kay://entity/"


#: The ``node`` table's columns, in table order, named exactly as :class:`Node`'s fields.
#: One list, because every SELECT and the upsert derive their SQL from it: it used to be
#: written out at five call sites, which is four places a new column can reach the table
#: and never the model. ``Node``'s remaining fields (``legal_name``, ``aliases``,
#: ``props``) are deliberately absent — they fold into ``node_key``/``node_prop`` rather
#: than becoming columns, and are not round-tripped on read.
NODE_COLUMN_NAMES: tuple[str, ...] = (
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
NODE_COLUMNS = ", ".join(NODE_COLUMN_NAMES)
#: What an upsert writes on conflict: every column but the derived effective level, which
#: keeps its value until the derive pass (a re-index never makes it momentarily lower).
UPSERT_SET = ", ".join(f"{c} = excluded.{c}" for c in NODE_COLUMN_NAMES if c not in {"uri", "sensitivity_eff"})
NODE_COLUMNS_N = ", ".join(f"n.{c}" for c in NODE_COLUMN_NAMES)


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
    """One file entity in the overview: its uri, a title to draw, how many links it has in the whole vault, and the day it
    happened (its own time, "2026-07-03"; ``None`` when it has none)."""

    uri: str
    title: str
    degree: int
    when: str | None = None


@dataclass(frozen=True)
class Overview:
    """The most linked file entities that pass a filter, the ``(source, target, edge type)`` links among them, and whether
    more passed than the cap."""

    nodes: list[OverviewNode]
    edges: list[tuple[str, str, str]]
    truncated: bool


@dataclass(frozen=True)
class Activity:
    """What the vault holds and when it was written: file entities per kind, and per kind how many were last written on each
    UTC day and in each month (by ``updated``, else ``created``: never the kind's own time). Kind-agnostic: the kinds are
    whatever the vault has."""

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


EDGE_COLUMNS = "source_uri, edge_type, key, text, origin, target_uri, source_span"
#: `origin IN (...)` for the authored origins, spelled once for the SQL below.
AUTHORED_SQL = "(" + ", ".join(f"'{o}'" for o in AUTHORED) + ")"


#: A ``node`` row as :data:`NODE_COLUMN_NAMES` selects it: the two time columns are text in the file.
NodeRow = tuple[
    str,
    str,
    str,
    str | None,
    str | None,
    str | None,
    int,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    int,
    int,
]

#: An ``edge`` row as :data:`EDGE_COLUMNS` selects it.
EdgeRow = tuple[str, str, str, str, str, str | None, str | None]


def row_to_node(row: NodeRow) -> Node:
    """A ``node`` row, selected as :data:`NODE_COLUMN_NAMES`, back into a :class:`Node`.

    Positional, so every SELECT here goes through that one column list. It used to be
    spelled out at each of the five call sites, which is four chances for a new column to
    reach the table and never the model. A time column is parsed back here, once.
    """
    (
        uri,
        type_,
        id_,
        title,
        path,
        content_hash,
        projection_pending,
        derived_from,
        declared_id,
        declared_type,
        when_lo,
        when_hi,
        when_source,
        create_fp,
        body_digest,
        sensitivity_own,
        sensitivity_eff,
    ) = row
    return Node(
        uri=uri,
        type=type_,
        id=id_,
        title=title,
        path=path,
        content_hash=content_hash,
        projection_pending=bool(projection_pending),
        derived_from=derived_from,
        declared_id=declared_id,
        declared_type=declared_type,
        when_lo=None if when_lo is None else from_text(when_lo),
        when_hi=None if when_hi is None else from_text(when_hi),
        when_source=when_source,
        create_fp=create_fp,
        body_digest=body_digest,
        sensitivity_own=sensitivity_own,
        sensitivity_eff=sensitivity_eff,
    )


def row_to_edge(row: EdgeRow) -> Edge:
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
