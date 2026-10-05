"""Homes for the facts K was navigated by (content-homes).

The migration parked attendees, verdicts and tags in `extra`, where nothing is an edge
or a property. These pin the declared homes, and the store's migration-only restamp.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_store_memory import MemoryEntityStore
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.services.entity_store import EntityStore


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


# --- restamp ------------------------------------------------------------------


@pytest.fixture(params=["vault", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EntityStore:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    if request.param == "vault":
        root = v.layout.vault_root
        return VaultEntityStore(vault_root=root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)
    return MemoryEntityStore(ontology=v.ontology, validation=validation)


def test_restamp_moves_created_and_nothing_else(store: EntityStore) -> None:
    seeded = datetime(2026, 9, 30, 10, tzinfo=UTC)
    store.create("project", id_="7", fields={"title": "Acme rollout", "status": "open"}, body="Body.", created=seeded)
    ref = entity_ref("project", "7")
    before = store.get(ref)
    assert before.meta is not None

    store.restamp(ref, created=datetime(2026, 3, 14, tzinfo=UTC))

    after = store.get(ref)
    assert after.meta is not None
    assert after.meta.created == datetime(2026, 3, 14, tzinfo=UTC)
    assert after.meta.updated == before.meta.updated
    assert after.fields == before.fields
    assert after.body == before.body


def test_restamp_can_put_updated_back(store: EntityStore) -> None:
    store.create("project", id_="7", fields={"title": "Acme rollout"})
    ref = entity_ref("project", "7")
    earlier = datetime(2026, 4, 1, 12, tzinfo=UTC)
    store.save(ref, set={"status": "open"})

    store.restamp(ref, updated=earlier)

    meta = store.get(ref).meta
    assert meta is not None
    assert meta.updated == earlier


def test_no_router_and_no_tool_offers_a_restamp(tmp_path: Path) -> None:
    c = _k(tmp_path, "kernel")
    for router in c.routers:
        assert not any("restamp" in name for name in dir(router)), type(router).__name__
    created = run(c.entity_router.create(type_="project", title="Acme rollout"))
    with pytest.raises(A2KayError) as exc:
        run(c.entity_router.update(ref=created.ref, version=created.version, fields={"created": "2026-03-14T00:00:00Z"}))
    assert exc.value.code == "server_owned_key"
