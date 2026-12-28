from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL, Visibility

if TYPE_CHECKING:
    from a2kay.services.graph.store import GraphReads

ASK_KIND = "ask"

_SCAN_LIMIT = 10_000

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
    def __init__(self, *, graph: GraphReads) -> None:
        self._graph = graph
        self._sessions: dict[str, _Session] = {}

    def line(self, session: str) -> str | None:
        asks = open_asks(self._graph)
        current = {(a.id, a.question) for a in asks}
        state = self._sessions.get(session)
        if state is None:
            persistent = {(a.id, a.question) for a in asks if not (a.asked_by or "").startswith("job-failure:")}
            state = self._sessions[session] = _Session(announced=persistent)
        new = [a for a in asks if (a.id, a.question) not in state.announced]
        state.announced = current
        if new:
            state.counted = True
            return _new_line(new)
        if asks and not state.counted:
            state.counted = True
            return _count_line(len(asks))
        return None


def open_count_line(graph: GraphReads) -> str | None:
    asks = open_asks(graph)
    return _count_line(len(asks)) if asks else None


def _count_line(count: int) -> str:
    return f"{count} open ask{'s' if count != 1 else ''} — intro(view='asks') lists them"


def _new_line(new: list[OpenAsk]) -> str:
    named = "; ".join(a.question for a in new[:_NAMED])
    more = f"; and {len(new) - _NAMED} more" if len(new) > _NAMED else ""
    return f"{len(new)} new ask{'s' if len(new) != 1 else ''}: {named}{more}"


__all__ = ["ASK_KIND", "AskNotices", "OpenAsk", "open_asks", "open_count_line"]
