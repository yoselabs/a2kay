"""A conversation already on file: the same transcript bytes, or the same start and a shared participant.

A create of a conversation lands and is told of the twin (a ``near_duplicate`` warning with its ref),
as ``duplicate_body`` is: the server never refuses on similarity (ADR 0055). Two ways to be the same
call: an attachment whose sha256 another conversation holds (the usual one: the transcript filed
again), else the same ``started_at`` and at least one ``participants`` name in common.

A chat or email that ends up to 14 days before a new one begins on the same ``channel``, with a shared participant, is
told of as a ``later_chunk`` (ADR 0065 §4): the new one may be the next part of that thread.

A conversation of the same ``channel`` and ``thread`` over an overlapping span is the stronger case, and
is refused, not warned (ADR 0065): :func:`refuse_overlap`, and :func:`refuse_narrowing` for a fuller version.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, NoReturn
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from a2kay.core.schema import is_unknown_thread
from a2kay.core.typed_errors import ConflictError, InvalidArgumentError
from a2kay.services.graph.store import Predicate
from a2kay.services.graph.store_schema import ATTACHMENT_SHA

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads

Span = tuple[datetime, datetime]

_KIND = "conversation"
_INSTANT_ID = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}Z(-\d+)?")
_STARTED = "started_at"
_PARTICIPANTS = "participants"
_ENDED = "ended_at"
_THREAD = "thread"
_CHANNEL = "channel"
_MEDIUM = "medium"
#: A chat or an email thread goes on over days; a call is over when it ends, so only these can have a next part.
_CHUNKED = frozenset({"chat", "email"})
#: How long a thread may go quiet and still be one conversation.
_CHUNK_DAYS = 14
#: The nearest earlier parts named, most recent first.
_CHUNK_LISTED = 3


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
        *(
            f"near_duplicate: {nodes[uri]} {reason}; if it is the same call, update that one instead and retire this one"
            for uri, reason in sorted(why.items())
            if uri in nodes
        ),
        *_later_chunks(mine, props, graph, visibility=visibility),
    ]


def _later_chunks(mine: str, props: Mapping[str, list[str]], graph: GraphReads, *, visibility: Visibility) -> list[str]:
    """``later_chunk`` warnings: a chat or email on the same channel, sharing a participant, that ended up to
    :data:`_CHUNK_DAYS` before this one began. A thread goes on over days, so this may be its next part, filed as
    a second conversation. The server cannot tell, so it names the candidates and says how to join (ADR 0065 §4)."""
    channel = _same(_first(props.get(_CHANNEL)))
    names = {n.casefold(): n for n in props.get(_PARTICIPANTS, [])}
    began = span_of(_first(props.get(_STARTED)), _first(props.get(_ENDED)))
    if _first(props.get(_MEDIUM)) not in _CHUNKED or not channel or not names or began is None:
        return []
    found: set[str] = set()
    for name in names.values():
        found |= graph.match_uris(type_=_KIND, predicates=[Predicate(_PARTICIPANTS, "=", "text", name)], visibility=visibility)
    found.discard(mine)
    out: list[tuple[datetime, str]] = []
    for node in graph.nodes_at_uris(sorted(found), visibility=visibility):
        held = graph.props_for(node.uri)
        if _first(held.get(_MEDIUM)) not in _CHUNKED or _same(_first(held.get(_CHANNEL))) != channel:
            continue
        before = span_of(_first(held.get(_STARTED)), _first(held.get(_ENDED)))
        if before is None or not timedelta(0) <= began[0] - before[1] <= timedelta(days=_CHUNK_DAYS):
            continue
        shared = sorted(names[n.casefold()] for n in held.get(_PARTICIPANTS, []) if n.casefold() in names)
        if not shared:
            continue
        gap = f"[gap: nothing held between {_stamp(before[1])} and {_stamp(began[0])}]"
        head = f"later_chunk: {node.anchor} (same channel, shares {', '.join(shared)}) ended {_stamp(before[1])}"
        how = (
            "if this is its next part, file it as a fuller version of that one, keeping its started_at and moving "
            f"ended_at to this end: its transcript, then `{gap}`, then this one's; retire this one"
        )
        out.append((before[1], f"{head}; {how}"))
    return [text for _, text in sorted(out, reverse=True)[:_CHUNK_LISTED]]


def _stamp(instant: datetime) -> str:
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def refuse_overlap(fields: Mapping[str, object], graph: GraphReads, *, visibility: Visibility, own: str | None = None) -> None:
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


def refuse_narrowing(held: Mapping[str, object], new: Mapping[str, object]) -> None:
    """Refuse a fuller version of a conversation with a thread whose span does not contain the old span (ADR 0065)."""
    old = span_of(held.get(_STARTED), held.get(_ENDED))
    now = span_of(new.get(_STARTED), new.get(_ENDED))
    if _text(held.get(_THREAD)) is None or is_unknown_thread(held.get(_THREAD)) or old is None or now is None:
        return
    if now[0] > old[0] or now[1] < old[1]:
        msg = f"conflict: the new span {shown(now)} does not contain the span this conversation holds, {shown(old)}"
        hint = "a fuller version covers all of the old: send started_at and ended_at that include it"
        raise ConflictError(msg, hint=hint, details={"held": shown(old), "new": shown(now)})


_CLOCK = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_ZONED = re.compile(r"(?:Z|[+-]\d{2}(?::?\d{2})?)$", re.IGNORECASE)
_TZ = "tz"
_APPROXIMATE = "time_approximate"


def _needs_time(why: str, hint: str, argument: str) -> NoReturn:
    msg = f"invalid_argument: {why}"
    raise InvalidArgumentError(msg, hint=hint, details={"argument": argument, "kind": _KIND})


def require_time(fields: Mapping[str, object], *, supplied_id: str | None = None) -> dict[str, object]:
    """``fields`` of a new conversation with its start as an instant, or a refusal that asks for what is missing.

    A conversation needs the time it started and a time zone (ADR 0046's neighbour, a2kay-ba8o.12): ``started_at``
    carries a zone (``Z``, ``+03:00``), or a local time comes with ``tz`` (an IANA name) and is converted to the
    UTC instant the id keeps. A start the caller can only estimate is written with ``time_approximate: true``,
    which stays on the entity: a guess is never silent. An id that is already an instant stands for the start."""
    out = dict(fields)
    raw = out.get(_STARTED)
    text = raw.isoformat() if isinstance(raw, datetime) else (raw.strip() if isinstance(raw, str) else "")
    zone = out.get(_TZ)
    if not text and supplied_id is not None and _INSTANT_ID.fullmatch(supplied_id):
        return out
    if not text or not _CLOCK.match(text):
        what = "no start time" if not text else f"{text!r} has a date but no time of day"
        _needs_time(
            f"a conversation needs the time it started and its time zone; {what}. Ask the user, or estimate it and say so",
            "supply started_at as an instant with a zone (2026-10-14T15:01:00+03:00), or local time with tz (Europe/Berlin); "
            "when only roughly known, estimate (morning is about 11:00) and add time_approximate: true",
            _STARTED,
        )
    if not _ZONED.search(text):
        if not isinstance(zone, str) or not zone.strip():
            _needs_time(
                f"started_at {text!r} is local time and no time zone is known; never assume one",
                "ask the user which time zone it was, then send tz (an IANA name, Europe/Berlin) with it, or started_at with an offset",
                _TZ,
            )
        try:
            local = datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone.strip()))
        except (ZoneInfoNotFoundError, ValueError):
            _needs_time(f"tz {zone!r} is not a time zone name", "use an IANA name such as Europe/Berlin or America/New_York", _TZ)
        out[_STARTED] = local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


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
