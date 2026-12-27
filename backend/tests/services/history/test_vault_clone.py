"""A deployment's deploy key and the empty-folder test (ADR 0066 decision 3).

The clone itself is the use-case scenarios' (tests/usecases/owner/serve_a_vault_cloned_from_its_remote.feature),
against a local bare remote; SSH never runs in the gate, so the key's file and command are checked here.
"""

from __future__ import annotations

import shlex
import stat
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.history.vault_clone import GITHUB_KNOWN_HOSTS, VaultSource, install_deploy_key, is_empty

if TYPE_CHECKING:
    from pathlib import Path

_KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\nZmFrZS1rZXktZm9yLXRlc3Rz\n-----END OPENSSH PRIVATE KEY-----\n"


@pytest.mark.parametrize(
    "delivered",
    [
        pytest.param(_KEY, id="literal-newlines"),
        pytest.param(_KEY.strip().replace("\n", "\\n"), id="escaped-newlines"),
        pytest.param(_KEY.replace("\n", "\r\n"), id="crlf"),
    ],
)
def test_the_key_is_written_private_and_every_git_ssh_call_uses_only_it(tmp_path: Path, delivered: str) -> None:
    folder = tmp_path / "ssh"
    command = shlex.split(install_deploy_key(delivered, folder))

    key_path, hosts_path = folder / "deploy_key", folder / "known_hosts"
    assert key_path.read_text(encoding="utf-8") == _KEY
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600
    assert hosts_path.read_text(encoding="utf-8") == GITHUB_KNOWN_HOSTS
    assert command[:3] == ["ssh", "-i", str(key_path)]
    options = {command[i + 1] for i, arg in enumerate(command) if arg == "-o"}
    assert options == {"IdentitiesOnly=yes", f"UserKnownHostsFile={hosts_path}", "StrictHostKeyChecking=yes", "BatchMode=yes"}


def test_a_key_already_there_is_rewritten_and_made_private_again(tmp_path: Path) -> None:
    folder = tmp_path / "ssh"
    folder.mkdir()
    old = folder / "deploy_key"
    _ = old.write_text("stale", encoding="utf-8")
    old.chmod(0o644)

    _ = install_deploy_key(_KEY, folder)

    assert old.read_text(encoding="utf-8") == _KEY
    assert stat.S_IMODE(old.stat().st_mode) == 0o600


def test_the_pinned_host_is_githubs_ed25519_key() -> None:
    host, kind, _key = GITHUB_KNOWN_HOSTS.split()
    assert (host, kind) == ("github.com", "ssh-ed25519")


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({}, VaultSource(remote=None, ssh_key=None)),
        ({"A2KAY_VAULT_REMOTE": " ", "A2KAY_VAULT_SSH_KEY": ""}, VaultSource(remote=None, ssh_key=None)),
        (
            {"A2KAY_VAULT_REMOTE": "git@github.com:acme/vault.git", "A2KAY_VAULT_SSH_KEY": _KEY},
            VaultSource("git@github.com:acme/vault.git", _KEY.strip()),
        ),
    ],
)
def test_the_source_is_read_from_the_environment_blank_as_unset(environ: dict[str, str], expected: VaultSource) -> None:
    assert VaultSource.from_env(environ) == expected


@pytest.mark.parametrize(("make", "empty"), [("missing", True), ("empty folder", True), ("hidden file", False), ("a file", False)])
def test_only_a_missing_or_empty_folder_is_empty(tmp_path: Path, make: str, empty: bool) -> None:
    vault = tmp_path / "vault"
    if make != "missing":
        vault.mkdir()
    if make == "hidden file":
        _ = (vault / ".keep").write_text("", encoding="utf-8")
    if make == "a file":
        _ = (vault / "README.md").write_text("x", encoding="utf-8")
    assert is_empty(vault) is empty


def test_the_key_is_read_from_the_file_named_by_the_file_variant(tmp_path: Path) -> None:
    secret = tmp_path / "deploy_key"
    _ = secret.write_text(_KEY, encoding="utf-8")
    source = VaultSource.from_env({"A2KAY_VAULT_REMOTE": "ssh://example.test/vault.git", "A2KAY_VAULT_SSH_KEY_FILE": str(secret)})
    assert source == VaultSource("ssh://example.test/vault.git", _KEY.strip())


def test_a_blank_file_variant_is_unset() -> None:
    assert VaultSource.from_env({"A2KAY_VAULT_SSH_KEY_FILE": " "}).ssh_key is None
    assert VaultSource.from_env({"A2KAY_VAULT_SSH_KEY_FILE": "", "A2KAY_VAULT_SSH_KEY": _KEY}).ssh_key == _KEY.strip()


@pytest.mark.parametrize("make", ["missing", "empty"])
def test_a_file_variant_that_names_nothing_usable_is_refused_with_its_path(tmp_path: Path, make: str) -> None:
    secret = tmp_path / "deploy_key"
    if make == "empty":
        _ = secret.write_text("\n", encoding="utf-8")
    with pytest.raises(InvalidArgumentError, match="A2KAY_VAULT_SSH_KEY_FILE") as refused:
        _ = VaultSource.from_env({"A2KAY_VAULT_SSH_KEY_FILE": str(secret)})
    assert str(secret) in str(refused.value)


def test_both_variants_set_is_refused_rather_than_one_silently_winning(tmp_path: Path) -> None:
    secret = tmp_path / "deploy_key"
    _ = secret.write_text(_KEY, encoding="utf-8")
    with pytest.raises(InvalidArgumentError, match="only one of"):
        _ = VaultSource.from_env({"A2KAY_VAULT_SSH_KEY": _KEY, "A2KAY_VAULT_SSH_KEY_FILE": str(secret)})


@pytest.mark.parametrize(
    "remote", ["ssh://user@example.test/acme/vault.git", "user@example.test:acme/vault.git", "example.test:acme/vault.git"]
)
def test_an_ssh_remote_without_a_key_is_refused_naming_both_variables(remote: str) -> None:
    source = VaultSource.from_env({"A2KAY_VAULT_REMOTE": remote})
    with pytest.raises(InvalidArgumentError) as refused:
        source.require_key_for_remote()
    text = str(refused.value)
    assert "A2KAY_VAULT_SSH_KEY" in text
    assert "A2KAY_VAULT_SSH_KEY_FILE" in text
    assert remote not in text


@pytest.mark.parametrize("remote", ["https://example.test/acme/vault.git", "/srv/vault.git", "file:///srv/vault.git", None])
def test_a_remote_that_needs_no_key_is_accepted_without_one(remote: str | None) -> None:
    VaultSource(remote=remote, ssh_key=None).require_key_for_remote()


def test_an_ssh_remote_with_a_key_is_accepted() -> None:
    VaultSource("user@example.test:acme/vault.git", _KEY).require_key_for_remote()
