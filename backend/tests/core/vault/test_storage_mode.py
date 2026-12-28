"""Where a vault lives against how it says it is stored (ADR 0046 section 5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import StorageModeError, VaultFormatError
from a2kay.core.vault.storage_mode import require_storage, storage_problem, sync_service

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("relative", "service"),
    [
        ("Library/Mobile Documents/com~apple~CloudDocs/Vault", "icloud"),
        ("Library/CloudStorage/Dropbox/Vault", "dropbox"),
        ("Library/CloudStorage/GoogleDrive-me@example.com/Vault", "google-drive"),
        ("Library/CloudStorage/OneDrive-Acme/Vault", "onedrive"),
        ("Library/CloudStorage/SomethingElse/Vault", "cloud-storage"),
        ("Dropbox/Vault", "dropbox"),
        ("Knowledge/Vault", None),
        ("Documents/Vault", None),
    ],
)
def test_the_service_a_folder_is_inside(tmp_path: Path, relative: str, service: str | None) -> None:
    assert sync_service(tmp_path / relative, tmp_path) == service


def test_a_syncthing_folder_is_known_by_its_marker(tmp_path: Path) -> None:
    (tmp_path / "Sync" / ".stfolder").mkdir(parents=True)
    assert sync_service(tmp_path / "Sync" / "Vault", tmp_path) == "syncthing"


def test_a_git_vault_in_a_synced_folder_is_refused(tmp_path: Path) -> None:
    vault = tmp_path / "Dropbox" / "Vault"
    with pytest.raises(StorageModeError) as caught:
        require_storage(vault, "git", tmp_path)
    assert isinstance(caught.value, VaultFormatError)
    assert caught.value.details["service"] == "dropbox"


def test_a_synced_vault_with_git_history_is_refused(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    (vault / ".git").mkdir(parents=True)
    assert "holds a .git" in (storage_problem(vault, "icloud", tmp_path) or "")


def test_a_synced_vault_in_another_service_is_refused(tmp_path: Path) -> None:
    vault = tmp_path / "Dropbox" / "Vault"
    assert "inside dropbox" in (storage_problem(vault, "icloud", tmp_path) or "")


@pytest.mark.parametrize(("relative", "storage"), [("Knowledge/Vault", "git"), ("Dropbox/Vault", "dropbox"), ("Work/repo/vault", "repo")])
def test_a_vault_that_matches_where_it_lives_starts(tmp_path: Path, relative: str, storage: str) -> None:
    require_storage(tmp_path / relative, storage, tmp_path)
