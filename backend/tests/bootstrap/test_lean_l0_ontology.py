"""The L0 type menu is routing information only (lean-l0-ontology).

The `intro` char ceiling stood in for a ~400-token target and had been raised three
times, because 75% of the manifest was the type menu: `ontology` (3675) plus
`where_to_look` (1036) of 6291 chars, both enumerating the same 18 names.

The principle: the L0 menu answers *which kind*. `shape` / `composition` are
write-time structure, so they are L1; one kind's fields are `intro(kinds=[…])`. Where a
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
from a2kay.core.writes.write_scope import WriteScope
from a2kay.routers.meta import MetaRouter
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from a2kay.wire.models import IntroResult

# MEASURED, not estimated, on the fixture `_loaded_intro` builds: 20 kinds, 6 projects, an owner profile of ~250
# chars and a vault `## global` of ~350. The first intro was 6,484 there (a2kay-6x01.23): counts, recents, routes,
# the admission ladder, scopes, stats and a stock copilot paragraph beside the kinds. ADR 0068 cut it to the owner,
# the kinds by group (names only), a find-first line, the kernel brief and a pointer. The ceiling is that size plus a
# small margin (1,974 measured; about 1,300 of it is the engine's, the rest the owner's own profile and global);
# the next growth must be paid for, not raised for. A rule that is only a kind's own rides in
# `intro(kinds=[...])`; a vault's size must never move this number.
_CEILING = 2050


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    entity = v.entity_router()
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope())
    return meta, entity


def test_directory_cards_are_navigation_only(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    leaf = run(meta.intro(plugin="kernel", group="work")).catalog
    assert leaf is not None and leaf.items
    for card in leaf.items:
        assert set(card.model_dump()) <= {"name", "category", "about", "next"}
        assert card.about


def test_structural_discovery_is_kind_local(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    assert run(meta.intro()).catalog is not None
    kind = run(meta.intro(purpose="read", kinds=["project"])).kinds[0]
    assert kind is not None and kind.children is not None
    assert "decision" in [child.kind for child in kind.children]


def test_where_to_look_is_not_a_view(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    assert "where_to_look" not in run(meta.intro()).model_dump(mode="json")
    with pytest.raises(InvalidArgumentError):
        run(meta.intro(view="where_to_look"))  # pyrefly: ignore[bad-argument-type]  # the value the signature refuses, on purpose


# --- the budget ---------------------------------------------------------------

#: What an owner's first screen holds besides the engine's own text: a profile of ~250 chars and a vault `## global` of ~350.
_PROFILE = (
    "Robin Vale runs a small harbour consultancy: tide tables, berth plans, dredging work. Prefers short notes with the berth named first. "
    * 2
)
_VAULT_GLOBAL = "Harbour notes name the berth first. A tide table is measured, never estimated. Quote the surveyor, not the summary. " * 3


def _loaded(tmp_path: Path) -> tuple[IntroResult, list[str]]:
    """The first intro of a realistic vault: 20 kinds, 6 projects (a recents list would show 2 of them), an owner profile and global."""
    meta, entity = _setup(tmp_path)
    layout, ontology = meta._layout, meta._ontology
    (layout.ontology_dir / "note.yml").unlink()  # the test-only kind: the vault is the 20 the product ships
    ontology.load()
    assert len(ontology.schemas) == 22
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
    assert set(wire) <= {"catalog", "next", "asks", "build"}
    for gone in ("user", "groups", "constitution", "copilot", "skills", "map", "ontology", "empty", "stats"):
        assert gone not in wire
    assert set(wire.get("constitution", {})) <= {"plugin_rules", "vault_rules"}
    text = json.dumps(wire)
    for word in ('"count"', '"recent"', '"stats"', '"scopes"', '"engine_rules"', '"empty"', "Project 0", "admission ladder"):
        assert word not in text, word


def test_the_directory_remains_bounded_instead_of_dumping_all_kinds(tmp_path: Path) -> None:
    out, kinds = _loaded(tmp_path)
    assert out.catalog is not None and len(out.catalog.items) <= 8
    assert out.catalog.total < len(kinds)
    assert all(card.category == "plugin" for card in out.catalog.items)
    assert not any(name in [card.name for card in out.catalog.items] for name in kinds)


def test_the_first_intro_counts_open_asks_without_a_shown_zero(tmp_path: Path) -> None:
    """L0 lists no ask, so `shown: 0` is noise: the pending count alone prompts (ADR 0068, a2kay-wl94.30)."""
    meta, entity = _setup(tmp_path)
    assert "asks" not in json.loads(run(meta.intro()).model_dump_json())
    run(entity.create(type_="ask", title="Does document 1 back the assessment?", fields={"asked_by": "test"}))
    assert json.loads(run(meta.intro()).model_dump_json())["asks"] == {"total": 1}
    listed = json.loads(run(meta.intro(view="asks")).model_dump_json())["asks"]
    assert listed["shown"] == 1
    assert listed["total"] == 1
