"""MetaRouter.write_context_overlay — the fixed-path context-overlay primitive.

Writes the discovery memory overlay at `.a2kay/context.distilled.md` through the
core: needs no anchor entity, single-writer + audited, but un-indexed (no graph
node) and event-free (the file is `*.distilled.md`, so it never enters the graph
and cannot fire a job).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core import frontmatter_io
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.meta import MetaRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _router(tmp_path: Path) -> tuple[MetaRouter, VaultLayout, OntologyStore, GraphStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    router = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    return router, layout, ontology, graph


def _run(coro):
    return asyncio.run(coro)


def test_write_context_overlay_lands_at_the_fixed_path(tmp_path: Path) -> None:
    router, layout, *_ = _router(tmp_path)
    out = _run(router.write_context_overlay(body="Active focus: shipping discovery."))
    overlay = layout.context_distilled_path
    assert overlay.exists()
    assert frontmatter_io.read(overlay).body.strip() == "Active focus: shipping discovery."
    # The result carries the overlay path (relative to the vault).
    assert out.path.endswith("context.distilled.md")


def test_write_context_overlay_needs_no_anchor_entity(tmp_path: Path) -> None:
    # A fresh vault has no entities at all; the write still succeeds.
    router, layout, *_ = _router(tmp_path)
    _run(router.write_context_overlay(body="brief"))
    assert layout.context_distilled_path.exists()


def test_write_context_overlay_is_un_indexed(tmp_path: Path) -> None:
    router, layout, ontology, graph = _router(tmp_path)
    _run(router.write_context_overlay(body="brief"))
    # Re-index the whole vault: the overlay must produce no graph node.
    index_vault(layout.vault_root, ontology.schemas, graph)
    rel = (
        str(layout.context_distilled_path.relative_to(layout.vault_root))
        if _under(layout.context_distilled_path, layout.vault_root)
        else None
    )
    paths = {n.path for n in graph.all_nodes()}
    assert rel is None or rel not in paths
    assert not any(p and p.endswith("context.distilled.md") for p in paths)


def _under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
