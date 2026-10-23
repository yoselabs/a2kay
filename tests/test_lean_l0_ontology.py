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
from a2kay.wire.models import IntroResult, TypeLine
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter

# MEASURED, not estimated, on the fixture `_loaded_intro` builds: 19 kinds, 6 projects, an owner profile of ~250
# chars and a vault `## global` of ~350. The first intro was 6,484 there (a2kay-6x01.23): counts, recents, routes,
# the admission ladder, scopes, stats and a stock copilot paragraph beside the kinds. ADR 0068 cut it to the owner,
# the kinds by group (names only), a find-first line, the kernel brief and a pointer. The ceiling is that size plus a
# small margin (1,974 measured; about 1,300 of it is the engine's, the rest the owner's own profile and global);
# the next growth must be paid for, not raised for. A rule that is only a kind's own rides in
# `intro(kind=...)`; a vault's size must never move this number. The one raise (ADR 0071): the line saying that
# create, update, delete take items and find takes queries, 2,101 measured, no slack.
_CEILING = 2102
_MENU_SHARE = 0.4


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

#: What an owner's first screen holds besides the engine's own text: a profile of ~250 chars and a vault `## global` of ~350.
_PROFILE = (
    "Robin Vale runs a small harbour consultancy: tide tables, berth plans, dredging work. Prefers short notes with the berth named first. "
    * 2
)
_VAULT_GLOBAL = "Harbour notes name the berth first. A tide table is measured, never estimated. Quote the surveyor, not the summary. " * 3


def _loaded(tmp_path: Path) -> tuple[IntroResult, list[str]]:
    """The first intro of a realistic vault: 19 kinds, 6 projects (a recents list would show 2 of them), an owner profile and global."""
    meta, entity = _setup(tmp_path)
    layout, ontology = meta._layout, meta._ontology
    (layout.ontology_dir / "note.yml").unlink()  # the test-only kind: the vault is the 19 the product ships
    ontology.load()
    assert len(ontology.schemas) == 19
    for i in range(6):
        run(entity.create(type_="project", id_=str(i + 1), title=f"Project {i}", body="Notes.\n"))
    run(entity.create(type_="profile", id_="me", title="Robin Vale", body=_PROFILE[:250] + "\n", fields={"aliases": ["rv"]}))
    layout.constitution_path.write_text("## global\n\n" + _VAULT_GLOBAL[:350].rstrip() + "\n", encoding="utf-8")
    return run(meta.intro()), sorted(ontology.schemas)


def _loaded_intro(tmp_path: Path) -> IntroResult:
    return _loaded(tmp_path)[0]


def test_l0_manifest_fits_the_budget(tmp_path: Path) -> None:
    size = len(_loaded_intro(tmp_path).model_dump_json())
    assert size < _CEILING, f"L0 manifest too large: {size} chars"


def test_l0_carries_no_count_recent_stat_scope_or_engine_rule(tmp_path: Path) -> None:
    """What the evidence says no agent used: nothing in L0 grows with the vault (ADR 0068)."""
    wire = json.loads(_loaded_intro(tmp_path).model_dump_json())
    assert set(wire) <= {"user", "groups", "find_first", "constitution", "next", "copilot", "skills", "asks"}
    for gone in ("map", "ontology", "empty", "stats"):
        assert gone not in wire
    assert set(wire.get("constitution", {})) <= {"plugin_rules", "vault_rules"}
    text = json.dumps(wire)
    for word in ('"count"', '"recent"', '"stats"', '"scopes"', '"engine_rules"', '"empty"', "Project 0", "admission ladder"):
        assert word not in text, word


def test_the_kind_groups_are_not_most_of_the_manifest(tmp_path: Path) -> None:
    """The assertion that ATTRIBUTES a regression: the kinds block is names only, and stays under 40% of the ceiling."""
    out = _loaded_intro(tmp_path)
    groups = len(json.dumps([json.loads(g.model_dump_json()) for g in out.groups or []], separators=(",", ":")))
    budget = _MENU_SHARE * _CEILING
    assert groups < budget, f"kind groups are {groups} chars, over their {budget:.0f} share of the {_CEILING} ceiling"


def test_every_kind_is_named_once_in_its_group(tmp_path: Path) -> None:
    """No kind is hidden from L0: a kind with no group falls in `other`; an inline kind is not a kind to file."""
    out, kinds = _loaded(tmp_path)
    named = [name for g in out.groups or [] for name in g.kinds.split()]
    assert sorted(named) == kinds
    assert [g.group for g in out.groups or []] == ["record", "reasoning", "work", "people", "system"]  # the product's kinds all declare one
    assert len(named) == len(set(named))


def test_the_first_intro_counts_open_asks_without_a_shown_zero(tmp_path: Path) -> None:
    """L0 lists no ask, so `shown: 0` is noise: the pending count alone prompts (ADR 0068, a2kay-wl94.30)."""
    meta, entity = _setup(tmp_path)
    assert "asks" not in json.loads(run(meta.intro()).model_dump_json())
    run(entity.create(type_="ask", title="Does document 1 back the assessment?", fields={"asked_by": "test"}))
    assert json.loads(run(meta.intro()).model_dump_json())["asks"] == {"total": 1}
    listed = json.loads(run(meta.intro(sections=["asks"], detail=True)).model_dump_json())["asks"]
    assert listed["shown"] == 1
    assert listed["total"] == 1
