"""Where a vault lives and how it is stored (ADR 0046 section 5).

``storage`` in ``.a2kay/config.yml`` says how a vault keeps its history: ``git`` (the default), ``repo`` (a vault
folder in a project repository: the repository's git is the history), or a synced folder with no git
(``icloud``, ``dropbox``, ``syncthing``). git's own FAQ says never to sync a repository with a cloud service, so a
git vault inside a synced folder is refused, and so is git history inside a vault that says it is synced.

The folder is judged by its path alone (and a ``.stfolder`` marker for Syncthing): a service this cannot see is not
refused. Once a vault records its storage, the record wins; a contradiction refuses the start with the reason.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from a2kay.core.typed_errors import StorageModeError

#: The values of ``storage``.
STORAGE_MODES: Final = ("git", "repo", "icloud", "dropbox", "syncthing")

#: The modes whose vault is a synced folder with no git.
SYNCED_MODES: Final = frozenset({"icloud", "dropbox", "syncthing"})

#: A service name Claude-visible in ``~/Library/CloudStorage/<Service>-<account>``, by folder-name prefix.
_CLOUD_STORAGE: Final = (("Dropbox", "dropbox"), ("GoogleDrive", "google-drive"), ("OneDrive", "onedrive"), ("Box", "box"))


def sync_service(path: Path, home: Path) -> str | None:
    """The synced-folder service ``path`` is inside, or ``None``: ``icloud``, ``dropbox``, ``syncthing``,
    ``google-drive``, ``onedrive``, ``box``, or ``cloud-storage`` for another File Provider folder."""
    where = path.expanduser().absolute()
    home = home.absolute()
    try:
        under = where.relative_to(home).parts
    except ValueError:
        under = ()
    if under[:2] == ("Library", "Mobile Documents"):
        return "icloud"
    if under[:2] == ("Library", "CloudStorage") and len(under) > 2:
        name = under[2]
        return next(
            (svc for prefix, svc in _CLOUD_STORAGE if name.startswith(prefix)), "icloud" if name.startswith("iCloud") else "cloud-storage"
        )
    if under[:1] == ("Dropbox",):
        return "dropbox"
    for folder in (where, *where.parents):
        if (folder / ".stfolder").exists():
            return "syncthing"
        if folder == home:
            break
    return None


def storage_problem(vault_root: Path, storage: str, home: Path) -> str | None:
    """Why ``storage`` contradicts where ``vault_root`` is, or ``None`` when it does not."""
    service = sync_service(vault_root, home)
    has_git = (vault_root / ".git").exists()
    if storage == "git" and service is not None:
        return (
            f"this vault keeps its history in git, and its folder is inside a synced folder ({service}). git's FAQ: never sync a "
            "repository with a cloud service. Move the vault to a plain folder, such as ~/Knowledge/Vault."
        )
    if storage in SYNCED_MODES and has_git:
        return f"this vault says storage: {storage} (a synced folder, no git), and its folder holds a .git. Remove one of the two."
    if storage in SYNCED_MODES and service is not None and service != storage:
        return (
            f"this vault says storage: {storage}, and its folder is inside {service}. Fix `storage` in .a2kay/config.yml or move the vault."
        )
    return None


def require_storage(vault_root: Path, storage: str, home: Path | None = None) -> None:
    """Raise :class:`StorageModeError` when the vault's recorded storage contradicts its folder."""
    problem = storage_problem(vault_root, storage, home if home is not None else Path.home())
    if problem is not None:
        raise StorageModeError(
            problem,
            hint="storage is set in .a2kay/config.yml",
            details={"vault": str(vault_root), "storage": storage, "service": sync_service(vault_root, home or Path.home())},
        )


__all__ = ["STORAGE_MODES", "SYNCED_MODES", "require_storage", "storage_problem", "sync_service"]
