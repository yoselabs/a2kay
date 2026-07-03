"""Schedule parsing + due check — interval form only in v0.1 (job-scheduler)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from a2kay.services.jobs.schedule import is_cron_like, is_due, parse_interval


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("30s", timedelta(seconds=30)),
        ("15m", timedelta(minutes=15)),
        ("6h", timedelta(hours=6)),
        ("1d", timedelta(days=1)),
        ("  45m  ", timedelta(minutes=45)),  # surrounding whitespace tolerated
    ],
)
def test_parse_interval_units(spec: str, expected: timedelta) -> None:
    assert parse_interval(spec) == expected


@pytest.mark.parametrize("spec", ["", "abc", "10", "5x", "m", "-3h", "0s", "1.5h"])
def test_bad_interval_strings_return_none(spec: str) -> None:
    assert parse_interval(spec) is None


def test_cron_like_is_recognized_and_not_parsed_as_interval() -> None:
    cron = "*/5 * * * *"
    assert is_cron_like(cron) is True
    # A cron expression is recognized-but-unsupported in v0.1, never coerced to an interval.
    assert parse_interval(cron) is None
    # Interval strings are not mistaken for cron.
    assert is_cron_like("30s") is False


def test_is_due_first_run_is_immediate() -> None:
    now = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert is_due(timedelta(minutes=15), None, now) is True


def test_is_due_when_interval_elapsed() -> None:
    interval = timedelta(minutes=15)
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert is_due(interval, last, last + timedelta(minutes=15)) is True
    assert is_due(interval, last, last + timedelta(minutes=20)) is True


def test_is_not_due_before_interval_elapsed() -> None:
    interval = timedelta(minutes=15)
    last = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    assert is_due(interval, last, last + timedelta(minutes=14, seconds=59)) is False
