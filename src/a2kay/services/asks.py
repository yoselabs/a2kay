"""Asks — questions from the system to the owner (asks).

An ask is a core kind stored as a vault file under ``Asks/``, so it syncs to every
device. It is **open** while it has no ``answer``. Answering is an ordinary update; the
asker (a job, or the engine) reads the answer, applies it and deletes the ask.

This module reads asks off the graph index (``answer`` and ``asked_by`` are node
properties, ``about`` too), so neither ``intro`` nor a notice opens a file.

**Notices.** :class:`AskNotices` decides the one line a tool result carries. Per
session it keeps the asks it has announced and when it last reminded the session of
open asks:

- an ask it has not announced is announced once (``1 new ask: <question>``);
- otherwise, when no reminder was given in the last 30 minutes, the open count;
- otherwise nothing, so a session that postponed its asks is not told again on
  every call.

A session's first call counts every existing ask as announced: those are reached
through the reminder and ``intro``, not announced one by one. An ask is known by id and
question together, because an id is minted as max+1 and comes back once the newest ask
is deleted.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.services.graph_store import GraphReads

ASK_KIND = "ask"

#: How often a session is reminded of asks it has already been told about.
REMIND_EVERY_S = 30 * 60

#: More asks than anyone answers; a notice and intro are read by a person.
_SCAN_LIMIT = 10_000

#: Questions named in one "new asks" line before the rest are counted.
_NAMED = 3


@dataclass(frozen=True)
class OpenAsk:
    """One ask still waiting for its answer."""

    id: str
    question: str
    about: list[str] = field(default_factory=list)
    asked_by: str | None = None


def _number(id_: str) -> int:
    return int(id_) if id_.isdigit() else -1


def open_asks(graph: GraphReads) -> list[OpenAsk]:
    """Every ask without an answer, oldest first."""
    found: list[OpenAsk] = []
    for node in graph.query_nodes(type_=ASK_KIND, limit=_SCAN_LIMIT):
        props = graph.props_for(node.uri)
        if props.get("answer"):
            continue
        asked_by = props.get("asked_by") or [None]
        found.append(OpenAsk(id=node.id, question=node.title or node.id, about=props.get("about", []), asked_by=asked_by[0]))
    return sorted(found, key=lambda a: _number(a.id))


@dataclass
class _Session:
    announced: set[tuple[str, str]]
    reminded_at: float | None = None


class AskNotices:
    """The notice line a tool result carries, per session."""

    def __init__(self, *, graph: GraphReads, clock: Callable[[], float] = time.monotonic) -> None:
        self._graph = graph
        self._clock = clock
        self._sessions: dict[str, _Session] = {}

    def line(self, session: str) -> str | None:
        """The notice for this call of ``session``, or ``None``; advances its state."""
        asks = open_asks(self._graph)
        current = {(a.id, a.question) for a in asks}
        state = self._sessions.get(session)
        if state is None:
            state = self._sessions[session] = _Session(announced=set(current))
        new = [a for a in asks if (a.id, a.question) not in state.announced]
        # Forget answered and deleted asks, so a reused id is new again.
        state.announced = current
        now = self._clock()
        if new:
            # Being told of a new ask is being reminded: the count waits another 30 minutes.
            state.reminded_at = now
            return _new_line(new)
        if asks and (state.reminded_at is None or now - state.reminded_at >= REMIND_EVERY_S):
            state.reminded_at = now
            return f"{len(asks)} open ask{'s' if len(asks) != 1 else ''} — intro(sections=['asks'], detail=true) lists them"
        return None


def _new_line(new: list[OpenAsk]) -> str:
    named = "; ".join(a.question for a in new[:_NAMED])
    more = f"; and {len(new) - _NAMED} more" if len(new) > _NAMED else ""
    return f"{len(new)} new ask{'s' if len(new) != 1 else ''}: {named}{more}"


__all__ = ["ASK_KIND", "REMIND_EVERY_S", "AskNotices", "OpenAsk", "open_asks"]
