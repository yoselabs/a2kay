from __future__ import annotations

import datetime as dt

import pytest
from any_frontmatter import written_nothing
from lean_wire import is_empty


@pytest.mark.parametrize("value", [None, "", [], {}, 0, False, (), " ", "x", [None], {"a": 1}, dt.date(2026, 1, 1), frozenset()])
def test_a_read_and_a_write_agree_on_what_is_absent(value: object) -> None:
    assert written_nothing(value) is is_empty(value)
