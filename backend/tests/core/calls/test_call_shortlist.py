"""The shortlist the minutes call picks from, and the answer it must give."""

from __future__ import annotations

import pytest

from a2kay.core.calls.call_evidence import Evidence
from a2kay.core.calls.call_shortlist import SHORTLIST_MAX, Entry, ask_block, is_ambiguous, parse_answer, split_answer

_ENTRIES = [Entry("project/acme", "Acme harbor", "Berth the cranes."), Entry("project/acme-berth", "Acme berth", "")]
_ALLOWED = {e.ref for e in _ENTRIES}


def _ev(ref: str, tier: str) -> Evidence:
    return Evidence(ref=ref, in_title=tier == "strong", mentions=1, segments=1, first_at=0, tier=tier)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("scored", "expected"),
    [
        ([_ev("project/a", "strong"), _ev("project/b", "strong")], True),
        ([_ev("project/a", "strong"), _ev("org/b", "strong")], False),
        ([_ev("project/a", "strong"), _ev("project/b", "weak")], False),
        ([_ev("project/a", "strong")], False),
        ([], False),
    ],
)
def test_two_strong_candidates_of_one_kind_are_ambiguous(scored: list[Evidence], expected: bool) -> None:
    assert is_ambiguous(scored) is expected


def test_the_block_lists_each_candidate_on_one_line_and_names_the_schema() -> None:
    block = ask_block(_ENTRIES)
    assert "- project/acme: Acme harbor: Berth the cranes." in block
    assert "- project/acme-berth: Acme berth\n" in block
    assert '{"pick": ["<ref>", ...]}' in block
    assert '{"pick": "none"}' in block


def test_the_block_is_cut_to_the_maximum() -> None:
    many = [Entry(f"project/p{i}", f"P{i}", "") for i in range(SHORTLIST_MAX + 5)]
    assert ask_block(many).count("\n- ") == SHORTLIST_MAX


def test_the_answer_is_split_from_the_minutes() -> None:
    minutes, raw = split_answer('## Summary\nx\n\nATTRIBUTION {"pick": "none"}\n')
    assert minutes.strip() == "## Summary\nx"
    assert raw == '{"pick": "none"}'


def test_a_missing_answer_is_none_for_the_caller_to_refuse() -> None:
    assert split_answer("## Summary\nx\n") == ("## Summary\nx\n", None)


def test_a_pick_from_the_list_is_accepted() -> None:
    assert parse_answer('{"pick": ["project/acme"]}', _ALLOWED) == ["project/acme"]


def test_none_is_accepted_and_picks_nothing() -> None:
    assert parse_answer('{"pick": "none"}', _ALLOWED) == []


@pytest.mark.parametrize(
    "raw",
    [
        '{"pick": ["project/invented"]}',
        '{"pick": ["project/acme", "project/invented"]}',
        '{"pick": []}',
        '{"pick": "all"}',
        '{"pick": [1]}',
        '{"choice": "none"}',
        '["project/acme"]',
        "not json",
        None,
    ],
)
def test_an_invented_target_or_a_schema_violation_is_refused(raw: str | None) -> None:
    with pytest.raises(ValueError, match="attribution"):
        parse_answer(raw, _ALLOWED)
