"""``A2KAY_SWITCH_INTERVAL``: read once at start, the default untouched, a bad value warned once (a2kay-6x01.54)."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import pytest

from a2kay.transport import switch_interval
from a2kay.transport.stage_log import STARTUP_LOGGER

if TYPE_CHECKING:
    from collections.abc import Iterator

ENV = switch_interval.SWITCH_INTERVAL_ENV


@pytest.fixture(autouse=True)
def _restore_interval() -> Iterator[None]:
    before = sys.getswitchinterval()
    yield
    sys.setswitchinterval(before)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0.001", 0.001), (" 0.0005 ", 0.0005), ("0.0001", 0.0001), ("0.1", 0.1), ("", None)],
)
def test_a_value_in_range_is_read_and_unset_is_the_default(raw: str, expected: float | None, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=STARTUP_LOGGER):
        assert switch_interval.requested({ENV: raw}) == expected
    assert caplog.records == []


def test_unset_reads_the_default() -> None:
    assert switch_interval.requested({}) is None


@pytest.mark.parametrize("raw", ["fast", "0", "-0.001", "0.00001", "0.5", "nan", "inf"])
def test_an_invalid_or_absurd_value_warns_once_and_keeps_the_default(raw: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=STARTUP_LOGGER):
        assert switch_interval.requested({ENV: raw}) is None
    assert len(caplog.records) == 1
    assert ENV in caplog.records[0].getMessage()


def test_apply_sets_the_interval_and_logs_the_one_in_effect(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=STARTUP_LOGGER):
        effective = switch_interval.apply({ENV: "0.001"})

    assert effective == pytest.approx(0.001)
    assert sys.getswitchinterval() == pytest.approx(0.001)
    assert [r.getMessage() for r in caplog.records] == [f"gil switch interval 0.001 s ({ENV})"]


def test_apply_with_nothing_set_changes_nothing_and_still_says_the_interval(caplog: pytest.LogCaptureFixture) -> None:
    before = sys.getswitchinterval()
    with caplog.at_level(logging.INFO, logger=STARTUP_LOGGER):
        assert switch_interval.apply({}) == before
    assert sys.getswitchinterval() == before
    assert len(caplog.records) == 1
    assert "gil switch interval" in caplog.records[0].getMessage()


def test_apply_with_a_bad_value_keeps_the_default(caplog: pytest.LogCaptureFixture) -> None:
    before = sys.getswitchinterval()
    with caplog.at_level(logging.INFO, logger=STARTUP_LOGGER):
        assert switch_interval.apply({ENV: "9"}) == before
    assert sys.getswitchinterval() == before


def test_apply_reads_the_process_environment_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV, "0.002")
    _ = switch_interval.apply()
    assert sys.getswitchinterval() == pytest.approx(0.002)
