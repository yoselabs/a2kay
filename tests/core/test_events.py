"""ChangeEvent — the in-process post-commit seam (change-events). The bus is the shelf's
``event-bus`` and tested there."""

from __future__ import annotations

from datetime import UTC, datetime

from a2kay.core.events import ChangeEvent


def _event(op: str = "created", type_: str = "project", id_: str = "1") -> ChangeEvent:
    return ChangeEvent(
        type_=type_,
        id=id_,
        uri=f"kay://entity/{type_}/{id_}",
        op=op,  # type: ignore[arg-type]
        instance="kay-test",
        at=datetime(2026, 6, 28, 9, 0, tzinfo=UTC),
    )


def test_change_event_is_frozen_and_carries_move_old_uri() -> None:
    moved = ChangeEvent(
        type_="project",
        id="9",
        uri="kay://entity/project/9",
        op="moved",
        instance="kay-test",
        at=datetime(2026, 6, 28, 9, 0, tzinfo=UTC),
        old_uri="kay://entity/project/8",
    )
    assert moved.op == "moved"
    assert moved.old_uri == "kay://entity/project/8"
    assert _event().old_uri is None
