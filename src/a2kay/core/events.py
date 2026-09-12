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
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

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


class ChangeEventBus:
    """In-memory synchronous publish/subscribe over :class:`ChangeEvent`."""

    def __init__(self) -> None:
        self._subscribers: list[Callable[[ChangeEvent], None]] = []

    def subscribe(self, callback: Callable[[ChangeEvent], None]) -> Callable[[], None]:
        """Attach ``callback``; return an idempotent unsubscribe callable."""
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            with contextlib.suppress(ValueError):
                self._subscribers.remove(callback)

        return unsubscribe

    def publish(self, event: ChangeEvent) -> None:
        """Invoke every current subscriber synchronously (no-op if none).

        Iterates a snapshot so a subscriber may detach during delivery.
        """
        for callback in tuple(self._subscribers):
            callback(event)


__all__ = ["ChangeEvent", "ChangeEventBus", "ChangeOp"]
