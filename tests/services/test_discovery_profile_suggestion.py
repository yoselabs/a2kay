"""discovery.profile_suggestion — the non-mutating kernel-edit proposal packet (ADR 0016).

Deterministic assembly: the full kernel body + identity signals (backlinks,
recency, type counts, staleness) + guidance pointing at entity.update. Reads only;
mutates nothing. Degrades cleanly when no kernel exists.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services import discovery
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _vault(tmp_path: Path) -> tuple[VaultLayout, OntologyStore, GraphStore, EntityRouter]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return layout, ontology, graph, entity


def _run(coro):
    return asyncio.run(coro)


def test_packet_returns_full_kernel_and_signals(tmp_path: Path) -> None:
    layout, _o, graph, entity = _vault(tmp_path)
    long_body = "I am Robin. " + ("Lots of identity prose. " * 80)  # > intro truncation
    _run(entity.create(type_="profile", id_="me", frontmatter={"title": "Robin"}, body=long_body))
    # A project that links to the profile projects identity onto it.
    _run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}, body="Owner [[me]]."))

    out = discovery.profile_suggestion(layout, graph)

    assert out.has_kernel is True
    assert out.current_kernel is not None
    assert out.current_kernel.strip() == long_body.strip()  # FULL, not truncated
    assert len(out.current_kernel) > 600
    assert out.recent  # recently-touched entities present
    assert any(kc.type == "project" for kc in out.type_counts)
    assert "entity.update" in out.guidance


def test_backlinks_are_surfaced_as_identity_projection(tmp_path: Path) -> None:
    layout, _o, graph, entity = _vault(tmp_path)
    _run(entity.create(type_="profile", id_="me", frontmatter={"title": "Robin"}, body="me"))
    _run(entity.create(type_="project", id_="9", slug="proj", frontmatter={"title": "Proj"}, body="See [[me]]."))

    out = discovery.profile_suggestion(layout, graph)

    assert out.backlinks_total >= 1
    assert any(b.type == "project" and b.id == "9" for b in out.identity_backlinks)


def test_assembler_mutates_nothing(tmp_path: Path) -> None:
    layout, _o, graph, entity = _vault(tmp_path)
    _run(entity.create(type_="profile", id_="me", frontmatter={"title": "Robin"}, body="me"))
    kernel = layout.vault_root / "Profile" / "me.md"
    before = kernel.read_text(encoding="utf-8")
    nodes_before = len(graph.all_nodes())

    discovery.profile_suggestion(layout, graph)

    assert kernel.read_text(encoding="utf-8") == before
    assert len(graph.all_nodes()) == nodes_before


def test_no_kernel_degrades_cleanly(tmp_path: Path) -> None:
    layout, _o, graph, _e = _vault(tmp_path)

    out = discovery.profile_suggestion(layout, graph)

    assert out.has_kernel is False
    assert out.current_kernel is None
    assert "entity.create" in out.guidance
    assert out.staleness.kernel_is_stale is False
