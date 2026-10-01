"""Foldering keys on composition cardinality (graph-index delta, change 1 group 7)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path, *, companion: bool = False) -> tuple[EntityRouter, VaultLayout]:
    v = build_vault(tmp_path)
    if companion:
        add_timeline_companion(v.ontology)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout


def test_first_card_n_child_materializes_grouping_folder(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    decisions = layout.vault_root / "Projects" / "136-a2kay" / "decisions"
    assert not decisions.exists()  # no eager empty folder
    asyncio.run(router.create(type_="decision", parent="136", frontmatter={"title": "Foundation"}))
    assert (decisions / "0001-foundation.md").exists()  # card-n → grouping folder materialized


def test_card_1_child_stays_flat_no_folder(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path, companion=True)
    asyncio.run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    project_dir = layout.vault_root / "Projects" / "136-a2kay"
    # timeline (card-1) is a flat file directly under the project, no per-kind folder
    assert (project_dir / "timeline.md").exists()
    assert not (project_dir / "timeline").exists()
