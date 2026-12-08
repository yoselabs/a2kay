"""``core/lean_reply``: what the agent wire leaves out of a row list (a2kay-6cwt.9, .10)."""

from __future__ import annotations

import json

import pytest

from a2kay.core.lean_reply import refusals_once, tsv_rows
from tests._helpers import as_map, as_str, dig, maps, rows_of_tsv


def _tsv(value: object) -> dict[str, object]:
    return as_map(tsv_rows(value))


def _once(value: object) -> dict[str, object]:
    return as_map(refusals_once(value))


def _rows(value: object) -> list[dict[str, object]]:
    """The rows a page-tsv string holds."""
    return rows_of_tsv(as_str(value))


_ROWS: list[dict[str, object]] = [
    {"ref": "decision/7", "type": "decision", "title": "Cache the tide tables", "match": "text", "status": "accepted"},
    {"ref": "project/tide", "type": "project", "title": "Tide", "match": "name"},
    {"ref": "research/12", "type": "research", "title": "Tide gauges", "match": "partial", "missing": ["tables"]},
    {"ref": "inbox/3", "type": "inbox", "title": "Harbor", "match": "related", "weak": True},
]


def _sent(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    page = _tsv({"items": rows})
    return _rows(page["items"])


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
def test_a_type_the_ref_does_not_say_is_sent(row: dict[str, object]) -> None:
    assert _sent([row]) == [row]


def test_a_batch_leaves_out_the_same_in_each_question() -> None:
    sent = _tsv({"results": [{"items": _ROWS[:1]}, {"code": "invalid_filter"}, {"items": _ROWS[2:3]}]})
    assert [_rows(q["items"]) if "items" in q else q for q in maps(sent["results"])] == [
        [{"ref": "decision/7", "title": "Cache the tide tables", "status": "accepted"}],
        {"code": "invalid_filter"},
        [{"ref": "research/12", "title": "Tide gauges", "match": "partial", "missing": ["tables"]}],
    ]


def _refused(n: int, hint: str | None = "an item is flat: {ref, digest}") -> dict[str, object]:
    row: dict[str, object] = {
        "code": "invalid_argument",
        "message": f"invalid_argument: refs[{n}].options is not an argument",
        "details": {"argument": f"refs[{n}].options"},
    }
    return {**row, "hint": hint} if hint is not None else row


_OK = {"ref": "project/1", "title": "Harbor"}


def test_a_batch_says_a_hint_once_when_every_refusal_shares_it_and_no_message_repeats_its_code() -> None:
    sent = _once({"results": [_refused(0), _OK, _refused(2)]})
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
    results: list[dict[str, object]], kept_hints: list[str | None]
) -> None:
    sent = _once({"results": results})
    assert "hint" not in sent
    assert [r.get("hint") for r in maps(sent["results"]) if "code" in r] == kept_hints


def test_a_reply_that_is_not_a_batch_is_left_alone() -> None:
    reply = {"code": "invalid_argument", "message": "invalid_argument: x", "hint": "h"}
    assert _once(reply) == reply
    assert _once({"results": [_OK, _OK]}) == {"results": [_OK, _OK]}


_OUTLINE: list[dict[str, object]] = [
    {"id": "plan", "heading": "Plan", "level": 1, "chars": 410},
    {"id": "risks-and-costs", "heading": "Risks and costs", "level": 2, "chars": 120},
    {"id": "notes-2", "heading": "Notes", "level": 2, "chars": 50},
    {"id": "lines:1-40", "level": 0, "chars": 900},
]


def test_an_outline_is_one_tsv_string_and_names_an_id_only_where_the_heading_does_not() -> None:
    """a2kay-6cwt.19: a heading addresses a section (``read(section=<heading>)``, any case), so an id that is its slug is blank."""
    sent = _tsv({"ref": "project/1", "outline": _OUTLINE})
    assert sent["_outline_format"] == "tsv"
    assert _rows(sent["outline"]) == [
        {"heading": "Plan", "level": 1, "chars": 410},
        {"heading": "Risks and costs", "level": 2, "chars": 120},
        {"heading": "Notes", "level": 2, "chars": 50, "id": "notes-2"},
        {"level": 0, "chars": 900, "id": "lines:1-40"},
    ]


def test_a_batch_read_sends_each_outline_the_same_way() -> None:
    sent = _tsv({"results": [{"ref": "project/1", "outline": _OUTLINE[:1]}, {"code": "not_found", "message": "x"}]})
    assert _rows(dig(sent, "results", 0, "outline")) == [{"heading": "Plan", "level": 1, "chars": 410}]
    assert dig(sent, "results", 1) == {"code": "not_found", "message": "x"}


_THREE = [{"ref": f"project/{n}", "type": "project", "title": f"P{n}"} for n in range(3)]


@pytest.mark.parametrize(
    ("page", "kept"),
    [
        ({"items": _THREE, "total": 3}, {}),
        ({"items": _THREE, "total": 3, "semantic": "off"}, {"semantic": "off"}),
        ({"items": _THREE[:2], "total": 3, "next_cursor": "k4.abc"}, {"total": 3, "next_cursor": "k4.abc"}),
        ({"items": _THREE[:2], "total": 3}, {"total": 3}),
        ({"items": [], "total": 0, "note": "no entity matches 'x'"}, {"total": 0, "note": "no entity matches 'x'"}),
        ({"items": _ROWS[3:], "total": 0}, {"total": 0}),
    ],
    ids=["complete", "complete-beside-another-key", "truncated", "fewer-rows-than-total", "none-says-so", "none-beside-related-rows"],
)
def test_a_page_says_its_total_only_where_there_are_more_rows_than_it_shows(page: dict[str, object], kept: dict[str, object]) -> None:
    """a2kay-6cwt.11: ``total`` beside a complete list repeats what the reader counts; a page with rows left, or none, keeps it."""
    sent = _tsv(page)
    assert {k: v for k, v in sent.items() if k not in {"items", "_items_format"}} == kept


def test_a_related_count_is_left_out_because_the_related_rows_say_so() -> None:
    """a2kay-6cwt.11: ``related: 1`` beside nine rows is unexplained; the row with ``match: related`` already is the answer."""
    sent = _tsv({"items": _ROWS, "total": 3, "related": 1})
    assert "related" not in sent
    assert [r.get("match") for r in _rows(sent["items"])] == [None, None, "partial", "related"]


def test_a_batch_leaves_out_the_same_counters_in_each_question() -> None:
    sent = _tsv({"results": [{"items": _THREE, "total": 3}, {"total": 0, "filter": {"text": "zzz"}}]})
    assert "total" not in as_map(dig(sent, "results", 0))
    assert dig(sent, "results", 1) == {"total": 0, "filter": {"text": "zzz"}}


def test_a_catalog_and_an_empty_asks_section_count_nothing_the_reader_cannot_see() -> None:
    sent = _tsv({"catalog": {"items": [{"name": "core"}, {"name": "kernel"}], "total": 2}, "asks": {"total": 0}})
    assert sent == {"catalog": {"items": [{"name": "core"}, {"name": "kernel"}]}}
    assert _tsv({"asks": {"total": 2}}) == {"asks": {"total": 2}}
    assert _tsv({"catalog": {"items": [{"name": "core"}], "total": 9}}) == {"catalog": {"items": [{"name": "core"}], "total": 9}}


_LINKS: list[dict[str, object]] = [
    {"ref": "person/robin", "title": "Robin Vale", "edge": "mention", "dir": "out", "text": "person/robin|Robin"},
    {"ref": "project/harbor", "title": "Harbor", "edge": "mention", "dir": "out", "text": "project/harbor", "children": 2},
    {"ref": "person/ana", "title": "Ana Ortiz", "edge": "mention", "dir": "out", "text": "Ana"},
    {"ref": None, "title": "Quay budget", "edge": "mention", "dir": "out", "text": "Quay budget"},
    {"ref": "decision/4", "title": "Keep the cranes", "edge": "evidence", "dir": "in"},
    {"ref": "project/dock", "title": "Dock", "edge": "mention", "dir": "in", "text": "decision/1"},
    {"ref": "project/pier", "title": "Pier", "edge": "mention", "dir": "in", "text": "decision/1|the cranes call"},
    {"ref": "project/quay", "title": "Quay", "edge": "mention", "dir": "in", "text": "the cranes"},
]


def test_links_are_one_tsv_string_and_a_mention_text_is_sent_only_where_the_ref_does_not_say_it() -> None:
    """a2kay-6cwt.21: the body holds each wikilink as written; a row names it by its ref, so ``text`` that starts with the
    ref is the body's own and is left out. On an incoming row the text names the entity READ (a2kay-nyu8: the other body links
    to it), so it is compared with the read's ref. An alias (``Ana``) or a pending target's text is the only way to match it, so
    it stays."""
    sent = _tsv({"ref": "decision/1", "links": _LINKS})
    assert sent["_links_format"] == "tsv"
    assert _rows(sent["links"]) == [
        {"ref": "person/robin", "title": "Robin Vale", "edge": "mention", "dir": "out"},
        {"ref": "project/harbor", "title": "Harbor", "edge": "mention", "dir": "out", "children": 2},
        {"ref": "person/ana", "title": "Ana Ortiz", "edge": "mention", "dir": "out", "text": "Ana"},
        {"title": "Quay budget", "edge": "mention", "dir": "out", "text": "Quay budget"},
        {"ref": "decision/4", "title": "Keep the cranes", "edge": "evidence", "dir": "in"},
        {"ref": "project/dock", "title": "Dock", "edge": "mention", "dir": "in"},
        {"ref": "project/pier", "title": "Pier", "edge": "mention", "dir": "in"},
        {"ref": "project/quay", "title": "Quay", "edge": "mention", "dir": "in", "text": "the cranes"},
    ]


def test_a_batch_read_sends_each_links_list_the_same_way_and_a_read_without_links_is_left_alone() -> None:
    sent = _tsv({"results": [{"ref": "decision/1", "links": _LINKS[:1]}, {"ref": "decision/2", "title": "No links"}]})
    assert _rows(dig(sent, "results", 0, "links")) == [{"ref": "person/robin", "title": "Robin Vale", "edge": "mention", "dir": "out"}]
    assert dig(sent, "results", 1) == {"ref": "decision/2", "title": "No links"}


def test_a_related_neighbour_that_is_a_row_of_the_page_is_named_by_its_ref_alone() -> None:
    """a2kay-ztek: its title is in the row; one project's title repeated under 8 of 10 rows."""
    project: dict[str, object] = {"ref": "project/harbor", "title": "Harbor migration", "match": "text"}
    child: dict[str, object] = {
        "ref": "decision/1",
        "title": "Cache the tide tables",
        "related": [
            {"ref": "project/harbor", "title": "Harbor migration", "edge": "contained_in", "dir": "out"},
            {"ref": "research/9", "title": "Off the page", "edge": "mention", "dir": "out"},
        ],
    }
    sent = _sent([project, child])
    assert sent[1]["related"] == [
        {"ref": "project/harbor", "edge": "contained_in", "dir": "out"},
        {"ref": "research/9", "title": "Off the page", "edge": "mention", "dir": "out"},
    ]


def test_an_off_page_neighbour_is_titled_where_it_first_appears_and_by_its_ref_after() -> None:
    """a2kay-ztek: 14 related entries on one page repeated an off-page neighbour's title an earlier row already gave."""

    def row(ref: str) -> dict[str, object]:
        return {"ref": ref, "title": ref, "related": [{"ref": "project/off", "title": "Off the page", "edge": "mention", "dir": "out"}]}

    sent = _sent([row("decision/1"), row("decision/2"), row("decision/3")])
    assert [as_map(dig(r, "related", 0)).get("title") for r in sent] == ["Off the page", None, None]


_FIELDS: list[dict[str, object]] = [
    {"name": "title", "type": "string", "required": True},
    {"name": "status", "type": "string", "default": "accepted", "enum": ["tentative", "accepted"], "classes": {"live": ["tentative"]}},
    {"name": "evidence", "type": "set[link[assessment]]", "set": True},
    {"name": "aliases", "type": "set[string]", "set": True, "inherited_from": "base"},
]


def test_a_kinds_field_list_is_a_table_of_the_columns_its_fields_use() -> None:
    """a2kay-n0pj: 23 field objects repeated their key names, a third of the list; a nested value stays JSON in its cell."""
    reply = {"purpose": "write", "kinds": [{"kind": "decision", "fields": _FIELDS, "guidance": "Lead with the Y-statement."}]}
    sent = _tsv(reply)
    kind = as_map(dig(sent, "kinds", 0))
    assert kind["_fields_format"] == "tsv"
    assert kind["guidance"] == "Lead with the Y-statement."
    assert as_str(kind["fields"]).splitlines()[0] == "name\ttype\trequired\tdefault\tenum\tclasses\tset\tinherited_from"
    assert _rows(kind["fields"]) == _FIELDS
    assert len(as_str(kind["fields"])) < len(json.dumps(_FIELDS, separators=(",", ":")))
