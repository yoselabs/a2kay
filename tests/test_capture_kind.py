"""The `capture` kind: the one inbox for anything that arrived unclassified (ontology-v2 D8).

It replaced `dropped_file`. A dropped file, a dictated idea and a K inbox note are the
same thing to the owner — something to triage — so they wait in one queue and leave it
absorbed into a real entity, parked, or dropped.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationFailedError
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _store(tmp_path: Path) -> VaultEntityStore:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)


def test_a_dictated_idea_waits_in_the_inbox(tmp_path: Path) -> None:
    store = _store(tmp_path)
    capture = store.create("capture", fields={"title": "Try a dedupe job for sources", "subtype": "idea"}).entity
    assert store.locate(capture.ref).startswith("Inbox/")
    assert capture.fields.get("status", "new") == "new"


def test_absorbed_without_a_target_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    capture = store.create("capture", fields={"title": "Scan"}).entity
    with pytest.raises(ValidationFailedError, match="absorbed_into"):
        store.save(capture.ref, fields={"status": "absorbed"})


def test_a_dropped_file_is_not_projected(tmp_path: Path) -> None:
    """Until triage says what it is, a dropped file is not a projecting artifact."""
    schema = build_vault(tmp_path, pack="kernel").ontology.schemas["capture"]
    assert schema.projection is None
