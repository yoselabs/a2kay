from __future__ import annotations

from datetime import UTC, datetime

import pytest

from a2kay.core.record_merge import Field, Record, Writer
from a2kay.services.history.side_metadata import RecordCommit, derive_side


def _at(hour: int) -> datetime:
    return datetime(2026, 12, 1, hour, tzinfo=UTC)


def _commit(hour: int, record: Record | None, principal: str = "cli", *trailers: tuple[str, str]) -> RecordCommit:
    return RecordCommit(_at(hour), (("A2kay-Principal", principal), *trailers), record)


@pytest.mark.parametrize(
    ("principal", "trailers", "writers", "job_run"),
    [
        ("cli", (), {Writer.PERSON}, None),
        ("mcp:demo", (), {Writer.PERSON}, None),
        ("fs", (), {Writer.HAND}, None),
        ("job:demo", (), {Writer.PAID_JOB}, None),
        ("job:demo", (("A2kay-Job-Paid", "no"),), {Writer.FREE_JOB}, None),
        ("job:demo", (("A2kay-Job-Paid", "yes"),), {Writer.PAID_JOB}, None),
        ("job:demo", (("A2kay-Job-Paid", "invalid"),), {Writer.PAID_JOB}, None),
        ("cli", (("A2kay-Job-Run", "run-1"),), {Writer.PAID_JOB}, "run-1"),
        ("sync", (), set(), None),
    ],
)
def test_writer_classification(principal: str, trailers: tuple[tuple[str, str], ...], writers: set[Writer], job_run: str | None) -> None:
    record = Record({"title": "Acme"}, "Notes")

    side = derive_side("Notes/acme.md", None, [_commit(12, record, principal, *trailers)])

    assert side.record == record
    assert side.writers == frozenset(writers)
    assert side.job_run == job_run


def test_job_names_include_each_job_that_changed_the_record_but_not_noops() -> None:
    side = derive_side(
        "note.md",
        Record({}, "base"),
        [
            _commit(10, Record({}, "one"), "job:extract"),
            _commit(12, Record({}, "two"), "job:summarize"),
            _commit(18, Record({}, "two"), "job:noop"),
        ],
    )
    assert side.job_names == frozenset({"extract", "summarize"})


def test_each_field_keeps_its_own_write_time_and_body_has_a_distinct_key() -> None:
    base = Record({"title": "Acme", "body": "field", "removed": True}, "Old")
    first = Record({"title": "Fabrikam", "body": "field"}, "Old")
    final = Record({"title": "Fabrikam", "body": "new field"}, "New")

    side = derive_side("note.md", base, [_commit(10, first), _commit(12, final)])

    assert side.field_times == {"title": _at(10), "removed": _at(10), "body": _at(12), Field.BODY: _at(12)}
    assert side.written_at == _at(12)


def test_a_late_committed_hand_edit_keeps_its_actual_edit_time() -> None:
    record = Record({"title": "Acme"}, "Hand edited")
    side = derive_side(
        "Notes/Acme plan.md",
        None,
        [
            _commit(
                18,
                record,
                "fs",
                ("A2kay-Edited-At", "Notes/other.md 2026-12-01T17:00:00+00:00"),
                ("A2kay-Edited-At", "Notes/Acme plan.md 2026-12-01T10:00:00+00:00"),
            )
        ],
    )
    person = derive_side("note.md", None, [_commit(12, record)])

    assert side.written_at == _at(10)
    assert person.written_at == _at(12)
    assert side.field_times == {"title": _at(10), Field.BODY: _at(10)}


@pytest.mark.parametrize("value", [None, "other.md 2026-12-01T10:00:00Z", "note.md invalid"])
def test_a_hand_edit_without_a_usable_mtime_has_unknown_time(value: str | None) -> None:
    trailers = () if value is None else (("A2kay-Edited-At", value),)
    side = derive_side("note.md", None, [_commit(18, Record({}, "Edited"), "fs", *trailers)])

    assert side.written_at is None
    assert side.field_times[Field.BODY] is None


def test_sync_and_unchanged_records_add_no_authorship_or_time() -> None:
    base = Record({"title": "Acme"}, "Old")
    synced = Record({"title": "Fabrikam"}, "Old")
    final = Record({"title": "Fabrikam"}, "New")
    side = derive_side(
        "note.md",
        base,
        [_commit(10, synced, "sync"), _commit(12, final), _commit(18, final, "job:demo", ("A2kay-Job-Run", "noop"))],
    )

    assert side.writers == frozenset({Writer.PERSON})
    assert side.field_times == {Field.BODY: _at(12)}
    assert side.written_at == _at(12)
    assert side.job_run is None


def test_mixed_writers_keep_the_latest_job_run_and_latest_actual_write_time() -> None:
    first = Record({"title": "Acme"}, "Job")
    final = Record({"title": "Acme"}, "Hand")
    side = derive_side(
        "note.md",
        None,
        [
            _commit(10, first, "job:demo", ("A2kay-Job-Run", "run-1")),
            _commit(12, first, "job:demo", ("A2kay-Job-Run", "noop")),
            _commit(18, final, "fs", ("A2kay-Edited-At", "note.md 2026-12-01T09:00:00Z")),
        ],
    )

    assert side.writers == frozenset({Writer.PAID_JOB, Writer.HAND})
    assert side.job_run == "run-1"
    assert side.written_at == _at(10)
    assert side.field_times[Field.BODY] == _at(9)


def test_deletion_and_recreation_are_record_changes() -> None:
    base = Record({"title": "Acme"}, "Notes")
    deleted = derive_side("note.md", base, [_commit(10, None)])
    recreated = derive_side("note.md", base, [_commit(10, None), _commit(12, base)])

    assert deleted.record is None
    assert deleted.field_times == {"title": _at(10), Field.BODY: _at(10)}
    assert recreated.record == base
    assert recreated.field_times == {"title": _at(12), Field.BODY: _at(12)}


def test_empty_history_preserves_the_base_without_claiming_authorship() -> None:
    base = Record({}, "Notes")
    side = derive_side("note.md", base, [])

    assert side.record == base
    assert side.writers == frozenset()
    assert side.written_at is None
    assert side.field_times == {}


def test_missing_principal_is_a_person_and_person_time_ignores_hand_trailers() -> None:
    record = Record({}, "Notes")
    side = derive_side(
        "note.md",
        None,
        [RecordCommit(_at(12), (("A2kay-Edited-At", "note.md 2026-12-01T10:00:00Z"),), record)],
    )

    assert side.writers == frozenset({Writer.PERSON})
    assert side.written_at == _at(12)


def test_a_hand_deletion_has_unknown_time_without_claiming_the_commit_time() -> None:
    side = derive_side("note.md", Record({}, "Notes"), [_commit(18, None, "fs")])

    assert side.record is None
    assert side.writers == frozenset({Writer.HAND})
    assert side.written_at is None
    assert side.field_times == {Field.BODY: None}
