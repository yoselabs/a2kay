"""How an MCP argument names an entity: a ``type/id`` ref, or a name one entity answers to.

mcp-wire-v2 D4. Every result names an entity as ``type/id``; every addressing argument
(``ref``, ``parent``, ``backlinks_of``, ``outgoing_of``) also takes a name: a string
equal, ignoring case, to one entity's id, title, alias or legal name — the keys link
binding already uses (``node_key``). One rule, here, so the verbs cannot disagree:

- a ``type/id`` of a registered kind is that address, and is never retried as a name;
  whether it exists is the caller's question (a read asks the store, which also knows
  an unparseable file; a filter asks the graph);
- otherwise the name: exactly one entity → it; several → ``ambiguous_ref`` with up to ten
  candidates; none → ``not_found``, pointing at ``find``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError, NotFoundError, ambiguous_ref
from a2kay.core.uri import EntityURI, parse_anchor

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads

#: Most candidates an ``ambiguous_ref`` lists.
CANDIDATES_SHOWN = 10

NOT_FOUND_HINT = "nothing answers to that name; old codes are kept as aliases — search with `find(text=…)`"


def resolve(graph: GraphReads, text: str, *, kinds: Collection[str], argument: str, visibility: Visibility) -> EntityURI:
    """The entity ``text`` addresses (see the module docstring).

    A name is matched only among the entities ``visibility`` admits: a withheld entity
    answers to no name, so a name neither confirms one nor lists it as a candidate. A
    ``type/id`` still resolves; the caller decides whether to refuse it (entity-sensitivity).
    """
    stripped = text.strip()
    if not stripped:
        msg = f"{argument} is empty — pass a type/id ref or a name"
        raise InvalidArgumentError(msg, details={"argument": argument})
    anchor = _anchor(stripped, kinds)
    if anchor is not None:
        return anchor
    named = [n for n in graph.nodes_named(stripped, visibility=visibility) if n.derived_from is None]
    if len(named) == 1:
        return EntityURI(type=named[0].type, id=named[0].id)
    if named:
        candidates = [{"ref": f"{n.type}/{n.id}", "title": n.title} for n in named[:CANDIDATES_SHOWN]]
        raise ambiguous_ref(stripped, candidates, argument=argument)
    msg = f"not_found: no entity answers to {stripped!r}"
    raise NotFoundError(msg, hint=NOT_FOUND_HINT, details={"ref": stripped})


def resolve_existing(graph: GraphReads, text: str, *, kinds: Collection[str], argument: str, visibility: Visibility) -> EntityURI:
    """:func:`resolve`, and a ``type/id`` that names no entity in the graph is ``not_found``."""
    found = resolve(graph, text, kinds=kinds, argument=argument, visibility=visibility)
    if graph.get_node(str(found)) is None:
        msg = f"not_found: {found.type}/{found.id}"
        raise NotFoundError(msg, hint=NOT_FOUND_HINT, details={"ref": f"{found.type}/{found.id}"})
    return found


def ref_of(uri: str) -> str:
    """A node uri as the ``type/id`` ref the wire names it by."""
    prefix = "kay://entity/"
    return uri.removeprefix(prefix) if uri.startswith(prefix) else uri


def _anchor(text: str, kinds: Collection[str]) -> EntityURI | None:
    """``text`` as a ``type/id`` address of a known kind, else ``None`` (a name)."""
    try:
        anchor = parse_anchor(text)
    except InvalidArgumentError:
        return None
    return anchor if anchor.type in kinds else None


__all__ = ["CANDIDATES_SHOWN", "NOT_FOUND_HINT", "ref_of", "resolve", "resolve_existing"]
