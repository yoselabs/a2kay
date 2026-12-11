"""The rows of a ``find`` page: an entity as the wire shows it, and what a text query adds beside it.

Split from :mod:`a2kay.services.search.retrieval`. :class:`Rows` reads the graph for the page's nodes (summaries, handles,
chosen columns, child counts, facets) and the evidence a text query keeps (how a row matched, its passages, the hits it
links to); the functions around it are the small rules that shape a row and a miss's note.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from partial_time import format_interval

from a2kay.core.sensitivity import level_of
from a2kay.services.addressing import ref_of
from a2kay.services.graph.store import CONTAINED_IN, MENTION, REFERENCES, FacetOn
from a2kay.services.links.resolution import mask_withheld_links
from a2kay.services.search.retrieval.rank import ENTITY_PREFIX, UNSEARCHED
from a2kay.wire.models import EntityRow, Facets, FacetValue, NameGuess, Neighbour, Passage

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads, Node
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.retrieval.plan import Columns, Scope
    from a2kay.services.search.retrieval.rank import Match
    from a2kay.wire.models import SearchMatch

#: Most values a facet counts (graph-index: "A query can count its rows by one field").
_FACET_VALUES = 20
#: Longest passage text a row shows: the words around the match, not the section.
PASSAGE_CHARS = 120
#: A ``related`` row's passage: the chunk nearest the question, with no match to keep, so the cheaper window (a2kay-ztek).
_RELATED_PASSAGE_CHARS = 100
#: The rows of a page that name their linked entities: the top of the page, where an agent
#: reads on; further down, the links cost a quarter of the page and are one ``find`` away.
NEIGHBOUR_ROWS = 10
#: Most linked entities a row names.
_NEIGHBOURS = 3


def named_row(ref: str, title: str) -> EntityRow:
    """A private match the call was not shown, as a row: its ref and title (so the agent links it), marked withheld, nothing else."""
    return EntityRow(ref=ref, title=title, sensitivity="private", withheld=True, match="name")


_LIST_MARK = re.compile(r"^\s*(?:[-*+]\s+)?(?:\[[ xX]\]\s+)?#*\s*")


def passage_width(tier: str) -> int:
    return _RELATED_PASSAGE_CHARS if tier == "related" else PASSAGE_CHARS


def restates(title: str | None, passage: str) -> bool:
    """Whether ``passage`` says nothing the title does not: its words, once a list marker, an ellipsis, case and spacing are
    set aside, are a run of the title's. A passage is a window that starts a quarter of its width before the hit, so it may
    begin or end inside a word (``er gloves``): the cut first or last word is set aside too, when that leaves most of the
    passage. A hit in the title adds no passage (a2kay-6cwt readability run 3)."""
    if not title:
        return False
    flat = [" ".join(_LIST_MARK.sub("", s).replace("…", " ").replace("...", " ").casefold().split()) for s in (title, passage)]
    whole, text = flat
    words = text.split()
    windows = [text, " ".join(words[1:]), " ".join(words[:-1]), " ".join(words[1:-1])]
    return any(w and w in whole and len(w) * 5 >= len(text) * 4 for w in windows)


def day_if_midnight(when: str, source: str | None) -> str:
    """``when`` as its date when it is a ``created`` instant at 00:00:00Z: no time of day was recorded, so 10 B say all it knows."""
    return when.removesuffix("T00:00:00Z") if source == "created" else when


def blind_guesses(words: Mapping[str, int], rows: Sequence[EntityRow]) -> bool:
    """Whether a miss's rows are only weak guesses at words the vault never holds: every word counts none, and the reranker
    rated every row under its floor. The note and ``words`` already say nothing matched, so the rows are noise (a2kay-6cwt)."""
    return bool(words) and not any(words.values()) and bool(rows) and all(r.weak for r in rows)


def miss_note(text: str, guesses: Sequence[NameGuess], words: Mapping[str, int], *, rows: bool) -> str:
    """What a text that matched nothing tells the agent: that nothing matches, which words the vault
    does not know, what to do, and that any related row is close in meaning only."""
    if not words:
        return f"no entity matches {text!r}" + ("; the closest names are in did_you_mean" if guesses else "")
    unknown = [w for w, n in words.items() if n == 0]
    why = (
        f"{', '.join(map(repr, unknown))} match{'es' if len(unknown) == 1 else ''} no item"
        if unknown
        else "each word is in some item but no item holds them all"
    )
    if unknown and len(unknown) == len(words):
        todo = "check the spelling, search by name"
    else:
        todo = ("drop that word" if len(unknown) == 1 else "drop those words") if unknown else "search fewer words"
        todo += ", search by name" if unknown else ", by name"
    todo += ", or filter with type or where"
    tail = "; rows marked related are close in meaning only, not matches" if rows else ""
    return f"no entity matches {text!r}: {why}; to look further {todo}{tail}"


@dataclass(frozen=True)
class Shown:
    """What a text query's row carries beside the entity itself."""

    match: str | None = None
    hits: int | None = None
    passages: list[Passage] | None = None
    related: list[Neighbour] | None = None
    alias: str | None = None
    missing: list[str] | None = None
    weak: bool | None = None


_NOT_SHOWN = Shown()


def how_matched(matches: Iterable[Match]) -> dict[str, Shown]:
    """What a compact row of a text query keeps: how it matched, and the words a partial row lacks."""
    return {m.uri: Shown(m.tier, missing=list(m.missing) or None, weak=m.weak or None) for m in matches}


def _fallback_source(node: Node, schemas: Mapping[str, EntityType]) -> str | None:
    """``created`` when the kind declares a time field and the entity's was empty. A kind with no
    time field has ``created`` for its time: that is no fallback, and the row does not say so."""
    schema = schemas.get(node.type)
    return "created" if node.when_source == "created" and schema is not None and schema.time_fields else None


def _at_default(spec: FieldSpec | None, shown: Sequence[str]) -> bool:
    """Whether the one value ``shown`` is the default of the field ``spec`` declares."""
    default = None if spec is None else spec.default
    return default is not None and len(shown) == 1 and shown[0].lower() == str(default).lower()


def _visible_summary(schema: EntityType, visibility: Visibility) -> EntityType:
    """``schema`` with its summary cut to the fields ``visibility`` admits."""
    hidden = {f.name for f in schema.fields if f.sensitivity is not None and not visibility.admits(f.sensitivity)}
    return schema.model_copy(update={"summary": tuple(n for n in schema.summary if n not in hidden)}) if hidden else schema


class Rows:
    """The rows of a page, read off the graph: one query per kind of column, never one per row."""

    def __init__(self, graph: GraphReads) -> None:
        self._graph = graph

    def shown(
        self,
        store: SearchStore,
        nodes: Sequence[Node],
        evidence: Mapping[str, Match],
        patterns: Sequence[str],
        visibility: Visibility,
        *,
        text: str,
        in_results: Collection[str] = (),
    ) -> dict[str, Shown]:
        """What each row of a text query shows: how it matched (for a name reached through an
        alias, which alias: ``P168`` read as ``research/166`` looked like a miss), its passages
        (the section ``read`` opens, and the words there) and the other hits it is linked to. A linked
        entity the query did not find is not named: ``read`` and ``find(backlinks_of=…)`` list it (a2kay-6cwt.18)."""
        from a2kay.services.search import query as tiered  # noqa: PLC0415 — pulls the search stack; not every Retrieval wants it

        shown: dict[str, Shown] = {}
        neighbours = self._neighbours([n.uri for n in nodes[:NEIGHBOUR_ROWS]], {*in_results, *evidence}, visibility)
        named = [n.uri for n in nodes if (ev := evidence.get(n.uri)) is not None and ev.tier == "name"]
        aliases = self._graph.aliases_matching(named, text)
        for node in nodes:
            ev = evidence.get(node.uri)
            if ev is None:
                continue
            passages: list[Passage] = []
            for cid in ev.cids:
                # A second passage only when it opens another section: two windows of one
                # section are one `read` away, and doubled the page (find-fuzzy-tier D7).
                found = tiered.passage(store, cid, patterns, width=passage_width(ev.tier))
                if found is None or not found[1] or restates(node.title, found[1]):
                    continue
                # A wikilink to a withheld entity shows its ref only, here as in a read (D9).
                text = mask_withheld_links(self._graph, node.derived_from or node.uri, found[1], visibility)
                if all((p.section, p.attachment) != (found[0], found[2]) and p.text != text for p in passages):
                    passages.append(Passage(section=found[0], text=text, attachment=found[2]))
            near = neighbours.get(node.uri, [])
            shown[node.uri] = Shown(
                ev.tier,
                ev.hits,
                passages or None,
                near or None,
                aliases.get(node.uri),
                list(ev.missing) or None,
                weak=ev.weak or None,
            )
        return shown

    def _neighbours(self, uris: Sequence[str], in_results: set[str], visibility: Visibility) -> dict[str, list[Neighbour]]:
        """Up to :data:`_NEIGHBOURS` entities per uri that are linked to it and are hits of the query too.

        A neighbour the query did not find is left out: the agent that reads a hit gets every link in the read,
        and paying a title for it under each row repeated the same few entities across a page (a2kay-6cwt.18).
        Ranked: a child last (a container's own children crowded out the result it is confused with); then
        declared links and containment, then body mentions."""
        ends: dict[str, list[tuple[str, str, Literal["in", "out"]]]] = {}
        for uri in uris:
            pairs: list[tuple[str | None, str, Literal["in", "out"]]] = [
                *((e.target_uri, e.edge_type, "out") for e in self._graph.outgoing(uri)),
                *((e.source_uri, e.edge_type, "in") for e in self._graph.backlinks(uri)),
            ]
            ends[uri] = [(other, edge, way) for other, edge, way in pairs if other is not None and other != uri and other in in_results]
        # A withheld neighbour is not named at all: a row is no place for a stub.
        linked = list({o for pairs in ends.values() for o, _, _ in pairs})
        nodes = {n.uri: n for n in self._graph.nodes_at_uris(linked, visibility=visibility)}

        def rank(end: tuple[str, str, Literal["in", "out"]]) -> tuple[bool, bool]:
            _, edge, way = end
            return (edge == CONTAINED_IN and way == "in", edge in {MENTION, REFERENCES})

        out: dict[str, list[Neighbour]] = {}
        for uri, linked in ends.items():
            seen: dict[str, Neighbour] = {}
            ranked = sorted(linked, key=rank)
            for other, edge, way in ranked:
                node = nodes.get(other)
                if node is None or node.derived_from is not None or node.type in UNSEARCHED or other in seen:
                    continue
                seen[other] = Neighbour(ref=ref_of(other), title=node.title, type=node.type, edge=edge, dir=way)
            out[uri] = list(seen.values())[:_NEIGHBOURS]
        return out

    def rows(
        self,
        nodes: Sequence[Node],
        schemas: Mapping[str, EntityType],
        visibility: Visibility,
        shown: Mapping[str, Shown] | None = None,
        *,
        columns: Columns = (),
        compact: bool = False,
    ) -> list[EntityRow]:
        if compact:
            return self._compact_rows(nodes, schemas, visibility, columns, shown)
        summaries = self._summaries(nodes, schemas, visibility)
        handles = self._handles(nodes, schemas)
        chosen, titles = self._columns_of(nodes, columns, visibility)
        children = self._graph.child_counts([n.uri for n in nodes], visibility=visibility)
        out: list[EntityRow] = []
        for node in nodes:
            row = (shown or {}).get(node.uri, _NOT_SHOWN)
            out.append(
                EntityRow(
                    ref=ref_of(node.uri),
                    handle=handles.get(node.uri),
                    title=node.title,
                    sensitivity=level_of(node.sensitivity_eff),
                    when=day_if_midnight(format_interval(node.when_lo, node.when_hi), node.when_source)
                    if node.when_lo and node.when_hi
                    else None,
                    when_source=_fallback_source(node, schemas),
                    derived_from=ref_of(node.derived_from) if node.derived_from else None,
                    summary=summaries.get(node.uri),
                    children=children.get(node.uri),
                    match=cast("SearchMatch | None", row.match),
                    hits=row.hits,
                    missing=row.missing,
                    weak=row.weak,
                    passages=row.passages,
                    related=row.related,
                    alias=row.alias,
                    fields=chosen.get(node.uri),
                    titles=titles.get(node.uri),
                )
            )
        return out

    def _compact_rows(
        self,
        nodes: Sequence[Node],
        schemas: Mapping[str, EntityType],
        visibility: Visibility,
        columns: Columns,
        matched: Mapping[str, Shown] | None = None,
    ) -> list[EntityRow]:
        """``find(rows="compact")``: ref, title and status (and the columns asked for), one query for the page's statuses.

        A row of a text query also keeps its kind, how it matched and the words it lacks: without
        them the page cannot tell a name hit from a partial or related row (a2kay-6x01.32).

        A kind's ``status`` declared above what the call may see is left out, as a column of it would be refused."""
        visible = {
            kind
            for kind in {n.type for n in nodes}
            if kind in schemas and any(f.name == "status" and visibility.admits(f.sensitivity) for f in schemas[kind].fields)
        }
        shown = [n.uri for n in nodes if n.type in visible]
        held = self._graph.field_values(shown, ["status"], [])
        chosen, titles = self._columns_of(nodes, columns, visibility)
        out: list[EntityRow] = []
        for node in nodes:
            row = (matched or {}).get(node.uri, _NOT_SHOWN)
            # A row of a text query keeps its kind: a ``type`` given is a ``type`` sent.
            kind = node.type if row.match is not None else ""
            out.append(
                EntityRow(
                    ref=ref_of(node.uri),
                    type=kind,
                    title=node.title,
                    sensitivity=level_of(node.sensitivity_eff),
                    status=next(iter(held.get(node.uri, {}).get("status", [])), None),
                    match=cast("SearchMatch | None", row.match),
                    missing=row.missing,
                    weak=row.weak,
                    fields=chosen.get(node.uri),
                    titles=titles.get(node.uri),
                )
            )
        return out

    def _handles(self, nodes: Sequence[Node], schemas: Mapping[str, EntityType]) -> dict[str, str]:
        """Each handled node's handle as people write it (``ADR 0007``), from the graph's property index."""
        wanted = [n.uri for n in nodes if n.type in schemas and schemas[n.type].handle is not None]
        if not wanted:
            return {}
        values = self._graph.field_values(wanted, ["handle"], [])
        by_uri = {n.uri: n for n in nodes}
        out: dict[str, str] = {}
        for uri, held in values.items():
            number = held.get("handle")
            label = schemas[by_uri[uri].type].handle_label(int(number[0])) if number and number[0].isdigit() else None
            if label:
                out[uri] = label
        return out

    def _columns_of(
        self, nodes: Sequence[Node], columns: Columns, visibility: Visibility
    ) -> tuple[dict[str, dict[str, str | list[str]]], dict[str, dict[str, str]]]:
        """Each node's values of the chosen ``columns`` (links as refs), and the title of each ref a link column holds.

        One query for the values and one for every title of the page, never one per row. A ref whose entity
        ``visibility`` does not admit gets no title: the title of a private entity is as withheld here as in a read.
        """
        if not columns or not nodes:
            return {}, {}
        held = self._graph.field_values(
            [n.uri for n in nodes], [c.field for c in columns if c.kind == "prop"], [c.field for c in columns if c.kind == "link"]
        )
        links = {c.field for c in columns if c.kind == "link"}
        targets = sorted({v for values in held.values() for name in links for v in values.get(name, []) if v.startswith(ENTITY_PREFIX)})
        known = {n.uri: n.title for n in self._graph.nodes_at_uris(targets, visibility=visibility)} if targets else {}
        out: dict[str, dict[str, str | list[str]]] = {}
        named: dict[str, dict[str, str]] = {}
        for uri, values in held.items():
            row: dict[str, str | list[str]] = {}
            for column in columns:
                shown = [ref_of(v) if column.field in links else v for v in values.get(column.field, []) if v]
                if shown:
                    row[column.field] = shown[0] if len(shown) == 1 else shown
            if row:
                out[uri] = row
            titles = {ref_of(v): t for name in links for v in values.get(name, []) if (t := known.get(v))}
            if titles:
                named[uri] = titles
        return out, named

    def _summaries(self, nodes: Sequence[Node], schemas: Mapping[str, EntityType], visibility: Visibility) -> dict[str, str]:
        """Each row's ``summary`` from the index: ``field=value`` joined by `` · `` (D14); a
        field declared above ``visibility`` is left out, and so is one at its kind's default
        (a2kay-rded): the default says nothing the kind's ``intro`` does not."""
        wanted = {n.uri: _visible_summary(schemas[n.type], visibility) for n in nodes if n.type in schemas and schemas[n.type].summary}
        if not wanted:
            return {}
        props: set[str] = set()
        links: set[str] = set()
        for schema in wanted.values():
            specs = {f.name: f for f in schema.fields}
            for name in schema.summary:
                spec = specs.get(name)
                (links if spec is not None and spec.link_target is not None else props).add(name)
        values = self._graph.field_values(list(wanted), sorted(props), sorted(links))
        out: dict[str, str] = {}
        when_of = {n.uri: n.when_source for n in nodes}
        for uri, schema in wanted.items():
            held = values.get(uri, {})
            specs = {f.name: f for f in schema.fields}
            parts = []
            for name in schema.summary:
                shown = [ref_of(v) for v in held.get(name, []) if v]
                if name == when_of[uri]:
                    continue  # the row's `when` says it (a2kay-6cwt readability run 2)
                if shown and not _at_default(specs.get(name), shown):
                    parts.append(f"{name}={', '.join(shown)}")
            if parts:
                out[uri] = " · ".join(parts)
        return out

    def counts(self, counts_on: Sequence[FacetOn], scope: Scope) -> list[Facets] | None:
        """One breakdown per field of ``counts_on`` over ``scope``, or None when none was asked."""
        return [self._facets(on, scope) for on in counts_on] or None

    def _facets(self, facet_on: FacetOn, scope: Scope) -> Facets:
        """The counts by ``facet_on`` over ``scope``: one more value is asked for than is
        shown, so a cut list says so (``truncated``)."""
        counted = scope.facet(self._graph, facet_on, limit=_FACET_VALUES + 1)
        # A link value is a ref; its title saves the caller one read per value.
        linked = [v for v, _ in counted[:_FACET_VALUES] if v is not None and v.startswith(ENTITY_PREFIX)]
        titles = {n.uri: n.title for n in self._graph.nodes_at_uris(linked, visibility=scope.visibility)} if linked else {}
        values = [
            FacetValue(value=ref_of(v) if v is not None else None, count=c, title=titles.get(v) if v is not None else None)
            for v, c in counted[:_FACET_VALUES]
        ]
        return Facets(field=facet_on.field, values=values, truncated=True if len(counted) > _FACET_VALUES else None)
