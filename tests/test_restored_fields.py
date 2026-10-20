"""Fields the migration dropped and the owner kept (restore-dropped-fields, a2kay-p0h0.77)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import AppError, ValidationFailedError
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def test_a_call_keeps_its_event_title_organiser_and_attendees_as_names(c: Components) -> None:
    fields = {"event_title": "Quarterly planning", "organiser": "Robin Doe", "participants": ["Robin Doe", "Sam Roe"]}
    ref = run(c.entity_router.create(type_="conversation", id_="2026-05-29_17-00-00Z", title="Planning", fields=fields, body="x")).ref
    assert {k: v for k, v in run(c.entity_router.read(ref=ref)).fields.items() if k in fields} == fields


def test_an_assessment_says_how_sure_we_are(c: Components) -> None:
    ref = run(
        c.entity_router.create(
            type_="assessment", title="Caching halves latency", fields={"source_lost": "fixture", "confidence": "low"}, body="x"
        )
    ).ref
    assert run(c.entity_router.read(ref=ref)).fields["confidence"] == "low"
    with pytest.raises(AppError):
        run(c.entity_router.create(type_="assessment", title="Another", fields={"source_lost": "fixture", "confidence": "M"}, body="x"))


def test_a_decision_says_who_decided(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    ada = run(c.entity_router.create(type_="person", title="Ada Quill")).ref
    ref = run(
        c.entity_router.create(
            type_="decision", title="Use SQLite", parent="project/1", fields={"decided_by": ada, "source_lost": "fixture"}, body="x"
        )
    ).ref
    assert run(c.entity_router.read(ref=ref)).fields["decided_by"]["ref"] == ada
    found = run(c.graph_router.query(type_="decision", backlinks_of=ada, edge="decided_by"))
    assert [r.ref for r in found.items] == [ref]


def test_an_experiment_settles_several_questions(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    assessment = run(
        c.entity_router.create(type_="assessment", fields={"source_lost": "fixture"}, title="C", parent="project/1", body="x")
    ).ref
    q1 = run(
        c.entity_router.create(
            type_="question", title="Q one", parent="project/1", fields={"source_lost": "fixture", "kind": "blocking"}, body="x"
        )
    ).ref
    q2 = run(
        c.entity_router.create(
            type_="question", title="Q two", parent="project/1", fields={"source_lost": "fixture", "kind": "tension"}, body="x"
        )
    ).ref
    fields = {"tests": [assessment], "settles": [q1, q2]}
    ref = run(c.entity_router.create(type_="experiment", title="Spike", parent="project/1", fields=fields, body="x")).ref
    settles = run(c.entity_router.read(ref=ref)).fields["settles"]
    assert [s["ref"] if isinstance(s, dict) else s for s in settles] == [q1, q2]


def test_validate_vault_reports_a_waiting_link_field(c: Components) -> None:
    """A link field naming no entity yet was a warning at write and then invisible (a2kay-p0h0.70)."""
    run(
        c.entity_router.create(
            type_="assessment", title="C", fields={"source_lost": "fixture", "evidence": ["Some missing observation"]}, body="x"
        )
    )
    report = run(c.graph_router.validate_vault())
    assert report.summary.get("waiting_link") == 1
    (row,) = [r for r in report.schema_findings if r.check == "waiting_link"]
    assert "Some missing observation" in row.reason
    assert "evidence" in row.reason


# --- create defects from mcp-feedback r3 (W7, W8, W9) -----------------------------------------


def test_a_second_entity_with_the_same_title_is_refused_naming_the_first(c: Components) -> None:
    first = run(c.entity_router.create(type_="inbox", title="Same", body="one"))
    with pytest.raises(ValidationFailedError) as caught:
        run(c.entity_router.create(type_="inbox", title="Same", body="two"))
    (finding,) = caught.value.details["findings"]
    assert (finding["check"], finding["existing"]) == ("duplicate_entity", [first.ref])
