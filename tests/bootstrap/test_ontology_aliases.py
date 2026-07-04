"""Bootstrap kinds alias the legacy `name` key onto their label field (bootstrap-ontology spec)."""

from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.schema import label_field
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

_TITLE_KINDS = ("note", "artifact", "raw_signal", "timeline", "scoping_doc", "adr", "research", "project")
_DISPLAY_NAME_KINDS = ("person", "profile")


def _store(tmp_path: Path) -> OntologyStore:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    return store


@pytest.mark.parametrize("kind", _TITLE_KINDS)
def test_title_kinds_alias_title_from_name(tmp_path: Path, kind: str) -> None:
    store = _store(tmp_path)
    lf = label_field(store.get(kind))
    assert lf is not None
    assert lf.name == "title"
    assert lf.aliases == ("name",)


@pytest.mark.parametrize("kind", _DISPLAY_NAME_KINDS)
def test_display_name_kinds_alias_display_name_from_name(tmp_path: Path, kind: str) -> None:
    store = _store(tmp_path)
    lf = label_field(store.get(kind))
    assert lf is not None
    assert lf.name == "display_name"
    assert lf.aliases == ("name",)


def test_name_authored_entity_indexes_and_validates_clean(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    install_bootstrap(layout)
    ontology = OntologyStore(dir_=layout.ontology_dir)
    ontology.load()

    note = layout.vault_root / "Notes" / "legacy.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nkind: note\nname: Legacy Note\n---\n", encoding="utf-8")

    with GraphStore.open(":memory:") as store:
        index_vault(layout.vault_root, ontology.schemas, store)
        node = store.get_node("kay://entity/note/legacy")
        assert node is not None
        assert node.title == "Legacy Note"

    svc = ValidationService(schemas=ontology.schemas)
    res = svc.validate_entity("note", {"name": "Legacy Note"}, body="")
    assert not any(w.reason == "missing:title" for w in res.warnings)
