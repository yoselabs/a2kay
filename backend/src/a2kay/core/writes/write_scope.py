"""The write scope — the one critical section every vault write runs in (server-owned-history D1).

A write scope serializes writers on the process-global :class:`WriteGuard`, collects every
path the writers inside it touch, and — when the outermost scope exits — hands that exact
set to history as one commit. Nothing else decides what a commit contains: the file storage
reports each path at the moment it writes, moves or removes it (:meth:`WriteScope.touched`,
:meth:`WriteScope.moved`), and staging reads only that collection.

Nesting is per task: a scope entered while another is open in the same task joins it, so a
verb that calls another verb, or a loop of N updates inside
:meth:`WriteScope.batch`, commits once. The lock is not re-acquired on nesting — the guard
is a plain :class:`asyncio.Lock` and re-acquiring it would deadlock.

The commit runs on exit even when the body raised: files already written are the truth
(D8, D17), so history records what landed. Recording is best-effort and never raises.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from a2kay.core.calls.call_context import current_call
from a2kay.core.typed_errors import InternalError, ReadOnlyError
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
    and the trailers that name what caused it."""

    paths: tuple[str, ...]
    label: str
    principal: str
    trailers: tuple[tuple[str, str], ...] = ()


class Recorder(Protocol):
    """What a write scope needs from history: record one change, never raise."""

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
    """Guard + history + touched-path collector. One per vault, shared by every writer."""

    def __init__(self, guard: WriteGuard | None = None, history: Recorder | None = None, *, vault: Path | None = None) -> None:
        self.guard = guard or WriteGuard()
        self.history = history
        # What this process wrote, by content, so the fs-watcher can drop its own echo.
        # ``None`` without a vault root: nothing to hash against, nothing recorded.
        self.own_writes = OwnWrites(vault) if vault is not None else None

    def binaries_allowed(self) -> bool:
        """False when history could not commit a binary file now (git LFS is missing).

        Asked before a binary attachment is written, so its bytes are never left on disk
        with no way into history. A recorder that does not say allows them.
        """
        check: Callable[[], bool] | None = getattr(self.history, "binaries_allowed", None)
        return True if check is None else check()

    @contextlib.asynccontextmanager
    async def __call__(self, *, label: str | None = None, principal: str | None = None) -> AsyncGenerator[None]:
        """Enter the scope. ``label``/``principal`` name a commit no verb call names — the
        watcher's batch, boot recovery."""
        call = current_call()
        if call is not None and call.read_only:
            # A read verb may not write (init-only-vaults D4): refuse before any file changes.
            msg = f"read verb {call.verb or '?'} tried to write to the vault"
            raise InternalError(msg)
        if call is not None and read_only() and principal != SYNC_PRINCIPAL:
            # A call writes nothing on a read-only server; the watcher and boot recovery (no call) keep the index in step.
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
                # Still under the guard: a watcher burst that waits on the guard finds the
                # record already there.
                self._record_own(opened)
                await self._commit(opened)

    def batch(self, label: str, *, principal: str | None = None) -> contextlib.AbstractAsyncContextManager[None]:
        """One commit for a loop of writes (a link-name resync), labelled ``label``."""
        return self(label=label, principal=principal)

    @staticmethod
    def touched(*paths: str, entity: str | None = None) -> None:
        """Report vault-relative ``paths`` written or removed inside the open scope.

        ``entity`` is the ``kay://entity/<type>/<id>`` the paths belong to, when they belong
        to one. Outside any scope this is a no-op: code that writes with no scope open (a
        test, a one-off tool) is not in history's business.
        """
        opened = _OPEN.get()
        if opened is None:
            return
        for path in paths:
            opened.paths[path] = None
        if entity is not None:
            opened.entities[entity] = None

    @staticmethod
    def moved(old: str, new: str, *, entity: str | None = None) -> None:
        """Report a relocation: both paths are staged and the commit records ``old -> new``."""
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
                # A few writers report an absolute path; the watcher speaks vault-relative.
                prefix = f"{own.vault}/"
                if not path.startswith(prefix):
                    continue
                path = path.removeprefix(prefix)  # noqa: PLW2901 — normalized in place
            rels.append(path)
        try:
            own.record(rels)
        except OSError:  # best-effort: a missed record costs one scoped reconcile, no more
            _log.debug("own-writes: could not record %s", rels, exc_info=True)

    async def _commit(self, opened: _Open) -> None:
        if self.history is None or not opened.paths:
            return
        change = _change_for(opened)
        try:
            await asyncio.to_thread(self.history.record, change)
        except Exception:  # noqa: BLE001 — history is best-effort by contract
            # A recorder that raised anyway must not turn a write that already landed into a
            # failed verb.
            _log.exception("history: recording %r failed", change.label)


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
