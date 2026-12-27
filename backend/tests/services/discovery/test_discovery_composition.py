"""intro/ontology_section surfaces composition (change 1 group 8)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.vault.layout import VaultLayout
from a2kay.services.discovery import sections as discovery
from a2kay.services.ontology_store import OntologyStore
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path


def _ontology(tmp_path: Path) -> OntologyStore:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    install_plugin(layout, plugin="numbered")
    store = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    store.load()
    return store


def test_ontology_section_includes_composition(tmp_path: Path) -> None:
    """Composition is write-time structure: L1-only (lean-l0-ontology D1)."""
    lines = discovery.ontology_section(_ontology(tmp_path), detail=True)
    by_name = {line.name: line for line in lines}
    project = by_name["project"]
    assert project.structure is not None
    assert "decision" in project.structure.composition
    # nothing names a decision as its parent
    decision = by_name["decision"].structure
    assert decision is not None
    assert decision.composition == []


def test_composition_is_absent_at_l0(tmp_path: Path) -> None:
    assert all(line.structure is None for line in discovery.ontology_section(_ontology(tmp_path)))
