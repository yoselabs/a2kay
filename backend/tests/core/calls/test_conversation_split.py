"""``core/calls/conversation_split.py``: cut a recorder transcript at times, re-time the later parts."""

from __future__ import annotations

import pytest

from a2kay.core.calls import conversation_split as split
from a2kay.core.typed_errors import InvalidArgumentError

_TEXT = "---\nkind: call\n---\n[00:04] me: Hello.\n  and more\n[58:32] others: A second call.\n[1:02:00] me: Bye.\n"


@pytest.mark.parametrize(("spelled", "seconds"), [("00:58:32", 3512), ("58:32", 3512), ("1:02:00", 3720), ("00:00:04", 4)])
def test_an_offset_reads_as_seconds_from_the_start(spelled: str, seconds: int) -> None:
    assert split.parse_offset(spelled) == seconds


@pytest.mark.parametrize("bad", ["", "58", "ab:cd", "1:2:3:4", None, 5])
def test_a_time_that_is_not_one_is_refused(bad: object) -> None:
    with pytest.raises(InvalidArgumentError):
        split.parse_offset(bad)


@pytest.mark.parametrize(("seconds", "spelled"), [(4, "00:04"), (3512, "58:32"), (3720, "1:02:00")])
def test_seconds_are_spelled_as_a_transcript_spells_them(seconds: int, spelled: str) -> None:
    assert split.format_offset(seconds) == spelled


def test_a_cut_keeps_the_front_matter_and_continuations_and_retimes_the_later_part() -> None:
    first, second = split.cut(_TEXT, [3512])
    assert first == "---\nkind: call\n---\n[00:04] me: Hello.\n  and more\n"
    assert second == "[00:00] others: A second call.\n[03:28] me: Bye.\n"


def test_three_parts_are_cut_at_two_points() -> None:
    assert len(split.cut(_TEXT, [3512, 3700])) == 3


@pytest.mark.parametrize("offsets", [[0], [3512, 3512], [3720, 3512], [7200], [2]])
def test_a_cut_out_of_range_overlapping_or_leaving_a_part_empty_is_refused(offsets: list[int]) -> None:
    with pytest.raises(InvalidArgumentError):
        split.cut(_TEXT, offsets)


def test_the_labels_that_speak_in_a_part_are_found() -> None:
    assert split.speakers_in(_TEXT) == {"me", "others"}
    assert split.speakers_in("[00:00] others: A second call.\n") == {"others"}


def test_the_last_time_of_a_transcript() -> None:
    assert split.last_time(_TEXT) == 3720
    assert split.last_time("no turns\n") is None
