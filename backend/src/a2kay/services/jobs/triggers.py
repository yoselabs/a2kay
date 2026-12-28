from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.jobs.manifest import missing_kinds

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable

    from a2kay.core.events import ChangeEvent
    from a2kay.services.jobs.manifest import JobRecord


def trigger_matches(trigger: str, event: ChangeEvent) -> bool:
    segments = trigger.split(".")
    if len(segments) == 1 and segments[0] == "*":
        return True
    if len(segments) != 2:
        return False
    type_seg, op_seg = segments
    if not type_seg or not op_seg:
        return False
    type_ok = type_seg in ("*", event.type_)
    op_ok = op_seg in ("*", event.op)
    return type_ok and op_ok


def jobs_for_event(records: Iterable[JobRecord], event: ChangeEvent, *, registered: Collection[str] | None = None) -> list[str]:
    fired: list[str] = []
    for record in records:
        if not record.valid or record.meta is None:
            continue
        if registered is not None and missing_kinds(record.meta, registered):
            continue
        if any(trigger_matches(t, event) for t in record.meta.triggers):
            fired.append(record.meta.name)
    return fired


__all__ = ["jobs_for_event", "trigger_matches"]
