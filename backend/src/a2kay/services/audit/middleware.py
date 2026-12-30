from __future__ import annotations

import contextlib
import functools
import inspect
import itertools
import logging
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, ParamSpec, Protocol, TypeVar, cast

import verbs

from a2kay.core.calls.call_context import CLI_PRINCIPAL, Call, acting_job, came_through_cli, current_call, entered, stamp_trace
from a2kay.services.audit.store import AuditEntry, AuditStore
from a2kay.transport.agent_surface import BRIDGE_CLIENT_HEADER, BRIDGE_SESSION_HEADER
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from fastmcp.server.context import Context

    from a2kay.core.writes.leases import LeaseRegistry

_log = logging.getLogger(__name__)

_emitter_observers: ContextVar[tuple[Callable[[AuditEmitter], object], ...]] = ContextVar("audit_emitter_observers", default=())


@contextlib.contextmanager
def observe_emitters(observer: Callable[[AuditEmitter], object]) -> Generator[None]:
    token = _emitter_observers.set((*_emitter_observers.get(), observer))
    try:
        yield
    finally:
        _emitter_observers.reset(token)


class _HasSessionId(Protocol):
    @property
    def session_id(self) -> str: ...


class _VerbLock(Protocol):
    def refuse(self, verb: str) -> None: ...


P = ParamSpec("P")
R = TypeVar("R")

_DEFAULT_REDACT: frozenset[str] = frozenset({"body", "frontmatter", "file", "bytes", "binary"})


def _redact_args(args: dict[str, object], extra: frozenset[str]) -> dict[str, object]:
    drop = _DEFAULT_REDACT | extra
    return {k: v for k, v in args.items() if k not in drop}


def _session() -> Context | None:
    from fastmcp.server.context import _current_context  # noqa: PLC0415

    return _current_context.get()


def _spoke_token() -> str | None:
    from fastmcp.server.dependencies import get_http_headers  # noqa: PLC0415

    try:
        return get_http_headers(include={SPOKE_TOKEN_HEADER.lower()}).get(SPOKE_TOKEN_HEADER.lower())
    except RuntimeError:
        return None


def _bridge_headers() -> dict[str, str]:
    from fastmcp.server.dependencies import get_http_headers  # noqa: PLC0415

    try:
        return get_http_headers(include={BRIDGE_SESSION_HEADER.lower(), BRIDGE_CLIENT_HEADER.lower()})
    except RuntimeError:
        return {}


def bridged_session() -> str | None:
    return _bridge_headers().get(BRIDGE_SESSION_HEADER.lower())


UI_CLIENT_NAME = "a2kay-ui"
UI_PRINCIPAL = "ui"


def resolve_call(leases: LeaseRegistry | None, verb: str | None = None) -> Call:
    ctx = _session()
    if came_through_cli():
        return Call(principal=CLI_PRINCIPAL, verb=verb, session_id=_session_id(ctx))
    if ctx is None:
        job = acting_job()
        if job is not None:
            return Call(principal=job.principal, verb=verb, job_run=job.job_run, job_paid=job.job_paid)
        return Call(principal=CLI_PRINCIPAL, verb=verb)
    token = _spoke_token()
    lease = leases.resolve(token) if leases is not None and token else None
    if lease is not None:
        run = lease.claims.get("run_id")
        paid = lease.claims.get("job_paid")
        return Call(
            principal=lease.subject,
            verb=verb,
            job_run=run if isinstance(run, str) else None,
            job_paid=paid if isinstance(paid, bool) else None,
        )
    bridged = _bridge_headers()
    session_id = bridged.get(BRIDGE_SESSION_HEADER.lower()) or _session_id(ctx)
    try:
        params = ctx.session.client_params
        own = params.clientInfo.name if params is not None and params.clientInfo.name else "unknown"
    except Exception:  # noqa: BLE001
        own = "unknown"
    name = bridged.get(BRIDGE_CLIENT_HEADER.lower()) or own
    principal = UI_PRINCIPAL if name == UI_CLIENT_NAME else f"mcp:{name}"
    return Call(principal=principal, verb=verb, session_id=session_id)


def _session_id(ctx: _HasSessionId | None) -> str | None:
    try:
        return ctx.session_id if ctx is not None else None
    except Exception:  # noqa: BLE001
        return None


def _result_label(value: object, raised: BaseException | None) -> str:
    if raised is not None and not isinstance(raised, Exception):
        return f"cancelled:{type(raised).__name__}"
    if raised is not None:
        kind = getattr(type(raised), "kind", None) or type(raised).__name__.lower()
        reason = type(raised).__name__
        return f"error:{kind}:{reason}"
    sev = getattr(value, "severity", None)
    if sev == "warn":
        return f"warn:{type(value).__name__}"
    return "ok"


SLOW_AFTER_SECONDS = 5.0
WATCH_INTERVAL_SECONDS = 1.0


@dataclass
class _Flight:
    """One verb call that has begun and not ended."""

    began: float
    verb: str
    kwargs: dict[str, object]
    extra_redact: frozenset[str]
    call: Call
    announced: bool = False


class _AuditEmitter:
    def __init__(
        self,
        store: AuditStore,
        instance: str = "default",
        leases: LeaseRegistry | None = None,
        lock: _VerbLock | None = None,
        *,
        sensitivity: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self._clock = clock
        self._flights: dict[int, _Flight] = {}
        self._flight_ids = itertools.count()
        self._flights_lock = threading.Lock()
        self._watch: threading.Thread | None = None
        self._stop = threading.Event()
        self.sensitivity = sensitivity
        self.instance = instance
        self.leases = leases
        self.lock = lock
        for observer in _emitter_observers.get():
            observer(self)

    def begin(self, verb: str, kwargs: dict[str, object], extra_redact: frozenset[str], call: Call) -> int:
        flight = _Flight(self._clock(), verb, kwargs, extra_redact, call)
        with self._flights_lock:
            if self._stop.is_set():
                msg = "the audit emitter is closed"
                raise ValueError(msg)
            token = next(self._flight_ids)
            self._flights[token] = flight
            if self._watch is None:
                self._watch = threading.Thread(target=self._watch_flights, name="audit-watch", daemon=True)
                self._watch.start()
        return token

    def close(self) -> None:
        with self._flights_lock:
            self._stop.set()
            watch = self._watch
        if watch is not None:
            watch.join()
        self.store.close()

    def end(self, token: int) -> None:
        with self._flights_lock:
            self._flights.pop(token, None)

    def announce_slow(self) -> int:
        now = self._clock()
        with self._flights_lock:
            slow = [f for f in self._flights.values() if not f.announced and now - f.began >= SLOW_AFTER_SECONDS]
            for flight in slow:
                flight.announced = True
        for flight in slow:
            self.emit(
                flight.verb,
                _redact_args(dict(flight.kwargs), flight.extra_redact),
                "started",
                int((now - flight.began) * 1000),
                flight.call,
            )
        return len(slow)

    def _watch_flights(self) -> None:
        while not self._stop.wait(WATCH_INTERVAL_SECONDS):
            if self.store.closed:
                return
            try:
                self.announce_slow()
            except Exception:  # noqa: BLE001
                _log.debug("audit watch skipped a look", exc_info=True)

    def emit(
        self,
        verb: str,
        args_redacted: dict[str, object],
        result_label: str,
        latency_ms: int,
        call: Call,
    ) -> None:
        self.store.append(
            AuditEntry(
                verb=verb,
                args_redacted=args_redacted,
                result=result_label,
                latency_ms=latency_ms,
                instance=self.instance,
                principal=call.principal,
                session_id=call.session_id,
                trace_id=call.trace_id,
                exposed=call.exposure.lines(),
                consent=call.exposure.consent,
            ),
        )


def audited(
    verb: str,
    *,
    redact: tuple[str, ...] = (),
    emitter: _AuditEmitter | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    extra_redact = frozenset(redact)

    def _decorate(func: Callable[P, R]) -> Callable[P, R]:
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def _async_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                em = emitter or _emitter_from_self(args)
                start = time.perf_counter()
                raised: BaseException | None = None
                value: R | None = None
                with entered(current_call() or _start(em, verb, _async_wrapper)) as call, _in_flight(em, verb, kwargs, extra_redact, call):
                    try:
                        _refuse_while_locked(em, verb)
                        value = await func(*args, **kwargs)
                    except BaseException as exc:
                        raised = exc
                        stamp_trace(exc, call)
                        raise
                    else:
                        return cast("R", value)
                    finally:
                        latency_ms = int((time.perf_counter() - start) * 1000)
                        if em is not None:
                            em.emit(
                                verb=verb,
                                args_redacted=_redact_args(dict(kwargs), extra_redact),
                                result_label=_result_label(value, raised),
                                latency_ms=latency_ms,
                                call=call,
                            )

            return cast("Callable[P, R]", _async_wrapper)

        @functools.wraps(func)
        def _sync_wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            em = emitter or _emitter_from_self(args)
            start = time.perf_counter()
            raised: BaseException | None = None
            value: R | None = None
            with entered(current_call() or _start(em, verb, _sync_wrapper)) as call, _in_flight(em, verb, kwargs, extra_redact, call):
                try:
                    _refuse_while_locked(em, verb)
                    value = func(*args, **kwargs)
                except BaseException as exc:
                    raised = exc
                    stamp_trace(exc, call)
                    raise
                else:
                    return value
                finally:
                    latency_ms = int((time.perf_counter() - start) * 1000)
                    if em is not None:
                        em.emit(
                            verb=verb,
                            args_redacted=_redact_args(dict(kwargs), extra_redact),
                            result_label=_result_label(value, raised),
                            latency_ms=latency_ms,
                            call=call,
                        )

        return cast("Callable[P, R]", _sync_wrapper)

    return _decorate


@contextlib.contextmanager
def _in_flight(em: _AuditEmitter | None, verb: str, kwargs: dict[str, object], extra_redact: frozenset[str], call: Call) -> Generator[None]:
    token = em.begin(verb, kwargs, extra_redact, call) if em is not None else None
    try:
        yield
    finally:
        if em is not None and token is not None:
            em.end(token)


def _start(em: _AuditEmitter | None, verb: str, wrapper: object) -> Call:
    call = resolve_call(em.leases if em else None, verb)
    return replace(call, read_only=verbs.is_read(wrapper), sensitivity=em.sensitivity if em else True)


def _refuse_while_locked(em: _AuditEmitter | None, verb: str) -> None:
    if em is not None and em.lock is not None:
        em.lock.refuse(verb)


def _emitter_from_self(args: tuple[object, ...]) -> _AuditEmitter | None:
    if not args:
        return None
    self = args[0]
    em = getattr(self, "audit", None)
    return em if isinstance(em, _AuditEmitter) else None


__all__ = ["_AuditEmitter", "audited", "bridged_session", "resolve_call"]


AuditEmitter = _AuditEmitter
