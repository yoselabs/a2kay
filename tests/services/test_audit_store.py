from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import a2kay.services.audit_middleware as audit_mw
import a2kay.services.audit_store as audit_store_mod
from a2kay.services.audit_store import SCHEMA_VERSION, AuditEntry, AuditStore


def test_schema_version_matches_constant() -> None:
    with AuditStore.open(":memory:") as store:
        assert store.schema_version == SCHEMA_VERSION


def test_append_and_count() -> None:
    with AuditStore.open(":memory:") as store:
        store.append(AuditEntry(verb="entity.read", args_redacted={"type_": "project", "id": "p1"}, result="ok", latency_ms=2))
        assert store.count() == 1


def test_query_filters_by_verb_and_result_prefix() -> None:
    with AuditStore.open(":memory:") as store:
        store.append(AuditEntry(verb="entity.read", args_redacted={"id": "p1"}, result="ok", latency_ms=1))
        store.append(AuditEntry(verb="entity.read", args_redacted={"id": "p2"}, result="error:not_found", latency_ms=1))
        store.append(AuditEntry(verb="entity.write", args_redacted={"id": "p3"}, result="ok", latency_ms=1))

        reads = store.query(verb="entity.read")
        assert len(reads) == 2

        errors = store.query(result_prefix="error")
        assert len(errors) == 1
        assert errors[0].verb == "entity.read"


def test_query_filters_by_time_range() -> None:
    with AuditStore.open(":memory:") as store:
        now = datetime.now(UTC)
        old = AuditEntry(verb="x", args_redacted={}, result="ok", latency_ms=0, ts=now - timedelta(hours=2))
        recent = AuditEntry(verb="x", args_redacted={}, result="ok", latency_ms=0, ts=now)
        store.append(old)
        store.append(recent)
        rows = store.query(since=now - timedelta(minutes=5))
        assert len(rows) == 1


def test_a_time_window_filters_in_time_order() -> None:
    """audit-log "A time window filters in time order"."""
    with AuditStore.open(":memory:") as store:
        day = datetime(2026, 7, 1, tzinfo=UTC)
        for hour in (9, 10, 11):
            store.append(AuditEntry(verb=f"v{hour}", args_redacted={}, result="ok", latency_ms=0, ts=day + timedelta(hours=hour)))
        rows = store.query(since=day + timedelta(hours=9, minutes=30), until=day + timedelta(hours=10, minutes=30))
        assert [r.verb for r in rows] == ["v10"]
        assert rows[0].ts == day + timedelta(hours=10)
        assert rows[0].ts.tzinfo is UTC


def test_persists_to_disk(tmp_path: Path) -> None:
    target = tmp_path / "audit.sqlite"
    with AuditStore.open(target) as store:
        store.append(AuditEntry(verb="x", args_redacted={"a": 1}, result="ok", latency_ms=0))
    # Reopen and confirm the row survived.
    with AuditStore.open(target) as reopened:
        assert reopened.count() == 1


def test_application_code_has_no_update_or_delete_paths() -> None:
    """Spec: codebase MUST NOT execute UPDATE or DELETE on audit_log rows.

    Inspect the audit_store + middleware sources and assert neither contains
    forbidden SQL fragments. This is the executable form of the spec's
    'No application UPDATE path exists' scenario.
    """
    for mod in (audit_store_mod, audit_mw):
        src_path = Path(mod.__file__)
        body = src_path.read_text(encoding="utf-8")
        assert "UPDATE audit_log" not in body
        assert "DELETE FROM audit_log" not in body
        assert "delete from audit_log" not in body.lower()
        assert "update audit_log" not in body.lower()
