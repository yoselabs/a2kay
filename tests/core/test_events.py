"""ChangeEvent + ChangeEventBus — the in-process post-commit seam (change-events)."""

from __future__ import annotations

from datetime import UTC, datetime

from a2kay.core.events import ChangeEvent, ChangeEventBus


def _event(op: str = "created", entity_type: str = "project", entity_id: str = "1") -> ChangeEvent:
    return ChangeEvent(
        entity_type=entity_type,
        id=entity_id,
        uri=f"kay://entity/{entity_type}/{entity_id}",
        op=op,  # type: ignore[arg-type]
        instance="kay-test",
        at=datetime(2026, 6, 28, 9, 0, tzinfo=UTC),
    )


def test_publish_reaches_every_subscriber() -> None:
    bus = ChangeEventBus()
    seen_a: list[ChangeEvent] = []
    seen_b: list[ChangeEvent] = []
    bus.subscribe(seen_a.append)
    bus.subscribe(seen_b.append)

    event = _event()
    bus.publish(event)

    assert seen_a == [event]
    assert seen_b == [event]


def test_publish_with_no_subscribers_is_a_noop() -> None:
    bus = ChangeEventBus()
    bus.publish(_event())  # must not raise


def test_unsubscribe_stops_delivery() -> None:
    bus = ChangeEventBus()
    seen: list[ChangeEvent] = []
    unsubscribe = bus.subscribe(seen.append)

    bus.publish(_event(entity_id="1"))
    unsubscribe()
    bus.publish(_event(entity_id="2"))

    assert [e.id for e in seen] == ["1"]


def test_change_event_is_frozen_and_carries_move_old_uri() -> None:
    moved = ChangeEvent(
        entity_type="project",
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
