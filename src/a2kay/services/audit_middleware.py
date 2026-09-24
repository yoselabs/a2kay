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

import functools
import inspect
import time
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar, cast

from a2kay.services.audit_store import AuditEntry, AuditStore

if TYPE_CHECKING:
    from collections.abc import Callable

P = ParamSpec("P")
R = TypeVar("R")

_DEFAULT_REDACT: frozenset[str] = frozenset({"body", "frontmatter", "file", "bytes", "binary"})


def _redact_args(args: dict[str, Any], extra: frozenset[str]) -> dict[str, Any]:
    drop = _DEFAULT_REDACT | extra
    return {k: v for k, v in args.items() if k not in drop}


def _request_principal() -> str | None:
    """The calling MCP session's id, or ``None`` when off an MCP request.

    One serve process is shared by MANY sessions, so the principal cannot be
    baked at emitter construction — it is resolved here, per invocation, from the
    live FastMCP request context. Returns ``None`` for CLI calls and tests (no
    active context) so the emitter falls back to its constructed principal.
    """
    from fastmcp.server.context import _current_context  # noqa: PLC0415 — optional per-request

    ctx = _current_context.get()
    if ctx is None:
        return None
    try:
        return ctx.session_id
    except Exception:  # noqa: BLE001
        # stdio / no-session transports expose no session id — not an error.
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


class _AuditEmitter:
    """Holds the AuditStore reference + instance/principal context.

    The decorator looks for an emitter on the wrapped function's first
    argument (``self``) — routers carry the emitter via the DI container.
    Tests can pass an emitter explicitly via ``audited(..., emitter=...)``.
    """

    def __init__(self, store: AuditStore, instance: str = "default", principal: str | None = None) -> None:
        self.store = store
        self.instance = instance
        self.principal = principal

    def emit(
        self,
        verb: str,
        args_redacted: dict[str, Any],
        result_label: str,
        latency_ms: int,
    ) -> None:
        # The principal is per-request (this server is shared by many sessions),
        # falling back to the constructed principal off an MCP request (CLI/tests).
        self.store.append(
            AuditEntry(
                verb=verb,
                args_redacted=args_redacted,
                result=result_label,
                latency_ms=latency_ms,
                instance=self.instance,
                principal=_request_principal() or self.principal,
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
                try:
                    value = await func(*args, **kwargs)
                except BaseException as exc:
                    raised = exc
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
                        )

            return cast("Callable[P, R]", _async_wrapper)

        @functools.wraps(func)
        def _sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            em = emitter or _emitter_from_self(args)
            start = time.perf_counter()
            raised: BaseException | None = None
            value: Any = None
            try:
                value = func(*args, **kwargs)
            except BaseException as exc:
                raised = exc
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
                    )

        return cast("Callable[P, R]", _sync_wrapper)

    return _decorate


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


__all__ = ["_AuditEmitter", "audited"]


# Public re-export with a friendlier name for routers.
AuditEmitter = _AuditEmitter
