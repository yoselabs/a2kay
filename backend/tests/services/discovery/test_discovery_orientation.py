"""`intro` orients from the graph, not from whatever a file happens to hold (06-orientation)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.services.discovery import sections as discovery
from tests._helpers import run

if TYPE_CHECKING:
    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


_SECRET = "Passport X0000000"


def _self_person(entity: EntityRouter) -> str:
    made = run(
        entity.create(
            type_="person",
            id_="17",
            title="Sable Northwind",
            fields={"tags": ["self"], "aliases": ["Sable"]},
            body=f"# Sable\n\n## Restricted\n\n{_SECRET}.\n",
        )
    )
    return made.ref


def _robin_at_acme(entity: EntityRouter) -> None:
    run(entity.create(type_="org", id_="12", title="Acme"))
    run(entity.create(type_="person", id_="5", title="Robin", fields={"employment": [{"company": "[[org/12]]", "role": "Engineer"}]}))


# --- user --------------------------------------------------------------------------


def test_user_from_the_profile_kernel(vault: Vault) -> None:
    v, entity = vault, vault.entity_router()
    run(entity.create(type_="profile", id_="me", title="Robin Vale", fields={"aliases": ["Robin"]}, body="Who I am: an architect.\n"))
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL)
    assert user.status == "ok"
    assert user.ref == "profile/me"
    assert user.name == "Robin Vale"
    assert user.aliases == ["Robin"]
    assert "architect" in (user.text or "")
    assert user.fix is None


def test_user_falls_back_to_the_self_tagged_person_by_ref_and_title_only(vault: Vault) -> None:
    v, entity = vault, vault.entity_router()
    _self_person(entity)
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL)
    assert user.status == "fallback"
    assert user.person is not None
    assert user.person.ref == "person/17"
    assert user.person.title == "Sable Northwind"
    assert user.text is None
    assert user.aliases is None  # nothing of the person but its ref and title
    assert _SECRET not in user.model_dump_json()
    assert user.fix is not None
    assert "create(" in user.fix


def test_user_missing_says_so_and_names_the_fix(vault: Vault) -> None:
    v = vault
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL)
    assert user.status == "missing"
    assert user.person is None
    assert user.fix is not None
    assert 'create(type="profile", id="me"' in user.fix


def test_user_section_leaves_absent_values_out_and_names_no_file(vault: Vault) -> None:
    """Absent values are left out, not sent as null; the section carries no file name."""
    v = vault
    wire = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL).model_dump(mode="json")
    assert set(wire) == {"status", "fix"}
    assert ".md" not in str(wire)


# --- the menu joined to the counts ---------------------------------------------------


def test_menu_rows_carry_counts_and_inline_items_under_their_owner(vault: Vault) -> None:
    v, entity = vault, vault.entity_router()
    run(entity.create(type_="project", id_="1", title="P", body="Notes.\n"))
    _robin_at_acme(entity)
    assert any(n.derived_from is not None for n in v.graph.all_nodes(visibility=FULL)), "the fixture must make an inline item node"
    menu = discovery.catalogue_section(v.ontology, v.graph, visibility=FULL)
    rows = {line.name: line for line in menu}
    assert rows["project"].count == 1
    assert rows["person"].count == 1
    assert rows["profile"].count == 0
    assert "employment" not in rows  # an inline kind is not a top-level row
    assert rows["person"].items is not None
    assert [(i.field, i.kind, i.count) for i in rows["person"].items] == [("employment", "employment", 1)]
    # every registered file kind is a row (routing on a fresh vault needs them), and
    # every node is counted exactly once, on its row or under its owner
    assert set(rows) == set(v.ontology.schemas)
    counted = sum(line.count for line in menu) + sum(i.count for line in menu for i in line.items or [])
    assert counted == len(v.graph.all_nodes(visibility=FULL))
