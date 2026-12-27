"""FeedbackStore — indexer-skipped markdown friction sink (feedback-loop).

The store writes one `.a2kay/feedback/<ts>-<slug>.md` per report: the envelope in
frontmatter, the prose + an auto-correlated recent-audit trail in the body. It never
touches the graph/search (that is the `.a2kay/` exclusion's job, tested separately).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from a2kay.core.files import frontmatter_io
from a2kay.core.vault.layout import VaultLayout
from a2kay.services.audit.feedback_store import FeedbackStore
from a2kay.services.audit.store import AuditEntry, AuditStore


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", config_root=tmp_path / "config")


def _fixed_clock(ts: datetime):
    return lambda: ts


def _entry(verb: str, ts: datetime, *, args_redacted: dict, latency_ms: int) -> AuditEntry:
    return AuditEntry(verb=verb, args_redacted=args_redacted, result="ok", latency_ms=latency_ms, instance="kay-test", ts=ts)


def test_write_produces_a_feedback_file_with_envelope_and_prose(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    ts = datetime(2026, 7, 22, 14, 30, 12, tzinfo=UTC)
    store = FeedbackStore(layout=layout, audit=None, clock=_fixed_clock(ts))

    rec = store.write(
        situation="linking two notes",
        friction="the verb wanted full paths, not ids",
        suggestion="accept bare ids",
        kind="ux",
        instance="kay-test",
        a2kay_version="0.1.0",
    )

    written = layout.feedback_dir / Path(rec.path).name
    assert written.exists()
    assert written.parent == layout.feedback_dir
    doc = frontmatter_io.read(written)
    assert doc.frontmatter["situation"] == "linking two notes"
    assert doc.frontmatter["friction"] == "the verb wanted full paths, not ids"
    assert doc.frontmatter["suggestion"] == "accept bare ids"
    assert doc.frontmatter["kind"] == "ux"
    assert doc.frontmatter["source_tool"] == "a2kay"
    assert doc.frontmatter["instance"] == "kay-test"
    assert doc.frontmatter["a2kay_version"] == "0.1.0"
    assert "the verb wanted full paths" in doc.body
    # The returned record mirrors the persisted envelope for the router.
    assert rec.kind == "ux"
    assert rec.source_tool == "a2kay"
    assert rec.path.startswith(".a2kay/feedback/")


def test_two_same_second_reports_get_distinct_filenames(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    ts = datetime(2026, 7, 22, 14, 30, 12, tzinfo=UTC)
    store = FeedbackStore(layout=layout, audit=None, clock=_fixed_clock(ts))

    a = store.write(situation="same slug here", friction="one", instance="kay-test", a2kay_version="0.1.0")
    b = store.write(situation="same slug here", friction="two", instance="kay-test", a2kay_version="0.1.0")

    assert a.path != b.path
    files = sorted(layout.feedback_dir.glob("*.md"))
    assert len(files) == 2  # neither overwrote the other


def test_recent_audit_window_is_embedded_as_a_trail(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    ts = datetime(2026, 7, 22, 14, 30, 12, tzinfo=UTC)
    with AuditStore.open(tmp_path / "audit.jsonl") as audit:
        audit.append(_entry("meta.intro", ts - timedelta(seconds=30), args_redacted={}, latency_ms=12))
        audit.append(_entry("entity.read", ts - timedelta(seconds=5), args_redacted={"id": "p1"}, latency_ms=3))
        store = FeedbackStore(layout=layout, audit=audit, clock=_fixed_clock(ts))

        rec = store.write(situation="s", friction="f", instance="kay-test", a2kay_version="0.1.0")

    body = (layout.feedback_dir / Path(rec.path).name).read_text(encoding="utf-8")
    assert "meta.intro" in body
    assert "entity.read" in body
