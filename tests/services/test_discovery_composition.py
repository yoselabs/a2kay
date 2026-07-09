"""intro/ontology_section surfaces composition (change 1 group 8)."""

from __future__ import annotations

from pathlib import Path

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.services import discovery
from a2kay.services.ontology_store import OntologyStore


def _ontology(tmp_path: Path) -> OntologyStore:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    install_bootstrap(layout, pack="k")
    store = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    store.load()
    return store


def test_ontology_section_includes_composition(tmp_path: Path) -> None:
    lines = discovery.ontology_section(_ontology(tmp_path))
    by_name = {line.name: line for line in lines}
    project = by_name["project"]
    assert project.composition["timeline"] == "1"
    assert project.composition["decision"] == "0..n"
    # leaf kinds have empty composition
    assert by_name["timeline"].composition == {}
