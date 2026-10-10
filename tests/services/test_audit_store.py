"""The audit log as rotated JSON lines (audit-log, lean-logs D1-D5).

The file mechanics (rotation, the size count, reopen, append-only) are the shelf's
`jsonl-log` and are tested there; these pin the entry codec and the queries."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from a2kay.services.audit_store import SCHEMA_VERSION, AuditEntry, AuditStore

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
    assert row["schema_version"] == SCHEMA_VERSION == 3
    assert row["ts"].startswith("2026-07-01T00:00:00")


def test_filters_by_verb_principal_and_result_prefix(tmp_path: Path) -> None:
    with AuditStore.open(tmp_path / "audit.jsonl") as store:
        store.append(_entry("entity.read", principal="cli"))
        store.append(_entry("entity.read", result="error:not_found", principal="mcp:claude-code"))
        store.append(_entry("entity.write", principal="cli"))

        assert len(store.query(verb="entity.read")) == 2
        assert [e.verb for e in store.query(result_prefix="error")] == ["entity.read"]
        assert [e.verb for e in store.query(principal="cli")] == ["entity.write", "entity.read"]
