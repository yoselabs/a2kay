from __future__ import annotations

import asyncio
import contextlib
import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from a2kay.core.calls.call_context import current_call
from a2kay.core.typed_errors import InternalError, ReadOnlyError
from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.core.writes.own_writes import OwnWrites
from a2kay.core.writes.read_only import SYNC_PRINCIPAL, read_only
from a2kay.core.writes.write_guard import WriteGuard

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable
    from pathlib import Path

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Change:
    """One commit's worth of change: exact vault-relative paths, a subject line, who made it,
    and the trailers that name what caused it.
    """

    paths: tuple[str, ...]
    label: str
    principal: str
    trailers: tuple[tuple[str, str], ...] = ()


class Recorder(Protocol):
    def record(self, change: Change) -> str | None: ...


@dataclass
class _Open:
    """The outermost scope's collection, shared by every scope nested in it."""

    label: str | None = None
    principal: str | None = None
    paths: dict[str, None] = field(default_factory=dict)
    entities: dict[str, None] = field(default_factory=dict)
    moves: list[tuple[str, str]] = field(default_factory=list)


_OPEN: ContextVar[_Open | None] = ContextVar("a2kay_write_scope", default=None)


class WriteScope:
    def __init__(
        self,
        guard: WriteGuard | None = None,
        history: Recorder | None = None,
        *,
        vault: Path | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.guard = guard or WriteGuard()
        self.history = history
        self.own_writes = OwnWrites(vault) if vault is not None else None
        self._log = logger or _log

    def binaries_allowed(self) -> bool:
        check: Callable[[], bool] | None = getattr(self.history, "binaries_allowed", None)
        return True if check is None else check()

    @contextlib.asynccontextmanager
    async def __call__(self, *, label: str | None = None, principal: str | None = None) -> AsyncGenerator[None]:
        call = current_call()
        if call is not None and call.read_only:
            msg = f"read verb {call.verb or '?'} tried to write to the vault"
            raise InternalError(msg)
        if call is not None and read_only() and principal != SYNC_PRINCIPAL:
            msg = "this server is read-only (A2KAY_READ_ONLY): nothing can be written here"
            raise ReadOnlyError(msg)
        if _OPEN.get() is not None:
            yield
            return
        async with self.guard:
            opened = _Open(label=label, principal=principal)
            token = _OPEN.set(opened)
            try:
                yield
            finally:
                _OPEN.reset(token)
                self._record_own(opened)
                await self._commit(opened)

    def batch(self, label: str, *, principal: str | None = None) -> contextlib.AbstractAsyncContextManager[None]:
        return self(label=label, principal=principal)

    @staticmethod
    def touched(*paths: str, entity: str | None = None) -> None:
        opened = _OPEN.get()
        if opened is None:
            return
        for path in paths:
            opened.paths[path] = None
        if entity is not None:
            opened.entities[entity] = None

    @staticmethod
    def moved(old: str, new: str, *, entity: str | None = None) -> None:
        opened = _OPEN.get()
        if opened is None:
            return
        WriteScope.touched(old, new, entity=entity)
        opened.moves.append((old, new))

    def _record_own(self, opened: _Open) -> None:
        own = self.own_writes
        if own is None or not opened.paths:
            return
        rels: list[str] = []
        for path in opened.paths:
            if path.startswith("/"):
                prefix = f"{own.vault}/"
                if not path.startswith(prefix):
                    continue
                path = path.removeprefix(prefix)  # noqa: PLW2901
            rels.append(path)
        try:
            own.record(rels)
        except OSError:
            self._log.debug("own-writes: could not record %s", rels, exc_info=True)

    async def _commit(self, opened: _Open) -> None:
        if self.history is None or not opened.paths:
            return
        change = _change_for(opened)
        try:
            await asyncio.to_thread(self.history.record, change)
        except Exception:  # noqa: BLE001
            self._log.exception("history: recording %r failed", change.label)


def _change_for(opened: _Open) -> Change:
    call = current_call()
    principal = call.principal if call else (opened.principal or "fs")
    trailers: list[tuple[str, str]] = [("A2kay-Entity", uri) for uri in opened.entities]
    trailers.append(("A2kay-Principal", principal))
    if call is not None:
        trailers.append(("A2kay-Trace", call.trace_id))
        if call.session_id:
            trailers.append(("A2kay-Session", call.session_id))
        if call.job_run:
            trailers.append(("A2kay-Job-Run", call.job_run))
    if record_merge_on() and (principal.startswith("job:") or (call is not None and call.job_run)):
        trailers.append(("A2kay-Job-Paid", "no" if call is not None and call.job_paid is False else "yes"))
    trailers.extend(("A2kay-Path", f"{old} -> {new}") for old, new in opened.moves)
    return Change(
        paths=tuple(opened.paths), label=_label(opened, call.verb if call else None), principal=principal, trailers=tuple(trailers)
    )


def _label(opened: _Open, verb: str | None) -> str:
    if opened.label:
        return opened.label
    subjects = [uri.removeprefix("kay://entity/") for uri in opened.entities]
    what = ", ".join(subjects[:3]) + (f" (+{len(subjects) - 3})" if len(subjects) > 3 else "")
    return " ".join(part for part in (verb or "write", what) if part)


__all__ = ["Change", "Recorder", "WriteScope"]
