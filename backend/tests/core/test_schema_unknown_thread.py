"""``is_unknown_thread``: the one spelling of the reserved ``unknown`` thread (ADR 0072)."""

from __future__ import annotations

import pytest

from a2kay.core.schema import UNKNOWN_THREAD, is_unknown_thread


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (UNKNOWN_THREAD, True),
        ("  unknown  ", True),
        ("UNKNOWN", True),
        ("Unknown", True),
        ("unknowns", False),
        ("un known", False),
        ("", False),
        ("   ", False),
        (None, False),
        (0, False),
    ],
)
def test_is_unknown_thread(value: object, expected: bool) -> None:
    assert is_unknown_thread(value) is expected
