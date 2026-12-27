"""The `inbox` kind: the one inbox for anything that arrived unclassified (ontology-v2 D8).

It replaced `dropped_file`. A dropped file, a dictated idea and a K inbox note are the
same thing to the owner — something to triage — so they wait in one queue and leave it
absorbed into a real entity, parked, or dropped.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _store(tmp_path: Path) -> VaultEntityStore:
    v = build_vault(tmp_path, plugin="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)


def test_a_dropped_file_is_projected_like_any_other(tmp_path: Path) -> None:
    """Projection is blind to the kind (ADR 0054): triage reads the dropped file's Markdown, not its bytes."""
    store = _store(tmp_path)
    ref = store.create("inbox", fields={"title": "Pier brief"}).entity.ref
    entry = store.attach(ref, data=b"<html><body><p>Berth four opens in May.</p></body></html>", name="pier-brief.html")
    assert entry.projection is not None
    assert entry.projection.status == "pending"
