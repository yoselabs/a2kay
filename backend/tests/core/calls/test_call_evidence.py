"""``core/calls/call_evidence.py``: how strongly a call's words support one project, company or person (a2kay-cc0s.3)."""

from __future__ import annotations

import pytest

from a2kay.core.calls.call_attribution import Known
from a2kay.core.calls.call_evidence import Turn, parse_turns, score

_NORTHWIND = Known("project/northwind", "Northwind — Tailspin.ai Agentic Payments Workshop")
_ANNA_V = Known("person/anna-vale", "Anna Vale")
_ANNA_K = Known("person/anna-kerr", "Anna Kerr")
_BOB = Known("person/bob-ames", "Bob Ames")


def _turns(*texts: str) -> list[Turn]:
    """One turn per text, a minute apart, alternating two speakers."""
    return [Turn(at=60 * i, speaker=("me", "S1")[i % 2], text=text) for i, text in enumerate(texts)]


@pytest.mark.parametrize(
    ("title", "texts", "tier", "mentions", "segments"),
    [
        ("Northwind sync", [], "strong", 0, 0),  # the title names it
        (None, ["Northwind", "about Northwind", "Northwind again"], "strong", 3, 3),
        (None, ["Northwind and Northwind", "Northwind"], "strong", 3, 2),  # three mentions in two turns
        (None, ["Northwind Northwind Northwind Northwind"], "weak", 4, 1),  # a monologue repeating one name
        (None, ["Northwind", "nothing here"], "weak", 1, 1),
        (None, ["Northwind", "Northwind"], "weak", 2, 2),  # two mentions are not enough
        (None, ["nothing here", "still nothing"], "none", 0, 0),
        (None, [], "none", 0, 0),
    ],
)
def test_a_name_earns_its_tier_from_title_mentions_and_distinct_turns(
    title: str | None, texts: list[str], tier: str, mentions: int, segments: int
) -> None:
    got = score(_NORTHWIND, event_title=title, turns=_turns(*texts))
    assert (got.tier, got.mentions, got.segments) == (tier, mentions, segments)


def test_the_evidence_names_its_candidate_and_whether_the_title_has_it() -> None:
    got = score(_NORTHWIND, event_title="northwind", turns=[])
    assert (got.ref, got.in_title) == ("project/northwind", True)


def test_the_first_mention_is_the_earliest_turn_that_has_one() -> None:
    got = score(_NORTHWIND, event_title=None, turns=_turns("hello", "Northwind", "Northwind"))
    assert got.first_at == 60


def test_no_mention_has_no_first_time() -> None:
    assert score(_NORTHWIND, event_title=None, turns=_turns("hello")).first_at is None


def test_turns_may_come_in_any_order_and_the_earliest_wins() -> None:
    turns = [Turn(at=300, speaker="S1", text="Northwind"), Turn(at=20, speaker="me", text="Northwind")]
    assert score(_NORTHWIND, event_title=None, turns=turns).first_at == 20


@pytest.mark.parametrize(
    ("candidate", "rivals", "scope", "tier"),
    [
        (_ANNA_V, [_BOB], None, "strong"),  # the only Anna in the vault
        (_ANNA_V, [_ANNA_K], None, "none"),  # two Annas, nothing to tell them apart
        (_ANNA_V, [_ANNA_K], {"person/anna-vale", "person/bob-ames"}, "strong"),  # only one Anna on the project
        (_ANNA_K, [_ANNA_V], {"person/anna-vale", "person/bob-ames"}, "none"),  # the other Anna is the project's
        (_ANNA_V, [_ANNA_K], {"person/anna-vale", "person/anna-kerr"}, "none"),  # both Annas on the project
    ],
)
def test_a_first_name_counts_only_when_it_is_unique(candidate: Known, rivals: list[Known], scope: set[str] | None, tier: str) -> None:
    turns = _turns("Anna said so", "ask Anna", "Anna will do it")
    got = score(candidate, event_title=None, turns=turns, rivals=rivals, scope=scope)
    assert got.tier == tier


def test_a_full_name_counts_even_when_the_first_name_is_shared() -> None:
    turns = _turns("Anna Kerr said so", "ask Anna Kerr", "Anna Kerr will do it")
    got = score(_ANNA_K, event_title=None, turns=turns, rivals=[_ANNA_V])
    assert (got.tier, got.mentions) == ("strong", 3)


def test_a_first_name_inside_the_full_name_is_one_mention_not_two() -> None:
    got = score(_ANNA_V, event_title=None, turns=_turns("Anna Vale"), rivals=[])
    assert got.mentions == 1


def test_a_unique_first_name_in_the_title_names_the_person() -> None:
    assert score(_ANNA_V, event_title="Catch-up with Anna", turns=[], rivals=[_BOB]).tier == "strong"


def test_a_shared_first_name_in_the_title_does_not() -> None:
    assert score(_ANNA_V, event_title="Catch-up with Anna", turns=[], rivals=[_ANNA_K]).tier == "none"


@pytest.mark.parametrize(
    ("text", "turns"),
    [
        ("[00:04] me: Hello there.\n\n[01:10] S1: And you.", [Turn(4, "me", "Hello there."), Turn(70, "S1", "And you.")]),
        ("[1:02:03] others: Late.", [Turn(3723, "others", "Late.")]),
        ("---\nsession_id: x\n---\n\n[00:09] me: After a header.", [Turn(9, "me", "After a header.")]),
        ("[00:09] me: First line\ncontinues here\n[00:20] S1: Next", [Turn(9, "me", "First line continues here"), Turn(20, "S1", "Next")]),
        ("--- scheduled: Review at [30:00] (calendar) ---\n[30:12] S1: Moving on.", [Turn(1812, "S1", "Moving on.")]),
        ("no times at all", []),
        ("", []),
    ],
)
def test_a_transcript_reads_as_turns_with_their_second_and_speaker(text: str, turns: list[Turn]) -> None:
    assert parse_turns(text) == turns


@pytest.mark.parametrize(
    ("strong_mentions", "strong_turns", "tier"),
    [
        (3, 2, "weak"),  # the shipped bar: two mentions are not enough
        (2, 2, "strong"),  # a lower bar makes the same evidence strong
        (2, 3, "weak"),  # enough mentions, too few turns
    ],
)
def test_the_strong_bar_is_a_parameter(strong_mentions: int, strong_turns: int, tier: str) -> None:
    got = score(
        _NORTHWIND, event_title=None, turns=_turns("Northwind", "Northwind"), strong_mentions=strong_mentions, strong_turns=strong_turns
    )
    assert got.tier == tier
