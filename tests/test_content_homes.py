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


def _k(tmp_path: Path, pack: str = "k") -> Components:
    return init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg", pack=pack)


def _targets(c: Components, ref: str, edge_type: str) -> list[str | None]:
    return [e.target_uri for e in c.graph.outgoing(f"kay://entity/{ref}") if e.edge_type == edge_type]


@pytest.mark.parametrize("pack", ["kernel", "k"])
def test_call_attendees_are_typed_edges(tmp_path: Path, pack: str) -> None:
    c = _k(tmp_path, pack)
    person = run(c.entity_router.create(type_="person", title="Robin Vale"))
    project = run(c.entity_router.create(type_="project", title="Acme rollout"))
    call = run(
        c.entity_router.create(
            type_="call",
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


def test_call_companies_link_to_a_company(tmp_path: Path) -> None:
    c = _k(tmp_path)
    company = run(c.entity_router.create(type_="company", title="Fabrikam"))
    call = run(
        c.entity_router.create(
            type_="call", id_="2026-08-21_10-00-00Z", title="Vendor call", fields={"companies": [f"[[{company.ref}|Fabrikam]]"]}, body="x\n"
        )
    )
    assert _targets(c, call.ref, "companies") == [f"kay://entity/{company.ref}"]


@pytest.mark.parametrize("pack", ["kernel", "k"])
def test_research_verdict_and_tags_and_project_tags_are_fields(tmp_path: Path, pack: str) -> None:
    c = _k(tmp_path, pack)
    fields = {"verdict": "Use the small one.", "tags": ["agents"]}
    research = run(c.entity_router.create(type_="research", title="Harness survey", fields=fields))
    project = run(c.entity_router.create(type_="project", title="Zephyr pilot", fields={"tags": ["pilot"]}))

    read = run(c.entity_router.read(ref=research.ref))
    assert read.fields["verdict"] == "Use the small one."
    assert read.fields["tags"] == ["agents"]
    assert run(c.entity_router.read(ref=project.ref)).fields["tags"] == ["pilot"]
    assert c.graph.props_for(f"kay://entity/{research.ref}")["verdict"] == ["Use the small one."]


def test_bundled_kinds_keep_their_domain_time(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    expected = {
        "call": ["recorded_at"],
        "capture": ["arrived_at"],
        "decision": ["date"],
        "journal": ["date"],
        "signal": ["date"],
        "register_item": ["date"],
        "source": ["date", "fetched"],
    }
    assert {kind: list(c.ontology.schemas[kind].time_fields) for kind in expected} == expected


# --- created ------------------------------------------------------------------


def test_no_caller_can_set_created(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    assert "created" not in inspect.signature(c.entity_router.create).parameters
    assert "created" not in inspect.signature(c.entity_store.create).parameters
    assert not any(hasattr(store, "restamp") for store in (c.entity_store, MemoryEntityStore))
    created = run(c.entity_router.create(type_="project", title="Acme rollout"))
    with pytest.raises(A2KayError) as exc:
        run(c.entity_router.update(ref=created.ref, version=created.version, fields={"created": "2026-03-14T00:00:00Z"}))
    assert exc.value.code == "server_owned_key"
