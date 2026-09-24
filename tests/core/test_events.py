"""ChangeEvent + ChangeEventBus — the in-process post-commit seam (change-events)."""

from __future__ import annotations

import gc
import weakref
from datetime import UTC, datetime

import pytest

from a2kay.core.events import ChangeEvent, ChangeEventBus


def _event(op: str = "created", type_: str = "project", id_: str = "1") -> ChangeEvent:
    return ChangeEvent(
        type_=type_,
        id=id_,
        uri=f"kay://entity/{type_}/{id_}",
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

    bus.publish(_event(id_="1"))
    unsubscribe()
    bus.publish(_event(id_="2"))

    assert [e.id for e in seen] == ["1"]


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


def test_subscribed_releases_on_normal_exit() -> None:
    bus = ChangeEventBus()
    seen: list[ChangeEvent] = []
    with bus.subscribed(seen.append):
        bus.publish(_event(id_="1"))
    bus.publish(_event(id_="2"))

    assert [e.id for e in seen] == ["1"]


def test_subscribed_releases_when_the_block_raises() -> None:
    """The reason the scoped form exists: a `finally` that must be remembered is a leak
    waiting for the next service (a2kay-z4c)."""
    bus = ChangeEventBus()
    seen: list[ChangeEvent] = []
    with pytest.raises(RuntimeError), bus.subscribed(seen.append):
        raise RuntimeError

    bus.publish(_event(id_="after"))
    assert seen == []


def test_unsubscribing_drops_the_bus_reference_to_the_callback() -> None:
    """Subscribers are held STRONG on purpose, so release has to be real.

    A weak bus would collect `lambda e: ...` immediately and silently stop delivering —
    missed events with no error. The cost is that a live subscription pins whatever the
    callback closes over, which under `serve` is a router graph; this pins that the
    handle actually frees it.
    """
    bus = ChangeEventBus()

    class _Sink:
        def __call__(self, event: ChangeEvent) -> None: ...

    sink = _Sink()
    ref = weakref.ref(sink)
    with bus.subscribed(sink):
        assert bus._subscribers == [sink]
    del sink
    gc.collect()

    assert ref() is None, "the bus still holds the callback after unsubscribe"
