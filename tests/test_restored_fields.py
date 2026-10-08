"""Fields the migration dropped and the owner kept (restore-dropped-fields, a2kay-p0h0.77)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import AppError
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def test_a_call_keeps_its_event_title_organiser_and_attendees_as_names(c: Components) -> None:
    fields = {"event_title": "Quarterly planning", "organiser": "Robin Doe", "participants": ["Robin Doe", "Sam Roe"]}
    ref = run(c.entity_router.create(type_="call", id_="2026-05-29_17-00-00Z", title="Planning", fields=fields, body="x")).ref
    assert {k: v for k, v in run(c.entity_router.read(ref=ref)).fields.items() if k in fields} == fields


def test_a_claim_says_how_sure_we_are(c: Components) -> None:
    ref = run(c.entity_router.create(type_="claim", title="Caching halves latency", fields={"confidence": "low"}, body="x")).ref
    assert run(c.entity_router.read(ref=ref)).fields["confidence"] == "low"
    with pytest.raises(AppError):
        run(c.entity_router.create(type_="claim", title="Another", fields={"confidence": "M"}, body="x"))


def test_a_decision_says_who_decided(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P"))
    ref = run(
        c.entity_router.create(type_="decision", title="Use SQLite", parent="project/1", fields={"decided_by": "session"}, body="x")
    ).ref
    assert run(c.entity_router.read(ref=ref)).fields["decided_by"] == "session"
    found = run(c.graph_router.query(type_="decision", where={"decided_by": "session"}))
    assert [r.ref for r in found.items] == [ref]


def test_a_probe_settles_several_questions(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P"))
    claim = run(c.entity_router.create(type_="claim", title="C", parent="project/1", body="x")).ref
    q1 = run(c.entity_router.create(type_="question", title="Q one", parent="project/1", fields={"kind": "blocking"}, body="x")).ref
    q2 = run(c.entity_router.create(type_="question", title="Q two", parent="project/1", fields={"kind": "tension"}, body="x")).ref
    fields = {"tests": [claim], "settles": [q1, q2]}
    ref = run(c.entity_router.create(type_="probe", title="Spike", parent="project/1", fields=fields, body="x")).ref
    settles = run(c.entity_router.read(ref=ref)).fields["settles"]
    assert [s["ref"] if isinstance(s, dict) else s for s in settles] == [q1, q2]


def test_validate_vault_reports_a_waiting_link_field(c: Components) -> None:
    """A link field naming no entity yet was a warning at write and then invisible (a2kay-p0h0.70)."""
    run(c.entity_router.create(type_="claim", title="C", fields={"evidence": ["Some missing signal"]}, body="x"))
    report = run(c.graph_router.validate_vault())
    assert report.summary.get("waiting_link") == 1
    (row,) = [r for r in report.schema_findings if r.check == "waiting_link"]
    assert "Some missing signal" in row.reason
    assert "evidence" in row.reason


# --- create defects from mcp-feedback r3 (W7, W8, W9) -----------------------------------------


def test_a_second_entity_with_the_same_title_warns(c: Components) -> None:
    run(c.entity_router.create(type_="capture", title="Same", body="one"))
    second = run(c.entity_router.create(type_="capture", title="Same", body="two"))
    assert any(w.startswith("same_title:") for w in second.warnings)


def test_a_title_with_a_line_break_is_refused(c: Components) -> None:
    with pytest.raises(AppError):
        run(c.entity_router.create(type_="capture", title="first\nsecond", body="x"))


def test_a_new_capture_gets_its_arrival_time(c: Components) -> None:
    ref = run(c.entity_router.create(type_="capture", title="Note", body="x")).ref
    assert run(c.entity_router.read(ref=ref)).fields.get("arrived_at")
