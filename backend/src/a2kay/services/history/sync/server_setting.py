from __future__ import annotations

from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_text

from a2kay.core.vault.merge_switch import record_merge_on

if TYPE_CHECKING:
    from pathlib import Path

MARKER = "a2kay-sync-merge"
REFUSAL = "the server uses record sync; start the server, or set A2KAY_SYNC_MERGE=records before running a2kay sync"


def remember(vault: Path) -> None:
    directory = git.git_dir(vault)
    if directory is None:
        return
    marker = directory / MARKER
    if record_merge_on():
        atomic_write_text(marker, "records\n")
    else:
        marker.unlink(missing_ok=True)


def mismatch(vault: Path) -> bool:
    if record_merge_on():
        return False
    directory = git.git_dir(vault)
    return directory is not None and (directory / MARKER).is_file()
