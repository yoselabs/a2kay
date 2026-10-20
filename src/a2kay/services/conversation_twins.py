"""A conversation already on file: the same transcript bytes, or the same start and a shared participant.

A create of a conversation lands and is told of the twin (a ``near_duplicate`` warning with its ref),
as ``duplicate_body`` is: the server never refuses on similarity (ADR 0055). Two ways to be the same
call: an attachment whose sha256 another conversation holds (the usual one: the transcript filed
again), else the same ``started_at`` and at least one ``participants`` name in common.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph_indexer import ATTACHMENT_SHA
from a2kay.services.graph_store import Predicate

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads

_KIND = "conversation"
_STARTED = "started_at"
_PARTICIPANTS = "participants"


def twin_warnings(entity: Entity, graph: GraphReads, *, visibility: Visibility) -> list[str]:
    """``near_duplicate`` warnings naming the conversations that look like ``entity``, one each."""
    if entity.type != _KIND:
        return []
    mine = str(entity.ref)
    props = graph.props_for(mine)
    why: dict[str, str] = {}
    for sha in props.get(ATTACHMENT_SHA, []):
        for uri in graph.match_uris(type_=_KIND, predicates=[Predicate(ATTACHMENT_SHA, "=", "text", sha)], visibility=visibility):
            why.setdefault(uri, "holds the same transcript (same sha256)")
    for start in props.get(_STARTED, []):
        for uri in graph.match_uris(type_=_KIND, predicates=[Predicate(_STARTED, "=", "text", start)], visibility=visibility):
            if uri not in why and _shares_participant(props.get(_PARTICIPANTS, []), graph.props_for(uri).get(_PARTICIPANTS, [])):
                why[uri] = "started at the same time with a shared participant"
    why.pop(mine, None)
    nodes = {n.uri: n.anchor for n in graph.nodes_at_uris(sorted(why), visibility=visibility)}
    return [
        f"near_duplicate: {nodes[uri]} {reason}; if it is the same call, update that one instead and retire this one"
        for uri, reason in sorted(why.items())
        if uri in nodes
    ]


def _shares_participant(mine: list[str], other: list[str]) -> bool:
    return bool({name.casefold() for name in mine} & {name.casefold() for name in other})
