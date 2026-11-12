"""``core/lean_reply``: what the agent wire leaves out of a row list (a2kay-6cwt.9, .10)."""

from __future__ import annotations

from typing import Any

import pytest

from a2kay.core.lean_reply import refusals_once, tsv_rows
from tests._helpers import rows_of_tsv

_ROWS: list[dict[str, Any]] = [
    {"ref": "decision/7", "type": "decision", "title": "Cache the tide tables", "match": "text", "status": "accepted"},
    {"ref": "project/tide", "type": "project", "title": "Tide", "match": "name"},
    {"ref": "research/12", "type": "research", "title": "Tide gauges", "match": "partial", "missing": ["tables"]},
    {"ref": "inbox/3", "type": "inbox", "title": "Harbor", "match": "related", "weak": True},
]


def _sent(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    page = tsv_rows({"items": rows})
    return rows_of_tsv(page["items"])


def test_a_row_list_leaves_out_the_type_its_ref_says_and_a_match_that_is_a_full_one() -> None:
    assert _sent(_ROWS) == [
        {"ref": "decision/7", "title": "Cache the tide tables", "status": "accepted"},
        {"ref": "project/tide", "title": "Tide"},
        {"ref": "research/12", "title": "Tide gauges", "match": "partial", "missing": ["tables"]},
        {"ref": "inbox/3", "title": "Harbor", "match": "related", "weak": True},
    ]


@pytest.mark.parametrize(
    "row",
    [
        {"ref": "decision/7", "type": "project", "title": "A type its ref does not say is kept"},
        {"ref": "statement/1#statement-000", "type": "org", "title": "Inline item of another kind"},
    ],
)
def test_a_type_the_ref_does_not_say_is_sent(row: dict[str, Any]) -> None:
    assert _sent([row]) == [row]


def test_a_batch_leaves_out_the_same_in_each_question() -> None:
    sent = tsv_rows({"results": [{"items": _ROWS[:1]}, {"code": "invalid_filter"}, {"items": _ROWS[2:3]}]})
    assert [rows_of_tsv(q["items"]) if "items" in q else q for q in sent["results"]] == [
        [{"ref": "decision/7", "title": "Cache the tide tables", "status": "accepted"}],
        {"code": "invalid_filter"},
        [{"ref": "research/12", "title": "Tide gauges", "match": "partial", "missing": ["tables"]}],
    ]


def _refused(n: int, hint: str | None = "an item is flat: {ref, digest}") -> dict[str, Any]:
    row: dict[str, Any] = {
        "code": "invalid_argument",
        "message": f"invalid_argument: refs[{n}].options is not an argument",
        "details": {"argument": f"refs[{n}].options"},
    }
    return {**row, "hint": hint} if hint is not None else row


_OK = {"ref": "project/1", "title": "Harbor"}


def test_a_batch_says_a_hint_once_when_every_refusal_shares_it_and_no_message_repeats_its_code() -> None:
    sent = refusals_once({"results": [_refused(0), _OK, _refused(2)]})
    assert sent == {
        "results": [
            {"code": "invalid_argument", "message": "refs[0].options is not an argument", "details": {"argument": "refs[0].options"}},
            _OK,
            {"code": "invalid_argument", "message": "refs[2].options is not an argument", "details": {"argument": "refs[2].options"}},
        ],
        "hint": "an item is flat: {ref, digest}",
    }


@pytest.mark.parametrize(
    ("results", "kept_hints"),
    [
        ([_refused(0), _refused(1, hint="another")], ["an item is flat: {ref, digest}", "another"]),
        ([_refused(0), _OK], ["an item is flat: {ref, digest}"]),
        ([_refused(0), _refused(1, hint=None)], ["an item is flat: {ref, digest}", None]),
    ],
)
def test_a_hint_stays_on_its_refusal_unless_every_refusal_shares_it_and_there_are_two(
    results: list[dict[str, Any]], kept_hints: list[str | None]
) -> None:
    sent = refusals_once({"results": results})
    assert "hint" not in sent
    assert [r.get("hint") for r in sent["results"] if "code" in r] == kept_hints


def test_a_reply_that_is_not_a_batch_is_left_alone() -> None:
    reply = {"code": "invalid_argument", "message": "invalid_argument: x", "hint": "h"}
    assert refusals_once(reply) == reply
    assert refusals_once({"results": [_OK, _OK]}) == {"results": [_OK, _OK]}


_OUTLINE: list[dict[str, Any]] = [
    {"id": "plan", "heading": "Plan", "level": 1, "chars": 410},
    {"id": "risks-and-costs", "heading": "Risks and costs", "level": 2, "chars": 120},
    {"id": "notes-2", "heading": "Notes", "level": 2, "chars": 50},
    {"id": "lines:1-40", "level": 0, "chars": 900},
]


def test_an_outline_is_one_tsv_string_and_names_an_id_only_where_the_heading_does_not() -> None:
    """a2kay-6cwt.19: a heading addresses a section (``read(section=<heading>)``, any case), so an id that is its slug is blank."""
    sent = tsv_rows({"ref": "project/1", "outline": _OUTLINE})
    assert sent["_outline_format"] == "tsv"
    assert rows_of_tsv(sent["outline"]) == [
        {"heading": "Plan", "level": 1, "chars": 410},
        {"heading": "Risks and costs", "level": 2, "chars": 120},
        {"heading": "Notes", "level": 2, "chars": 50, "id": "notes-2"},
        {"level": 0, "chars": 900, "id": "lines:1-40"},
    ]


def test_a_batch_read_sends_each_outline_the_same_way() -> None:
    sent = tsv_rows({"results": [{"ref": "project/1", "outline": _OUTLINE[:1]}, {"code": "not_found", "message": "x"}]})
    assert rows_of_tsv(sent["results"][0]["outline"]) == [{"heading": "Plan", "level": 1, "chars": 410}]
    assert sent["results"][1] == {"code": "not_found", "message": "x"}
