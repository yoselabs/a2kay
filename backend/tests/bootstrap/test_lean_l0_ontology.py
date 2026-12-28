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
    assert leaf is not None
    assert leaf.items
    for card in leaf.items:
        assert set(card.model_dump()) <= {"name", "category", "about", "next"}
        assert card.about


def test_structural_discovery_is_kind_local(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    assert run(meta.intro()).catalog is not None
    kind = run(meta.intro(purpose="read", kinds=["project"])).kinds[0]
    assert kind is not None
    assert kind.children is not None
    assert "decision" in [child.kind for child in kind.children]


def test_where_to_look_is_not_a_view(tmp_path: Path) -> None:
    meta, _e = _setup(tmp_path)
    assert "where_to_look" not in run(meta.intro()).model_dump(mode="json")
    with pytest.raises(InvalidArgumentError):
        run(meta.intro(view="where_to_look"))  # pyrefly: ignore[bad-argument-type]


_PROFILE = (
    "Robin Vale runs a small harbour consultancy: tide tables, berth plans, dredging work. Prefers short notes with the berth named first. "
    * 2
)
_VAULT_GLOBAL = "Harbour notes name the berth first. A tide table is measured, never estimated. Quote the surveyor, not the summary. " * 3


def _loaded(tmp_path: Path) -> tuple[IntroResult, list[str]]:
    meta, entity = _setup(tmp_path)
    layout, ontology = meta._layout, meta._ontology
    (layout.ontology_dir / "note.yml").unlink()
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
    assert out.catalog is not None
    assert len(out.catalog.items) <= 8
    assert out.catalog.total < len(kinds)
    assert all(card.category == "plugin" for card in out.catalog.items)
    assert not any(name in [card.name for card in out.catalog.items] for name in kinds)


def test_the_first_intro_counts_open_asks_without_a_shown_zero(tmp_path: Path) -> None:
    meta, entity = _setup(tmp_path)
    assert "asks" not in json.loads(run(meta.intro()).model_dump_json())
    run(entity.create(type_="ask", title="Does document 1 back the assessment?", fields={"asked_by": "test"}))
    assert json.loads(run(meta.intro()).model_dump_json())["asks"] == {"total": 1}
    listed = json.loads(run(meta.intro(view="asks")).model_dump_json())["asks"]
    assert listed["shown"] == 1
    assert listed["total"] == 1
