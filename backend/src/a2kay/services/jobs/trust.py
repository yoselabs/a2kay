"""Per-vault-per-machine job trust (ADR 0018) — a2kay's policy over ``dir-trust``.

A cloned vault may carry hostile jobs, so jobs are inert until the operator trusts the
vault on this machine. Trust is keyed by vault path and a hash over the vault's ``*.py``
job files; editing or adding any job changes the hash and silently invalidates the grant
(direnv-style). The record lives under ``$A2KAY_CONFIG_HOME`` — never inside the vault or
its git history. The mechanism is ``dir-trust``; this module fixes the pattern and turns
an unusable trust file into ``trust_required``.
"""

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
    """The hash a grant records over ``jobs_dir``'s job files."""
    return dir_trust.folder_hash(jobs_dir, _JOBS)


class TrustStore:
    """The machine-local trust file (``trust.yml``) for vaults' jobs."""

    def __init__(self, trust_path: Path) -> None:
        self._store = dir_trust.TrustStore(trust_path)

    def grant(self, vault_root: Path, jobs_dir: Path) -> None:
        with _translated(vault_root):
            self._store.grant(vault_root, jobs_dir, pattern=_JOBS)

    def revoke(self, vault_root: Path) -> bool:
        with _translated(vault_root):
            return self._store.revoke(vault_root)

    def is_trusted(self, vault_root: Path, jobs_dir: Path) -> bool:
        """True only if a grant exists AND the recorded hash still matches."""
        with _translated(vault_root):
            return self._store.is_trusted(vault_root, jobs_dir, pattern=_JOBS)


@contextlib.contextmanager
def _translated(vault_root: Path) -> Generator[None]:
    """The one place ``TrustStoreError`` becomes a2kay's ``trust_required``."""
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
