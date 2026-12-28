"""ChangeEvent + ChangeEventBus — the post-commit change seam (change-events).

The entity write path publishes a :class:`ChangeEvent` after every committed
write (file + graph + search durable, success only). The bus is the shelf's
``event-bus``: in-process, synchronous, no persistence — a fresh process starts
empty and holds nothing beyond its current subscriber set.

Producer: ``routers/entity.py`` (injected, like ``search``/``write_scope``).
Consumer: the in-serve job trigger service subscribes a dispatcher under
``serve`` only. With no subscriber, ``publish`` is a cheap no-op — exactly the
CLI / standalone-job case.

Lives in ``core`` so both the router (producer) and the jobs layer (consumer)
depend on it without a ``routers → jobs`` import edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from event_bus import EventBus

from a2kay.core.calls.call_context import current_call

if TYPE_CHECKING:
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


class ChangeEventBus(EventBus[ChangeEvent]):
    """The shelf's ``EventBus`` over :class:`ChangeEvent`: synchronous, subscribers held
    strongly, ``subscribe`` returning the release and ``subscribed`` scoping it."""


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
