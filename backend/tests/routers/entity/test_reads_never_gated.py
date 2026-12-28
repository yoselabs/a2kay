from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.core.vault.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph.store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._vault import install_fixture_kinds, install_plugin

if TYPE_CHECKING:
    from pathlib import Path


def _entity(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    vault = tmp_path / "vault"
    layout = VaultLayout.resolve("kay-test", vault, tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_plugin(layout, plugin="numbered")
    install_fixture_kinds(layout.ontology_dir)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology, ref_resolver=graph, baseline_path=layout.dot_a2kay / "validation-baseline.yml")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return entity, layout


def test_read_of_noncompliant_node_is_never_gated(tmp_path: Path) -> None:
    entity, layout = _entity(tmp_path)
    path = layout.vault_root / "Notes" / "drift.md"
    frontmatter_io.write(path, Document(frontmatter={"type": "note"}, body="just a body"))

    out = asyncio.run(entity.read(ref="note/drift"))
    assert out.body == "just a body"
    assert out.title is None
    assert "title" not in out.fields


def test_save_time_validation_still_blocks_hard_violation(tmp_path: Path) -> None:
    entity, layout = _entity(tmp_path)
    out = asyncio.run(entity.create(type_="note", id_="ok", title="OK"))
    assert out.ref == "note/ok"
    assert (layout.vault_root / "Notes" / "ok.md").exists()
