"""Trigger matching — `type.op` grammar with `*` wildcards (change-events)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from a2kay.core.events import ChangeEvent
from a2kay.services.jobs.manifest import JobMeta, JobRecord
from a2kay.services.jobs.triggers import jobs_for_event, trigger_matches


def _event(entity_type: str = "project", op: str = "created") -> ChangeEvent:
    return ChangeEvent(
        entity_type=entity_type,
        id="1",
        uri=f"kay://entity/{entity_type}/1",
        op=op,  # type: ignore[arg-type]
        instance="kay-test",
        at=datetime(2026, 6, 28, 9, 0, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    ("trigger", "entity_type", "op", "expected"),
    [
        ("project.created", "project", "created", True),
        ("project.created", "task", "created", False),
        ("project.created", "project", "updated", False),
        ("*.updated", "project", "updated", True),
        ("*.updated", "task", "updated", True),
        ("*.updated", "project", "created", False),
        ("project.*", "project", "moved", True),
        ("project.*", "task", "moved", False),
        ("*.*", "anything", "deleted", True),
        ("*", "anything", "deleted", True),  # bare * is sugar for *.*
    ],
)
def test_trigger_matches(trigger: str, entity_type: str, op: str, expected: bool) -> None:
    assert trigger_matches(trigger, _event(entity_type, op)) is expected


@pytest.mark.parametrize("trigger", ["", "a.b.c", "project.created.now", "..", "project."])
def test_malformed_triggers_never_match(trigger: str) -> None:
    assert trigger_matches(trigger, _event()) is False


def _record(name: str, *, triggers: tuple[str, ...], valid: bool = True) -> JobRecord:
    meta = JobMeta(name=name, triggers=triggers) if valid else None
    return JobRecord(path=Path(f"{name}.py"), meta=meta, valid=valid, reason=None if valid else "bad")


def test_jobs_for_event_returns_matching_valid_jobs() -> None:
    records = [
        _record("on-project", triggers=("project.created",)),
        _record("on-any-update", triggers=("*.updated",)),  # no match for created
        _record("on-any-write", triggers=("*",)),
        _record("no-triggers", triggers=()),
        _record("broken", triggers=("project.created",), valid=False),
    ]
    fired = jobs_for_event(records, _event("project", "created"))
    assert fired == ["on-project", "on-any-write"]
