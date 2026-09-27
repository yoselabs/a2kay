"""A plain-folder snapshot of the vault (exit-cost defense, S5).

Not the rejected OKF path-link export (ADR 0030 dropped that): links stay id-anchored in
the copy and nothing is rewritten.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def copy_vault(layout: VaultLayout, dest: Path) -> int:
    """Copy the vault's markdown and attachments to ``dest``, leaving out ``.a2kay/``.

    Returns how many files were copied."""
    count = 0
    vault = layout.vault_root
    for src in vault.rglob("*"):
        if src == layout.dot_a2kay or layout.dot_a2kay in src.parents:
            continue
        out = dest / src.relative_to(vault)
        if src.is_dir():
            out.mkdir(parents=True, exist_ok=True)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)
            count += 1
    return count


__all__ = ["copy_vault"]
