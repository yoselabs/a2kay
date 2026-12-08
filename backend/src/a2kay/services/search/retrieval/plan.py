"""What a ``find`` works out from its arguments before it reads a page: refs resolved, filters compiled, cursor bound.

Split from :mod:`a2kay.services.search.retrieval`. :func:`plan_find` checks every argument against the ontology and the
caller's visibility and returns a :class:`Plan`; the :class:`Scope` it holds is the structural half of the query (what
narrows the entities before any text ranks them).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, NamedTuple

from lean_wire import is_empty

from a2kay.core import cursor as cursor_codec
from a2kay.core.meta_schema import VIRTUAL_TIME_FIELD
from a2kay.core.sensitivity import require_visible
from a2kay.core.typed_errors import InvalidArgumentError, InvalidFilterError
from a2kay.core.uri import parse_anchor
from a2kay.services import addressing
from a2kay.services.graph.store import CONTAINED_IN, MENTION, REFERENCES, ROOTS, FacetOn
from a2kay.services.query_filter import FILTER_COLUMNS, QueryShape, aspect_predicate, compile_order, compile_where

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads, Node, Predicate, Sort
    from a2kay.services.search.query import Tiers
    from a2kay.services.search.retrieval.rank import Ranked
    from a2kay.wire.models import Facets

#: The columns a `find` was asked to put on each row (`fields=[…]`): each a prop or a link field.
Columns = tuple[FacetOn, ...]
#: Edge types the engine names itself; every other is a field of a kind (ADR 0038).
_ENGINE_EDGES = frozenset({MENTION, CONTAINED_IN, REFERENCES})


def ref_to_uri(ref: str | None) -> str | None:
    """Resolve a ``type/id`` entity ref to its canonical node URI, or ``None``.

    The id is canonicalized (padding-insensitive) so ``project/0136`` and ``project/136``
    both bind the same node. A ref lacking a ``type/id`` shape raises ``InvalidArgumentError`` from
    :func:`parse_anchor`, surfacing as an input error.
    """
    if ref is None:
        return None
    return str(parse_anchor(ref))


def restore(after: tuple[object, str] | None, sort: Sort) -> tuple[object, str] | None:
    """A cursor's sort value back in the type the column holds; JSON carried it as text."""
    if after is None:
        return None
    value, uri = after
    if value is None:
        return None, uri
    try:
        if sort.kind in {"time", "when"}:
            return datetime.fromisoformat(str(value)), uri
        if sort.kind == "num":
            return float(str(value)), uri
    except ValueError as exc:
        msg = "malformed cursor"
        raise InvalidArgumentError(msg, details={"argument": "cursor"}) from exc
    return str(value), uri


@dataclass(frozen=True)
class Scope:
    """The structural half of a ``find``: what narrows the entities before any text ranks them."""

    type_: str | list[str] | None
    parent_uri: str | None
    backlinks_of: str | None
    outgoing_of: str | None
    predicates: Sequence[Predicate]
    transitive: bool
    edge_type: str | None
    visibility: Visibility
    within_uris: tuple[str, ...] | None = None

    def matching(self, graph: GraphReads) -> set[str]:
        """Every uri this filter matches (``GraphReads.match_uris``): the candidates a text is ranked over."""
        return graph.match_uris(
            type_=self.type_,
            parent_uri=self.parent_uri,
            backlinks_of=self.backlinks_of,
            outgoing_of=self.outgoing_of,
            predicates=self.predicates,
            transitive=self.transitive,
            edge_type=self.edge_type,
            visibility=self.visibility,
        )

    def page(self, graph: GraphReads, *, sort: Sort, limit: int, after: tuple[object, str] | None) -> tuple[list[tuple[Node, object]], int]:
        """One keyset page of this filter and its total (``GraphReads.query_page``)."""
        return graph.query_page(
            type_=self.type_,
            parent_uri=self.parent_uri,
            backlinks_of=self.backlinks_of,
            outgoing_of=self.outgoing_of,
            predicates=self.predicates,
            transitive=self.transitive,
            edge_type=self.edge_type,
            within=self._within(),
            sort=sort,
            limit=limit,
            after=after,
            visibility=self.visibility,
        )

    def facet(self, graph: GraphReads, on: FacetOn, *, limit: int) -> list[tuple[str | None, int]]:
        """The counts by ``on`` over this filter (``GraphReads.facet``)."""
        return graph.facet(
            on,
            type_=self.type_,
            parent_uri=self.parent_uri,
            backlinks_of=self.backlinks_of,
            outgoing_of=self.outgoing_of,
            predicates=self.predicates,
            transitive=self.transitive,
            edge_type=self.edge_type,
            within=self._within(),
            limit=limit,
            visibility=self.visibility,
        )

    def _within(self) -> list[str] | None:
        return None if self.within_uris is None else list(self.within_uris)

    def narrows(self) -> bool:
        return any(v is not None for v in (self.type_, self.parent_uri, self.backlinks_of, self.outgoing_of)) or bool(self.predicates)

    def within(self, uris: Sequence[str]) -> Scope:
        return replace(self, within_uris=tuple(uris))

    def counting(self, visibility: Visibility) -> Scope:
        """The same filter under ``visibility``: what is matched before the withheld are cut."""
        return replace(self, visibility=visibility)


Front = tuple["Ranked", "set[str] | None", "Tiers", "list[Facets] | None"]


class Plan(NamedTuple):
    """What ``page`` works out from its arguments and the graph before it reads a page: refs resolved, filters compiled."""

    types: str | list[str] | None
    shape: QueryShape
    matched: list[Predicate]
    predicates: list[Predicate]
    sort: Sort
    edge_type: str | None
    counts_on: list[FacetOn]
    columns: Columns
    query_print: str
    after: tuple[object, str] | None
    scope: Scope
    parent_uri: str | None
    backlinks_uri: str | None
    outgoing_uri: str | None
    #: The call's own arguments the page reads again: the text (stripped; empty when none), ``where``, ``aspect``, the kinds'
    #: schemas, the page size, the other wordings, and whether rows are compact.
    text: str
    where: Mapping[str, object] | None
    aspect: str | None
    schemas: Mapping[str, EntityType]
    limit: int
    phrasings: Sequence[str]
    compact: bool


def _field_of(key: str) -> str:
    """A ``where`` key's field name, before any operator suffix (``date>=`` → ``date``)."""
    for op in (">=", "<=", "!=", ">", "<"):
        if key.endswith(op):
            return key.removesuffix(op)
    return key


def _addressable(schemas: Mapping[str, EntityType]) -> set[str]:
    """The kinds a ``type/id`` may name: every file kind and every inline kind."""
    inline = {f.node_kind for s in schemas.values() for f in s.fields if f.node_kind is not None}
    return {*schemas, *inline}


def _edge(schemas: Mapping[str, EntityType], types: str | list[str] | None, edge: str | None, *, linked: bool) -> str | None:
    """``edge`` checked: it narrows a link walk, and names an edge the kinds in scope know."""
    if is_empty(edge) or edge is None:
        return None
    if not linked:
        msg = "invalid_argument: edge narrows backlinks_of or outgoing_of; pass one of them"
        raise InvalidArgumentError(msg, details={"argument": "edge", "value": edge})
    names = [types] if isinstance(types, str) else types
    kinds = [schemas[n] for n in names if n in schemas] if names else list(schemas.values())
    known = {f.name for s in kinds for f in s.fields if f.link_target is not None or f.node_kind is not None}
    allowed = sorted(known | _ENGINE_EDGES)
    if edge in allowed:
        return edge
    reason = f"{edge!r} is no edge of {', '.join(names or ['any kind'])}"
    finding = {"check": "undeclared_edge", "field": "edge", "reason": reason}
    msg = f"edge: {reason}"
    raise InvalidFilterError(
        msg,
        hint="pick an edge from `details.findings[].allowed`",
        details={"type": ", ".join(names) if names else None, "findings": [{**finding, "value": edge, "allowed": allowed}]},
    )


def _columns(shape: QueryShape, fields: Sequence[str] | None) -> Columns:
    """What ``fields`` asks each row to carry, or ``invalid_argument`` naming the fields it may."""
    if fields is None or is_empty(list(fields)):
        return ()
    chosen: list[FacetOn] = []
    for name in fields:
        field = shape.field(name)
        if field is None or shape.opaque(name) or field.kind in {"column", "when"}:
            allowed = sorted(
                n
                for n in shape.names()
                if n != VIRTUAL_TIME_FIELD
                and not shape.opaque(n)
                and (f := shape.field(n)) is not None
                and f.kind not in {"column", "when"}
            )
            msg = f"invalid_argument: {name!r} is not a field a row can carry"
            details: dict[str, object] = {"argument": "fields", "value": name, "allowed": allowed}
            raise InvalidArgumentError(msg, hint="name fields from `details.allowed`", details=details)
        chosen.append(FacetOn(name, "link" if field.is_link else "prop"))
    return tuple(dict.fromkeys(chosen))


def _counts(shape: QueryShape, counts: Sequence[str] | None) -> list[FacetOn]:
    """What ``counts`` counts by, field by field, or ``invalid_argument`` naming the fields it may."""
    if counts is None or is_empty(list(counts)):
        return []
    chosen: list[FacetOn] = []
    for name in dict.fromkeys(counts):
        if name == "type" or name in FILTER_COLUMNS:
            chosen.append(FacetOn(name, "column"))
            continue
        field = shape.field(name)
        if field is not None and name != VIRTUAL_TIME_FIELD and not shape.opaque(name) and field.kind not in {"column", "when"}:
            chosen.append(FacetOn(name, "link" if field.is_link else "prop"))
            continue
        allowed = sorted({n for n in shape.names() if n != VIRTUAL_TIME_FIELD} | {"type"})
        msg = f"invalid_argument: cannot count by {name!r}"
        details: dict[str, object] = {"argument": "counts", "value": name, "allowed": allowed}
        raise InvalidArgumentError(msg, hint="count by fields from `details.allowed`", details=details)
    return chosen


def existing(graph: GraphReads, text: str | None, kinds: set[str], argument: str, visibility: Visibility) -> str | None:
    """The canonical uri of the entity ``text`` (a ref or a name) names; ``None`` when ``text`` is absent; refused when withheld."""
    if is_empty(text) or text is None:
        return None
    found = addressing.resolve_existing(graph, text, kinds=kinds, argument=argument, visibility=visibility)
    node = graph.get_node(str(found))
    require_visible(node.sensitivity_eff if node is not None else 0, found.anchor, visibility)
    return str(found)


def linked(graph: GraphReads, predicate: Predicate, kinds: set[str], visibility: Visibility) -> Predicate:
    """A link field's predicate with its value resolved to the entity's uri."""
    target = existing(graph, str(predicate.value), kinds, f"where.{predicate.field}", visibility)
    if target is None:
        msg = f"invalid_filter: {predicate.field} needs a ref or a name"
        raise InvalidFilterError(msg, hint="name the linked entity: `type/id` or its title", details={"field": predicate.field})
    return replace(predicate, value=target)


def _require_visible_fields(
    shape: QueryShape,
    visibility: Visibility,
    *,
    where: Mapping[str, object] | None,
    order: str | None,
    counts: Sequence[str] | None,
    fields: Sequence[str] | None,
) -> None:
    """A field declared sensitive is no filter, order, count or column above the caller's level:
    each would confirm or list its values (entity-sensitivity)."""
    for name in [*(_field_of(k) for k in where or {}), (order or "").removeprefix("-"), *(counts or ()), *(fields or ())]:
        if name:
            require_visible(shape.level(name), name, visibility, member="field")


def plan_find(
    graph: GraphReads,
    cursors: cursor_codec.HeldCursors,
    *,
    schemas: Mapping[str, EntityType],
    text: str | None,
    type_: str | list[str] | None,
    parent: str | None,
    backlinks_of: str | None,
    outgoing_of: str | None,
    edge: str | None,
    where: Mapping[str, object] | None,
    aspect: str | None,
    aspects: Collection[str],
    order: str | None,
    counts: Sequence[str] | None,
    fields: Sequence[str] | None,
    transitive: bool,
    phrasings: Sequence[str],
    limit: int,
    compact: bool,
    cursor: str | None,
    visibility: Visibility,
) -> Plan:
    """Check every argument of a ``find`` against ``schemas`` and ``visibility``, resolve its refs and compile its filters."""
    types = None if is_empty(type_) else type_
    shape = QueryShape(schemas, types)
    _require_visible_fields(shape, visibility, where=where, order=order, counts=counts, fields=fields)
    kinds = _addressable(schemas)
    # A link field's value names an entity like an addressing argument does: a ref or a
    # name, refused when it names none — never a text compared with the file's spelling.
    matched = [linked(graph, p, kinds, visibility) if p.kind == "link" else p for p in compile_where(shape, where)]
    predicates = [*matched, aspect_predicate(aspect, aspects, shape.type_)] if aspect is not None else matched
    sort = compile_order(shape, order)
    parent_uri = ROOTS if parent is not None and parent.strip() == ROOTS else existing(graph, parent, kinds, "parent", visibility)
    backlinks_uri = existing(graph, backlinks_of, kinds, "backlinks_of", visibility)
    outgoing_uri = existing(graph, outgoing_of, kinds, "outgoing_of", visibility)
    edge_type = _edge(schemas, types, edge, linked=backlinks_uri is not None or outgoing_uri is not None)
    counts_on = _counts(shape, counts)
    columns = _columns(shape, fields)
    # Every argument that changes which rows come back, in a fixed order: a cursor from another query is refused.
    asked = [text, types, parent_uri, backlinks_uri, outgoing_uri, edge_type, where or {}, aspect, order]
    query_print = cursor_codec.fingerprint([*asked, list(counts or ()), transitive, list(phrasings)])
    after = cursors.resolve(cursor, query_print)
    scope = Scope(
        type_=types,
        parent_uri=parent_uri,
        backlinks_of=backlinks_uri,
        outgoing_of=outgoing_uri,
        predicates=predicates,
        transitive=transitive,
        edge_type=edge_type,
        visibility=visibility,
    )
    return Plan(
        types,
        shape,
        matched,
        predicates,
        sort,
        edge_type,
        counts_on,
        columns,
        query_print,
        after,
        scope,
        parent_uri,
        backlinks_uri,
        outgoing_uri,
        (text or "").strip(),
        where,
        aspect,
        schemas,
        limit,
        phrasings,
        compact,
    )
