"""The UI's plain words for names, times and spans (``ui/humanize.js``): ``started_at`` reads "Started", a timestamp reads
"last month" with its UTC time on hover, 2520 seconds reads "42 min". Driven under node, one call for every case."""

from __future__ import annotations

from typing import Any

import pytest

from tests.ui._node import js_map

_NOW = "2026-11-11T12:00:00Z"
# (function, arguments) -> what it says.
CASES: list[tuple[list[Any], Any]] = [
    # Relative time: minutes and hours inside today, then days, weeks, months, years; the future mirrors the past.
    (["ago", "2026-11-11T11:59:30Z", _NOW], "just now"),
    (["ago", "2026-11-11T11:30:00Z", _NOW], "30 min ago"),
    (["ago", "2026-11-11T08:00:00Z", _NOW], "4 h ago"),
    (["ago", "2026-11-11", _NOW], "today"),
    (["ago", "2026-11-10", _NOW], "yesterday"),
    (["ago", "2026-11-08", _NOW], "3 days ago"),
    (["ago", "2026-11-01", _NOW], "last week"),
    (["ago", "2026-10-20", _NOW], "3 weeks ago"),
    (["ago", "2026-10-06T10:00:00Z", _NOW], "last month"),
    (["ago", "2026-08-01", _NOW], "3 months ago"),
    (["ago", "2025-12-01", _NOW], "11 months ago"),
    (["ago", "2025-06-01", _NOW], "last year"),
    (["ago", "2023-11-11", _NOW], "3 years ago"),
    (["ago", "2026-11-12", _NOW], "tomorrow"),
    (["ago", "2026-11-15", _NOW], "in 4 days"),
    (["ago", "2026-11-20", _NOW], "next week"),
    (["ago", "2026-12-01", _NOW], "in 3 weeks"),
    (["ago", "2027-01-15", _NOW], "in 2 months"),
    # The exact time shown on hover is always UTC.
    (["utc", "2026-10-06T10:00:00Z"], "2026-10-06 10:00 UTC"),
    (["utc", "2026-10-06T10:00:00+02:00"], "2026-10-06 08:00 UTC"),
    (["utc", "2026-10-10"], "2026-10-10"),
    # A span of days: how long something has waited or is overdue.
    (["span", 1], "1 day"),
    (["span", 5], "5 days"),
    (["span", 14], "2 weeks"),
    (["span", 36], "5 weeks"),
    (["span", 75], "2 months"),
    (["span", 400], "1 year"),
    (["span", 800], "2 years"),
    (["duration", 45], "45 s"),
    (["duration", 2520], "42 min"),
    (["duration", 4200], "1 h 10 min"),
    (["duration", 7200], "2 h"),
    # Names: the underscore is a space; the unit a field's type or format already says is dropped.
    (["label", "started_at"], "Started at"),
    (["label", "started_at", {"type": "datetime"}], "Started"),
    (["label", "duration_sec", {"type": "int", "format": "duration"}], "Duration"),
    (["label", "owed_by"], "Owed by"),
    (["label", "people"], "People"),
    (["label", "line_key"], "Line key"),
    # A field as the page shows it, by its type and format hint: label, words, and the UTC time on hover.
    (
        ["fieldView", "started_at", "2026-10-06T10:00:00Z", _NOW, {"type": "datetime"}],
        {"label": "Started", "text": "last month", "title": "2026-10-06 10:00 UTC", "kind": "time", "value": "2026-10-06T10:00:00Z"},
    ),
    (
        ["fieldView", "seen", "2026-10-06T10:00:00Z", _NOW],
        {"label": "Seen", "text": "last month", "title": "2026-10-06 10:00 UTC", "kind": "time", "value": "2026-10-06T10:00:00Z"},
    ),
    (
        ["fieldView", "duration_sec", 2520, _NOW, {"type": "int", "format": "duration"}],
        {"label": "Duration", "text": "42 min", "kind": "duration"},
    ),
    (["fieldView", "wait_sec", 2520, _NOW, {"type": "int"}], {"label": "Wait sec", "text": "2520", "kind": "text"}),
    (["fieldView", "medium", "call", _NOW, {"type": "string"}], {"label": "Medium", "text": "call", "kind": "text"}),
    (
        ["fieldView", "status", "dropped", _NOW, {"type": "string", "classes": {"live": ["open"], "done": ["dropped"]}}],
        {"label": "Status", "text": "dropped", "kind": "chip", "tone": "done"},
    ),
    (
        ["fieldView", "status", "open", _NOW, {"type": "string", "classes": {"live": ["open"], "done": ["dropped"]}}],
        {"label": "Status", "text": "open", "kind": "chip"},
    ),
    (
        ["fieldView", "people", [{"ref": "person/robin-vale", "title": "Robin Vale"}], _NOW, {"type": "link", "many": True}],
        {"label": "People", "kind": "raw"},
    ),
    (["isTimestamp", "2026-10-06T10:00:00Z"], True),
    (["isTimestamp", "2026-10-06"], True),
    (["isTimestamp", "call"], False),
    (["isTimestamp", "2026-10-06 and more"], False),
    # A nested object is drawn as labelled parts, one per key, never as JSON text; a ref-carrying object is a link, not parts.
    (
        ["parts", {"conversation": {"ref": "conversation/1", "title": "Call"}, "line_key": "abc", "quote": "- [ ] Draft"}],
        [
            {"label": "Conversation", "value": {"ref": "conversation/1", "title": "Call"}},
            {"label": "Line key", "value": "abc"},
            {"label": "Quote", "value": "- [ ] Draft"},
        ],
    ),
    (["parts", {"ref": "conversation/1", "title": "Call"}], None),
    (["parts", ["a", "b"]], None),
    # A search snippet is cut anywhere, so a wikilink cut at either end is shown as its words, never as raw brackets.
    (["tidy", "-10-16_16-33-09Z|10-16 peer review]] - and [[doc/a|Deck]] more"], "10-16 peer review - and [[doc/a|Deck]] more"),
    (["tidy", "see [[doc/contoso-portal|CMS & Portal Network Proposal (PD"], "see CMS & Portal Network Proposal (PD"),
    (["tidy", "tail of a/link]] after"], " after"),
    (["tidy", "see [[doc/a"], "see "),
    (["tidy", "whole [[doc/a|Deck]] stays"], "whole [[doc/a|Deck]] stays"),
    (["parts", "text"], None),
]


@pytest.fixture(scope="module")
def answers() -> list[Any]:
    return js_map("humanize.js", "m[x[0]](...x.slice(1))", [c for c, _ in CASES])


@pytest.mark.parametrize("index", range(len(CASES)), ids=lambda i: " ".join(str(a) for a in CASES[i][0])[:60])
def test_it_says_it_in_plain_words(answers: list[Any], index: int) -> None:
    assert answers[index] == CASES[index][1]
