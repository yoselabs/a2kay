"""Foldering keys on composition cardinality (graph-index delta, change 1 group 7)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout


def test_first_card_n_child_materializes_grouping_folder(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    decisions = layout.vault_root / "Projects" / "136-a2kay" / "decisions"
    assert not decisions.exists()  # no eager empty folder
    asyncio.run(router.create(type_="decision", parent="136", slug="foundation", frontmatter={"title": "F"}, args={"n": 1}))
    assert (decisions / "0001-foundation.md").exists()  # card-n → grouping folder materialized


def test_card_1_child_stays_flat_no_folder(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    project_dir = layout.vault_root / "Projects" / "136-a2kay"
    # timeline (card-1) is a flat file directly under the project, no per-kind folder
    assert (project_dir / "timeline.md").exists()
    assert not (project_dir / "timeline").exists()
