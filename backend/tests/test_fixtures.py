from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.sensitivity import FULL
from tests import conftest as fixtures
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.core.vault.layout import VaultLayout
    from tests.conftest import Vault


def test_vault_scaffolds_and_loads_the_plugin(vault: Vault) -> None:
    assert (vault.root / ".a2kay" / "ontology" / "project.yml").exists()
    assert "project" in vault.ontology.schemas
    assert vault.instance == "kay-test"
    assert vault.graph.all_nodes(visibility=FULL) == []


def test_vault_does_not_make_the_repo_git_ready(vault: Vault) -> None:
    assert not (vault.root / ".gitignore").exists()


def test_git_vault_is_committable(git_vault: Vault) -> None:
    assert (git_vault.root / ".gitignore").exists()
    assert (git_vault.root / ".gitattributes").exists()


@pytest.mark.parametrize("vault", [{"plugin": "kernel"}], indirect=True)
def test_vault_takes_an_indirect_plugin(vault: Vault) -> None:
    assert "org" in vault.ontology.schemas
    assert "person" in vault.ontology.schemas


@pytest.mark.parametrize("vault", [{"instance": "other"}], indirect=True)
def test_vault_takes_an_indirect_instance(vault: Vault) -> None:
    assert vault.instance == "other"


def test_vault_write_and_reindex_round_trip(vault: Vault) -> None:
    assert vault.graph.all_nodes(visibility=FULL) == []
    vault.write("Projects/0001-alpha/README.md", "---\ntype: project\nid: '0001'\ntitle: Alpha\n---\n\nBody.\n")
    vault.reindex()
    assert [n.type for n in vault.graph.all_nodes(visibility=FULL)] == ["project"]


def test_audit_and_search_open_only_when_asked(vault: Vault) -> None:
    assert vault._audit is None
    assert vault._search is None
    assert vault.audit is vault.audit
    assert vault.search(build=False) is not None


def test_components_fixture_wires_the_routers(components: Components) -> None:
    assert len(components.routers) == 6
    assert components.entity_router.audit is components.emitter


def test_run_drives_a_verb(components: Components) -> None:
    types = run(components.ontology_router.list_types())
    assert [t.name for t in types]


def test_repeated_vaults_install_the_plugin_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fixtures._vault_files.cache_clear()
    installed: list[str] = []
    install = fixtures.install_plugin

    def counted(layout: VaultLayout, *, plugin: str) -> dict[str, list[str]]:
        installed.append(plugin)
        return install(layout, plugin=plugin)

    monkeypatch.setattr(fixtures, "install_plugin", counted)
    for folder in ("first", "second"):
        fixtures.build_vault(tmp_path / folder, plugin="none").close()

    assert installed == ["none"]


@pytest.mark.parametrize("plugin", ["none", "kernel", "numbered"])
def test_vault_files_and_stores_are_isolated(tmp_path: Path, plugin: str) -> None:
    reference = fixtures.VaultLayout.resolve("kay-test", tmp_path / "reference", tmp_path / "reference-config")
    reference.scaffold_config()
    fixtures.install_plugin(reference, plugin=plugin)
    fixtures.write_format(reference.vault_root)
    if plugin != "none":
        fixtures.install_fixture_kinds(reference.ontology_dir)
    expected = {p.relative_to(reference.vault_root): p.read_bytes() for p in reference.vault_root.rglob("*") if p.is_file()}
    first = fixtures.build_vault(tmp_path / "first", plugin=plugin)
    try:
        assert {p.relative_to(first.root): p.read_bytes() for p in first.root.rglob("*") if p.is_file()} == expected
        for rel in expected:
            (first.root / rel).write_text("changed")
        if plugin != "none":
            first.ontology.delete("org")
        second = fixtures.build_vault(tmp_path / "second", plugin=plugin, instance="other")
        try:
            assert {p.relative_to(second.root): p.read_bytes() for p in second.root.rglob("*") if p.is_file()} == expected
            assert second.ontology is not first.ontology
            assert second.graph is not first.graph
            assert second.graph.all_nodes(visibility=FULL) == []
            assert second.instance == "other"
        finally:
            second.close()
    finally:
        first.close()
