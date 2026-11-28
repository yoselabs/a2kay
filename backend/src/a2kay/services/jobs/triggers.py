"""Trigger matching for event-driven jobs (change-events, D4).

A job's ``triggers`` are matched against a :class:`ChangeEvent` by a ``type.op``
grammar: two dot-separated segments, each a literal or ``*`` (a bare ``*`` is
sugar for ``*.*``). A trigger matches when its type segment equals the event's
``type`` or is ``*``, and its op segment equals the event's ``op`` or is ``*``. A
trigger that is not one or two segments never matches (the job stays runnable by
schedule / ``admin run_job``). Stdlib only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.jobs.manifest import missing_kinds

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable

    from a2kay.core.events import ChangeEvent
    from a2kay.services.jobs.manifest import JobRecord


def trigger_matches(trigger: str, event: ChangeEvent) -> bool:
    """True if ``trigger`` (``type.op`` with ``*`` wildcards) matches ``event``."""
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
    """Names of valid jobs with at least one trigger matching ``event``.

    With ``registered`` (the vault's kinds), a job declaring a kind the vault lacks is
    left out (ADR 0037); ``None`` skips that check.
    """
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
