"""Audit middleware — the `@audited` decorator that wraps every router verb.

Per ADR 0011 + audit-log spec, one row per verb invocation (MCP or CLI).
We achieve that by decorating each verb function with ``@audited(verb_name)``
inside the router modules. Since both transports end at the verb function,
this captures both paths without a transport-specific wrapper.

Redaction rules (default + per-verb opt-in):

- The default redactor drops ``body``, ``frontmatter``, and ``file`` from the
  recorded args dict (bodies and binaries never reach the audit log).
- Verbs that take additional sensitive args pass ``redact=("profile_body",)``
  to extend the drop list.
- Filenames, types, ids, and slugs are kept (the spec calls them out as safe).

It lives in ``services`` rather than ``core`` because it constructs an ``AuditEntry``
and writes it to the ``AuditStore``: it is a service that happens to be spelled as a
decorator, and while it sat in ``core`` it was the substrate importing a store.

Latency is measured around the wrapped function call. Result is:
- ``ok``                — function returned normally
- ``warn:<class_name>`` — function returned a ValidationResult with warnings
- ``error:<kind>``      — function raised; the error's a2effect ``kind`` is captured
"""

from __future__ import annotations

import contextlib
import functools
import inspect
import itertools
import logging
import os
import threading
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar, cast

from a2kay.core.call_context import CLI_PRINCIPAL, Call, acting_job, came_through_cli, current_call, entered, is_read_verb, stamp_trace
from a2kay.core.web_base import WEB_URL_ENV, web_base
from a2kay.services.audit_store import AuditEntry, AuditStore
from a2kay.transport.agent_surface import BRIDGE_CLIENT_HEADER, BRIDGE_SESSION_HEADER
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from fastmcp.server.context import Context

    from a2kay.core.leases import LeaseRegistry
    from a2kay.services.history_sync import MergeLock

_log = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

_DEFAULT_REDACT: frozenset[str] = frozenset({"body", "frontmatter", "file", "bytes", "binary"})


def _redact_args(args: dict[str, Any], extra: frozenset[str]) -> dict[str, Any]:
    drop = _DEFAULT_REDACT | extra
    return {k: v for k, v in args.items() if k not in drop}


def _session() -> Context | None:
    """The live FastMCP request context, or None off an MCP request (CLI, tests)."""
    from fastmcp.server.context import _current_context  # noqa: PLC0415 — optional per-request

    return _current_context.get()


def _spoke_token() -> str | None:
    """The lease token on the current HTTP request, when the call came over the spoke."""
    from fastmcp.server.dependencies import get_http_headers  # noqa: PLC0415 — optional per-request

    try:
        return get_http_headers(include={SPOKE_TOKEN_HEADER.lower()}).get(SPOKE_TOKEN_HEADER.lower())
    except RuntimeError:
        return None


def _bridge_headers() -> dict[str, str]:
    """The session and client ``a2kay bridge`` names for the client behind it, when it does."""
    from fastmcp.server.dependencies import get_http_headers  # noqa: PLC0415 — optional per-request

    try:
        return get_http_headers(include={BRIDGE_SESSION_HEADER.lower(), BRIDGE_CLIENT_HEADER.lower()})
    except RuntimeError:
        return {}


def _request_headers() -> dict[str, str]:
    """What the web base is read from on the current HTTP request, or ``{}`` off HTTP (stdio, a test)."""
    from fastmcp.server.dependencies import get_http_headers  # noqa: PLC0415 — optional per-request

    try:
        return get_http_headers(include={"host", "x-forwarded-proto", "x-forwarded-prefix"})
    except RuntimeError:
        return {}


def _web_base() -> str | None:
    """Where this request's caller reaches the web UI; ``None`` with no HTTP request, even when ``A2KAY_WEB_URL`` is set."""
    headers = _request_headers()
    return web_base(headers, override=os.environ.get(WEB_URL_ENV)) if "host" in headers else None


def bridged_session() -> str | None:
    """The session ``a2kay bridge`` names for the client behind it, or ``None`` off the bridge.

    The bridge's proxy opens a fresh MCP session per request, so the MCP session id changes on
    every call; this is the one that stays put for the client's whole session."""
    return _bridge_headers().get(BRIDGE_SESSION_HEADER.lower())


#: The MCP client name the web UI introduces itself by, and the principal its calls carry
#: (audit-log). The minimal marker: the UI is an MCP client like any other, so its
#: ``clientInfo.name`` is what tells it apart; no separate transport or token.
UI_CLIENT_NAME = "a2kay-ui"
UI_PRINCIPAL = "ui"


def resolve_call(leases: LeaseRegistry | None, verb: str | None = None) -> Call:
    """Who is calling, decided once when a verb call starts (the one principal resolver).

    ``job:<name>`` when the request carries a live spoke lease or a job runs in process
    (:func:`~a2kay.core.call_context.as_job`), ``ui`` on an MCP session whose
    client is the web UI (``a2kay-ui``), ``mcp:<client name>`` on any other MCP session (the
    session id kept beside it, so two sessions of one client stay apart), ``cli`` through the
    server's CLI endpoint and otherwise.
    """
    ctx = _session()
    if came_through_cli():
        return Call(principal=CLI_PRINCIPAL, verb=verb, session_id=_session_id(ctx))
    if ctx is None:
        job = acting_job()
        return Call(principal=f"job:{job}" if job is not None else CLI_PRINCIPAL, verb=verb)
    token = _spoke_token()
    lease = leases.resolve(token) if leases is not None and token else None
    if lease is not None:
        run = lease.claims.get("run_id")
        return Call(principal=lease.subject, verb=verb, job_run=run if isinstance(run, str) else None)
    bridged = _bridge_headers()
    session_id = bridged.get(BRIDGE_SESSION_HEADER.lower()) or _session_id(ctx)
    try:
        params = ctx.session.client_params
        own = params.clientInfo.name if params is not None and params.clientInfo.name else "unknown"
    except Exception:  # noqa: BLE001 — a context without an initialized session
        own = "unknown"
    name = bridged.get(BRIDGE_CLIENT_HEADER.lower()) or own
    principal = UI_PRINCIPAL if name == UI_CLIENT_NAME else f"mcp:{name}"
    return Call(principal=principal, verb=verb, session_id=session_id, web_base=_web_base())


def _session_id(ctx: Any) -> str | None:
    try:
        return ctx.session_id if ctx is not None else None
    except Exception:  # noqa: BLE001 — stdio / no-session transports expose no session id
        return None


def _result_label(value: Any, raised: BaseException | None) -> str:
    if raised is not None and not isinstance(raised, Exception):
        # `asyncio.CancelledError`, `KeyboardInterrupt`, `SystemExit` derive from
        # BaseException, not Exception. Labelling one `error:bug:CancelledError` reads
        # as an a2kay defect in the audit log; a cancelled verb is an outcome, not a bug.
        return f"cancelled:{type(raised).__name__}"
    if raised is not None:
        # a2effect AppError subclasses expose ``kind`` as a class attribute.
        kind = getattr(type(raised), "kind", None) or type(raised).__name__.lower()
        reason = type(raised).__name__
        return f"error:{kind}:{reason}"
    # If the verb returned an object exposing ``severity`` (ValidationResult,
    # ConversionResult), surface its warning state.
    sev = getattr(value, "severity", None)
    if sev == "warn":
        return f"warn:{type(value).__name__}"
    return "ok"


#: A verb still running after this long leaves a ``started`` line, so a call that hangs or is killed has a trace (a2kay-9shh).
SLOW_AFTER_SECONDS = 5.0
#: How often the watch looks.
WATCH_INTERVAL_SECONDS = 1.0


@dataclass
class _Flight:
    """One verb call that has begun and not ended."""

    began: float
    verb: str
    kwargs: dict[str, Any]
    extra_redact: frozenset[str]
    call: Call
    announced: bool = False


class _AuditEmitter:
    """Holds the AuditStore reference + instance/principal context.

    The decorator looks for an emitter on the wrapped function's first
    argument (``self``) — routers carry the emitter via the DI container.
    Tests can pass an emitter explicitly via ``audited(..., emitter=...)``.
    """

    def __init__(
        self,
        store: AuditStore,
        instance: str = "default",
        leases: LeaseRegistry | None = None,
        lock: MergeLock | None = None,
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
        #: Whether the vault enforces sensitivity (ADR 0077): every call it starts carries it.
        self.sensitivity = sensitivity
        self.instance = instance
        self.leases = leases
        # The knowledge-base lock (server-owned-history D34): checked before every verb, so
        # a refused call is audited like any other failure.
        self.lock = lock

    def begin(self, verb: str, kwargs: dict[str, Any], extra_redact: frozenset[str], call: Call) -> int:
        """Note a verb call that has begun; ``end`` it when it returns. A watch thread looks for the slow ones."""
        flight = _Flight(self._clock(), verb, kwargs, extra_redact, call)
        with self._flights_lock:
            token = next(self._flight_ids)
            self._flights[token] = flight
            if self._watch is None:
                self._watch = threading.Thread(target=self._watch_flights, name="audit-watch", daemon=True)
                self._watch.start()
        return token

    def end(self, token: int) -> None:
        with self._flights_lock:
            self._flights.pop(token, None)

    def announce_slow(self) -> int:
        """Write a ``started`` line for each call running for :data:`SLOW_AFTER_SECONDS` or more that has none; how many."""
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
        """The watch thread: its own thread, since a verb that blocks the event loop is the one to catch (a2kay-v115)."""
        while not self.store.closed:
            time.sleep(WATCH_INTERVAL_SECONDS)
            try:
                self.announce_slow()
            except Exception:  # noqa: BLE001 — a closed store or a bad row must not end the watch
                _log.debug("audit watch skipped a look", exc_info=True)

    def emit(
        self,
        verb: str,
        args_redacted: dict[str, Any],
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
    """Decorate a router verb to emit one audit row per invocation.

    The decorator captures the keyword-argument dict, redacts sensitive keys,
    times the call, and emits a single audit entry on the way out (success or
    failure). Position-only args are not included in the recorded dict — that
    is intentional; verbs are keyword-driven.

    Parameters
    ----------
    verb : str
        The wire verb name (e.g., ``entity.read``). Goes into the audit row.
    redact : tuple[str, ...]
        Additional argument names to drop from the recorded dict.
    emitter : _AuditEmitter | None
        Test hook. Production code attaches an emitter to ``self`` via DI
        and the decorator picks it up from there.
    """
    extra_redact = frozenset(redact)

    def _decorate(func: Callable[P, R]) -> Callable[P, R]:
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def _async_wrapper(*args: Any, **kwargs: Any) -> Any:
                em = emitter or _emitter_from_self(args)
                start = time.perf_counter()
                raised: BaseException | None = None
                value: Any = None
                with entered(current_call() or _start(em, verb, _async_wrapper)) as call, _in_flight(em, verb, kwargs, extra_redact, call):
                    try:
                        _refuse_while_locked(em, verb)
                        value = await func(*args, **kwargs)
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

            return cast("Callable[P, R]", _async_wrapper)

        @functools.wraps(func)
        def _sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            em = emitter or _emitter_from_self(args)
            start = time.perf_counter()
            raised: BaseException | None = None
            value: Any = None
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
def _in_flight(em: _AuditEmitter | None, verb: str, kwargs: dict[str, Any], extra_redact: frozenset[str], call: Call) -> Generator[None]:
    """The verb call is in flight for the block: the watch may announce it when it runs long."""
    token = em.begin(verb, kwargs, extra_redact, call) if em is not None else None
    try:
        yield
    finally:
        if em is not None and token is not None:
            em.end(token)


def _start(em: _AuditEmitter | None, verb: str, wrapper: object) -> Call:
    """The call a verb starts: its principal, and whether the verb is read-only. The verb
    marker is stamped on ``wrapper`` after decoration, so it is read here, at call time."""
    call = resolve_call(em.leases if em else None, verb)
    return replace(call, read_only=is_read_verb(wrapper), sensitivity=em.sensitivity if em else True)


def _refuse_while_locked(em: _AuditEmitter | None, verb: str) -> None:
    """Raise when a merge conflict locks the knowledge base and ``verb`` must wait (D34)."""
    if em is not None and em.lock is not None:
        em.lock.refuse(verb)


def _emitter_from_self(args: tuple[Any, ...]) -> _AuditEmitter | None:
    """Look for an emitter on the wrapped function's first argument.

    Routers are constructed with an ``audit: _AuditEmitter`` attribute via
    DI; the decorator pulls it off automatically so verb functions stay
    clean. When ``self`` is missing (free function) or has no emitter, the
    decorator becomes a no-op for audit purposes (silent on dev fixtures).
    """
    if not args:
        return None
    self = args[0]
    em = getattr(self, "audit", None)
    return em if isinstance(em, _AuditEmitter) else None


__all__ = ["_AuditEmitter", "audited", "bridged_session", "resolve_call"]


# Public re-export with a friendlier name for routers.
AuditEmitter = _AuditEmitter
