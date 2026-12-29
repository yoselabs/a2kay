from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import combinations
from typing import TYPE_CHECKING

import pytest

from a2kay.core.record_merge import Field, Outcome, Record, Side, SideName, Writer, merge_record

if TYPE_CHECKING:
    from collections.abc import Collection

_EARLY = datetime(2026, 1, 1, tzinfo=UTC)
_LATE = _EARLY + timedelta(hours=1)
_WRITERS = tuple(frozenset(group) for size in range(1, 5) for group in combinations(Writer, size))


def _side(
    record: Record | None,
    writer: Writer = Writer.PERSON,
    time: datetime | None = _EARLY,
) -> Side:
    return Side(record, frozenset({writer}), time, job_run=f"run-{writer.value}")


def _problems(_record: Record) -> Collection[str]:
    return ()


def _merge(base: Record | None, published: Side, late: Side) -> Outcome:
    return merge_record(base, published, late, set_fields=frozenset({"tags"}), problems=_problems)


@pytest.mark.parametrize("fuller_late", [False, True])
def test_new_records_keep_containing_text_without_a_question(fuller_late: bool) -> None:
    short = Record({"title": "Demo"}, "## Transcript\nWords.\n")
    full = replace(short, body=short.body + "## Minutes\nComplete minutes.\n")
    sent, late = (short, full) if fuller_late else (full, short)
    result = _merge(None, _side(sent, Writer.PAID_JOB), _side(late, Writer.HAND))
    assert result.record == full
    assert not result.asks


@pytest.mark.parametrize("human", [False, True])
def test_new_record_kind_fallback_keeps_newest_and_preserves_lost_person_content(human: bool) -> None:
    sent = _side(Record({"status": "done"}, "## Transcript\nWords.\n"), Writer.PAID_JOB, _LATE)
    late = _side(Record({"outcome": "missing"}, "## Minutes\nOne-sided minutes.\n"), Writer.HAND if human else Writer.FREE_JOB)

    def problems(record: Record) -> Collection[str]:
        return ("incompatible fields",) if len(record.fields) == 2 else ()

    result = merge_record(None, sent, late, set_fields=(), problems=problems)
    assert result.record == sent.record
    assert bool(result.asks) == human
    if human:
        assert result.asks[0].record == late.record


@pytest.mark.parametrize("writer", [Writer.FREE_JOB, Writer.PAID_JOB])
@pytest.mark.parametrize("human", [None, Writer.PERSON, Writer.HAND])
def test_same_job_drops_the_late_whole_record_and_offers_any_person_edit(writer: Writer, human: Writer | None) -> None:
    base = Record({"left": 0, "right": 0}, "")
    published = replace(_side(Record({"left": 1, "right": 0}, ""), writer), job_names=frozenset({"extract"}))
    late = replace(_side(Record({"left": 0, "right": 1}, ""), writer), job_names=frozenset({"extract"}))
    if human is not None:
        late = replace(late, writers=late.writers | {human})
    outcome = _merge(base, published, late)
    assert outcome.record == published.record
    assert outcome.dropped == frozenset({SideName.LATE})
    assert bool(outcome.asks) == (human is not None)
    if outcome.asks:
        assert outcome.asks[0].record == late.record


@pytest.mark.parametrize("published_writer", [Writer.FREE_JOB, Writer.PAID_JOB])
@pytest.mark.parametrize("late_writer", [Writer.FREE_JOB, Writer.PAID_JOB])
@pytest.mark.parametrize("clash", [False, True])
def test_different_jobs_merge_independent_fields_but_redo_a_clashing_late_job(
    published_writer: Writer, late_writer: Writer, *, clash: bool
) -> None:
    base = Record({"left": 0, "right": 0}, "")
    published = replace(_side(Record({"left": 1, "right": 0}, ""), published_writer), job_names=frozenset({"extract"}))
    late = replace(_side(Record({"left": 2 if clash else 0, "right": 1}, ""), late_writer), job_names=frozenset({"summarize"}))
    outcome = _merge(base, published, late)
    assert outcome.record == (published.record if clash else Record({"left": 1, "right": 1}, ""))
    assert bool(outcome.redo) == clash
    assert not outcome.reapply_paid_answer
    assert not outcome.asks
    if clash:
        assert outcome.redo[0].job_run == late.job_run


@pytest.mark.parametrize("human_side", [None, SideName.PUBLISHED, SideName.LATE])
def test_concurrent_job_creations_keep_published_unless_a_person_wrote_either_side(human_side: SideName | None) -> None:
    published = _side(Record({"title": "sent"}, ""), Writer.PAID_JOB)
    late = _side(Record({"title": "late"}, ""), Writer.FREE_JOB)
    if human_side == SideName.PUBLISHED:
        published = replace(published, writers=published.writers | {Writer.PERSON})
    if human_side == SideName.LATE:
        late = replace(late, writers=late.writers | {Writer.HAND})
    outcome = _merge(None, published, late)
    assert outcome.record == published.record
    assert not outcome.needs_owner
    assert bool(outcome.asks) == (human_side is not None)


@pytest.mark.parametrize("writer", tuple(Writer))
@pytest.mark.parametrize("same", [False, True])
def test_rule_1_independent_and_identical_changes_stand_without_asks(writer: Writer, *, same: bool) -> None:
    base = Record({"title": "old", "status": "open"}, "old body")
    published = Record({"title": "new", "status": "open"}, "old body")
    late = published if same else Record({"title": "old", "status": "done"}, "new body")
    outcome = _merge(base, _side(published, writer), _side(late, writer))
    expected = published if same else Record({"title": "new", "status": "done"}, "new body")
    assert outcome == Outcome(expected)


@pytest.mark.parametrize("published_writer", [Writer.PERSON, Writer.HAND])
@pytest.mark.parametrize("late_writer", [Writer.PERSON, Writer.HAND])
@pytest.mark.parametrize(
    ("published_time", "late_time", "winner"),
    [
        (_EARLY, _LATE, SideName.LATE),
        (_LATE, _EARLY, SideName.PUBLISHED),
        (_EARLY, _EARLY, SideName.PUBLISHED),
        (None, _LATE, SideName.PUBLISHED),
        (_EARLY, None, SideName.PUBLISHED),
        (None, None, SideName.PUBLISHED),
    ],
)
def test_rule_2_people_use_field_times_and_offer_every_dropped_value(
    published_writer: Writer,
    late_writer: Writer,
    published_time: datetime | None,
    late_time: datetime | None,
    winner: SideName,
) -> None:
    base = Record({"title": "old", "body": "frontmatter"}, "old")
    published = Side(
        Record({"title": "sent", "body": "frontmatter"}, "sent body"),
        frozenset({published_writer}),
        _LATE,
        {"title": published_time, Field.BODY: _LATE},
    )
    late = Side(
        Record({"title": "unsent", "body": "frontmatter"}, "late body"),
        frozenset({late_writer}),
        _EARLY,
        {"title": late_time, Field.BODY: _EARLY},
    )
    outcome = _merge(base, published, late)
    assert outcome.record == Record({"title": "unsent" if winner == SideName.LATE else "sent", "body": "frontmatter"}, "sent body")
    assert len(outcome.asks) == 2
    title_ask = next(ask for ask in outcome.asks if ask.field == "title")
    assert title_ask.value == ("sent" if winner == SideName.LATE else "unsent")
    assert next(ask for ask in outcome.asks if ask.field == Field.BODY).value == "late body"


@pytest.mark.parametrize("field", ["tags", "aspects"])
def test_rule_3_sets_merge_additions_and_removals_but_other_lists_clash(field: str) -> None:
    base = Record({field: ["a", "b"], "ordered": ["a"]}, "")
    published = Record({field: ["b", "c"], "ordered": ["b"]}, "")
    late = Record({field: ["a", "d"], "ordered": ["c"]}, "")
    outcome = _merge(base, _side(published), _side(late, time=_LATE))
    assert outcome.record == Record({field: ["c", "d"], "ordered": ["c"]}, "")
    assert [ask.field for ask in outcome.asks] == ["ordered"]
    jobs = _merge(
        Record({field: ["a", "b"]}, ""),
        _side(Record({field: ["b", "c"]}, ""), Writer.PAID_JOB),
        _side(Record({field: ["a", "d"]}, ""), Writer.FREE_JOB),
    )
    assert jobs == Outcome(Record({field: ["c", "d"]}, ""))


def test_rule_4_server_timestamps_take_extremes_without_clash_or_ask() -> None:
    base = Record({"created": _EARLY, "updated": _EARLY}, "")
    published = Record({"created": _LATE, "updated": _LATE}, "")
    late = Record({"created": _EARLY - timedelta(days=1), "updated": _EARLY + timedelta(days=1)}, "")
    outcome = _merge(base, _side(published, Writer.PAID_JOB), _side(late, Writer.FREE_JOB))
    assert outcome == Outcome(Record({"created": _EARLY - timedelta(days=1), "updated": _EARLY + timedelta(days=1)}, ""))


def test_rule_5_attachments_merge_by_name_and_offer_conflicting_content() -> None:
    original = {"name": "same", "sha256": "original"}
    sent = {"name": "same", "sha256": "sent"}
    unsent = {"name": "same", "sha256": "unsent"}
    extra = {"name": "extra", "sha256": "extra"}
    removed = {"name": "removed", "sha256": "removed"}
    base = Record({"attachments": [original, removed]}, "")
    published = Record({"attachments": [sent, removed]}, "")
    late = Record({"attachments": [unsent, extra]}, "")
    outcome = _merge(base, _side(published), _side(late, time=_LATE))
    assert outcome.record == Record({"attachments": [sent, extra]}, "")
    assert len(outcome.asks) == 1
    assert outcome.asks[0].attachment_name == "same"
    assert outcome.asks[0].value == unsent


@pytest.mark.parametrize("published_writers", _WRITERS)
@pytest.mark.parametrize("late_writers", _WRITERS)
def test_rule_6_job_clashes_choose_whole_records_using_mixed_writer_precedence(
    published_writers: frozenset[Writer],
    late_writers: frozenset[Writer],
) -> None:
    base = Record({"title": "base", "left": 0, "right": 0}, "")
    published = Side(Record({"title": "sent", "left": 1, "right": 0}, ""), published_writers, _EARLY, job_run="sent-run")
    late = Side(Record({"title": "late", "left": 0, "right": 1}, ""), late_writers, _LATE, job_run="late-run")
    if not ((published_writers | late_writers) & {Writer.FREE_JOB, Writer.PAID_JOB}):
        return
    late_is_person = Writer.PAID_JOB not in late_writers and bool(late_writers & {Writer.PERSON, Writer.HAND})
    late_wins = late_is_person and Writer.PAID_JOB not in published_writers
    outcome = _merge(base, published, late)
    assert outcome.record == (late.record if late_wins else published.record)
    dropped = SideName.PUBLISHED if late_wins else SideName.LATE
    assert outcome.dropped == frozenset({dropped})
    loser = published if late_wins else late
    only_jobs = published_writers <= {Writer.FREE_JOB, Writer.PAID_JOB} and late_writers <= {Writer.FREE_JOB, Writer.PAID_JOB}
    assert bool(outcome.redo) == (only_jobs or Writer.FREE_JOB in loser.writers)
    if outcome.redo:
        assert outcome.redo[0].job_run == loser.job_run
    assert bool(outcome.reapply_paid_answer) == (not only_jobs and not late_wins and Writer.PAID_JOB in late_writers)
    assert not outcome.needs_owner


@pytest.mark.parametrize("delete_published", [False, True])
@pytest.mark.parametrize("delete_newer", [False, True])
def test_rule_7_person_delete_against_edit_chooses_whole_and_offers_the_other(*, delete_published: bool, delete_newer: bool) -> None:
    base = Record({"title": "old"}, "old")
    edited = Record({"title": "new"}, "new")
    deletion = _side(None, time=_LATE if delete_newer else _EARLY)
    edit = _side(edited, Writer.HAND, time=_EARLY if delete_newer else _LATE)
    outcome = _merge(base, deletion if delete_published else edit, edit if delete_published else deletion)
    assert outcome.record == (None if delete_newer else edited)
    assert len(outcome.asks) == 1
    assert outcome.asks[0].field is None
    assert outcome.asks[0].record == (edited if delete_newer else None)
    assert _merge(base, _side(None), _side(None)) == Outcome(None)
    assert _merge(base, _side(base), _side(None)) == Outcome(None)


@pytest.mark.parametrize("writer", tuple(Writer))
@pytest.mark.parametrize("finding_side", ["published", "late", "both"])
def test_rule_8_only_new_kind_findings_fall_back_to_a_whole_side(writer: Writer, finding_side: str) -> None:
    base = Record({"status": "open", "outcome": "present"}, "")
    published = _side(Record({"status": "done", "outcome": "present"}, ""), writer)
    late = _side(Record({"status": "open"}, ""), time=_LATE)

    def problems(record: Record) -> Collection[str]:
        return ("missing outcome",) if record.fields.get("status") == "done" and not record.fields.get("outcome") else ()

    outcome = merge_record(base, published, late, set_fields=(), problems=problems)
    assert outcome.record == (published.record if writer == Writer.PAID_JOB else late.record)
    assert len(outcome.asks) == (0 if writer == Writer.FREE_JOB else 1)
    if outcome.asks:
        assert outcome.asks[0].field is None
        assert outcome.asks[0].record == (late.record if writer == Writer.PAID_JOB else published.record)

    def existing_problems(record: Record) -> Collection[str]:
        present = (
            finding_side == "both"
            or (finding_side == "published" and record.fields.get("status") == "done")
            or (finding_side == "late" and "outcome" not in record.fields)
        )
        return ("existing finding",) if present else ()

    existing = merge_record(base, published, late, set_fields=(), problems=existing_problems)
    assert existing == Outcome(Record({"status": "done"}, ""))


@pytest.mark.parametrize("published_writer", [Writer.FREE_JOB, Writer.PAID_JOB])
@pytest.mark.parametrize("late_writer", [Writer.FREE_JOB, Writer.PAID_JOB])
def test_job_only_kind_rule_fallback_drops_the_late_result_without_asking(published_writer: Writer, late_writer: Writer) -> None:
    base = Record({"status": "open", "outcome": "present"}, "")
    published = _side(Record({"status": "done", "outcome": "present"}, ""), published_writer)
    late = _side(Record({"status": "open"}, ""), late_writer)

    def problems(record: Record) -> Collection[str]:
        return ("missing outcome",) if record.fields.get("status") == "done" and "outcome" not in record.fields else ()

    outcome = merge_record(base, published, late, set_fields=(), problems=problems)

    assert outcome.record == published.record
    assert not outcome.asks


def test_rule_9_concurrent_creation_requires_owner_only_for_different_content() -> None:
    published = Record({"title": "sent"}, "")
    late = Record({"title": "late"}, "")
    outcome = _merge(None, _side(published), _side(late))
    assert not outcome.needs_owner
    assert outcome.record == published
    assert not outcome.dropped
    assert {ask.side for ask in outcome.asks} == {SideName.LATE}
    assert _merge(None, _side(published), _side(published)) == Outcome(published)
    assert _merge(None, _side(None), _side(late)) == Outcome(late)


@pytest.mark.parametrize("published_writers", _WRITERS)
@pytest.mark.parametrize("late_writers", _WRITERS)
@pytest.mark.parametrize("case", ["field", "delete", "kind", "creation", "attachment"])
def test_rule_10_every_dropped_person_change_is_recoverable_from_an_ask(
    published_writers: frozenset[Writer],
    late_writers: frozenset[Writer],
    case: str,
) -> None:
    base: Record | None = Record({"title": "base", "status": "open", "outcome": "present"}, "")
    published_record: Record | None = Record({"title": "sent", "status": "open", "outcome": "present"}, "sent")
    late_record = Record({"title": "late", "status": "open", "outcome": "present"}, "late")
    if case == "delete":
        published_record = None
    elif case == "creation":
        base = None
    elif case == "kind":
        published_record = Record({"title": "base", "status": "done", "outcome": "present"}, "")
        late_record = Record({"title": "base", "status": "open"}, "")
    elif case == "attachment":
        base = Record({}, "")
        published_record = Record({"attachments": [{"name": "image", "sha256": "sent"}]}, "")
        late_record = Record({"attachments": [{"name": "image", "sha256": "late"}]}, "")
    published = Side(published_record, published_writers, _EARLY)
    late = Side(late_record, late_writers, _LATE)

    def problems(record: Record) -> Collection[str]:
        return ("missing outcome",) if record.fields.get("status") == "done" and "outcome" not in record.fields else ()

    outcome = merge_record(base, published, late, set_fields=(), problems=problems)
    for name, side in ((SideName.PUBLISHED, published), (SideName.LATE, late)):
        if not side.writers & {Writer.PERSON, Writer.HAND}:
            continue
        if side.record != outcome.record:
            assert any(ask.side == name and ask.record == side.record for ask in outcome.asks)
    assert published.record == published_record
    assert late.record == late_record


@pytest.mark.parametrize("name", ["title", "tags", "aspects", "attachments", "created", "updated"])
@pytest.mark.parametrize("change", ["kept", "added", "removed"])
def test_null_frontmatter_preserves_presence_separately_from_absence(name: str, change: str) -> None:
    old = {} if change == "added" else {name: None}
    sent = {} if change == "removed" else {name: None}
    base = Record(old, "old")
    published = Record(sent, "old")
    late = Record(old, "new")
    outcome = _merge(base, _side(published), _side(late))
    expected = {name: None} if change != "removed" else {}
    if change == "removed" and name in {"created", "updated"}:
        expected = {name: None}
    assert outcome == Outcome(Record(expected, "new"))


@pytest.mark.parametrize("delete_newer", [False, True])
def test_null_against_field_removal_offers_the_dropped_presence(*, delete_newer: bool) -> None:
    base = Record({"title": "old"}, "")
    published = Record({"title": None}, "")
    late = Record({}, "")
    outcome = _merge(
        base,
        _side(published, Writer.HAND, _EARLY if delete_newer else _LATE),
        _side(late, time=_LATE if delete_newer else _EARLY),
    )
    assert outcome.record == (late if delete_newer else published)
    assert len(outcome.asks) == 1
    assert outcome.asks[0].value is None
    assert outcome.asks[0].value_present == delete_newer


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("tags", "handwritten scalar"),
        ("aspects", {"unexpected": "mapping"}),
        ("attachments", "handwritten scalar"),
        ("attachments", ["not a mapping"]),
        ("attachments", [{"sha256": "missing-name"}]),
        ("attachments", [{"name": "duplicate", "sha256": "one"}, {"name": "duplicate", "sha256": "two"}]),
        ("attachments", [{"name": 1}]),
    ],
)
@pytest.mark.parametrize("bad_side", ["base", "published", "late"])
def test_malformed_collections_merge_as_ordinary_values_without_raising(name: str, bad: object, bad_side: str) -> None:
    old: object = [{"name": "old", "sha256": "old"}] if name == "attachments" else ["old"]
    sent: object = [{"name": "sent", "sha256": "sent"}] if name == "attachments" else ["sent"]
    unsent: object = [{"name": "late", "sha256": "late"}] if name == "attachments" else ["late"]
    base = Record({name: bad if bad_side == "base" else old}, "")
    published = Record({name: bad if bad_side == "published" else sent}, "")
    late = Record({name: bad if bad_side == "late" else unsent}, "")
    outcome = _merge(base, _side(published, Writer.HAND), _side(late, Writer.HAND, _LATE))
    assert outcome.record == late
    assert len(outcome.asks) == 1
    assert outcome.asks[0].field == name
    assert outcome.asks[0].value == published.fields[name]
    assert outcome.asks[0].attachment_name is None
    job = _merge(base, _side(published, Writer.PAID_JOB), _side(late, Writer.HAND, _LATE))
    assert job.record == published
    assert job.asks[0].record == late
    assert job.asks[0].field is None


@pytest.mark.parametrize("name", ["tags", "aspects", "attachments"])
@pytest.mark.parametrize("change", ["published", "late", "equal", "removed", "null", "malformed"])
def test_collection_shortcuts_preserve_the_selected_value_order_and_presence(name: str, change: str) -> None:
    first: object = {"name": "first", "sha256": "first"} if name == "attachments" else "first"
    second: object = {"name": "second", "sha256": "second"} if name == "attachments" else "second"
    base = Record({name: [first, second]}, "old")
    chosen: object = [second, first]
    if change == "null":
        chosen = None
    elif change == "malformed":
        chosen = "handwritten scalar"
    selected = {} if change == "removed" else {name: chosen}
    published_fields = base.fields if change == "late" else selected
    late_fields = selected if change in {"late", "equal"} else base.fields
    published = Record(published_fields, "old")
    late = Record(late_fields, "new")
    outcome = _merge(base, _side(published, Writer.HAND), _side(late, Writer.HAND))
    assert outcome == Outcome(Record(selected, "new"))
    assert outcome.record is not None
    if change != "removed":
        assert outcome.record.fields[name] is chosen


@pytest.mark.parametrize("published_writer", tuple(Writer))
@pytest.mark.parametrize("late_writer", tuple(Writer))
@pytest.mark.parametrize("timestamps", ["both", "created", "updated", "missing", "null"])
def test_concurrent_creation_ignores_timestamp_differences_and_takes_extremes(
    published_writer: Writer,
    late_writer: Writer,
    timestamps: str,
) -> None:
    sent: dict[str, object] = {"title": "same", "tags": ["second", "first"]}
    unsent: dict[str, object] = dict(sent)
    if timestamps in {"both", "created", "missing", "null"}:
        sent["created"] = _LATE
        unsent["created"] = _EARLY
    if timestamps in {"both", "updated", "missing", "null"}:
        sent["updated"] = _EARLY
        unsent["updated"] = _LATE
    if timestamps == "missing":
        del sent["created"]
        del unsent["updated"]
    elif timestamps == "null":
        sent["created"] = None
        unsent["updated"] = None
    expected = dict(sent)
    if timestamps != "updated":
        expected["created"] = _EARLY
    if timestamps != "created":
        expected["updated"] = _EARLY if timestamps in {"missing", "null"} else _LATE
    outcome = _merge(None, _side(Record(sent, "same body"), published_writer), _side(Record(unsent, "same body"), late_writer))
    assert outcome == Outcome(Record(expected, "same body"))
