"""What the FS watcher reacts to, judged on the path relative to the vault."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.services.watcher import classify_change

if TYPE_CHECKING:
    from pathlib import Path


def _layout(root: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", root, config_root=root.parent / "config")


def test_an_entity_file_is_an_entity_change(tmp_path: Path) -> None:
    layout = _layout(tmp_path / "vault")
    assert classify_change(str(layout.vault_root / "Notes" / "a.md"), layout) == "entity"


def test_a_kind_definition_is_an_ontology_change(tmp_path: Path) -> None:
    layout = _layout(tmp_path / "vault")
    assert classify_change(str(layout.ontology_dir / "note.yml"), layout) == "ontology"


def test_other_config_and_derived_files_are_ignored(tmp_path: Path) -> None:
    layout = _layout(tmp_path / "vault")
    for path in (layout.dot_a2kay / "prompt.md", layout.vault_root / ".obsidian" / "x.md", layout.vault_root / "Notes" / "a.distilled.md"):
        assert classify_change(str(path), layout) is None, path


def test_a_vault_that_lives_under_a_dot_directory_is_still_watched(tmp_path: Path) -> None:
    """The rule reads the path RELATIVE to the vault, so where the vault sits does not matter."""
    layout = _layout(tmp_path / ".hidden" / "vault")
    assert classify_change(str(layout.vault_root / "Notes" / "a.md"), layout) == "entity"


def test_a_path_outside_the_vault_is_ignored(tmp_path: Path) -> None:
    layout = _layout(tmp_path / "vault")
    assert classify_change(str(tmp_path / "elsewhere" / "a.md"), layout) is None
