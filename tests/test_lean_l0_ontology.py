"""The L0 type menu is routing information only (lean-l0-ontology).

The `intro` char ceiling stood in for a ~400-token target and had been raised three
times, because 75% of the manifest was the type menu: `ontology` (3675) plus
`where_to_look` (1036) of 6291 chars, both enumerating the same 18 names.

The principle: the L0 menu answers *which kind*. `shape` / `composition` are
write-time structure, so they are L1; one kind's fields are `intro(kind=…)`. Where a
kind's files live left the manifest altogether (mcp-wire-v2): no `where_to_look`, no
location on a type line.

The budget assertions live here too, including the share one: a bare total records only
that the budget broke, while the share attributes what broke it — which is precisely
what three successive raises failed to do.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.write_scope import WriteScope
from a2kay.routers.meta import MetaRouter
from a2kay.wire.models import TypeLine
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter

# MEASURED, not estimated. 6291 -> 4686 on an empty vault, 5125 on the loaded one this
# test builds. The pre-implementation estimate was ~4376; it missed that pydantic
# serializes an unset optional as an explicit `null`, so `"structure":null` costs ~306
# chars across 18 types. That is the honest price of tiering inside one model, and it is
# still a 1600-char drop.
#
# 5500 is a ceiling coming DOWN from 6800 after three raises (design D3) — not a number
# nudged up to fit. The share assertion below is the one that does the real work: it
# attributes a future regression instead of absorbing it.
#
# mcp-wire-v2 (`map` paid for by removing `memory`, `where_to_look`, `stats.per_type`
# and locations) measured 4167 on the loaded vault: the ceiling holds unchanged.
#
# Raised once, on purpose, for ADR 0052: the engine rules now state every write rule a write
# refuses, with the counter-example a model needs (the one-line "a label names its target" was
# read as free text by a whole filing job). 5,876 measured on the loaded vault; the menu's share
# below is untouched, and the next growth must be paid for, not raised for.
#
# ADR 0055 paid for its own: the `## global` sentence on what a person said and three rule scopes
# (`doc_type, source_type`, `absorbed_into`, `nature`) were bought by a shorter observation trigger and
# one-sentence global rule; 5,978 measured on the loaded vault.
_CEILING = 6000
_MENU_SHARE = 0.65


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    entity = v.entity_router()
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope())
    return meta, entity


# --- the lean type line -------------------------------------------------------


def test_l0_type_line_is_name_trigger_and_count(tmp_path: Path) -> None:
    """The menu routes by kind; where a kind's files live is not an agent's concern (mcp-wire-v2)."""
    meta, _e = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"]))
    assert out.ontology
    assert "location" not in TypeLine.model_fields
    for line in out.ontology:
        assert line.name
        assert line.when_to_use, f"{line.name} lost its routing trigger"
        assert "location" not in line.model_dump(mode="json")


def test_l0_omits_write_time_structure(tmp_path: Path) -> None:
    """Choosing a kind needs the trigger; shaping it needs the structure, later."""
    meta, _e = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"]))
    for line in out.ontology or []:
        assert line.structure is None


def test_l1_is_a_strict_superset(tmp_path: Path) -> None:
    """Nothing leaves the manifest — it moves across a tier line (design D4)."""
    meta, _e = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"], detail=True))
    assert out.ontology
    for line in out.ontology:
        assert line.structure is not None
        assert line.structure.shape in ("leaf", "container")
        assert line.structure.composition is not None


# --- the default manifest -----------------------------------------------------


def test_where_to_look_is_gone_from_every_tier(tmp_path: Path) -> None:
    """mcp-wire-v2 removed the section: it is in no manifest, and asking for it is refused."""
    meta, _e = _setup(tmp_path)
    for out in (run(meta.intro()), run(meta.intro(detail=True))):
        assert "where_to_look" not in out.model_dump(mode="json")
    with pytest.raises(InvalidArgumentError):
        run(meta.intro(sections=["where_to_look"]))


# --- the budget ---------------------------------------------------------------


def _loaded_intro(tmp_path: Path):
    meta, entity = _setup(tmp_path)
    # Short titles: `recent` lists two of the twenty, whichever shares the newest second, so the
    # manifest's size varies by a few chars between runs and long titles put it on the ceiling.
    for i in range(20):
        run(entity.create(type_="project", id_=str(i + 1), title=f"Project {i}", body="Notes.\n"))
    return run(meta.intro())


def test_l0_manifest_fits_the_budget(tmp_path: Path) -> None:
    size = len(_loaded_intro(tmp_path).model_dump_json())
    assert size < _CEILING, f"L0 manifest too large: {size} chars"


def test_the_type_menu_is_not_most_of_the_manifest(tmp_path: Path) -> None:
    """The assertion that ATTRIBUTES a regression rather than absorbing it.

    Three ceiling raises in three changes each recorded that the budget broke and
    none of them recorded that the type menu was 75% of it. If this fails, the menu
    grew — and the fix is a menu that pages or scopes to the kinds a vault uses, not
    a fourth raise.

    Measured against the ceiling, not the current total: when another section leaves
    the manifest (intro's git block did, server-owned-history), the total shrinks and a
    share of it would fail with the menu unchanged — blaming the menu for a removal.
    """
    out = _loaded_intro(tmp_path)
    menu = len(json.dumps([json.loads(t.model_dump_json(exclude_none=True)) for t in out.ontology or []], separators=(",", ":")))
    budget = _MENU_SHARE * _CEILING
    assert menu < budget, f"type menu is {menu} chars, over its {budget:.0f} share of the {_CEILING} ceiling"


def test_the_ontology_section_is_under_60_percent_of_the_default_manifest(tmp_path: Path) -> None:
    """discovery-handshake: the `ontology` section is less than 60% of the serialized L0 result.

    Measured at 2351 of 4167 chars (56%) after mcp-wire-v2 removed `memory`,
    `where_to_look`, `stats.per_type` and the per-kind locations, and added `map`.
    """
    out = _loaded_intro(tmp_path)
    total = len(out.model_dump_json())
    menu = len(json.dumps([json.loads(t.model_dump_json(exclude_none=True)) for t in out.ontology or []], separators=(",", ":")))
    assert menu < 0.6 * total, f"ontology is {menu} of {total} chars"
