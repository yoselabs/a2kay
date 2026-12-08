"""The merge lock: the knowledge base refuses every verb but a few while a merge of the remote is in progress (D34)."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.typed_errors import VaultLockedError
from a2kay.services.history.sync.status import read_status

if TYPE_CHECKING:
    from pathlib import Path

#: What a locked knowledge base says to whoever calls it (D34).
LOCK_HINT = (
    "the knowledge base is in a merge conflict: resolve the conflict markers in the named files in the "
    "vault folder (by hand or with an AI that has file access), then run `a2kay sync`"
)

#: The verbs that still answer while the knowledge base is locked: they report the lock or
#: lift it, and read no entity (D34).
LOCK_EXEMPT = frozenset({"meta.intro", "admin.health", "admin.history_status", "admin.instance_info", "admin.sync"})


class MergeLock:
    """The knowledge base is locked while a merge of the remote is in progress (D34).

    The lock is git's own ``MERGE_HEAD``: it survives a restart, and ``git merge --abort``
    lifts it as surely as `a2kay sync` does. Checking it is one file stat.
    """

    def __init__(self, vault: Path, status_path: Path | None = None) -> None:
        self.vault = vault
        self.status_path = status_path
        self._merge_head: Path | None = None
        self._resolved = False

    def _head_file(self) -> Path | None:
        # Resolved once, from the filesystem: a verb pays one stat, not a git process. A
        # vault that is not a repository is never locked.
        if not self._resolved:
            found = git.git_dir(self.vault)
            self._resolved = True
            self._merge_head = found / "MERGE_HEAD" if found is not None else None
        return self._merge_head

    def locked(self) -> bool:
        head = self._head_file()
        return head is not None and head.exists()

    def conflicted(self) -> tuple[str, ...]:
        """The files the merge conflicted on: remembered in the status file, because a person
        who ran ``git add`` has cleared git's own list."""
        remembered = read_status(self.status_path).conflicted if self.status_path is not None else ()
        return remembered or tuple(git.unmerged_paths(self.vault, ambient=os.environ))

    def message(self) -> str | None:
        """What a locked knowledge base says, with the conflicted files; ``None`` when it is not locked."""
        if not self.locked():
            return None
        files = self.conflicted()
        return f"{LOCK_HINT}. Conflicted: {', '.join(files) or 'see `git status` in the vault'}"

    def refuse(self, verb: str) -> None:
        """Raise :class:`VaultLockedError` when locked, unless ``verb`` reports or lifts the lock."""
        if verb in LOCK_EXEMPT or not self.locked():
            return
        msg = self.message() or LOCK_HINT
        raise VaultLockedError(msg, hint="run `a2kay sync` once the markers are gone", details={"files": list(self.conflicted())})
