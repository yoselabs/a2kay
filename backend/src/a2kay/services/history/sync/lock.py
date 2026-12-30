from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.typed_errors import VaultLockedError
from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.services.history.sync.disclosure import FileDisclosure, disclose_files
from a2kay.services.history.sync.status import read_status

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import GraphReads

LOCK_HINT = (
    "the knowledge base is in a merge conflict: the owner can run `git status` in the vault folder "
    "to see every file and `a2kay admin history_status` for details, reconcile the files and commit the resolution, "
    "then run `a2kay sync`"
)

LOCK_EXEMPT = frozenset({"meta.intro", "admin.health", "admin.history_status", "admin.instance_info", "admin.sync"})


class MergeLock:
    def __init__(
        self,
        vault: Path,
        status_path: Path | None = None,
        *,
        graph: GraphReads | None = None,
        schemas: Callable[[], Mapping[str, EntityType]] | None = None,
    ) -> None:
        self.vault = vault
        self.status_path = status_path
        self.graph = graph
        self.schemas = schemas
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
        return head is not None and (head.exists() or self.record_lock() or self.recovering())

    def recovering(self) -> bool:
        head = self._head_file()
        return head is not None and (head.parent / "record-merge-recovery").exists()

    def record_lock(self) -> bool:
        if not record_merge_on():
            return False
        head = self._head_file()
        return head is not None and (head.parent / "record-merge-owner").exists()

    def clear_record_lock(self) -> None:
        head = self._head_file()
        if head is not None:
            (head.parent / "record-merge-owner").unlink(missing_ok=True)

    def conflicted(self) -> tuple[str, ...]:
        remembered = read_status(self.status_path).conflicted if self.status_path is not None else ()
        return remembered or tuple(git.unmerged_paths(self.vault, ambient=os.environ))

    def message(self) -> str | None:
        if not self.locked():
            return None
        return f"{LOCK_HINT}. {self.disclosure().summary}"

    def disclosure(self) -> FileDisclosure:
        try:
            return disclose_files(self.vault, self.conflicted(), self.graph, self.schemas() if self.schemas is not None else None)
        except (git.GitError, OSError, ValueError):
            return FileDisclosure(None, ())

    def refuse(self, verb: str) -> None:
        if verb in LOCK_EXEMPT or not self.locked():
            return
        msg = self.message() or LOCK_HINT
        files = self.disclosure()
        raise VaultLockedError(
            msg, hint="run `a2kay sync` once the markers are gone", details={"files": list(files.named), "file_count": files.count}
        )
