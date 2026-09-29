"""ChangeEvent + ChangeEventBus — the post-commit change seam (change-events).

The entity write path publishes a :class:`ChangeEvent` after every committed
write (file + graph + search durable, success only). The bus is a plain
in-process, synchronous publish/subscribe — no async, no persistence: a fresh
process starts empty and holds nothing beyond its current subscriber set.

Producer: ``routers/entity.py`` (injected, like ``search``/``write_guard``).
Consumer: the in-serve job trigger service subscribes a dispatcher under
``serve`` only. With no subscriber, ``publish`` is a cheap no-op — exactly the
CLI / standalone-job case.

Lives in ``core`` so both the router (producer) and the jobs layer (consumer)
depend on it without a ``routers → jobs`` import edge.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from a2kay.core.call_context import current_call

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from a2kay.core.uri import EntityURI

ChangeOp = Literal["created", "updated", "deleted", "moved"]


@dataclass(frozen=True)
class ChangeEvent:
    """A committed entity mutation. ``old_uri`` is set only for ``moved``."""

    type_: str
    id: str
    uri: str
    op: ChangeOp
    instance: str
    at: datetime
    old_uri: str | None = None
    #: The trace, principal and job run of the verb call that made the change, when
    #: one was in progress — the same values its audit row and history commit carry.
    trace_id: str | None = None
    principal: str | None = None
    job_run: str | None = None


class ChangeEventBus:
    """In-memory synchronous publish/subscribe over :class:`ChangeEvent`.

    **Subscribers are held by STRONG reference, deliberately.** A weak one would make
    the ordinary spelling — ``bus.subscribe(lambda e: ...)``, or a bound method of an
    object the caller does not otherwise keep — collect immediately and silently stop
    delivering. Missed events with no error is a worse failure than a held reference,
    and it is the one a caller cannot see. The cost is that a subscription outlives its
    subscriber until released, pinning whatever the callback closes over — under
    ``serve`` that is a whole router graph. Releasing it is the caller's job, which is
    why :meth:`subscribe` returns the handle and :meth:`subscribed` exists to hold it.
    """

    def __init__(self) -> None:
        self._subscribers: list[Callable[[ChangeEvent], None]] = []

    def subscribe(self, callback: Callable[[ChangeEvent], None]) -> Callable[[], None]:
        """Attach ``callback``; return an idempotent unsubscribe callable.

        The returned handle is part of the contract, not a convenience (AGENTS.md §2):
        dropping it leaves the handler attached for the life of the process, and a
        second start on the same bus then delivers every event twice. Prefer
        :meth:`subscribed` wherever the subscription has a scope.
        """
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            with contextlib.suppress(ValueError):
                self._subscribers.remove(callback)

        return unsubscribe

    @contextlib.contextmanager
    def subscribed(self, callback: Callable[[ChangeEvent], None]) -> Generator[None]:
        """:meth:`subscribe` for the duration of a ``with`` block, released on any exit.

        The scoped spelling, because every subscriber here is a serve-lifetime service
        whose subscription ends when it is cancelled — and a ``finally`` that has to be
        remembered is a leak waiting for the next service.
        """
        unsubscribe = self.subscribe(callback)
        try:
            yield
        finally:
            unsubscribe()

    def publish(self, event: ChangeEvent) -> None:
        """Invoke every current subscriber synchronously (no-op if none).

        Iterates a snapshot so a subscriber may detach during delivery.
        """
        for callback in tuple(self._subscribers):
            callback(event)


def publish_change(
    bus: ChangeEventBus | None,
    ref: EntityURI,
    op: ChangeOp,
    *,
    instance: str,
    old_uri: str | None = None,
) -> None:
    """Publish that ``ref`` was ``op``-ed, now. A no-op when no bus is wired (CLI, tests).

    The one way to build a :class:`ChangeEvent`. Its ``type_``, ``id`` and ``uri`` are one
    address spelled three times; taking the address once is what keeps them agreeing, and
    every writer — the entity verbs, the admin writes, reconcile's divergence — goes here.
    """
    if bus is None:
        return
    call = current_call()
    bus.publish(
        ChangeEvent(
            type_=ref.type,
            id=ref.id,
            uri=str(ref),
            op=op,
            instance=instance,
            at=datetime.now(UTC),
            old_uri=old_uri,
            trace_id=call.trace_id if call else None,
            principal=call.principal if call else None,
            job_run=call.job_run if call else None,
        )
    )


__all__ = ["ChangeEvent", "ChangeEventBus", "ChangeOp", "publish_change"]
