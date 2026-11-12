"""``core/lean_reply``: what the agent wire leaves out of a row list (a2kay-6cwt.9, .10)."""

from __future__ import annotations

from typing import Any

import pytest

from a2kay.core.lean_reply import tsv_rows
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
