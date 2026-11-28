"""Homes for the facts K was navigated by (content-homes).

The migration parked attendees, verdicts and tags in `extra`, where nothing is an edge
or a property. These pin the declared homes, and that only the store stamps `created`.
"""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.services.entity_store_memory import MemoryEntityStore
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _k(tmp_path: Path, plugin: str = "numbered") -> Components:
    return init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg", plugin=plugin)


def _targets(c: Components, ref: str, edge_type: str) -> list[str | None]:
    return [e.target_uri for e in c.graph.outgoing(f"kay://entity/{ref}") if e.edge_type == edge_type]


@pytest.mark.parametrize("plugin", ["kernel", "numbered"])
def test_call_attendees_are_typed_edges(tmp_path: Path, plugin: str) -> None:
    c = _k(tmp_path, plugin)
    person = run(c.entity_router.create(type_="person", title="Robin Vale"))
    project = run(c.entity_router.create(type_="project", title="Acme rollout", body="Notes.\n"))
    call = run(
        c.entity_router.create(
            type_="conversation",
            id_="2026-08-20_16-30-33Z",
            title="Intro call",
            fields={
                "participants": ["Speaker 1", "Robin"],
                "people": [f"[[{person.ref}|Robin Vale]]"],
                "projects": [f"[[{project.ref}|Acme rollout]]"],
            },
            body="[00:00] hello\n",
        )
    )

    assert _targets(c, call.ref, "people") == [f"kay://entity/{person.ref}"]
    assert _targets(c, call.ref, "projects") == [f"kay://entity/{project.ref}"]
    assert _targets(c, call.ref, "participants") == []
    assert f"kay://entity/{call.ref}" in {e.source_uri for e in c.graph.backlinks(f"kay://entity/{person.ref}")}


def test_call_orgs_link_to_an_org(tmp_path: Path) -> None:
    c = _k(tmp_path)
    org = run(c.entity_router.create(type_="org", title="Fabrikam"))
    call = run(
        c.entity_router.create(
            type_="conversation",
            id_="2026-08-21_10-00-00Z",
            title="Vendor call",
            fields={"companies": [f"[[{org.ref}|Fabrikam]]"]},
            body="x\n",
        )
    )
    assert _targets(c, call.ref, "companies") == [f"kay://entity/{org.ref}"]


@pytest.mark.parametrize("plugin", ["kernel", "numbered"])
def test_a_research_has_no_verdict_and_a_project_keeps_its_tags(tmp_path: Path, plugin: str) -> None:
    c = _k(tmp_path, plugin)
    project = run(c.entity_router.create(type_="project", title="Zephyr pilot", fields={"tags": ["pilot"]}, body="Notes.\n"))
    assert run(c.entity_router.read(ref=project.ref)).fields["tags"] == ["pilot"]
    with pytest.raises(A2KayError, match="undeclared_field"):
        run(c.entity_router.create(type_="research", title="Harness survey", fields={"verdict": "Use the small one."}, body="Notes.\n"))


@pytest.mark.parametrize("plugin", ["kernel", "numbered"])
def test_an_ongoing_open_research_filters_as_open(tmp_path: Path, plugin: str) -> None:
    c = _k(tmp_path, plugin)
    research = run(
        c.entity_router.create(type_="research", title="AI factories", fields={"horizon": "ongoing", "status": "open"}, body="Notes.\n")
    )
    run(c.entity_router.create(type_="research", title="Harness survey", fields={"status": "concluded"}, body="Notes.\n"))

    page = run(c.graph_router.query(type_="research", where={"status": "@open"}))

    assert [row.ref for row in page.items] == [research.ref]


def test_a_research_lists_its_assessments_with_status_in_one_call(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    research = run(c.entity_router.create(type_="research", title="Harness survey", body="Notes.\n"))
    run(
        c.entity_router.create(
            type_="assessment",
            parent=research.ref,
            title="Small harnesses ship faster",
            fields={"source_lost": "fixture", "status": "open"},
            body="Notes.\n",
        )
    )
    run(
        c.entity_router.create(
            type_="assessment",
            parent=research.ref,
            title="Agents need lint",
            fields={"source_lost": "fixture", "status": "supported"},
            body="Notes.\n",
        )
    )

    page = run(c.graph_router.query(parent=research.ref, type_="assessment"))

    assert sorted((row.title, row.summary) for row in page.items) == [
        ("Agents need lint", "status=supported"),
        ("Small harnesses ship faster", None),  # open is the kind's default: left out
    ]


def test_bundled_kinds_keep_their_domain_time(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    expected = {
        "conversation": ["started_at"],
        "inbox": ["arrived_at"],
        "decision": ["date"],
        "journal": ["date"],
        "observation": ["date"],
        "list_item": ["date"],
        "source": ["date", "fetched"],
    }
    assert {kind: list(c.ontology.schemas[kind].time_fields) for kind in expected} == expected


# --- created ------------------------------------------------------------------


def test_no_caller_can_set_created(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    assert "created" not in inspect.signature(c.entity_router.create).parameters
    assert "created" not in inspect.signature(c.entity_store.create).parameters
    assert not any(hasattr(store, "restamp") for store in (c.entity_store, MemoryEntityStore))
    created = run(c.entity_router.create(type_="project", title="Acme rollout", body="Notes.\n"))
    with pytest.raises(A2KayError) as exc:
        run(c.entity_router.update(ref=created.ref, version=created.version, fields={"created": "2026-03-14T00:00:00Z"}))
    assert exc.value.code == "server_owned_key"
