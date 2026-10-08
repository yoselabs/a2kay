"""The ontology-v2 kinds, one scenario per rule their specs state (openspec/changes/ontology-v2).

Each kind has one job and names its neighbour; these pin what the kinds refuse, where they
live and what links them, against the shipped packs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import A2KayError, ValidationFailedError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.entity import Entity
    from tests.conftest import Vault


class _Kb:
    def __init__(self, tmp_path: Path) -> None:
        self.v: Vault = build_vault(tmp_path)
        validation = ValidationService(schemas=self.v.ontology, ref_resolver=self.v.graph)
        self.store = VaultEntityStore(
            vault_root=self.v.layout.vault_root,
            ontology=self.v.ontology,
            validation=validation,
            graph=self.v.graph,
            instance=self.v.instance,
        )
        self.project = self.store.create("project", id_="7", fields={"title": "Acme"}).entity

    def make(self, type_: str, parent: Entity | None = None, **fields: Any) -> Entity:
        return self.store.create(type_, parent=parent.ref if parent else None, fields=fields).entity

    def refused(self, type_: str, parent: Entity | None = None, **fields: Any) -> str:
        with pytest.raises(A2KayError) as exc:
            self.make(type_, parent, **fields)
        return str(exc.value)

    def backlinks(self, entity: Entity) -> set[str]:
        return {e.source_uri for e in self.v.graph.backlinks(str(entity.ref))}


@pytest.fixture
def kb(tmp_path: Path) -> _Kb:
    return _Kb(tmp_path)


def _link(entity: Entity) -> str:
    return f"[[{entity.type}/{entity.id}]]"


# --- claim -------------------------------------------------------------------


def test_a_claim_with_evidence_starts_open(kb: _Kb) -> None:
    signal = kb.make("signal", kb.project, title="Acme CIO said nobody owns AI", date="2026-09-01")
    claim = kb.make("claim", kb.project, title="Clients lack an AI governance owner", evidence=[_link(signal)])
    assert claim.fields.get("status", "open") == "open"
    assert str(claim.ref) in kb.backlinks(signal)


def test_claim_evidence_must_be_a_document_or_signal(kb: _Kb) -> None:
    decision = kb.make("decision", kb.project, title="Use DuckDB")
    assert "link_target" in kb.refused("claim", kb.project, title="X", evidence=[_link(decision)])


def test_a_claim_status_outside_its_enum_is_refused(kb: _Kb) -> None:
    assert "invalid_status" in kb.refused("claim", title="X", status="validated")


def test_a_refuted_claim_names_what_refuted_it(kb: _Kb) -> None:
    assert "counter_evidence" in kb.refused("claim", title="X", status="refuted")
    signal = kb.make("signal", kb.project, title="It failed", date="2026-09-01")
    kb.make("claim", title="X", status="refuted", counter_evidence=[_link(signal)])


def test_a_claim_sits_at_the_root_or_in_a_project(kb: _Kb) -> None:
    root = kb.make("claim", title="LLM agents cannot hold state across sessions")
    nested = kb.make("claim", kb.project, title="Acme needs SSO")
    assert kb.store.locate(root.ref).startswith("Claims/")
    assert kb.store.locate(nested.ref).startswith("Projects/007-acme/claims/")


# --- option, decision ----------------------------------------------------------


def test_an_option_with_counter_evidence(kb: _Kb) -> None:
    claim = kb.make("claim", kb.project, title="Clients will not pay for X")
    option = kb.make("option", kb.project, title="Build X", counter_evidence=[_link(claim)])
    assert str(option.ref) in kb.backlinks(claim)


def test_option_evidence_is_only_claims(kb: _Kb) -> None:
    signal = kb.make("signal", kb.project, title="Seen", date="2026-09-01")
    assert "link_target" in kb.refused("option", kb.project, title="Build X", evidence=[_link(signal)])


def test_a_decision_rests_on_claims_in_evidence(kb: _Kb) -> None:
    claim = kb.make("claim", kb.project, title="DuckDB is fast enough")
    decision = kb.make("decision", kb.project, title="Use DuckDB", evidence=[_link(claim)])
    assert str(decision.ref) in kb.backlinks(claim)


@pytest.mark.parametrize(
    ("kind", "old"),
    [
        ("option", "supported_by"),
        ("option", "undermined_by"),
        ("decision", "based_on"),
        ("claim", "refuted_by"),
        ("signal", "evidence"),
    ],
)
def test_the_old_relation_names_are_undeclared(kb: _Kb, kind: str, old: str) -> None:
    claim = kb.make("claim", kb.project, title="Something holds")
    fields: dict[str, Any] = {"title": "X", old: [_link(claim)]}
    if kind == "signal":
        fields["date"] = "2026-09-01"
    assert "undeclared_field" in kb.refused(kind, kb.project, **fields)


def test_a_refused_option_says_when_to_look_again(kb: _Kb) -> None:
    assert "revisit_trigger" in kb.refused("option", kb.project, title="Build X", status="refused")


def test_proposed_is_not_a_decision_status(kb: _Kb) -> None:
    assert "invalid_status" in kb.refused("decision", kb.project, title="Use DuckDB", status="proposed")


# --- question, probe -------------------------------------------------------------


def test_a_request_to_a_client(kb: _Kb) -> None:
    company = kb.make("company", title="Fabrikam")
    question = kb.make("question", kb.project, title="What SSO do you run?", kind="request", addressed_to=_link(company))
    assert kb.store.locate(question.ref).startswith("Projects/007-acme/questions/")


def test_a_tension_names_two_claims(kb: _Kb) -> None:
    a = kb.make("claim", title="Agents need memory")
    b = kb.make("claim", title="Agents need no memory")
    question = kb.make("question", title="Do agents need memory?", kind="tension", about=[_link(a), _link(b)])
    assert str(question.ref) in kb.backlinks(a)
    assert str(question.ref) in kb.backlinks(b)


def test_a_question_blocks_an_option(kb: _Kb) -> None:
    option = kb.make("option", kb.project, title="Build X")
    question = kb.make("question", kb.project, title="Can we host it?", kind="blocking", blocks=[_link(option)])
    assert str(question.ref) in kb.backlinks(option)
    signal = kb.make("signal", kb.project, title="Seen", date="2026-09-01")
    assert "link_target" in kb.refused("question", title="Q", kind="blocking", blocks=[_link(signal)])


def test_an_answered_question_names_its_answer(kb: _Kb) -> None:
    assert "answered_by" in kb.refused("question", title="Q", kind="blocking", status="answered")


def test_a_probe_cannot_run_without_written_outcomes(kb: _Kb) -> None:
    claim = kb.make("claim", kb.project, title="X holds")
    probe = kb.make("probe", kb.project, title="Benchmark X", tests=[_link(claim)])
    with pytest.raises(ValidationFailedError, match="missing_section"):
        kb.store.save(probe.ref, fields={"status": "running"})
    kb.store.save(probe.ref, fields={"status": "running"}, body="## Outcomes\n- faster: X holds\n- slower: X fails\n")


# --- signal, project, person, removed kinds ---------------------------------------


def test_a_signal_needs_a_date(kb: _Kb) -> None:
    assert "required_field" in kb.refused("signal", kb.project, title="Seen")


def test_an_ongoing_project_cannot_be_done(kb: _Kb) -> None:
    career = kb.make("project", title="Career", horizon="ongoing")
    with pytest.raises(ValidationFailedError, match="invalid_status"):
        kb.store.save(career.ref, fields={"status": "done"})


def test_a_bounded_project_inside_an_ongoing_one(kb: _Kb) -> None:
    home = kb.make("project", title="Home", horizon="ongoing")
    move = kb.make("project", title="Apartment move", part_of=_link(home))
    assert str(move.ref) in kb.backlinks(home)


def test_a_person_may_carry_a_relationship(kb: _Kb) -> None:
    person = kb.make("person", title="Sam Okoro", relationship={"status": "active", "trust": "high"})
    assert kb.store.get(person.ref).fields["relationship"] == {"status": "active", "trust": "high"}


def test_a_person_may_say_where_they_are(kb: _Kb) -> None:
    person = kb.make("person", title="Sam Okoro", location="Lisbon", tags=["friend"])
    assert kb.store.get(person.ref).fields["location"] == "Lisbon"


def test_a_kernel_person_may_say_where_they_are(tmp_path: Path) -> None:
    v = build_vault(tmp_path, pack="kernel")
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    person = store.create("person", fields={"title": "Sam Okoro", "location": "Lisbon"}).entity
    assert store.get(person.ref).fields["location"] == "Lisbon"


def test_a_company_relationship_is_one_of_four(kb: _Kb) -> None:
    kb.make("company", title="Fabrikam", relationship="client")
    assert "invalid_value" in kb.refused("company", title="Contoso", relationship="friend")
    assert "undeclared_field" in kb.refused("company", title="Zephyr", tags=["client"])


# --- base relations ---------------------------------------------------------------


@pytest.mark.parametrize("field", ["about", "related", "derived_from"])
def test_a_base_link_field_is_an_edge_named_after_it(kb: _Kb, field: str) -> None:
    source = kb.make("source", title="Acme annual report")
    fields: dict[str, Any] = {"title": "Sam Okoro", field: [_link(source)]}
    person = kb.make("person", None, **fields)
    edges = [e for e in kb.v.graph.backlinks(str(source.ref)) if e.source_uri == str(person.ref)]
    assert [e.edge_type for e in edges] == [field]


def test_a_signal_names_the_source_it_was_said_in(kb: _Kb) -> None:
    source = kb.make("source", title="Acme annual report")
    signal = kb.make("signal", kb.project, title="Acme ARR grew", date="2026-09-01", derived_from=[_link(source)])
    assert str(signal.ref) in kb.backlinks(source)


def test_the_removed_kinds_are_not_shipped(kb: _Kb) -> None:
    shipped = set(kb.v.ontology.schemas) | set(kb.v.ontology.inline_kinds)
    gone = {"scoping_doc", "timeline", "stage", "purchase_list", "dropped_file"}
    assert not gone & shipped
    project = kb.store.get(entity_ref("project", "7"))
    assert kb.store.locate(project.ref) == "Projects/007-acme/README.md"
    assert not (kb.v.layout.vault_root / "Projects/007-acme/timeline.md").exists(), "no companion timeline"
