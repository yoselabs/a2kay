from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.typed_errors import VaultLockedError
from a2kay.services.history.sync.status import read_status

if TYPE_CHECKING:
    from pathlib import Path

LOCK_HINT = (
    "the knowledge base is in a merge conflict: resolve the conflict markers in the named files in the "
    "vault folder (by hand or with an AI that has file access), then run `a2kay sync`"
)

LOCK_EXEMPT = frozenset({"meta.intro", "admin.health", "admin.history_status", "admin.instance_info", "admin.sync"})


class MergeLock:
    def __init__(self, vault: Path, status_path: Path | None = None) -> None:
        self.vault = vault
        self.status_path = status_path
        self._merge_head: Path | None = None
        self._resolved = False

    def _head_file(self) -> Path | None:
        if not self._resolved:
            found = git.git_dir(self.vault)
            self._resolved = True
            self._merge_head = found / "MERGE_HEAD" if found is not None else None
        return self._merge_head

    def locked(self) -> bool:
        head = self._head_file()
        return head is not None and head.exists()

    def conflicted(self) -> tuple[str, ...]:
        remembered = read_status(self.status_path).conflicted if self.status_path is not None else ()
        return remembered or tuple(git.unmerged_paths(self.vault, ambient=os.environ))

    def message(self) -> str | None:
        if not self.locked():
            return None
        files = self.conflicted()
        return f"{LOCK_HINT}. Conflicted: {', '.join(files) or 'see `git status` in the vault'}"

    def refuse(self, verb: str) -> None:
        if verb in LOCK_EXEMPT or not self.locked():
            return
        msg = self.message() or LOCK_HINT
        raise VaultLockedError(msg, hint="run `a2kay sync` once the markers are gone", details={"files": list(self.conflicted())})
