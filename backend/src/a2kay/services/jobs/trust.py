from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import dir_trust

from a2kay.core.typed_errors import TrustRequiredError

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

_JOBS = "*.py"


def jobs_hash(jobs_dir: Path) -> str:
    return dir_trust.folder_hash(jobs_dir, _JOBS)


class TrustStore:
    def __init__(self, trust_path: Path) -> None:
        self._store = dir_trust.TrustStore(trust_path)

    def grant(self, vault_root: Path, jobs_dir: Path) -> None:
        with _translated(vault_root):
            self._store.grant(vault_root, jobs_dir, pattern=_JOBS)

    def revoke(self, vault_root: Path) -> bool:
        with _translated(vault_root):
            return self._store.revoke(vault_root)

    def is_trusted(self, vault_root: Path, jobs_dir: Path) -> bool:
        with _translated(vault_root):
            return self._store.is_trusted(vault_root, jobs_dir, pattern=_JOBS)


@contextlib.contextmanager
def _translated(vault_root: Path) -> Generator[None]:
    try:
        yield
    except dir_trust.TrustStoreError as exc:
        msg = f"trust file unusable: {exc}"
        raise TrustRequiredError(
            msg,
            hint=f"repair or remove {exc.path}, then run `a2kay admin trust_vault`",
            details={"vault": str(vault_root)},
        ) from exc


__all__ = ["TrustStore", "jobs_hash"]
