"""``services/retrieval``: what a miss says (a2kay-6cwt readability run 2)."""

from __future__ import annotations

import pytest

from a2kay.services.search.retrieval.rank import Match, Ranked, Tier, lead_with_a_match
from a2kay.services.search.retrieval.rows import (
    PASSAGE_CHARS,
    blind_guesses,
    day_if_midnight,
    miss_note,
    passage_width,
    restates,
)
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
    assert (blind_guesses(words, rows)) is dropped


def test_a_note_says_which_way_out_the_unknown_words_leave() -> None:
    """Dropping every word leaves no query: when none is known the note says to check the spelling."""
    assert "check the spelling" in miss_note("qwplk vorbax", [], {"qwplk": 0, "vorbax": 0}, rows=False)
    assert "drop those words" in miss_note("harbor zzqxv flarb", [], {"harbor": 1, "zzqxv": 0, "flarb": 0}, rows=False)
    assert "drop that word" in miss_note("harbor zzqxv", [], {"harbor": 1, "zzqxv": 0}, rows=False)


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
    assert day_if_midnight(when, source) == sent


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
    assert restates(title, passage) is same


@pytest.mark.parametrize(
    ("tier", "width"), [("text", PASSAGE_CHARS), ("partial", PASSAGE_CHARS), ("name", PASSAGE_CHARS), ("related", 100)]
)
def test_a_related_row_gets_a_shorter_passage_than_a_match(tier: str, width: int) -> None:
    """a2kay-ztek: a related passage is the chunk nearest the question, with no match to keep, so it is the cheaper window."""
    assert passage_width(tier) == width
    assert PASSAGE_CHARS == 120


def _hit(uri: str, tier: Tier) -> Match:
    return Match(uri, tier)


def _ranked(*matches: Match) -> Ranked:
    return Ranked.of(list(matches), withheld=0, named=())


@pytest.mark.parametrize(
    ("limit", "head", "counted", "uris"),
    [
        # a2kay-e20a: the one text match is 8th; a page of 5 shows none of it.
        (5, ["r1", "r2", "r3", "r4", "r5", "r6", "r7", "t"], ["t"], ["r1", "r2", "r3", "r4", "t", "r5", "r6", "r7"]),
        # A counted row on the page already: nothing moves.
        (5, ["r1", "t", "r2", "r3", "r4", "r5"], ["t"], ["r1", "t", "r2", "r3", "r4", "r5"]),
        # A counted row the head left out (beyond its depth) is brought in.
        (3, ["r1", "r2", "r3", "r4"], ["t"], ["r1", "r2", "t", "r3", "r4"]),
        # Nothing counted: nothing to promise.
        (5, ["r1", "r2", "r3"], [], ["r1", "r2", "r3"]),
        # A page of one keeps the best row: the rule needs a page to share.
        (1, ["r1", "t"], ["t"], ["r1", "t"]),
        # Several counted rows: the best one, not all.
        (2, ["r1", "r2", "t1", "t2"], ["t1", "t2"], ["r1", "t1", "r2", "t2"]),
    ],
    ids=["match behind the page", "match on the page", "match outside the head", "no match", "page of one", "best of several"],
)
def test_a_page_that_would_show_no_counted_row_gives_the_best_one_its_last_slot(
    limit: int, head: list[str], counted: list[str], uris: list[str]
) -> None:
    rows = tuple(_hit(u, "text" if u in counted else "related") for u in head)
    base = _ranked(*(_hit(u, "text") for u in counted))
    assert [m.uri for m in lead_with_a_match(rows, base, limit)] == uris


def test_a_name_row_is_a_counted_row_on_the_page() -> None:
    rows = (_hit("r1", "related"), _hit("r2", "related"))
    base = _ranked(_hit("n", "name"), _hit("t", "text"))
    assert [m.uri for m in lead_with_a_match(rows, base, 2)] == ["r1", "r2"]
