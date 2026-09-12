"""Auto-emit derived from composition (ADR 0027 D-3, change 1 group 4)."""

from __future__ import annotations

import asyncio
import dataclasses
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, OntologyStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
    )
    return router, layout, ontology


def test_project_emits_timeline_from_composition_without_declaration(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    assert ontology.get("project").on_create_emit == ()  # not hand-declared
    out = asyncio.run(router.create(type_="project", id_="137", slug="ex", frontmatter={"title": "Ex"}))
    assert (layout.vault_root / "Projects" / "137-ex" / "timeline.md").exists()
    assert any("timeline.md" in e for e in out.emitted)


def test_research_emits_timeline_from_composition(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    asyncio.run(router.create(type_="research", id_="141", slug="ex", frontmatter={"title": "Ex"}))
    assert (layout.vault_root / "Researches" / "141-ex" / "timeline.md").exists()


def test_explicit_on_create_emit_does_not_double_emit(tmp_path: Path) -> None:
    router, _layout, ontology = _setup(tmp_path)
    # Force an explicit declaration alongside the required card-1 composition.
    project = ontology.get("project")
    ontology.upsert(dataclasses.replace(project, on_create_emit=("timeline",)))
    router._validation.register(ontology.get("project"))
    out = asyncio.run(router.create(type_="project", id_="150", slug="ex", frontmatter={"title": "Ex"}))
    emitted_timelines = [e for e in out.emitted if "timeline.md" in e]
    assert len(emitted_timelines) == 1  # exactly one, no duplicate


def test_no_transitive_emit_cascade(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="160", slug="ex", frontmatter={"title": "Ex"}))
    # timeline has no companions of its own → nothing nested under the emitted timeline.
    timeline = layout.vault_root / "Projects" / "160-ex" / "timeline.md"
    assert timeline.exists()
    # depth-1: no companion-of-companion files appeared beside it.
    siblings = {p.name for p in timeline.parent.iterdir()}
    assert siblings == {"README.md", "timeline.md"}
