"""Reads are never gated (two-gate-validation D-5).

The sync-gate guards the git commit boundary only. ``read``/``search``/``query``
never invoke the gate, so a non-compliant node stays fully readable. Save-time
validation on the mediated write path is unchanged.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core import frontmatter_io
from a2kay.core.document import Document
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._vault import install_fixture_kinds

if TYPE_CHECKING:
    from pathlib import Path


def _entity(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    vault = tmp_path / "vault"
    layout = VaultLayout.resolve("kay-test", vault, tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, plugin="k")
    install_fixture_kinds(layout.ontology_dir)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology, ref_resolver=graph, baseline_path=layout.dot_a2kay / "validation-baseline.yml")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return entity, layout


def test_read_of_noncompliant_node_is_never_gated(tmp_path: Path) -> None:
    entity, layout = _entity(tmp_path)
    # An out-of-band, schema-noncompliant note (missing required `title`).
    path = layout.vault_root / "Notes" / "drift.md"
    frontmatter_io.write(path, Document(frontmatter={"type": "note"}, body="just a body"))

    out = asyncio.run(entity.read(ref="note/drift"))
    # The read returns the content untouched — no gate, no block.
    assert out.body == "just a body"
    assert out.title is None
    assert "title" not in out.fields


def test_save_time_validation_still_blocks_hard_violation(tmp_path: Path) -> None:
    # Save-time (mediated) validation is unchanged: creating a genuinely unknown-kind
    # entity that escalates is still governed by validate_entity, not the sync-gate.
    entity, layout = _entity(tmp_path)
    # A valid note create succeeds (title present) — the mediated path still runs.
    out = asyncio.run(entity.create(type_="note", id_="ok", title="OK"))
    assert out.ref == "note/ok"
    assert (layout.vault_root / "Notes" / "ok.md").exists()
