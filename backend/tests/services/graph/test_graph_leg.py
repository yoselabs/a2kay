"""The graph leg of ``find``'s related tier: names in a question seed a walk over the graph."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.sensitivity import FULL
from a2kay.services.graph.leg import rank
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    comp = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    run(comp.entity_router.create(type_="person", id_="1", title="Lev Arkhipov"))
    run(comp.entity_router.create(type_="org", id_="1", title="Contoso"))
    run(comp.entity_router.create(type_="project", id_="1", title="Ledger", body="Run by [[person/1|Lev Arkhipov]] for [[org/1|Contoso]]."))
    run(comp.entity_router.create(type_="project", id_="2", title="Garden", body="Tomatoes."))
    run(
        comp.entity_router.create(
            type_="assessment",
            fields={"source_lost": "fixture"},
            title="Reconciliation takes two days",
            parent="project/1",
            body="Notes.\n",
        )
    )
    run(
        comp.entity_router.create(
            type_="assessment", fields={"source_lost": "fixture"}, title="Tomatoes need shade", parent="project/2", body="Notes.\n"
        )
    )
    return comp


def _kinds(c: Components) -> list[str]:
    return list(c.ontology.schemas)


def _refs(uris: list[str]) -> list[str]:
    return [u.removeprefix("kay://entity/") for u in uris]


def test_a_possessive_first_name_seeds_the_walk_and_the_asked_kind_answers(c: Components) -> None:
    leg = rank(c.graph, "assessments in Lev's projects", _kinds(c), visibility=FULL)
    answers = _refs(leg.answers)
    assert len(answers) == 1
    assert answers[0].startswith("assessment/")
    assert run(c.entity_router.read(ref=answers[0])).title == "Reconciliation takes two days"
    assert "project/2" not in _refs(leg.ranked)  # not tied to Lev


def test_a_question_that_names_no_entity_has_no_graph_leg(c: Components) -> None:
    leg = rank(c.graph, "what did we decide about caching", _kinds(c), visibility=FULL)
    assert leg.ranked == []
    assert leg.answers == []


def test_without_a_kind_word_the_leg_ranks_but_names_no_answers(c: Components) -> None:
    leg = rank(c.graph, "what is going on with Contoso", _kinds(c), visibility=FULL)
    assert "project/1" in _refs(leg.ranked)
    assert leg.answers == []
