"""``services/retrieval``: what a miss says (a2kay-6cwt readability run 2)."""

from __future__ import annotations

import pytest

from a2kay.services.retrieval import PASSAGE_CHARS, _blind_guesses, _day_if_midnight, _miss_note, _passage_width, _restates
from a2kay.wire.models import EntityRow


def _row(ref: str, *, weak: bool | None) -> EntityRow:
    return EntityRow(ref=ref, title=ref, match="related", weak=weak)


@pytest.mark.parametrize(
    ("words", "rows", "dropped"),
    [
        ({"qwplk": 0, "vorbax": 0}, [_row("a/1", weak=True), _row("a/2", weak=True)], True),
        ({"qwplk": 0, "harbor": 3}, [_row("a/1", weak=True)], False),
        ({"qwplk": 0, "vorbax": 0}, [_row("a/1", weak=True), _row("a/2", weak=None)], False),
        ({}, [_row("a/1", weak=True)], False),
        ({"qwplk": 0, "vorbax": 0}, [], False),
    ],
    ids=["every word unknown and every row weak", "a known word", "one row not weak", "no word counts", "no rows"],
)
def test_rows_that_are_only_weak_guesses_at_words_nobody_knows_are_not_sent(
    words: dict[str, int], rows: list[EntityRow], dropped: bool
) -> None:
    assert (_blind_guesses(words, rows)) is dropped


def test_a_note_says_which_way_out_the_unknown_words_leave() -> None:
    """Dropping every word leaves no query: when none is known the note says to check the spelling."""
    assert "check the spelling" in _miss_note("qwplk vorbax", [], {"qwplk": 0, "vorbax": 0}, rows=False)
    assert "drop those words" in _miss_note("harbor zzqxv flarb", [], {"harbor": 1, "zzqxv": 0, "flarb": 0}, rows=False)
    assert "drop that word" in _miss_note("harbor zzqxv", [], {"harbor": 1, "zzqxv": 0}, rows=False)


@pytest.mark.parametrize(
    ("when", "source", "sent"),
    [
        ("2026-05-26T00:00:00Z", "created", "2026-05-26"),
        ("2026-05-26T10:30:00Z", "created", "2026-05-26T10:30:00Z"),
        ("2026-05-26T00:00:00Z", None, "2026-05-26T00:00:00Z"),
        ("2026-05-26", "created", "2026-05-26"),
    ],
    ids=["a midnight creation", "a creation with a time", "a time field's midnight is its own", "already a date"],
)
def test_a_creation_that_is_only_a_day_is_sent_as_the_day(when: str, source: str | None, sent: str) -> None:
    assert _day_if_midnight(when, source) == sent


_LONG = "Rockrider Race MIPS helmets, gloves, padded shorts, bottle cages, a saddle bag and a repair kit for the Alanya ride"


@pytest.mark.parametrize(
    ("title", "passage", "same"),
    [
        ("Send the tide report", "Send the tide report", True),
        ("Send the tide report", "- [ ] Send the  Tide report", True),
        (_LONG, "…er gloves, padded shorts, bottle cages, a saddle bag and a repair kit for the Alan…", True),
        (_LONG, "gloves, padded shorts, bottle cages, a saddle bag", True),
        (_LONG, _LONG + ", then lunch at the quay", False),
        ("Send the tide report", "Send the tide report to Robin Vale and file the quay budget with the harbor office", False),
        ("Tide", "The tide tables are wrong in the harbor plan", False),
        (None, "Send the tide report", False),
    ],
    ids=[
        "same",
        "marker, case, spacing",
        "a window cut mid-word",
        "a window on whole words",
        "says more than the title",
        "a long passage that starts with it",
        "a title that is a word",
        "no title",
    ],
)
def test_a_passage_that_says_nothing_the_title_does_not_is_no_passage(title: str | None, passage: str, same: bool) -> None:
    assert _restates(title, passage) is same


@pytest.mark.parametrize(
    ("tier", "width"), [("text", PASSAGE_CHARS), ("partial", PASSAGE_CHARS), ("name", PASSAGE_CHARS), ("related", 100)]
)
def test_a_related_row_gets_a_shorter_passage_than_a_match(tier: str, width: int) -> None:
    """a2kay-ztek: a related passage is the chunk nearest the question, with no match to keep, so it is the cheaper window."""
    assert _passage_width(tier) == width
    assert PASSAGE_CHARS == 120
