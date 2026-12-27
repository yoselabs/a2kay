"""Auto-emit from `on_create_emit` (ADR 0027 D-3, change 1 group 4).

No shipped kind emits a child since ontology-v2, so these hang a test-only
`timeline` on project and research.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.services.validation import ValidationService
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.ontology_store import OntologyStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, OntologyStore, ValidationService]:
    v = build_vault(tmp_path)
    add_timeline_companion(v.ontology)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = v.entity_router()
    return router, layout, ontology, validation


def test_project_emits_its_declared_timeline(tmp_path: Path) -> None:
    router, layout, ontology, _validation = _setup(tmp_path)
    assert ontology.get("project").on_create_emit == ("timeline",)
    out = asyncio.run(router.create(type_="project", id_="137", title="Ex", body="Notes.\n"))
    assert (layout.vault_root / "Projects" / "137-ex" / "timeline.md").exists()
    assert any(e.startswith("timeline/") for e in out.emitted)


def test_research_emits_its_declared_timeline(tmp_path: Path) -> None:
    router, layout, _ontology, _validation = _setup(tmp_path)
    asyncio.run(router.create(type_="research", id_="141", title="Ex", body="Notes.\n"))
    assert (layout.vault_root / "Researches" / "141-ex" / "timeline.md").exists()


def test_no_transitive_emit_cascade(tmp_path: Path) -> None:
    router, layout, _ontology, _validation = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="160", title="Ex", body="Notes.\n"))
    # timeline has no companions of its own → nothing nested under the emitted timeline.
    timeline = layout.vault_root / "Projects" / "160-ex" / "timeline.md"
    assert timeline.exists()
    # depth-1: no companion-of-companion files appeared beside it.
    siblings = {p.name for p in timeline.parent.iterdir()}
    assert siblings == {"README.md", "timeline.md"}
