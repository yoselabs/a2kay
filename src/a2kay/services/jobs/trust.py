"""Per-vault-per-machine job trust (ADR 0018).

A cloned vault may carry hostile jobs, so jobs are inert until the operator
trusts the vault on this machine. Trust is keyed by vault path and a content
hash over the vault's job set; editing or adding any job changes the hash and
silently invalidates the grant (direnv-style). The record lives under
``$A2KAY_CONFIG_HOME`` — NEVER inside the vault or its git history.
"""

from __future__ import annotations

import hashlib
import io
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from ruamel.yaml import YAML

if TYPE_CHECKING:
    from pathlib import Path

_yaml = YAML(typ="safe")


def jobs_hash(jobs_dir: Path) -> str:
    """SHA-256 over the canonicalized concatenation of all ``*.py`` in jobs_dir.

    Sorted by relative name so the hash is order-independent; each file's bytes
    are length-prefixed by its name to avoid boundary ambiguity. An absent or
    empty jobs dir hashes to a stable "empty" digest.
    """
    h = hashlib.sha256()
    if jobs_dir.exists():
        for path in sorted(jobs_dir.glob("*.py"), key=lambda p: p.name):
            h.update(path.name.encode("utf-8"))
            h.update(b"\0")
            h.update(path.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


class TrustStore:
    """Reads/writes the machine-local trust file (``trust.yml``)."""

    def __init__(self, trust_path: Path) -> None:
        self._path = trust_path

    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        data = _yaml.load(self._path.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else {}

    def _save(self, data: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic: a torn write to the trust store leaves a vault that was granted
        # looking untrusted, so its jobs stop running until someone grants it again.
        buf = io.StringIO()
        _yaml.dump(data, buf)
        atomic_write_text(self._path, buf.getvalue())

    def grant(self, vault_root: Path, jobs_dir: Path) -> None:
        data = self._load()
        data[str(vault_root.resolve())] = jobs_hash(jobs_dir)
        self._save(data)

    def revoke(self, vault_root: Path) -> bool:
        data = self._load()
        removed = data.pop(str(vault_root.resolve()), None)
        self._save(data)
        return removed is not None

    def is_trusted(self, vault_root: Path, jobs_dir: Path) -> bool:
        """True only if a grant exists AND the recorded hash still matches."""
        recorded = self._load().get(str(vault_root.resolve()))
        return recorded is not None and recorded == jobs_hash(jobs_dir)


__all__ = ["TrustStore", "jobs_hash"]
