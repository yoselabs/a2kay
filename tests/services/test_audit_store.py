"""The audit log as rotated JSON lines (audit-log, lean-logs D1-D5)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import a2kay.services.audit_store as audit_store_mod
from a2kay.services.audit_store import ROTATE_BYTES, SCHEMA_VERSION, AuditEntry, AuditStore

_DAY = datetime(2026, 7, 1, tzinfo=UTC)


def _entry(verb: str = "entity.read", **kw: object) -> AuditEntry:
    return AuditEntry.model_validate({"verb": verb, "args_redacted": {}, "result": "ok", "latency_ms": 1, **kw})


def test_an_append_writes_one_line_with_every_field(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    with AuditStore.open(path) as store:
        store.append(
            AuditEntry(
                verb="entity.read",
                args_redacted={"type_": "project", "id": "p1", "where": Path("a/b")},
                result="ok",
                latency_ms=2,
                instance="kay-demo",
                principal="cli",
                session_id=None,
                ts=_DAY,
            )
        )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert list(row) == [
        "ts",
        "instance",
        "principal",
        "session_id",
        "verb",
        "args_redacted",
        "result",
        "latency_ms",
        "trace_id",
        "schema_version",
    ]
    assert row["args_redacted"] == {"type_": "project", "id": "p1", "where": "a/b"}
    assert row["schema_version"] == SCHEMA_VERSION == 2
    assert row["ts"].startswith("2026-07-01T00:00:00")


def test_filters_by_verb_principal_and_result_prefix(tmp_path: Path) -> None:
    with AuditStore.open(tmp_path / "audit.jsonl") as store:
        store.append(_entry("entity.read", principal="cli"))
        store.append(_entry("entity.read", result="error:not_found", principal="mcp:claude-code"))
        store.append(_entry("entity.write", principal="cli"))

        assert len(store.query(verb="entity.read")) == 2
        assert [e.verb for e in store.query(result_prefix="error")] == ["entity.read"]
        assert [e.verb for e in store.query(principal="cli")] == ["entity.write", "entity.read"]


def test_a_time_window_filters_in_time_order(tmp_path: Path) -> None:
    """audit-log "A time window filters in time order"."""
    with AuditStore.open(tmp_path / "audit.jsonl") as store:
        for hour in (9, 10, 11):
            store.append(_entry(f"v{hour}", ts=_DAY + timedelta(hours=hour)))
        rows = store.query(since=_DAY + timedelta(hours=9, minutes=30), until=_DAY + timedelta(hours=10, minutes=30))
        assert [r.verb for r in rows] == ["v10"]
        assert rows[0].ts == _DAY + timedelta(hours=10)
        assert rows[0].ts.tzinfo is UTC


def test_newest_first_and_limit(tmp_path: Path) -> None:
    with AuditStore.open(tmp_path / "audit.jsonl") as store:
        for minute in range(5):
            store.append(_entry(f"v{minute}", ts=_DAY + timedelta(minutes=minute)))
        assert [r.verb for r in store.query(limit=2)] == ["v4", "v3"]


def test_the_log_survives_a_reopen(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    with AuditStore.open(path) as store:
        store.append(_entry("first"))
    with AuditStore.open(path) as store:
        store.append(_entry("second"))
        assert [r.verb for r in store.query()] == ["second", "first"]


def _fill_to_the_limit(path: Path, verb: str) -> None:
    """A file one short line below the rotation limit."""
    line = _entry(verb, ts=_DAY).model_dump_json() + "\n"
    pad = ROTATE_BYTES - 10 - len(line.encode())
    path.write_text(line + "x" * (pad - 1) + "\n", encoding="utf-8")


def test_a_full_file_rotates(tmp_path: Path) -> None:
    """audit-log "A full file rotates"."""
    path = tmp_path / "audit.jsonl"
    _fill_to_the_limit(path, "current")
    for n in range(1, 5):
        path.with_name(f"audit.jsonl.{n}").write_text(_entry(f"old{n}").model_dump_json() + "\n", encoding="utf-8")

    with AuditStore.open(path) as store:
        store.append(_entry("new", ts=_DAY + timedelta(hours=1)))

    assert path.read_text(encoding="utf-8").count("\n") == 1
    assert "new" in path.read_text(encoding="utf-8")
    assert '"current"' in path.with_name("audit.jsonl.1").read_text(encoding="utf-8")
    assert '"old3"' in path.with_name("audit.jsonl.4").read_text(encoding="utf-8")
    assert not path.with_name("audit.jsonl.5").exists()
    assert "old4" not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())


def test_the_writer_counts_what_it_wrote(tmp_path: Path) -> None:
    """Rotation follows the in-process size count, seeded once at open."""
    path = tmp_path / "audit.jsonl"
    big = {"note": "x" * 4096}
    with AuditStore.open(path) as store:
        for i in range(ROTATE_BYTES // 4096 + 10):
            store.append(_entry(f"v{i}", args_redacted=big))
    assert path.with_name("audit.jsonl.1").exists()
    assert path.stat().st_size <= ROTATE_BYTES
    assert path.with_name("audit.jsonl.1").stat().st_size <= ROTATE_BYTES


def test_reads_span_the_retained_files(tmp_path: Path) -> None:
    """audit-log "Reads span the retained files"."""
    path = tmp_path / "audit.jsonl"
    path.with_name("audit.jsonl.1").write_text(_entry("before", ts=_DAY).model_dump_json() + "\n", encoding="utf-8")
    with AuditStore.open(path) as store:
        store.append(_entry("after", ts=_DAY + timedelta(hours=1)))
        assert [r.verb for r in store.query()] == ["after", "before"]


def test_a_window_stops_at_the_first_older_file(tmp_path: Path) -> None:
    """A file whose first line is older than `since` is the last one read."""
    path = tmp_path / "audit.jsonl"
    path.with_name("audit.jsonl.1").write_text(_entry("older", ts=_DAY).model_dump_json() + "\n", encoding="utf-8")
    path.with_name("audit.jsonl.2").write_text("not json at all\n", encoding="utf-8")
    with AuditStore.open(path) as store:
        store.append(_entry("recent", ts=_DAY + timedelta(hours=2)))
        assert [r.verb for r in store.query(since=_DAY + timedelta(hours=1))] == ["recent"]


def test_a_torn_last_line_is_skipped(tmp_path: Path) -> None:
    """audit-log "A torn last line"."""
    path = tmp_path / "audit.jsonl"
    good = [_entry(f"v{i}", ts=_DAY + timedelta(minutes=i)).model_dump_json() for i in range(2)]
    path.write_text("\n".join(good) + '\n{"ts": "2026-07-01T00:05:00Z", "verb": "ent', encoding="utf-8")
    with AuditStore.open(path, read_only=True) as store:
        assert [r.verb for r in store.query()] == ["v1", "v0"]


def test_no_log_yet_reads_empty(tmp_path: Path) -> None:
    with AuditStore.open(tmp_path / "audit.jsonl", read_only=True) as store:
        assert store.query() == []
    assert not (tmp_path / "audit.jsonl").exists()


def test_a_read_only_store_appends_nothing(tmp_path: Path) -> None:
    """audit-log "Only the owner appends to the audit log"."""
    path = tmp_path / "audit.jsonl"
    with AuditStore.open(path) as owner:
        owner.append(_entry("by-owner"))
        with AuditStore.open(path, read_only=True) as reader:
            reader.append(_entry("by-reader"))
            assert [r.verb for r in reader.query()] == ["by-owner"]
    assert path.read_text(encoding="utf-8").count("\n") == 1


def test_application_code_only_appends() -> None:
    """audit-log "No application rewrite path exists": the log is opened in append mode only."""
    body = Path(audit_store_mod.__file__).read_text(encoding="utf-8")
    assert '"ab"' in body
    for mode in ('"w"', '"wb"', '"r+"', '"r+b"', '"w+"'):
        assert f"open({mode}" not in body
        assert f", {mode})" not in body
    assert "write_text" not in body
    assert "write_bytes" not in body
