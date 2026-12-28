from __future__ import annotations

from pathlib import Path
from typing import Final

from a2kay.core.typed_errors import StorageModeError

STORAGE_MODES: Final = ("git", "repo", "icloud", "dropbox", "syncthing")

SYNCED_MODES: Final = frozenset({"icloud", "dropbox", "syncthing"})

_CLOUD_STORAGE: Final = (("Dropbox", "dropbox"), ("GoogleDrive", "google-drive"), ("OneDrive", "onedrive"), ("Box", "box"))


def sync_service(path: Path, home: Path) -> str | None:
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
    problem = storage_problem(vault_root, storage, home if home is not None else Path.home())
    if problem is not None:
        raise StorageModeError(
            problem,
            hint="storage is set in .a2kay/config.yml",
            details={"vault": str(vault_root), "storage": storage, "service": sync_service(vault_root, home or Path.home())},
        )


__all__ = ["STORAGE_MODES", "SYNCED_MODES", "require_storage", "storage_problem", "sync_service"]
