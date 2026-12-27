"""The ontology-v2 kinds, one scenario per rule ADR 0043 states.

Each kind has one job and names its neighbour; these pin what the kinds refuse, where they
live and what links them, against the shipped plugins.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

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
        self.project = self.store.create("project", id_="7", fields={"title": "Acme"}, body="Notes.\n").entity

    def make(self, type_: str, parent: Entity | None = None, /, **fields: object) -> Entity:
        if type_ == "decision" and "decided_by" not in fields:
            fields["decided_by"] = _link(self.store.create("person", fields={"title": "Ada Quill"}).entity)
        if type_ in {"decision", "question", "assessment", "option"} and not {"derived_from", "source_lost"} & fields.keys():
            fields["source_lost"] = "fixture"  # a judgement names its record or says it is lost (ADR 0065)
        if type_ == "observation" and "derived_from" not in fields:
            # An observation names the record it came from (ADR 0055).
            fields["derived_from"] = [_link(self.store.create("source", fields={"title": f"Log for {fields.get('title')}"}).entity)]
        return self.store.create(type_, parent=parent.ref if parent else None, fields=fields, body="Notes.\n").entity

    def refused(self, type_: str, parent: Entity | None = None, /, **fields: object) -> str:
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


# --- assessment -------------------------------------------------------------------


def test_an_assessment_sits_at_the_root_or_in_a_project(kb: _Kb) -> None:
    root = kb.make("assessment", title="LLM agents cannot hold state across sessions")
    nested = kb.make("assessment", kb.project, title="Acme needs SSO")
    assert kb.store.locate(root.ref).startswith("Assessments/")
    assert kb.store.locate(nested.ref).startswith("Projects/007-acme/assessments/")


# --- option, decision ----------------------------------------------------------


@pytest.mark.parametrize(
    ("assessment_title", "kind", "title", "field"),
    [
        ("Clients will not pay for X", "option", "Build X", "counter_evidence"),
        ("DuckDB is fast enough", "decision", "Use DuckDB", "evidence"),
    ],
    ids=["an-option-with-counter-evidence", "a-decision-rests-on-assessments-in-evidence"],
)
def test_an_assessment_cited_by_an_option_or_decision_backlinks_it(
    kb: _Kb, assessment_title: str, kind: str, title: str, field: str
) -> None:
    assessment = kb.make("assessment", kb.project, title=assessment_title)
    cited_by = kb.make(kind, kb.project, title=title, **{field: [_link(assessment)]})
    assert str(cited_by.ref) in kb.backlinks(assessment)


def test_option_evidence_is_only_assessments(kb: _Kb) -> None:
    observation = kb.make("observation", kb.project, title="Seen", date="2026-09-01")
    assert "link_target" in kb.refused("option", kb.project, title="Build X", evidence=[_link(observation)])


@pytest.mark.parametrize(
    ("kind", "old"),
    [
        ("option", "supported_by"),
        ("option", "undermined_by"),
        ("decision", "based_on"),
        ("assessment", "refuted_by"),
        ("observation", "evidence"),
    ],
)
def test_the_old_relation_names_are_undeclared(kb: _Kb, kind: str, old: str) -> None:
    assessment = kb.make("assessment", kb.project, title="Something holds")
    fields: dict[str, object] = {"title": "X", old: [_link(assessment)]}
    if kind == "observation":
        fields["date"] = "2026-09-01"
    assert "undeclared_field" in kb.refused(kind, kb.project, **fields)


@pytest.mark.parametrize(
    ("kind", "in_project", "fields", "code"),
    [
        ("option", True, {"title": "Build X", "status": "refused"}, "revisit_trigger"),
        ("decision", True, {"title": "Use DuckDB", "status": "proposed", "decided_by": "person/ada-quill"}, "invalid_status"),
        ("question", False, {"title": "Q", "kind": "blocking", "status": "answered"}, "answered_by"),
        ("observation", True, {"title": "Seen"}, "required_field"),
    ],
    ids=[
        "a-refused-option-says-when-to-look-again",
        "proposed-is-not-a-decision-status",
        "an-answered-question-names-its-answer",
        "a-observation-needs-a-date",
    ],
)
def test_a_kind_refuses_a_write_breaking_its_rule(kb: _Kb, kind: str, in_project: bool, fields: dict[str, object], code: str) -> None:
    assert code in kb.refused(kind, kb.project if in_project else None, **fields)


# --- question, experiment -------------------------------------------------------------


def test_a_request_to_a_client(kb: _Kb) -> None:
    org = kb.make("org", title="Fabrikam")
    question = kb.make("question", kb.project, title="What SSO do you run?", kind="request", addressed_to=_link(org))
    assert kb.store.locate(question.ref).startswith("Projects/007-acme/questions/")


def test_a_tension_names_two_assessments(kb: _Kb) -> None:
    a = kb.make("assessment", title="Agents need memory")
    b = kb.make("assessment", title="Agents need no memory")
    question = kb.make("question", title="Do agents need memory?", kind="tension", about=[_link(a), _link(b)])
    assert str(question.ref) in kb.backlinks(a)
    assert str(question.ref) in kb.backlinks(b)


def test_a_question_blocks_an_option(kb: _Kb) -> None:
    option = kb.make("option", kb.project, title="Build X")
    question = kb.make("question", kb.project, title="Can we host it?", kind="blocking", blocks=[_link(option)])
    assert str(question.ref) in kb.backlinks(option)
    observation = kb.make("observation", kb.project, title="Seen", date="2026-09-01")
    assert "link_target" in kb.refused("question", title="Q", kind="blocking", blocks=[_link(observation)])


def test_an_experiment_cannot_run_without_written_outcomes(kb: _Kb) -> None:
    assessment = kb.make("assessment", kb.project, title="X holds")
    experiment = kb.make("experiment", kb.project, title="Benchmark X", tests=[_link(assessment)])
    with pytest.raises(ValidationFailedError, match="missing_section"):
        kb.store.save(experiment.ref, fields={"status": "running"})
    kb.store.save(experiment.ref, fields={"status": "running"}, body="## Outcomes\n- faster: X holds\n- slower: X fails\n")


# --- observation, project, person, removed kinds ---------------------------------------


def test_an_ongoing_project_cannot_be_done(kb: _Kb) -> None:
    career = kb.make("project", title="Career", horizon="ongoing")
    with pytest.raises(ValidationFailedError, match="invalid_status"):
        kb.store.save(career.ref, fields={"status": "done"})


def test_a_bounded_project_inside_an_ongoing_one(kb: _Kb) -> None:
    home = kb.make("project", title="Home", horizon="ongoing")
    move = kb.make("project", title="Apartment move", part_of=_link(home))
    assert str(move.ref) in kb.backlinks(home)


@pytest.mark.parametrize(
    ("fields", "key", "expected"),
    [
        ({"relationship": {"status": "active", "trust": "high"}}, "relationship", {"status": "active", "trust": "high"}),
        ({"location": "Lisbon", "tags": ["friend"]}, "location", "Lisbon"),
    ],
    ids=["may-carry-a-relationship", "may-say-where-they-are"],
)
def test_a_person_keeps_an_optional_field(kb: _Kb, fields: dict[str, object], key: str, expected: object) -> None:
    person = kb.make("person", title="Sam Okoro", **fields)
    assert kb.store.get(person.ref).fields[key] == expected


def test_a_kernel_person_may_say_where_they_are(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="kernel")
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    person = store.create("person", fields={"title": "Sam Okoro", "location": "Lisbon"}).entity
    assert store.get(person.ref).fields["location"] == "Lisbon"


def test_an_org_relationship_is_one_of_four(kb: _Kb) -> None:
    kb.make("org", title="Fabrikam", relationship_type="client")
    assert "invalid_value" in kb.refused("org", title="Contoso", relationship_type="friend")
    assert "undeclared_field" in kb.refused("org", title="Zephyr", tags=["client"])


# --- base relations ---------------------------------------------------------------


@pytest.mark.parametrize("field", ["about", "related", "derived_from"])
def test_a_base_link_field_is_an_edge_named_after_it(kb: _Kb, field: str) -> None:
    source = kb.make("source", title="Acme annual report")
    fields: dict[str, object] = {"title": "Sam Okoro", field: [_link(source)]}
    person = kb.make("person", None, **fields)
    edges = [e for e in kb.v.graph.backlinks(str(source.ref)) if e.source_uri == str(person.ref)]
    assert [e.edge_type for e in edges] == [field]


def test_an_observation_names_the_source_it_was_said_in(kb: _Kb) -> None:
    source = kb.make("source", title="Acme annual report")
    observation = kb.make("observation", kb.project, title="Acme ARR grew", date="2026-09-01", derived_from=[_link(source)])
    assert str(observation.ref) in kb.backlinks(source)


def test_the_removed_kinds_are_not_shipped(kb: _Kb) -> None:
    shipped = set(kb.v.ontology.schemas) | set(kb.v.ontology.inline_kinds)
    gone = {"scoping_doc", "timeline", "purchase_list", "dropped_file"}
    assert not gone & shipped
    project = kb.store.get(entity_ref("project", "7"))
    assert kb.store.locate(project.ref) == "Projects/007-acme/README.md"
    assert not (kb.v.layout.vault_root / "Projects/007-acme/timeline.md").exists(), "no companion timeline"
