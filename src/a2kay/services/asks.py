"""Asks — questions from the system to the owner (asks).

An ask is a core kind stored as a vault file under ``Asks/``, so it syncs to every
device. It is **open** while it has no ``answer``. Answering is an ordinary update; the
asker (a job, or the engine) reads the answer, applies it and deletes the ask.

This module reads asks off the graph index (``answer`` and ``asked_by`` are node
properties, ``about`` too), so neither ``intro`` nor a notice opens a file.

**Notices.** :class:`AskNotices` decides the one line a tool result carries. Per
session it keeps the asks it has announced and whether it has said the open count:

- an ask it has not announced is announced once (``1 new ask: <question>``);
- otherwise the open count, once a session (a2kay-6x01.6);
- otherwise nothing, so a session that postponed its asks is not told again.

A session's first call counts ordinary existing asks as announced: those are reached
through the count and ``intro``. Persistent job failures are named immediately, including
after reconnect, so a missing provider's reason and hint are visible. An ask is known by id and
question together, because an id is minted as max+1 and comes back once the newest ask
is deleted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL, Visibility

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphReads

ASK_KIND = "ask"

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


def open_asks(graph: GraphReads, *, visibility: Visibility = FULL) -> list[OpenAsk]:
    """Every ask without an answer, oldest first."""
    found: list[OpenAsk] = []
    for node in graph.query_nodes(type_=ASK_KIND, limit=_SCAN_LIMIT):
        if not visibility.admits(node.sensitivity_eff):
            continue
        props = graph.props_for(node.uri)
        if props.get("answer"):
            continue
        asked_by = props.get("asked_by") or [None]
        found.append(OpenAsk(id=node.id, question=node.title or node.id, about=props.get("about", []), asked_by=asked_by[0]))
    return sorted(found, key=lambda a: _number(a.id))


@dataclass
class _Session:
    announced: set[tuple[str, str]]
    counted: bool = False


class AskNotices:
    """The notice line a tool result carries, per session."""

    def __init__(self, *, graph: GraphReads) -> None:
        self._graph = graph
        self._sessions: dict[str, _Session] = {}

    def line(self, session: str) -> str | None:
        """The notice for this call of ``session``, or ``None``; advances its state."""
        asks = open_asks(self._graph)
        current = {(a.id, a.question) for a in asks}
        state = self._sessions.get(session)
        if state is None:
            persistent = {(a.id, a.question) for a in asks if not (a.asked_by or "").startswith("job-failure:")}
            state = self._sessions[session] = _Session(announced=persistent)
        new = [a for a in asks if (a.id, a.question) not in state.announced]
        # Forget answered and deleted asks, so a reused id is new again.
        state.announced = current
        if new:
            # Being told of a new ask is being told there are asks: the count is not said after it.
            state.counted = True
            return _new_line(new)
        if asks and not state.counted:
            state.counted = True
            return _count_line(len(asks))
        return None


def open_count_line(graph: GraphReads) -> str | None:
    """The open-count notice with no session behind it, for a caller that is one call long (the CLI), or ``None``."""
    asks = open_asks(graph)
    return _count_line(len(asks)) if asks else None


def _count_line(count: int) -> str:
    return f"{count} open ask{'s' if count != 1 else ''} — intro(view='asks') lists them"


def _new_line(new: list[OpenAsk]) -> str:
    named = "; ".join(a.question for a in new[:_NAMED])
    more = f"; and {len(new) - _NAMED} more" if len(new) > _NAMED else ""
    return f"{len(new)} new ask{'s' if len(new) != 1 else ''}: {named}{more}"


__all__ = ["ASK_KIND", "AskNotices", "OpenAsk", "open_asks", "open_count_line"]
