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
    trace_id: str | None = None
    principal: str | None = None
    job_run: str | None = None


class ChangeEventBus(EventBus[ChangeEvent]):
    pass


def publish_change(
    bus: ChangeEventBus | None,
    ref: EntityURI,
    op: ChangeOp,
    *,
    instance: str,
    old_uri: str | None = None,
) -> None:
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
