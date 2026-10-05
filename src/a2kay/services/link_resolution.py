"""Write-time resolution of link field values, and their read view (links-as-values D3/D4/D7a).

**At write.** A caller names a link's target as ``type/id``, as a name, as ``[[…]]`` or as the
``{ref, title}`` a read returned. :meth:`LinkResolver.resolve_input` resolves each among the
kinds its field accepts, in the graph as it is now (the store indexes every write before the
next verb runs):

- an explicit ``type/id`` keeps its anchor and takes the target's title;
- a name with one match binds to it;
- a name with several refuses the write with ``ambiguous_ref`` and the candidates;
- a name with none among the accepted kinds and exactly one outside them binds to that one,
  so validation refuses the wrong kind (``link_target``);
- anything else waits, as written.

:meth:`LinkResolver.anchor_stored` is the lenient twin, for the link values already in a file
that the write did not send: a name-only link that binds uniquely is anchored; any other
value stays as written and never refuses the write.

**At read.** :func:`read_view` shows each link as ``{ref, title}`` from the graph's binding of
its edge — not from the file — so a read agrees with backlinks and walks.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.link import Link, map_links, parse_link_fields
from a2kay.core.sensitivity import level_of
from a2kay.core.typed_errors import InvalidArgumentError, ambiguous_ref
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import resolution_key
from a2kay.services.graph_inline_index import inline_items
from a2kay.services.graph_store import MENTION
from a2kay.wire.models import LinkRead, UnresolvedMention

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.ontology_store import OntologyStore


class LinkResolver:
    """Resolves link field values against the graph, scoped by each field's kinds."""

    def __init__(self, graph: GraphReads, ontology: OntologyStore) -> None:
        self._graph = graph
        self._ontology = ontology

    @property
    def _schemas(self) -> Mapping[str, EntityType]:
        return self._ontology.schemas  # read live: a kind registered later resolves as it is now

    # --- the caller's input ------------------------------------------------

    def resolve_input(self, type_: str, fields: Mapping[str, Any], *, visibility: Visibility) -> dict[str, Any]:
        """``fields`` with each link field value the caller sent resolved to a ``Link``.

        A value that cannot be read as a link is left for validation (``link_format``).
        Raises ``ambiguous_ref`` when a name matches several entities the field accepts; its
        candidates a caller may not see are stubs (entity-sensitivity).
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return dict(fields)
        parsed = parse_link_fields(schema.fields, fields, self._schemas.keys())
        return map_links(schema.fields, parsed, lambda link, spec, where, _holder: self._resolved(link, spec, where, visibility))

    def anchor_stored(self, type_: str, fields: Mapping[str, Any], sent: Collection[str]) -> dict[str, Any]:
        """The link fields of ``fields`` the write did not send, where anchoring changes them.

        Only a name-only link that binds uniquely changes (D7a); the rest stay as written.
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return {}
        unsent = tuple(f for f in schema.fields if f.name not in sent)
        anchored = map_links(unsent, fields, lambda link, spec, _where, _holder: self._anchored(link, spec))
        return {f.name: anchored[f.name] for f in unsent if f.name in anchored and anchored[f.name] != fields.get(f.name)}

    def _resolved(self, link: Link, spec: FieldSpec, where: str, visibility: Visibility) -> Link:
        if link.ref is not None:
            node = self._graph.get_node(str(link.ref))
            return Link(ref=link.ref, text=node.title or "") if node is not None else Link(ref=link.ref, text=link.text)
        uri, candidates = self._graph.resolve(link.text, "unknown", kinds=spec.link_kinds)
        if uri is None and candidates:
            raise ambiguous_ref(link.text, [target_view(self._graph, c, visibility).model_dump() for c, _ in candidates], field=where)
        if uri is None and spec.link_kinds is not None:
            uri, _ = self._graph.resolve(link.text, "unknown")  # the one entity of another kind, for `link_target`
        return self._bound(uri) or Link(ref=None, text=link.text)

    def _anchored(self, link: Link, spec: FieldSpec) -> Link:
        if link.ref is not None:
            return link
        uri, _ = self._graph.resolve(link.text, "unknown", kinds=spec.link_kinds)
        return self._bound(uri) or link

    def _bound(self, uri: str | None) -> Link | None:
        if uri is None:
            return None
        try:
            ref = parse_uri(uri)
        except InvalidArgumentError:
            return None
        node = self._graph.get_node(uri)
        return Link(ref=ref, text=(node.title or "") if node is not None else "")


def target_view(graph: GraphReads, uri: str, visibility: Visibility) -> LinkRead:
    """``{ref, title}`` of the entity at ``uri``; ``{ref, sensitivity}`` when ``visibility``
    does not admit it, and ``sensitivity`` beside the title when it is sensitive and shown."""
    ref = parse_uri(uri)
    node = graph.get_node(uri)
    if node is None:
        return LinkRead(ref=f"{ref.type}/{ref.id}", title=None)
    shown = visibility.admits(node.sensitivity_eff)
    return LinkRead(ref=f"{ref.type}/{ref.id}", title=node.title if shown else None, sensitivity=level_of(node.sensitivity_eff))


# --- the read view ---------------------------------------------------------------


def read_view(
    graph: GraphReads, owner_uri: str, schema: EntityType | None, fields: Mapping[str, Any], *, visibility: Visibility
) -> dict[str, Any]:
    """``fields`` with each ``Link`` shown as ``{ref, title}`` from the graph (D4).

    ``ref`` is the target its edge is bound to now, or ``None`` while it waits; ``title`` is
    that target's current title, else the text as written. Inline items' links are read
    from their item node's edges.
    """
    if schema is None:
        return _plain(fields)
    view = _ReadView(graph, owner_uri, schema, fields, visibility)
    return map_links(schema.fields, fields, view.one)


class _ReadView:
    """One entity's link values, joined to the edges they became."""

    def __init__(self, graph: GraphReads, owner_uri: str, schema: EntityType, fields: Mapping[str, Any], visibility: Visibility) -> None:
        self._graph = graph
        self._visibility = visibility
        # An inline item's links are its own node's edges; the item is found by identity
        # of the mapping `inline_items` was handed, the entity's own links by `fields`'.
        items = {id(item.values): item.uri for item in inline_items(owner_uri, schema, fields)}
        self._sources = {id(fields): owner_uri, **items}
        self._targets: dict[tuple[str, str, str], str] = {}
        for source in self._sources.values():
            for edge in graph.outgoing(source):
                if edge.target_uri is not None:
                    self._targets[edge.source_uri, edge.edge_type, edge.key] = edge.target_uri

    def one(self, link: Link, spec: FieldSpec, _where: str, holder: Mapping[str, Any]) -> object:
        source = self._sources.get(id(holder), "")  # a malformed item is no node: unbound
        target = self._targets.get((source, spec.name, resolution_key(link.anchor)))
        if target is not None:
            try:
                return target_view(self._graph, target, self._visibility).model_dump()
            except InvalidArgumentError:
                pass
        return LinkRead(ref=None, title=link.text or link.anchor).model_dump()


def _plain(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Links shown without a graph: each as what it names, unbound."""

    def one(value: Any) -> Any:
        if isinstance(value, Link):
            return LinkRead(ref=None, title=value.text or value.anchor).model_dump()
        if isinstance(value, dict):
            return {k: one(v) for k, v in cast("dict[str, Any]", value).items()}
        if isinstance(value, list):
            return [one(v) for v in cast("list[Any]", value)]
        return value

    return {k: one(v) for k, v in fields.items()}


# --- body mentions ---------------------------------------------------------------


def unresolved_mentions(graph: GraphReads, uri: str, *, visibility: Visibility) -> list[UnresolvedMention]:
    """Each body mention of ``uri`` that binds to nothing or to several entities (D7).

    Read from the entity's waiting mention edges, so a mention inside a code span — never
    an edge — is never listed. Information only: a forward mention is how notes get written.
    """
    out: dict[str, UnresolvedMention] = {}
    for edge in graph.outgoing(uri):
        if edge.edge_type != MENTION or edge.target_uri is not None or edge.text in out:
            continue
        _uri, candidates = graph.resolve(edge.text, "unknown")
        out[edge.text] = UnresolvedMention(text=edge.text, candidates=[target_view(graph, c, visibility) for c, _ in candidates])
    return list(out.values())


#: A body wikilink: its anchor, and its display text when it has one.
_WIKILINK = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")


def mask_withheld_links(graph: GraphReads, owner_uri: str, text: str, visibility: Visibility) -> str:
    """``text`` with each wikilink bound to an entity ``visibility`` does not admit written
    ``[[type/id]]`` (entity-sensitivity D9): the anchor and the display text may both be its
    name. A link is matched to its target by the mention edge of ``owner_uri`` it became."""
    if "[[" not in text:
        return text
    targets = {e.key: e.target_uri for e in graph.outgoing(owner_uri) if e.edge_type == MENTION and e.target_uri is not None}
    if not targets:
        return text
    levels = graph.levels(list(set(targets.values())))
    withheld = {key: uri for key, uri in targets.items() if not visibility.admits(levels.get(uri, 0))}
    if not withheld:
        return text

    def one(match: re.Match[str]) -> str:
        uri = withheld.get(resolution_key(match.group(1)))
        if uri is None:
            return match.group(0)
        ref = parse_uri(uri)
        return f"[[{ref.type}/{ref.id}]]"

    return _WIKILINK.sub(one, text)


__all__ = ["LinkResolver", "mask_withheld_links", "read_view", "target_view", "unresolved_mentions"]
