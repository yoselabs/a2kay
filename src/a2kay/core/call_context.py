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

from a2kay.core.sensitivity import FULL, NORMAL, Exposure, Visibility, marks_shown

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
    #: The sensitive refs this call returned and the consent that let them through
    #: (entity-sensitivity D12). Mutable on a frozen call: the verb fills it, the audit
    #: line reads it.
    exposure: Exposure = field(default_factory=Exposure, compare=False)
    #: Whether the vault enforces sensitivity (ADR 0077), as it was when the call started. Off, the call sees
    #: everything and no reply carries a level or a withheld count. True unless the emitter says otherwise.
    sensitivity: bool = True
    #: Where the web UI is reached from, as this call's request reached the server (``http://localhost:7842``,
    #: ``https://kay.example.com/kay``); ``None`` off HTTP, where nothing serves the UI (a2kay-es7d).
    web_base: str | None = None


#: Attribute the verb decorators stamp on a verb (``routers._base.VerbMarker``). Here, not in
#: ``routers``, so the call-starting wrapper in ``services`` can read a verb's kind.
VERB_MARKER_ATTR = "_a2kay_verb"


def is_read_verb(fn: object) -> bool:
    """True when ``fn`` is stamped as a read or list verb."""
    marker = getattr(fn, VERB_MARKER_ATTR, None)
    return getattr(marker, "kind", None) in ("read", "list")


_CURRENT: ContextVar[Call | None] = ContextVar("a2kay_call", default=None)

#: The principal that reads everything: the owner at a terminal (entity-sensitivity D6).
CLI_PRINCIPAL = "cli"
#: Principals a job's calls carry, over the spoke or in process.
JOB_PREFIX = "job"


_JOB: ContextVar[str | None] = ContextVar("a2kay_job", default=None)


@contextlib.contextmanager
def as_job(name: str) -> Generator[None]:
    """Make every verb call started in the block a call by job ``name`` (``job:<name>``).

    For a job driven in process (``admin run_job``): with no MCP session and no spoke lease,
    its calls would otherwise read as the CLI's and see everything (entity-sensitivity D6).
    """
    token = _JOB.set(name)
    try:
        yield
    finally:
        _JOB.reset(token)


def acting_job() -> str | None:
    """The job an in-process call is made for, set by :func:`as_job`; ``None`` otherwise."""
    return _JOB.get()


_CLI_ENDPOINT: ContextVar[bool] = ContextVar("a2kay_cli_endpoint", default=False)


@contextlib.contextmanager
def via_cli_endpoint() -> Generator[None]:
    """Make every verb call started in the block a call by the CLI (``cli``).

    Entered by the server's CLI endpoint around each tool call (cli-through-the-server): the
    principal follows the endpoint the call came through, which only the CLI token opens,
    never a client name, which any agent can choose.
    """
    token = _CLI_ENDPOINT.set(True)
    try:
        yield
    finally:
        _CLI_ENDPOINT.reset(token)


def came_through_cli() -> bool:
    """Whether the call in progress arrived through the server's CLI endpoint."""
    return _CLI_ENDPOINT.get()


def is_job(call: Call | None) -> bool:
    """Whether ``call`` was made by a job, which never sees past normal."""
    return call is not None and (call.principal == JOB_PREFIX or call.principal.startswith(f"{JOB_PREFIX}:"))


def base_visibility(call: Call | None) -> Visibility:
    """What a call sees before any opt-in: everything for the CLI (and code that runs outside
    any verb call — the indexer, boot) and in a vault that does not enforce sensitivity, normal for every other principal."""
    if call is None or call.principal == CLI_PRINCIPAL or not call.sensitivity:
        return FULL
    return NORMAL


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
        with marks_shown(shown=call.sensitivity):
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


__all__ = [
    "CLI_PRINCIPAL",
    "Call",
    "acting_job",
    "as_job",
    "base_visibility",
    "came_through_cli",
    "current_call",
    "entered",
    "is_job",
    "stamp_trace",
    "trace_of",
    "via_cli_endpoint",
]
