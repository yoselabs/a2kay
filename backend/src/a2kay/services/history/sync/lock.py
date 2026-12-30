from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.typed_errors import VaultLockedError
from a2kay.core.vault.merge_switch import record_merge_on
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
        head = self._head_file()
        reason = head.parent / "record-merge-recovery-reason" if head is not None else None
        if record_merge_on() and reason is not None and reason.exists():
            return f"History is locked: {reason.read_text(encoding='utf-8')}"
        if self.record_lock():
            head = self._head_file()
            reason = (head.parent / "record-merge-owner").read_text(encoding="utf-8") if head is not None else "owner decision required"
            return f"History is locked: {reason}. Reconcile and commit the two sides by hand, then run `a2kay sync`."
        files = self.conflicted()
        return f"{LOCK_HINT}. Conflicted: {', '.join(files) or 'see `git status` in the vault'}"

    def refuse(self, verb: str) -> None:
        if verb in LOCK_EXEMPT or not self.locked():
            return
        msg = self.message() or LOCK_HINT
        raise VaultLockedError(msg, hint="run `a2kay sync` once the markers are gone", details={"files": list(self.conflicted())})
