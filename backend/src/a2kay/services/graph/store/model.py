from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NamedTuple, cast

from sqlite_sidecar import from_text

from a2kay.core.sensitivity import Level, level_of

if TYPE_CHECKING:
    from datetime import datetime


class Prop(NamedTuple):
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
    projection_pending: bool = False
    legal_name: str | None = None
    aliases: tuple[str, ...] = ()
    derived_from: str | None = None
    props: tuple[Prop | tuple[str, str], ...] = ()
    declared_id: str | None = None
    declared_type: str | None = None
    when_lo: datetime | None = None
    when_hi: datetime | None = None
    when_source: str | None = None
    create_fp: str | None = None
    body_digest: str | None = None
    sensitivity_own: int = 0
    sensitivity_eff: int = 0

    @property
    def sensitivity(self) -> Level | None:
        return level_of(self.sensitivity_eff)

    @property
    def anchor(self) -> str:
        return anchor_of(self.uri)


def anchor_of(uri: str) -> str:
    return uri.removeprefix(URI_PREFIX)


def uri_of(anchor: str) -> str:
    return f"{URI_PREFIX}{anchor}"


URI_PREFIX = "kay://entity/"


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
UPSERT_SET = ", ".join(f"{c} = excluded.{c}" for c in NODE_COLUMN_NAMES if c not in {"uri", "sensitivity_eff"})
NODE_COLUMNS_N = ", ".join(f"n.{c}" for c in NODE_COLUMN_NAMES)


Origin = Literal["wikilink", "frontmatter_ref", "contained_in", "derived"]
AUTHORED: tuple[Origin, ...] = ("wikilink", "frontmatter_ref")

CONTAINED_IN = "contained_in"
MENTION = "mention"
REFERENCES = "references"


@dataclass(frozen=True)
class OverviewNode:
    """One file entity in the overview: its uri, a title to draw, how many links it has in the whole vault, and the day it
    happened (its own time, "2026-07-03"; ``None`` when it has none).
    """

    uri: str
    title: str
    degree: int
    when: str | None = None


@dataclass(frozen=True)
class Overview:
    """The most linked file entities that pass a filter, the ``(source, target, edge type)`` links among them, and whether
    more passed than the cap.
    """

    nodes: list[OverviewNode]
    edges: list[tuple[str, str, str]]
    truncated: bool


@dataclass(frozen=True)
class Activity:
    """What the vault holds and when it was written: file entities per kind, and per kind how many were last written on each
    UTC day and in each month (by ``updated``, else ``created``: never the kind's own time). Kind-agnostic: the kinds are
    whatever the vault has.
    """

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
    other_level: int = 0


@dataclass(frozen=True)
class FacetOn:
    """What a facet counts by: a ``node`` column, a property, or a link field's targets."""

    field: str
    kind: Literal["column", "prop", "link"]


EDGE_COLUMNS = "source_uri, edge_type, key, text, origin, target_uri, source_span"
AUTHORED_SQL = "(" + ", ".join(f"'{o}'" for o in AUTHORED) + ")"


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

EdgeRow = tuple[str, str, str, str, str, str | None, str | None]


def row_to_node(row: NodeRow) -> Node:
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
