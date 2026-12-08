"""The fixture plan and the answer key, checked against each other (fast, in the gate; no CLI is run)."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest

from evals.filing.fixture import TARGET, build_plan, entity_count, kinds_in, seed_vault
from evals.filing.runs import HERE, load_key
from tests._helpers import as_list

if TYPE_CHECKING:
    from evals.filing.fixture.data import Item

_KINDS = {
    "ask",
    "assessment",
    "conversation",
    "decision",
    "doc",
    "experiment",
    "inbox",
    "journal",
    "list",
    "list_item",
    "observation",
    "option",
    "org",
    "person",
    "profile",
    "project",
    "question",
    "research",
    "source",
}


@pytest.fixture(scope="module")
def plan() -> list[list[Item]]:
    return build_plan(7)


def test_the_vault_is_a_real_size_and_holds_all_nineteen_kinds(plan: list[list[Item]]) -> None:
    assert 300 <= entity_count(plan) <= 500
    assert kinds_in(plan) == _KINDS


def test_same_seed_same_plan_and_another_seed_another(plan: list[list[Item]]) -> None:
    assert json.dumps(build_plan(7), sort_keys=True) == json.dumps(plan, sort_keys=True)
    assert json.dumps(build_plan(8), sort_keys=True) != json.dumps(plan, sort_keys=True)


def test_the_newest_entities_belong_to_the_decoy_project_not_the_target(plan: list[list[Item]]) -> None:
    last = plan[-1]
    assert last
    assert {i["parent"] for i in last} == {"project/acme-phantom-listings-mvp"}
    assert any(i["id"] == TARGET for b in plan for i in b if i["type"] == "project")


def test_decoy_projects_and_look_alike_people_exist(plan: list[list[Item]]) -> None:
    flat = [i for b in plan for i in b]
    projects = {i["title"] for i in flat if i["type"] == "project"}
    assert len(projects) >= 5
    assert {"Acme Phantom Listings PoC", "Acme Phantom Listings MVP", "Contoso Ghost Listings PoC"} <= projects
    people = [i for i in flat if i["type"] == "person"]
    firsts = [p["title"].split()[0] for p in people]
    assert max(firsts.count(f) for f in set(firsts)) >= 3  # shared first names
    aliases = [str(a) for p in people for a in as_list(p["fields"].get("aliases", []))]
    assert any(re.search("[А-Яа-я]", a) for a in aliases)  # a Cyrillic spelling


def test_every_link_in_the_plan_names_something_planned(plan: list[list[Item]]) -> None:
    flat = [i for b in plan for i in b]
    ids = {f"{i['type']}/{i['id']}" for i in flat if "id" in i}
    ids |= {f"person/{i['id']}" for i in flat if i["type"] == "person"}
    # Number-id kinds (decision, question, ...) get their ids on create; nothing in the plan links to one.
    for item in flat:
        for ref in [item.get("parent", ""), *json.dumps(item.get("fields", {})).replace('"', " ").split()]:
            if re.fullmatch(r"(person|org|project|conversation)/[\w-]+", ref):
                assert ref in ids, (item["title"], ref)


def test_the_answer_key_names_only_what_the_vault_holds(plan: list[list[Item]]) -> None:
    key = load_key()
    flat = [i for b in plan for i in b]
    people = {i["id"] for i in flat if i["type"] == "person"}
    projects = {f"project/{i['id']}" for i in flat if i["type"] == "project"}
    assert key["parent"] in projects
    assert set(key["decoys"]) <= projects
    conversations = {f"conversation/{i['id']}" for i in flat if i["type"] == "conversation"}
    for name, task in key["tasks"].items():
        assert (HERE / "material" / task["material"]).read_text().strip(), name
        assert task["conversation"] not in conversations  # the seeded call is made at prepare, not by the plan
        assert set(task["seed"]["people"] if task.get("seed") else []) <= people
        assert set(task["speakers"].values()) <= people
        for unit in task["units"]:
            assert set(unit["kinds"]) <= _KINDS, (name, unit["id"])
            assert set(unit.get("tolerated", [])) <= _KINDS
            assert set(unit.get("attributed_to", [])) <= people, (name, unit["id"])
            assert unit["match"], unit["id"]
            [re.compile(p, re.IGNORECASE) for p in unit["match"]]


def test_seeding_stops_loudly_on_a_refused_item() -> None:
    answers = iter(['{"results":[{"ref":"org/a","version":"x"}]}', '{"results":[{"code":"not_found","message":"project/nope"}]}'])

    class Done:
        def __init__(self) -> None:
            self.returncode, self.stdout, self.stderr = 0, next(answers), ""

    plan: list[list[Item]] = [[{"type": "org", "title": "A"}], [{"type": "observation", "title": "B"}]]
    with pytest.raises(RuntimeError, match=r"batch 2/2.*not_found"):
        seed_vault(["a2kay"], plan, run=lambda *_a, **_k: Done())
