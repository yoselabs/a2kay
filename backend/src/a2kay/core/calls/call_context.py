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
    on one; ``job_run`` the run id of the job that made it. ``read_only`` is True when
    that verb is marked read or list: the write scope then refuses (init-only-vaults D4).
    """

    principal: str
    verb: str | None = None
    session_id: str | None = None
    job_run: str | None = None
    job_paid: bool | None = None
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    read_only: bool = False
    exposure: Exposure = field(default_factory=Exposure, compare=False)
    sensitivity: bool = True


_CURRENT: ContextVar[Call | None] = ContextVar("a2kay_call", default=None)

CLI_PRINCIPAL = "cli"
JOB_PREFIX = "job"


_JOB: ContextVar[Call | None] = ContextVar("a2kay_job", default=None)


@contextlib.contextmanager
def as_job(job: str | Call) -> Generator[None]:
    call = Call(principal=f"job:{job}", job_run=uuid.uuid4().hex[:12]) if isinstance(job, str) else job
    token = _JOB.set(call)
    try:
        yield
    finally:
        _JOB.reset(token)


def acting_job() -> Call | None:
    return _JOB.get()


_CLI_ENDPOINT: ContextVar[bool] = ContextVar("a2kay_cli_endpoint", default=False)


@contextlib.contextmanager
def via_cli_endpoint() -> Generator[None]:
    token = _CLI_ENDPOINT.set(True)
    try:
        yield
    finally:
        _CLI_ENDPOINT.reset(token)


def came_through_cli() -> bool:
    return _CLI_ENDPOINT.get()


def is_job(call: Call | None) -> bool:
    return call is not None and (call.principal == JOB_PREFIX or call.principal.startswith(f"{JOB_PREFIX}:"))


def base_visibility(call: Call | None) -> Visibility:
    if call is None or call.principal == CLI_PRINCIPAL or not call.sensitivity:
        return FULL
    return NORMAL


def current_call() -> Call | None:
    return _CURRENT.get()


@contextlib.contextmanager
def entered(call: Call) -> Generator[Call]:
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


_TRACE_ATTR = "a2kay_trace_id"


def stamp_trace(exc: BaseException, call: Call) -> None:
    if call.principal.startswith("job:"):
        exc.__dict__["a2kay_job"] = call.principal.removeprefix("job:")
    if getattr(exc, _TRACE_ATTR, None) is None:
        setattr(exc, _TRACE_ATTR, call.trace_id)


def trace_of(exc: BaseException) -> str:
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
