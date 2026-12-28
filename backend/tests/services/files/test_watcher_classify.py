"""What the FS watcher reacts to, judged on the path relative to the vault."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.vault.layout import VaultLayout
from a2kay.services.history.watcher import classify_change

if TYPE_CHECKING:
    from pathlib import Path


def test_a_path_outside_the_vault_is_ignored(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", config_root=tmp_path / "config")
    assert classify_change(str(tmp_path / "elsewhere" / "a.md"), layout) is None


def test_an_aspect_file_and_the_plugin_marker_reload_the_ontology(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", config_root=tmp_path / "config")
    layout.aspects_dir.mkdir(parents=True)
    assert classify_change(str(layout.aspects_dir / "crm.contact.yml"), layout) == "ontology"
    assert classify_change(str(layout.plugin_marker), layout) == "ontology"
