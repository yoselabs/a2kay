"""A conversation already on file: the same transcript bytes, or the same start and a shared participant.

A create of a conversation lands and is told of the twin (a ``near_duplicate`` warning with its ref),
as ``duplicate_body`` is: the server never refuses on similarity (ADR 0055). Two ways to be the same
call: an attachment whose sha256 another conversation holds (the usual one: the transcript filed
again), else the same ``started_at`` and at least one ``participants`` name in common.

A conversation of the same ``channel`` and ``thread`` over an overlapping span is the stronger case, and
is refused, not warned (ADR 0065): :func:`refuse_overlap`, and :func:`refuse_narrowing` for a fuller version.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from a2kay.core.schema import is_unknown_thread
from a2kay.core.typed_errors import ConflictError
from a2kay.services.graph_indexer import ATTACHMENT_SHA
from a2kay.services.graph_store import Predicate

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads

Span = tuple[datetime, datetime]

_KIND = "conversation"
_STARTED = "started_at"
_PARTICIPANTS = "participants"
_ENDED = "ended_at"
_THREAD = "thread"
_CHANNEL = "channel"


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


def span_of(started: object, ended: object = None) -> Span | None:
    """``started_at`` to ``ended_at`` as instants; a conversation with only a start is a point (ADR 0065).
    ``None`` when the start is missing or does not read as a time."""
    start = _instant(started)
    if start is None:
        return None
    end = _instant(ended)
    return (start, start if end is None else max(start, end))


def shown(span: Span) -> str:
    """A span as an agent reads it: ``2026-10-01T08:15:00Z`` for a point, else ``<start> to <end>``."""
    first, last = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in span)
    return first if first == last else f"{first} to {last}"


def refuse_overlap(fields: Mapping[str, Any], graph: GraphReads, *, visibility: Visibility, own: str | None = None) -> None:
    """Refuse a conversation of the same ``channel`` and ``thread`` whose span overlaps one on file (ADR 0065):
    the second is the first filed again, and a fuller version is an update of the first. ``own`` is the
    conversation being changed, which does not clash with itself."""
    thread = _same(fields.get(_THREAD))
    mine = span_of(fields.get(_STARTED), fields.get(_ENDED))
    if not thread or is_unknown_thread(thread) or mine is None:
        return
    channel = _same(fields.get(_CHANNEL))
    # Every conversation that names a thread: the spelling is compared here, not by the index, because a
    # display title differs by case and spacing between two exports of the same chat.
    found = graph.match_uris(type_=_KIND, predicates=[Predicate(_THREAD, "=", "present", "prop")], visibility=visibility)
    for node in graph.nodes_at_uris(sorted(found), visibility=visibility):
        if node.anchor == own:
            continue
        props = graph.props_for(node.uri)
        if _same(_first(props.get(_THREAD))) != thread or _same(_first(props.get(_CHANNEL))) != channel:
            continue
        theirs = span_of(_first(props.get(_STARTED)), _first(props.get(_ENDED)))
        if theirs is not None and mine[0] <= theirs[1] and theirs[0] <= mine[1]:
            msg = f"conflict: {node.anchor} is already on file for this thread ({shown(theirs)}); this one covers {shown(mine)}"
            hint = f"file the fuller version as update of {node.anchor}, with the whole span and the whole text"
            raise ConflictError(msg, hint=hint, details={"existing": node.anchor, "span": shown(theirs), "new": shown(mine)})


def refuse_narrowing(held: Mapping[str, Any], new: Mapping[str, Any]) -> None:
    """Refuse a fuller version of a conversation with a thread whose span does not contain the old span (ADR 0065)."""
    old = span_of(held.get(_STARTED), held.get(_ENDED))
    now = span_of(new.get(_STARTED), new.get(_ENDED))
    if _text(held.get(_THREAD)) is None or is_unknown_thread(held.get(_THREAD)) or old is None or now is None:
        return
    if now[0] > old[0] or now[1] < old[1]:
        msg = f"conflict: the new span {shown(now)} does not contain the span this conversation holds, {shown(old)}"
        hint = "a fuller version covers all of the old: send started_at and ended_at that include it"
        raise ConflictError(msg, hint=hint, details={"held": shown(old), "new": shown(now)})


def _instant(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _same(value: object) -> str:
    """``value`` as two spellings of one chat compare: casefolded, whitespace collapsed, stripped. No synonym
    table: ``Telegram Desktop`` is not ``Telegram`` here, and the required ``ended_at`` is what catches a re-export."""
    return " ".join(value.split()).casefold() if isinstance(value, str) else ""


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _first(values: list[str] | None) -> str | None:
    return values[0] if values else None
