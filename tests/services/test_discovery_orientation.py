"""`intro` orients from the graph, not from whatever a file happens to hold (06-orientation)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services import discovery
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _setup(tmp_path: Path) -> tuple[Vault, EntityRouter]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    return v, entity


_SECRET = "Passport X0000000"


def _self_person(entity: EntityRouter) -> str:
    made = run(
        entity.create(
            type_="person",
            id_="17",
            slug="sable-northwind",
            frontmatter={"title": "Sable Northwind", "tags": ["self"], "aliases": ["Sable"]},
            body=f"# Sable\n\n## Restricted\n\n{_SECRET}.\n",
        )
    )
    return made.uri


# --- user --------------------------------------------------------------------------


def test_user_from_the_profile_kernel(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    run(
        entity.create(
            type_="profile", id_="me", frontmatter={"title": "Robin Vale", "aliases": ["Robin"]}, body="Who I am: an architect.\n"
        )
    )
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph)
    assert user.status == "ok"
    assert user.ref == "profile/me"
    assert user.name == "Robin Vale"
    assert user.aliases == ["Robin"]
    assert "architect" in (user.text or "")
    assert user.fix is None


def test_user_falls_back_to_the_self_tagged_person_by_ref_and_title_only(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    _self_person(entity)
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph)
    assert user.status == "fallback"
    assert user.person is not None
    assert user.person.ref == "person/17"
    assert user.person.title == "Sable Northwind"
    assert user.text is None
    assert user.aliases is None  # nothing of the person but its ref and title
    assert _SECRET not in user.model_dump_json()
    assert user.fix is not None
    assert "entity_create" in user.fix


def test_user_missing_says_so_and_names_the_fix(tmp_path: Path) -> None:
    v, _ = _setup(tmp_path)
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph)
    assert user.status == "missing"
    assert user.person is None
    assert user.fix is not None
    assert 'entity_create(type="profile", id="me"' in user.fix


# --- memory.recent -----------------------------------------------------------------


def test_recent_orders_by_the_graphs_updated_not_file_mtime(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    for n in (1, 2, 3):
        run(entity.create(type_="project", id_=str(n), slug=f"p{n}", frontmatter={"title": f"P{n}"}))
    stamps = {"1": "2026-03-01T00:00:00Z", "2": "2026-09-01T00:00:00Z", "3": "2026-06-01T00:00:00Z"}
    for n, stamp in stamps.items():
        v.graph.set_prop(f"kay://entity/project/{n}", "updated", stamp)
    memory = discovery.memory_section(v.layout, v.graph, max_entities=3)
    assert [r.id for r in memory.recent] == ["2", "3", "1"]
    assert memory.recent[0].updated == "2026-09-01T00:00:00Z"


def test_recent_skips_derived_inline_nodes(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    run(entity.create(type_="company", id_="12", slug="acme", frontmatter={"title": "Acme"}))
    run(
        entity.create(
            type_="person",
            id_="5",
            slug="robin",
            frontmatter={"title": "Robin", "employment": [{"company": "[[company/12]]", "role": "Engineer"}]},
        )
    )
    derived = [n for n in v.graph.all_nodes() if n.derived_from is not None]
    assert derived, "the fixture must make an inline item node"
    memory = discovery.memory_section(v.layout, v.graph, max_entities=50)
    assert {r.type for r in memory.recent} == {"company", "person"}
    assert memory.recent_total == len(v.graph.all_nodes()) - len(derived)


# --- the menu joined to the counts ---------------------------------------------------


def test_menu_rows_carry_counts_and_zero_kinds_are_listed_as_empty(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    run(entity.create(type_="company", id_="12", slug="acme", frontmatter={"title": "Acme"}))
    run(
        entity.create(
            type_="person",
            id_="5",
            slug="robin",
            frontmatter={"title": "Robin", "employment": [{"company": "[[company/12]]", "role": "Engineer"}]},
        )
    )
    menu = discovery.catalogue_section(v.ontology, v.graph)
    rows = {line.name: line for line in menu.ontology}
    assert rows["project"].count == 1
    assert rows["person"].count == 1
    assert "employment" not in rows  # an inline kind is not a top-level row
    assert rows["person"].items is not None
    assert [(i.field, i.kind, i.count) for i in rows["person"].items] == [("employment", "employment", 1)]
    assert "profile" in menu.empty
    assert "project" not in menu.empty
    # every registered file kind is a row (routing on a fresh vault needs them), and
    # every node is counted exactly once, on its row or under its owner
    assert set(rows) == set(v.ontology.schemas)
    counted = sum(line.count for line in menu.ontology) + sum(i.count for line in menu.ontology for i in line.items or [])
    assert counted == len(v.graph.all_nodes())
