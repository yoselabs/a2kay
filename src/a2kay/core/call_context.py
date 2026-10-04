"""The call in progress: who made it and which trace it belongs to (server-owned-history D7).

One verb call is one trace. Its id and its principal are decided when the call starts,
and every record the call leaves — the audit row, the history commit's trailers, the
change events it publishes — reads them from here, so they agree by construction.

A verb invoked inside another verb's call joins the outer call: one user act, one trace.
Nothing is set outside a verb call; code that runs on its own (the watcher, boot
recovery) names itself when it records history.
"""

from __future__ import annotations

import contextlib
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator


@dataclass(frozen=True)
class Call:
    """The verb call in progress.

    ``principal`` is ``mcp:<client name>``, ``job:<name>`` or ``cli``. ``verb`` is the
    verb that started the call. ``session_id`` is the MCP session id when the call arrived
    on one; ``job_run`` the run id of the job whose lease made it. ``read_only`` is True when
    that verb is marked read or list: the write scope then refuses (init-only-vaults D4).
    """

    principal: str
    verb: str | None = None
    session_id: str | None = None
    job_run: str | None = None
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    read_only: bool = False


#: Attribute the verb decorators stamp on a verb (``routers._base.VerbMarker``). Here, not in
#: ``routers``, so the call-starting wrapper in ``services`` can read a verb's kind.
VERB_MARKER_ATTR = "_a2kay_verb"


def is_read_verb(fn: object) -> bool:
    """True when ``fn`` is stamped as a read or list verb."""
    marker = getattr(fn, VERB_MARKER_ATTR, None)
    return getattr(marker, "kind", None) in ("read", "list")


_CURRENT: ContextVar[Call | None] = ContextVar("a2kay_call", default=None)


def current_call() -> Call | None:
    """The call in progress, or None outside any verb call."""
    return _CURRENT.get()


@contextlib.contextmanager
def entered(call: Call) -> Generator[Call]:
    """Make ``call`` current for the block; an outer call already in progress wins."""
    outer = _CURRENT.get()
    if outer is not None:
        yield outer
        return
    token = _CURRENT.set(call)
    try:
        yield call
    finally:
        _CURRENT.reset(token)


#: Where a failed call leaves its trace id on the exception, so a boundary that renders the
#: exception after the call has ended (the MCP error wrap) names the same trace the audit
#: row and the server log do.
_TRACE_ATTR = "a2kay_trace_id"


def stamp_trace(exc: BaseException, call: Call) -> None:
    """Record on ``exc`` the trace of the call it ended (the innermost stamp wins)."""
    if getattr(exc, _TRACE_ATTR, None) is None:
        setattr(exc, _TRACE_ATTR, call.trace_id)


def trace_of(exc: BaseException) -> str:
    """The trace id ``exc`` was stamped with, or a fresh one when no call saw it."""
    stamped = getattr(exc, _TRACE_ATTR, None)
    return stamped if isinstance(stamped, str) else str(uuid.uuid4())


__all__ = ["Call", "current_call", "entered", "stamp_trace", "trace_of"]
