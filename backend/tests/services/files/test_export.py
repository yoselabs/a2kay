"""copy_vault: a plain-folder snapshot that never writes into the vault it copies."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.layout import VaultLayout
from a2kay.vaultfiles.export import copy_vault

if TYPE_CHECKING:
    from pathlib import Path


def _vault(tmp_path: Path) -> VaultLayout:
    root = tmp_path / "Vault"
    (root / "Projects").mkdir(parents=True)
    (root / "Projects" / "a.md").write_text("A\n")
    (root / ".a2kay").mkdir()
    (root / ".a2kay" / "config.yml").write_text("x: 1\n")
    return VaultLayout.resolve("kay-demo", root, tmp_path / "config")


def test_copies_markdown_and_leaves_out_dot_a2kay(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    assert copy_vault(layout, tmp_path / "out") == 1
    assert (tmp_path / "out" / "Projects" / "a.md").read_text() == "A\n"
    assert not (tmp_path / "out" / ".a2kay").exists()


@pytest.mark.parametrize("inside", ["vault-snapshot", "Projects/snap", "."])
def test_refuses_a_destination_inside_the_vault(tmp_path: Path, inside: str) -> None:
    """a2kay-cxqk: a snapshot written into the vault is walked again by its own copy, and nested
    itself 11 levels deep in the owner vault (4,444 shadowing index nodes)."""
    layout = _vault(tmp_path)
    with pytest.raises(InvalidArgumentError):
        copy_vault(layout, layout.vault_root / inside)
    assert not (layout.vault_root / "vault-snapshot").exists()


def test_refuses_a_relative_destination(tmp_path: Path) -> None:
    """A relative path resolves against the daemon's working folder, which is the vault; it is never what was meant."""
    layout = _vault(tmp_path)
    with pytest.raises(InvalidArgumentError):
        copy_vault(layout, (tmp_path / "x").relative_to(tmp_path))


def test_refuses_a_destination_that_reaches_the_vault_through_dot_dot(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    with pytest.raises(InvalidArgumentError):
        copy_vault(layout, tmp_path / "elsewhere" / ".." / "Vault" / "snap")
