"""`intro` orients from the graph, not from whatever a file happens to hold (06-orientation)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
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
            title="Sable Northwind",
            fields={"tags": ["self"], "aliases": ["Sable"]},
            body=f"# Sable\n\n## Restricted\n\n{_SECRET}.\n",
        )
    )
    return made.ref


def _robin_at_acme(entity: EntityRouter) -> None:
    run(entity.create(type_="company", id_="12", title="Acme"))
    run(entity.create(type_="person", id_="5", title="Robin", fields={"employment": [{"company": "[[company/12]]", "role": "Engineer"}]}))


# --- user --------------------------------------------------------------------------


def test_user_from_the_profile_kernel(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    run(entity.create(type_="profile", id_="me", title="Robin Vale", fields={"aliases": ["Robin"]}, body="Who I am: an architect.\n"))
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL)
    assert user.status == "ok"
    assert user.ref == "profile/me"
    assert user.name == "Robin Vale"
    assert user.aliases == ["Robin"]
    assert "architect" in (user.text or "")
    assert user.fix is None


def test_user_falls_back_to_the_self_tagged_person_by_ref_and_title_only(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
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


def test_user_missing_says_so_and_names_the_fix(tmp_path: Path) -> None:
    v, _ = _setup(tmp_path)
    user = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL)
    assert user.status == "missing"
    assert user.person is None
    assert user.fix is not None
    assert 'create(type="profile", id="me"' in user.fix


def test_user_section_leaves_absent_values_out_and_names_no_file(tmp_path: Path) -> None:
    """Absent values are left out, not sent as null; the section carries no file name."""
    v, _ = _setup(tmp_path)
    wire = discovery.user_section(v.layout, v.ontology.schemas, v.graph, visibility=FULL).model_dump(mode="json")
    assert set(wire) == {"status", "fix"}
    assert ".md" not in str(wire)


# --- map ---------------------------------------------------------------------------


def test_map_recent_follows_domain_time_not_the_updated_stamp(tmp_path: Path) -> None:
    """`recent` is ordered by `when`, which a migration or reindex does not move."""
    v, entity = _setup(tmp_path)
    arrivals = {"a": "2026-03-01T09:00:00Z", "b": "2026-09-01T09:00:00Z", "c": "2026-06-01T09:00:00Z"}
    refs = {}
    for name, arrived in arrivals.items():
        refs[name] = run(entity.create(type_="capture", title=f"Note {name}", fields={"arrived_at": arrived})).ref
    # The server's `updated` stamp says the opposite order; the map must not follow it.
    for name, stamp in {"a": "2026-12-01T00:00:00Z", "b": "2026-01-01T00:00:00Z", "c": "2026-02-01T00:00:00Z"}.items():
        v.graph.set_prop(f"kay://entity/{refs[name]}", "updated", stamp)
    rows = {k.kind: k for k in discovery.map_section(v.ontology, v.graph, detail=True, visibility=FULL).kinds}
    assert [r.ref for r in rows["capture"].recent] == [refs["b"], refs["c"], refs["a"]]
    assert all(r.when for r in rows["capture"].recent)


def test_map_lists_no_inline_kind(tmp_path: Path) -> None:
    """An inline item (`employment` on a person) is never a kind of its own on the map."""
    v, entity = _setup(tmp_path)
    _robin_at_acme(entity)
    assert any(n.derived_from is not None for n in v.graph.all_nodes(visibility=FULL)), "the fixture must make an inline item node"
    kinds = {k.kind: k.count for k in discovery.map_section(v.ontology, v.graph, visibility=FULL).kinds}
    assert kinds == {"company": 1, "person": 1}


def test_map_caps_kinds_and_recent_at_l0_and_lists_all_at_l1(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    for i in range(6):
        run(entity.create(type_="capture", title=f"Capture {i}", fields={"arrived_at": f"2026-07-0{i + 1}T09:00:00Z"}))
    project = run(entity.create(type_="project", title="Zephyr rollout")).ref
    run(entity.create(type_="decision", title="Ship Zephyr in May", parent=project))
    for kind in ("company", "person", "source", "research"):
        run(entity.create(type_=kind, title=f"One {kind}"))
    l0 = discovery.map_section(v.ontology, v.graph, visibility=FULL)
    l1 = discovery.map_section(v.ontology, v.graph, detail=True, visibility=FULL)
    assert len(l0.kinds) == discovery.MAP_KINDS_L0
    assert len(l1.kinds) > len(l0.kinds)
    assert l0.kinds[0].kind == "capture"
    assert len(l0.kinds[0].recent) == 2
    assert len(l1.kinds[0].recent) == 5
    # most entities first, ties by name
    keys = [(-k.count, k.kind) for k in l1.kinds]
    assert keys == sorted(keys)


# --- the menu joined to the counts ---------------------------------------------------


def test_menu_rows_carry_counts_and_zero_kinds_are_listed_as_empty(tmp_path: Path) -> None:
    v, entity = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P"))
    _robin_at_acme(entity)
    menu = discovery.catalogue_section(v.ontology, v.graph, visibility=FULL)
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
    assert counted == len(v.graph.all_nodes(visibility=FULL))
