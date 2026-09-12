"""MetaRouter.suggest_profile — the non-mutating kernel-edit proposal verb (ADR 0016).

Agent-facing read verb: delegates to the deterministic assembler, returns the full
kernel + identity signals + guidance, mutates nothing, and is on the MCP surface.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.entity import EntityRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from a2kay.verb_derivation import derive_descriptors

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter, VaultLayout, GraphStore]:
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
    return meta, entity, layout, graph


def _run(coro):
    return asyncio.run(coro)


def test_suggest_profile_returns_packet_and_mutates_nothing(tmp_path: Path) -> None:
    meta, entity, layout, graph = _setup(tmp_path)
    _run(entity.create(type_="profile", id_="me", frontmatter={"title": "Robin"}, body="I am Robin."))
    kernel = layout.vault_root / "Profile" / "me.md"
    before = kernel.read_text(encoding="utf-8")
    nodes_before = len(graph.all_nodes())

    out = _run(meta.suggest_profile())

    assert out.has_kernel is True
    assert out.current_kernel is not None
    assert "entity.update" in out.guidance
    # Mutates nothing.
    assert kernel.read_text(encoding="utf-8") == before
    assert len(graph.all_nodes()) == nodes_before


def test_suggest_profile_degrades_without_a_kernel(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = _run(meta.suggest_profile())
    assert out.has_kernel is False
    assert out.current_kernel is None
    assert "entity.create" in out.guidance


def test_suggest_profile_is_cli_only(tmp_path: Path) -> None:
    # lean-mcp-surface D-4: suggest_profile is a specialized operator verb, demoted
    # to CLI-only. It still EXISTS (method + behavior intact); it just leaves MCP.
    c = build_components("kay-test", tmp_path / "vault", tmp_path / "config")
    meta_tools = {d.name: d for d in derive_descriptors(c.meta_router)}
    assert "meta_suggest_profile" in meta_tools
    assert "mcp" not in meta_tools["meta_suggest_profile"].expose
    assert meta_tools["meta_suggest_profile"].expose == ()
