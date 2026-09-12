"""The L0 type menu is routing information only (lean-l0-ontology).

The `intro` char ceiling stood in for a ~400-token target and had been raised three
times, because 75% of the manifest was the type menu: `ontology` (3675) plus
`where_to_look` (1036) of 6291 chars, both enumerating the same 18 names.

Two fixes, one principle — the L0 menu answers *which kind, and where does it live*:

* a type's location rides on its own line instead of a parallel array keyed by name;
* `shape` / `required_relations` / `composition` are write-time structure, so they move
  to L1 beside the verb that already owns write-time detail (`ontology.describe`).

The budget assertions live here too, including the share one: a bare total records only
that the budget broke, while the share attributes what broke it — which is precisely
what three successive raises failed to do.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.entity import EntityRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path

# MEASURED, not estimated. 6291 -> 4686 on an empty vault, 5125 on the loaded one this
# test builds. The pre-implementation estimate was ~4376; it missed that pydantic
# serializes an unset optional as an explicit `null`, so `"structure":null` costs ~306
# chars across 18 types. That is the honest price of tiering inside one model, and it is
# still a 1600-char drop.
#
# 5500 is a ceiling coming DOWN from 6800 after three raises (design D3) — not a number
# nudged up to fit. The share assertion below is the one that does the real work: it
# attributes a future regression instead of absorbing it.
_CEILING = 5500
_MENU_SHARE = 0.65


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    return meta, entity


def _run(coro):
    return asyncio.run(coro)


# --- the lean type line -------------------------------------------------------


def test_l0_type_line_is_name_trigger_and_location(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"]))
    assert out.ontology
    for line in out.ontology:
        assert line.name
        assert line.when_to_use, f"{line.name} lost its routing trigger"
        assert line.location, f"{line.name} lost its location"


def test_l0_omits_write_time_structure(tmp_path: Path) -> None:
    """Choosing a kind needs the trigger; shaping it needs the structure, later."""
    meta, _e = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"]))
    for line in out.ontology or []:
        assert line.structure is None


def test_l1_is_a_strict_superset(tmp_path: Path) -> None:
    """Nothing leaves the manifest — it moves across a tier line (design D4)."""
    meta, _e = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology"], detail=True))
    assert out.ontology
    for line in out.ontology:
        assert line.structure is not None
        assert line.structure.shape in ("leaf", "container")
        assert line.structure.required_relations is not None
        assert line.structure.composition is not None
        assert line.location  # and it keeps the new field too


def test_location_on_the_type_line_matches_where_to_look(tmp_path: Path) -> None:
    """The merge must not drift from the section it replaces."""
    meta, _e = _setup(tmp_path)
    out = _run(meta.intro(sections=["ontology", "where_to_look"], detail=True))
    assert out.ontology and out.where_to_look
    by_type = {w.type: w.location for w in out.where_to_look}
    assert {line.name: line.location for line in out.ontology} == by_type


# --- the default manifest -----------------------------------------------------


def test_where_to_look_leaves_the_default_manifest(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    assert _run(meta.intro()).where_to_look is None


def test_where_to_look_is_still_returned_when_asked_for(tmp_path: Path) -> None:
    """Explicit beats default: nothing that depends on the section loses it."""
    meta, _e = _setup(tmp_path)
    assert _run(meta.intro(sections=["where_to_look"])).where_to_look is not None
    assert _run(meta.intro(detail=True)).where_to_look is not None


# --- the budget ---------------------------------------------------------------


def _loaded_intro(tmp_path: Path):
    meta, entity = _setup(tmp_path)
    for i in range(20):
        _run(entity.create(type_="project", id_=str(i + 1), slug=f"p{i}", frontmatter={"title": f"Project number {i}"}))
    return _run(meta.intro())


def test_l0_manifest_fits_the_budget(tmp_path: Path) -> None:
    size = len(_loaded_intro(tmp_path).model_dump_json())
    assert size < _CEILING, f"L0 manifest too large: {size} chars"


def test_the_type_menu_is_not_most_of_the_manifest(tmp_path: Path) -> None:
    """The assertion that ATTRIBUTES a regression rather than absorbing it.

    Three ceiling raises in three changes each recorded that the budget broke and
    none of them recorded that the type menu was 75% of it. If this fails, the menu
    grew — and the fix is a menu that pages or scopes to the kinds a vault uses, not
    a fourth raise.
    """
    out = _loaded_intro(tmp_path)
    total = len(out.model_dump_json())
    menu = len(json.dumps([json.loads(t.model_dump_json(exclude_none=True)) for t in out.ontology or []], separators=(",", ":")))
    assert menu / total < _MENU_SHARE, f"type menu is {menu / total:.0%} of the manifest ({menu}/{total})"
