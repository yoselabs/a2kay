"""Write-time resolution of link field values, and their read view (links-as-values D3/D4/D7a).

**At write.** A caller names a link's target as ``type/id``, as a name, as ``[[…]]`` or as the
``{ref, title}`` a read returned. :meth:`LinkResolver.resolve_input` resolves each among the
kinds its field accepts, in the graph as it is now (the store indexes every write before the
next verb runs):

- an explicit qualified ref that names an entity keeps its anchor and takes the target's title;
  a shorter chain (``decision/7``) is a name resolved from the writer's scope;
- a name with one match binds to it;
- a name with several refuses the write with ``ambiguous_ref`` and the candidates;
- a name with none among the accepted kinds and exactly one outside them binds to that one,
  so validation refuses the wrong kind (``link_target``);
- a link to an entity not created yet **waits** (a2kay-6x01.11, ADR 0052): a plain name is stored
  as text, a ``type/id`` as its anchor; either is a waiting ``frontmatter_ref`` that binds when the
  entity appears, and the write returns an ``unbound_link`` warning naming the nearest entities;
- ``link_not_found`` is for a value that can never bind: an address of a kind that does not exist
  (``decisin/188``, with the entity the closest kind's address names), an id that is no id of its
  kind (``decision/abc``), or a link inside a plain object, which is no edge and so cannot wait.

Names and relative refs resolve lexically (ADR 0050, :mod:`a2kay.core.vault.scope`): from the scope
of the entity writing outward, the first level with exactly one match binds, and a level with
several is ``ambiguous_ref`` listing the qualified candidates. What is stored is always the
qualified ref (``[[project/harbor/decision/7|ADR 7]]``).

A value the entity already holds in that field is kept as stored, whatever it is — a read sent
back, or the attendee names the lift kept as text (write-values-fit-their-field).

:meth:`LinkResolver.anchor_stored` is the lenient twin, for the link values already in a file
that the write did not send: a name-only link that binds uniquely is anchored; any other
value stays as written and never refuses the write.

**At read.** :func:`read_view` shows each link as ``{ref, title}`` from the graph's binding of
its edge — not from the file — so a read agrees with backlinks and walks.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import TYPE_CHECKING, cast

from any_markdown import Markdown

from a2kay.core.ids import id_problem
from a2kay.core.link import Link, iter_links, map_links, parse_link_fields
from a2kay.core.sensitivity import PRIVATE, level_of
from a2kay.core.typed_errors import InvalidArgumentError, ambiguous_ref
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import resolution_key
from a2kay.services.addressing import ref_of
from a2kay.services.graph.inline_index import inline_items
from a2kay.services.graph.store import MENTION, anchor_of
from a2kay.services.suggest import LIMIT, closest
from a2kay.services.validation import Finding
from a2kay.wire.models import LinkRead, UnresolvedMention

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI
    from a2kay.services.graph.store import GraphReads, Node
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

    def resolve_input(
        self,
        type_: str,
        fields: Mapping[str, object],
        *,
        visibility: Visibility,
        held: Mapping[str, object] | None = None,
        scope: str | None = None,
    ) -> Resolution:
        """``fields`` with each link field value the caller sent resolved to a ``Link``.

        A value that cannot be read as a link is left for validation (``link_format``).
        Raises ``ambiguous_ref`` when a name matches several entities the field accepts; its
        candidates a caller may not see are stubs (entity-sensitivity). A value naming nothing
        that can be found is a ``link_not_found`` finding; a plain name with no match is kept
        as text and reported as a wait. ``held`` is the entity's fields as stored: a value it
        already holds in that field is kept as stored, never refused (write-values-fit-their-field).
        ``scope`` is the qualified ref of the entity writing, or of the parent a new one sits under
        (``None``: nobody is writing, so names resolve from the vault root).
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return Resolution(fields=dict(fields))
        parsed = parse_link_fields(schema.fields, fields, self._schemas.keys())
        stored = _held_links(schema, held or {}, self._schemas.keys())
        run = _Run(self._graph, self._schemas, visibility, stored, scope, fields=schema.fields)
        resolved = map_links(schema.fields, parsed, lambda link, spec, where, _holder: self._as_written(link, run.one(link, spec, where)))
        return Resolution(fields=resolved, findings=run.findings, waits=run.waits)

    def mention_findings(
        self, body: str, *, held: str, own: Collection[str], visibility: Visibility, scope: str | None = None
    ) -> list[Finding]:
        """A ``link_not_found`` finding for each ``[[…]]`` in ``body`` that binds to no entity, or
        to several, and is not in ``held`` (the body as stored): the vault holds zero broken refs,
        so a write may not add one. ``own`` is the keys the entity being written answers to; a
        link to itself binds before it is indexed. The links are read as the indexer reads them."""
        before = {resolution_key(link.anchor) for link in Markdown(held).wikilinks}
        run = _Run(self._graph, self._schemas, visibility, {}, scope)
        seen: set[str] = set()
        for link in Markdown(body).wikilinks:
            key = resolution_key(link.anchor)
            if key in before or key in own or key in seen:
                continue
            seen.add(key)
            run.mention(link.anchor)
        return run.findings

    def _as_written(self, written: Link, bound: Link) -> Link:
        """``bound``, labelled as the writer wrote it when that is the target's handle (``ADR 0007``), else as titled."""
        if written.ref is not None or bound.ref is None:
            return bound
        node = self._graph.get_node(str(bound.ref))
        schema = self._schemas.get(node.type) if node is not None else None
        number = self._graph.props_for(str(bound.ref)).get("handle") if node is not None else None
        if schema is None or schema.handle is None or not number:
            return bound
        label = schema.handle_label(int(number[0])) or ""
        return Link(ref=bound.ref, text=written.text) if resolution_key(label) == resolution_key(written.text) else bound

    def anchor_stored(
        self, type_: str, fields: Mapping[str, object], sent: Collection[str], *, scope: str | None = None
    ) -> dict[str, object]:
        """The link fields of ``fields`` the write did not send, where anchoring changes them.

        Only a name-only link, or a relative ref, that binds uniquely changes (D7a, ADR 0050);
        the rest stay as written.
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return {}
        unsent = tuple(f for f in schema.fields if f.name not in sent)
        anchored = map_links(unsent, fields, lambda link, spec, _where, _holder: self._anchored(link, spec, scope))
        return {f.name: anchored[f.name] for f in unsent if f.name in anchored and anchored[f.name] != fields.get(f.name)}

    def _anchored(self, link: Link, spec: FieldSpec, scope: str | None) -> Link:
        if link.ref is not None and self._graph.get_node(str(link.ref)) is not None:
            return link
        uri, _ = self._graph.resolve(link.anchor, "unknown", kinds=spec.link_kinds, scope=scope)
        bound = _bound(self._graph, uri)
        if bound is None:
            return link
        return Link(ref=bound.ref, text=link.text or bound.text) if link.ref is not None else bound


def _bound(graph: GraphReads, uri: str | None) -> Link | None:
    """A link anchored on the entity at ``uri``, titled as it is now; ``None`` for no entity."""
    if uri is None:
        return None
    try:
        ref = parse_uri(uri)
    except InvalidArgumentError:
        return None
    node = graph.get_node(uri)
    return Link(ref=ref, text=(node.title or "") if node is not None else "")


@dataclass(frozen=True)
class Resolution:
    """What a write's link values resolved to: the fields to store, the values refused
    (``link_not_found`` findings) and the plain names kept waiting (``unbound_link`` warnings)."""

    fields: dict[str, object]
    findings: list[Finding] = dataclass_field(default_factory=list[Finding])
    waits: list[str] = dataclass_field(default_factory=list[str])


#: A value written like an address: a lowercase identifier, a slash, an id. Read as a name
#: first (``R&D/Ops`` is not one, nor is ``Acme/Contoso``); refused only when nothing answers.
_ADDRESS_SHAPED = re.compile(r"^(?P<kind>[a-z][a-z0-9_]*)/(?P<id>[^\s/|\[\]]+)$")


class _Run:
    """One write's resolution: each sent link value, judged and collected."""

    def __init__(
        self,
        graph: GraphReads,
        schemas: Mapping[str, EntityType],
        visibility: Visibility,
        held: Mapping[str, list[Link]],
        scope: str | None,
        *,
        fields: Sequence[FieldSpec] = (),
    ) -> None:
        self._graph = graph
        self._schemas = schemas
        self._kinds = schemas.keys()
        self._fields = fields
        self._visibility = visibility
        self._held = held
        self._scope = scope
        self.findings: list[Finding] = []
        self.waits: list[str] = []
        self._nodes: list[Node] | None = None

    def one(self, link: Link, spec: FieldSpec, where: str) -> Link:
        held = self._held_match(link, where)
        bound = self._binding(link, spec, where, held=held is not None)
        if bound is not None:
            return bound
        if held is not None:
            return held
        if link.ref is not None:
            problem = self._id_problem(link.ref)
            if problem is not None or not self._can_wait(where):
                self._not_found(link, where, problem)
                return link
            self._wait(link, spec, where)
            return link
        if (shaped := _ADDRESS_SHAPED.match(link.text)) is not None:
            self._unknown_kind(link, shaped["kind"], shaped["id"], where)
            return link
        self._wait(link, spec, where)
        return Link(ref=None, text=link.text, bare=True)

    def _binding(self, link: Link, spec: FieldSpec, where: str, *, held: bool) -> Link | None:
        """``link`` bound to the entity it names, or ``None`` when it names none.

        A name several entities answer to is ``ambiguous_ref``, unless the entity already
        holds it as it is. A name no accepted kind answers to binds to the one entity of
        another kind that does, so validation refuses the wrong kind (``link_target``).
        """
        if link.ref is not None:
            node = self._graph.get_node(str(link.ref))
            if node is not None:
                return Link(ref=link.ref, text=node.title or "")
        # A shorter chain than the whole (``decision/7``) is read as a name, from the writer's scope.
        uri, candidates = self._graph.resolve(link.anchor, "unknown", kinds=spec.link_kinds, scope=self._scope)
        if uri is None and candidates and not held:
            raise ambiguous_ref(
                link.anchor, [target_view(self._graph, c, self._visibility).model_dump() for c, _ in candidates], field=where
            )
        if uri is None and not candidates and not held and spec.link_kinds is not None:
            uri, _ = self._graph.resolve(link.anchor, "unknown", scope=self._scope)
        return _bound(self._graph, uri)

    # --- what a held value is ------------------------------------------------

    def _held_match(self, link: Link, where: str) -> Link | None:
        """The value the entity already holds in this field that ``link`` is, as stored."""
        for stored in self._held.get(_field_path(where), ()):
            if stored == link or (link.ref is not None and stored.ref == link.ref):
                return stored
            if link.ref is None and link.text in {stored.text, stored.anchor}:
                return stored
        return None

    # --- refusals and waits ----------------------------------------------------

    def _id_problem(self, ref: EntityURI) -> str | None:
        """Why ``ref``'s id can never be one of its kind's (ADR 0050), else ``None``."""
        schema = self._schemas.get(ref.type)
        return id_problem(schema, ref.id) if schema is not None else None

    def _can_wait(self, where: str) -> bool:
        """Whether a link at ``where`` is an edge, which can wait for its target: a top-level link field or
        one inside an inline item. A link inside a plain object is no edge (sets-and-nested-links)."""
        top = next((f for f in self._fields if f.name == where.split(".", maxsplit=1)[0]), None)
        return "." not in where or (top is not None and top.node_kind is not None)

    def _not_found(self, link: Link, where: str, problem: str | None) -> None:
        anchor = link.anchor
        assert link.ref is not None  # noqa: S101 — only an explicit ref reaches here
        nodes = [n for n in self._visible() if n.type == link.ref.type]
        near = closest(anchor, {n.uri: n.anchor for n in nodes})
        if link.text:
            near += closest(link.text, {n.uri: n.title for n in nodes if n.title})
        candidates = self._views(dict.fromkeys(uri for uri, _ in sorted(near, key=lambda m: -m[1])))
        why = problem or "a link inside an object is no edge, so it cannot wait for its target"
        reason = f"{where}: {anchor!r} can never name an entity — {why}"
        self._refuse(where, anchor, reason, candidates)

    def _unknown_kind(self, link: Link, kind: str, id_: str, where: str) -> None:
        kinds = difflib.get_close_matches(kind, list(self._kinds), n=3, cutoff=0.6)
        meant = [f"kay://entity/{k}/{id_}" for k in kinds]
        candidates = self._views([uri for uri in meant if self._graph.get_node(uri) is not None])
        hint = f" — did you mean {' or '.join(kinds)}?" if kinds else ""
        reason = f"{where}: '{kind}' is no kind, and nothing answers to {link.text!r} as a name{hint}"
        self._refuse(where, link.text, reason, candidates)

    def _refuse(self, where: str, text: str, reason: str, candidates: list[dict[str, object]]) -> None:
        facts = {"text": text, "candidates": candidates}
        self.findings.append(Finding("link_not_found", reason, field=where, facts=facts))

    def mention(self, anchor: str) -> None:
        """A finding for the body link ``anchor`` when it binds to no entity or to several."""
        uri, several = self._graph.resolve(anchor, "unknown", scope=self._scope)
        if uri is not None:
            return
        if several:
            reason = f"body: several entities answer to [[{anchor}]] — link one of them as [[type/id]]"
            self._refuse("body", anchor, reason, self._views(u for u, _ in several))
            return
        near = closest(anchor, {n.uri: n.title for n in self._visible() if n.title})
        reason = (
            f"body: [[{anchor}]] names no entity — a body link must name an entity that exists (a link field may name one not yet "
            "created): create it first, link one that exists, or drop the brackets"
        )
        self._refuse("body", anchor, reason, self._views(u for u, _ in near))

    def _wait(self, link: Link, spec: FieldSpec, where: str) -> None:
        kinds = spec.link_kinds
        nodes = [n for n in self._visible() if kinds is None or n.type in kinds]
        if link.ref is not None:
            near = closest(link.anchor, {n.uri: n.anchor for n in nodes if n.type == link.ref.type})
            near += closest(link.text, {n.uri: n.title for n in nodes if n.title}) if link.text else []
            held = f"{link.anchor!r}, which is not created yet; it waits and binds when it is"
        else:
            near = closest(link.text, {n.uri: n.title for n in nodes if n.title})
            held = f"{link.text!r}, which names no entity yet; it is kept as text and binds when one appears"
        shown = dict.fromkeys(ref_of(uri) for uri, _ in sorted(near, key=lambda m: -m[1]))
        meant = f" — did you mean {', '.join(list(shown)[:LIMIT])}?" if shown else ""
        self.waits.append(f"unbound_link: {where} holds {held}{meant}")

    def _views(self, uris: Iterable[str]) -> list[dict[str, object]]:
        return [target_view(self._graph, uri, self._visibility, offered=True).model_dump() for uri in list(uris)[:LIMIT]]

    def _visible(self) -> list[Node]:
        """The entities a near name is looked for among: those the call may see, and the private ones it may not, which are
        offered by ref and title so a link finds the entity instead of a twin being filed (a2kay-ba8o.44)."""
        if self._nodes is None:
            pool = self._visibility if self._visibility.admits("private") else PRIVATE
            self._nodes = [n for n in self._graph.all_nodes(visibility=pool) if n.derived_from is None]
        return self._nodes


def _field_path(where: str) -> str:
    """``where`` without list positions: ``statements.0.evidence`` → ``statements.evidence``."""
    return ".".join(part for part in where.split(".") if part and not part.isdigit())


def _held_links(schema: EntityType, held: Mapping[str, object], kinds: Collection[str]) -> dict[str, list[Link]]:
    """The link values the entity holds, by field path."""
    out: dict[str, list[Link]] = {}
    for where, _spec, value in iter_links(schema.fields, parse_link_fields(schema.fields, held, kinds)):
        if isinstance(value, Link):
            out.setdefault(_field_path(where), []).append(value)
    return out


def target_view(graph: GraphReads, uri: str, visibility: Visibility, *, offered: bool = False) -> LinkRead:
    """``{ref, title}`` of the entity at ``uri``; ``{ref, sensitivity}`` when ``visibility``
    does not admit it, and ``sensitivity`` beside the title when it is sensitive and shown. ``offered``: a private
    entity is a link candidate, so its title is shown too (marked by ``sensitivity``); a restricted one never is."""
    ref = parse_uri(uri)
    node = graph.get_node(uri)
    if node is None:
        return LinkRead(ref=ref.anchor, title=None)
    shown = visibility.admits(node.sensitivity_eff) or (offered and PRIVATE.admits(node.sensitivity_eff))
    return LinkRead(ref=ref.anchor, title=node.title if shown else None, sensitivity=level_of(node.sensitivity_eff))


# --- the read view ---------------------------------------------------------------


def read_view(
    graph: GraphReads, owner_uri: str, schema: EntityType | None, fields: Mapping[str, object], *, visibility: Visibility
) -> dict[str, object]:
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

    def __init__(self, graph: GraphReads, owner_uri: str, schema: EntityType, fields: Mapping[str, object], visibility: Visibility) -> None:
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

    def one(self, link: Link, spec: FieldSpec, _where: str, holder: Mapping[str, object]) -> object:
        source = self._sources.get(id(holder), "")  # a malformed item is no node: unbound
        target = self._targets.get((source, spec.name, resolution_key(link.anchor)))
        if target is None and not source and link.ref is not None and isinstance(holder, dict):
            # A link inside an object is no edge (sets-and-nested-links): it reads by its own ref.
            uri = str(link.ref)
            target = uri if self._graph.get_node(uri) is not None else None
        if target is not None:
            try:
                return target_view(self._graph, target, self._visibility).model_dump()
            except InvalidArgumentError:
                pass
        return LinkRead(ref=None, title=link.text or link.anchor).model_dump()


def _plain(fields: Mapping[str, object]) -> dict[str, object]:
    """Links shown without a graph: each as what it names, unbound."""

    def one(value: object) -> object:
        if isinstance(value, Link):
            return LinkRead(ref=None, title=value.text or value.anchor).model_dump()
        if isinstance(value, dict):
            return {k: one(v) for k, v in cast("dict[str, object]", value).items()}
        if isinstance(value, list):
            return [one(v) for v in cast("list[object]", value)]
        return value

    return {k: one(v) for k, v in fields.items()}


# --- body mentions ---------------------------------------------------------------


def unresolved_mentions(graph: GraphReads, uri: str, *, visibility: Visibility) -> list[UnresolvedMention]:
    """Each body mention of ``uri`` that binds to nothing or to several entities (D7).

    Read from the entity's waiting mention edges, so a mention inside a code span — never
    an edge — is never listed. A write cannot add one (``mention_findings``), so these are links the
    body held before, or left by a forced delete.
    """
    out: dict[str, UnresolvedMention] = {}
    for edge in graph.outgoing(uri):
        if edge.edge_type != MENTION or edge.target_uri is not None or edge.text in out:
            continue
        _uri, candidates = graph.resolve(edge.text, "unknown", scope=anchor_of(uri))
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
        return f"[[{parse_uri(uri).anchor}]]"

    return _WIKILINK.sub(one, text)


__all__ = ["LinkResolver", "mask_withheld_links", "read_view", "target_view", "unresolved_mentions"]
