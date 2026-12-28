from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


def copy_vault(layout: VaultLayout, dest: Path) -> int:
    vault = layout.vault_root.resolve()
    if not dest.is_absolute():
        msg = f"export destination {str(dest)!r} is relative; pass an absolute path"
        raise InvalidArgumentError(msg, hint="pass --dest /absolute/folder outside the vault", details={"argument": "dest"})
    target = dest.resolve()
    if target == vault or vault in target.parents:
        msg = f"export destination {str(dest)!r} is inside the vault it copies"
        raise InvalidArgumentError(msg, hint="pass --dest /absolute/folder outside the vault", details={"argument": "dest"})
    dot_a2kay = layout.dot_a2kay.resolve()
    count = 0
    for src in vault.rglob("*"):
        if src == dot_a2kay or dot_a2kay in src.parents:
            continue
        out = target / src.relative_to(vault)
        if src.is_dir():
            out.mkdir(parents=True, exist_ok=True)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)
            count += 1
    return count


__all__ = ["copy_vault"]
