"""What the FS watcher reacts to, judged on the path relative to the vault."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.layout import VaultLayout
from a2kay.services.watcher import classify_change

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _layout(root: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", root, config_root=root.parent / "config")


@pytest.mark.parametrize(
    ("vault", "path", "expected"),
    [
        pytest.param(
            ("vault",), lambda layout, tmp: layout.vault_root / "Notes" / "a.md", "entity", id="an_entity_file_is_an_entity_change"
        ),
        pytest.param(
            ("vault",), lambda layout, tmp: layout.ontology_dir / "note.yml", "ontology", id="a_kind_definition_is_an_ontology_change"
        ),
        # The rule reads the path RELATIVE to the vault, so where the vault sits does not matter.
        pytest.param(
            (".hidden", "vault"),
            lambda layout, tmp: layout.vault_root / "Notes" / "a.md",
            "entity",
            id="a_vault_that_lives_under_a_dot_directory_is_still_watched",
        ),
        pytest.param(("vault",), lambda layout, tmp: tmp / "elsewhere" / "a.md", None, id="a_path_outside_the_vault_is_ignored"),
    ],
)
def test_a_path_is_classified_by_where_it_sits_in_the_vault(
    tmp_path: Path, vault: tuple[str, ...], path: Callable[[VaultLayout, Path], Path], expected: str | None
) -> None:
    layout = _layout(tmp_path.joinpath(*vault))
    assert classify_change(str(path(layout, tmp_path)), layout) == expected


def test_other_config_and_derived_files_are_ignored(tmp_path: Path) -> None:
    layout = _layout(tmp_path / "vault")
    for path in (layout.dot_a2kay / "prompt.md", layout.vault_root / ".obsidian" / "x.md", layout.vault_root / "Notes" / "a.distilled.md"):
        assert classify_change(str(path), layout) is None, path
