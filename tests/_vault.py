"""A fresh vault for a test: `a2kay init`, then open it (init-only-vaults D2).

Opening refuses a folder that is not a vault, and almost every test starts from an empty
temp folder, so tests init first. Init is idempotent, so a test that reopens a vault can
call this again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import Components, build_components, init_vault

if TYPE_CHECKING:
    from pathlib import Path


def init_and_build(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    pack: str | None = None,
) -> Components:
    init_vault(instance, vault_root=vault_root, config_root=config_root, pack=pack)
    return build_components(instance, vault_root=vault_root, config_root=config_root)
