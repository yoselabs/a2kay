"""What a ``where`` filter and an order compile to: predicates, sorts, and the FROM/WHERE a page and its count share."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from a2kay.services.graph.store.sql import JSON_LIST, MAX_CONTAINMENT_DEPTH, as_json
from a2kay.services.graph.store_schema import NODE_FIELD_COLUMNS

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from a2kay.core.sensitivity import Visibility

#: Structural node columns a ``query`` ``where`` filter targets directly on the column
#: (lean-mcp-surface D-1). ``content_hash``/``uri`` are deliberately excluded — ``uri``
#: is served by ``read`` and ``content_hash`` is not a useful filter. Each key is also the
#: physical node column name. Any ``where`` key NOT in this set filters generically via
#: ``node_prop`` (generic-node-properties D4) — new ontology fields never extend this set.
QUERY_WHERE_FIELDS: frozenset[str] = NODE_FIELD_COLUMNS

#: The ``parent_uri`` that means "under no parent": the roots of the tree (``find(parent="/")``).
ROOTS = "/"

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
    the target's uri for ``link``, text otherwise. A ``column`` field must be one of :data:`QUERY_WHERE_FIELDS`."""

    field: str
    op: Operator
    kind: ValueKind
    value: str | float | tuple[datetime, datetime] | tuple[str, ...]

    def sql(self) -> tuple[str, list[object]]:
        if self.kind == "column":
            if self.field not in QUERY_WHERE_FIELDS:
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
    sorts by its least value. ``kind="when"`` is the domain time: an entity of a kind in ``dated`` (kinds with a time
    field of their own) that left that field empty has only ``created`` for a time, which is no date, so it sorts last
    either way."""

    field: str
    kind: ValueKind
    descending: bool = False
    dated: tuple[str, ...] = ()

    def expression(self) -> tuple[str, list[object]]:
        if self.field == "ref":
            # The default order: by kind, then a numeric id as a number (assessment/2 before
            # assessment/10; as text it came after assessment/100), then any other id as text.
            numeric = "n.id <> '' AND n.id NOT GLOB '*[^0-9]*'"
            return f"n.type || '/' || CASE WHEN {numeric} THEN printf('%020d', CAST(n.id AS INTEGER)) ELSE '~' || n.id END", []
        if self.kind == "column":
            if self.field not in {*QUERY_WHERE_FIELDS, "uri"}:
                msg = f"not a node column: {self.field}"
                raise ValueError(msg)
            return f"n.{self.field}", []
        if self.kind == "when":
            if not self.dated:
                return "n.when_lo", []
            return f"CASE WHEN n.when_source = 'created' AND n.type IN {JSON_LIST} THEN NULL ELSE n.when_lo END", [as_json(self.dated)]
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
class NodeFilter:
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
    ) -> NodeFilter:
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
            cte_params = [parent_uri, MAX_CONTAINMENT_DEPTH]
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
            clauses.append(f"n.uri IN {JSON_LIST}")
            params.append(as_json(within))
        # The untyped spelling internal callers use: a structural key filters its column,
        # any other key a property's text, with key and value both bound
        # (generic-node-properties D4).
        for field_name, value in (where or {}).items():
            kind: ValueKind = "column" if field_name in QUERY_WHERE_FIELDS else "text"
            sql, bound = Predicate(field_name, "=", kind, value).sql()
            clauses.append(sql)
            params.extend(bound)
        for predicate in predicates:
            sql, bound = predicate.sql()
            clauses.append(sql)
            params.extend(bound)
        return cls(cte, tuple(cte_params), joins, tuple(clauses), tuple(params))
