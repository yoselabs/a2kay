"""MetaRouter.suggest_profile — the non-mutating kernel-edit proposal verb (ADR 0016).

Agent-facing read verb: delegates to the deterministic assembler, returns the full
kernel + identity signals + guidance, mutates nothing, and is on the MCP surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.core.write_scope import WriteScope
from a2kay.routers.entity import EntityRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.validation import ValidationService
from a2kay.verb_derivation import derive_descriptors
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter, VaultLayout, GraphStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope())
    return meta, entity, layout, graph


def test_suggest_profile_returns_packet_and_mutates_nothing(tmp_path: Path) -> None:
    meta, entity, layout, graph = _setup(tmp_path)
    run(entity.create(type_="profile", id_="me", title="Robin", body="I am Robin."))
    kernel = layout.vault_root / "Profile" / "me.md"
    before = kernel.read_text(encoding="utf-8")
    nodes_before = len(graph.all_nodes(visibility=FULL))

    out = run(meta.suggest_profile())

    assert out.has_kernel is True
    assert out.current_kernel is not None
    assert 'update(ref="profile/me"' in out.guidance
    # Mutates nothing.
    assert kernel.read_text(encoding="utf-8") == before
    assert len(graph.all_nodes(visibility=FULL)) == nodes_before


def test_suggest_profile_degrades_without_a_kernel(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.suggest_profile())
    assert out.has_kernel is False
    assert out.current_kernel is None
    assert 'create(type="profile", id="me"' in out.guidance


def test_suggest_profile_is_cli_only(tmp_path: Path) -> None:
    # lean-mcp-surface D-4: suggest_profile is a specialized operator verb, demoted
    # to CLI-only. It still EXISTS (method + behavior intact); it just leaves MCP.
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    meta_tools = {d.name: d for d in derive_descriptors(c.meta_router)}
    assert "meta_suggest_profile" in meta_tools
    assert "mcp" not in meta_tools["meta_suggest_profile"].expose
    assert meta_tools["meta_suggest_profile"].expose == ()
