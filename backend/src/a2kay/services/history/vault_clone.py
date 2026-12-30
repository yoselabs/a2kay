from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING

import git_porcelain as git
import git_porcelain.lfs as git_lfs

from a2kay.core.typed_errors import GitError, InvalidArgumentError, NotAVaultError
from a2kay.core.vault.vault_format import FORMAT_FILE, VAULT_FORMAT, parse_format, read_format
from a2kay.services.history.commits import SERVER_COMMIT_CONFIG

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

log = logging.getLogger(__name__)

REMOTE_ENV = "A2KAY_VAULT_REMOTE"
SSH_KEY_ENV = "A2KAY_VAULT_SSH_KEY"
SSH_KEY_FILE_ENV = "A2KAY_VAULT_SSH_KEY_FILE"

GITHUB_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n"

_RECEIVING = re.compile(r"Receiving objects:\s+\d+% \((\d+)/(\d+)\)")
_REDIRECTS = frozenset({"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"})


@dataclass(frozen=True)
class VaultSource:
    """Where a deployment's vault comes from: its remote and the key to reach it, from the environment."""

    remote: str | None
    ssh_key: str | None

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> VaultSource:
        return cls(remote=environ.get(REMOTE_ENV, "").strip() or None, ssh_key=_key_from(environ))

    def require_key_for_remote(self) -> None:
        if self.remote is not None and self.ssh_key is None and _is_ssh(self.remote):
            msg = (
                f"{REMOTE_ENV} is an ssh remote and neither {SSH_KEY_ENV} nor {SSH_KEY_FILE_ENV} is set: "
                "the clone and every sync could not log in"
            )
            raise InvalidArgumentError(msg, hint=f"set {SSH_KEY_FILE_ENV} to the deploy key's file (a compose secret), or {SSH_KEY_ENV}")


def _is_ssh(remote: str) -> bool:
    if remote.startswith(("ssh://", "git+ssh://")):
        return True
    if "://" in remote or remote.startswith(("/", ".")):
        return False
    head, colon, _tail = remote.partition(":")
    return bool(colon) and "/" not in head


def _key_from(environ: Mapping[str, str]) -> str | None:
    text, named = environ.get(SSH_KEY_ENV, "").strip(), environ.get(SSH_KEY_FILE_ENV, "").strip()
    if not named:
        return text or None
    if text:
        msg = f"set only one of {SSH_KEY_ENV} and {SSH_KEY_FILE_ENV}: both name the deploy key"
        raise InvalidArgumentError(msg, hint=f"unset {SSH_KEY_ENV}; the file is the safer of the two")
    try:
        from_file = Path(named).read_text(encoding="utf-8").strip()
    except OSError as exc:
        msg = f"{SSH_KEY_FILE_ENV} names {named}, which cannot be read: {exc.strerror or exc}"
        raise InvalidArgumentError(msg, hint="mount the secret there, readable by uid 1000", details={"path": named}) from exc
    if not from_file:
        msg = f"{SSH_KEY_FILE_ENV} names {named}, which is empty"
        raise InvalidArgumentError(msg, hint="the file holds the private key in OpenSSH format", details={"path": named})
    return from_file


def is_empty(vault: Path) -> bool:
    return not vault.exists() or (vault.is_dir() and not any(vault.iterdir()))


def install_deploy_key(key: str, folder: Path) -> str:
    text = key.strip().replace("\r\n", "\n")
    if "\n" not in text:
        text = text.replace("\\n", "\n")
    folder.mkdir(parents=True, exist_ok=True)
    key_path, hosts_path = folder / "deploy_key", folder / "known_hosts"
    _write_private(key_path, text + "\n")
    _ = hosts_path.write_text(GITHUB_KNOWN_HOSTS, encoding="utf-8")
    return shlex.join(
        [
            "ssh",
            "-i",
            str(key_path),
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            f"UserKnownHostsFile={hosts_path}",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "BatchMode=yes",
        ]
    )


def _write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        os.fchmod(out.fileno(), 0o600)
        _ = out.write(text)


def refuse_empty(vault: Path) -> NotAVaultError:
    msg = f"the vault folder {vault} is empty and {REMOTE_ENV} is not set: there is nothing to clone, and a server never makes a vault"
    return NotAVaultError(msg, hint=f"set {REMOTE_ENV} to the vault's repository, or run `a2kay init` there", details={"vault": str(vault)})


def clone_vault(remote: str, vault: Path, *, progress: Callable[[int, int], None] | None = None) -> None:
    vault.parent.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _REDIRECTS}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"})
    _ = env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    argv = ["git", "-c", "core.hooksPath=/dev/null", "clone", "--progress", "--origin", "origin", "--", remote, str(vault)]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env) as proc:
        tail = _read_progress(proc.stderr, progress)
    if proc.returncode != 0:
        msg = f"cloning the vault from {REMOTE_ENV} failed: {tail.strip() or f'git exited {proc.returncode}'}"
        raise GitError(msg, details={"command": "git clone"})
    if git.upstream(vault, ambient=os.environ) is None:
        msg = f"the repository {REMOTE_ENV} names has no branch to serve"
        raise GitError(msg, hint="push the vault to it first", details={"command": "git clone"})
    if git_lfs.lfs_setup(vault, ambient=os.environ):
        git_lfs.lfs_fetch(vault, "origin", "HEAD", config=SERVER_COMMIT_CONFIG, ambient=os.environ)
        git_lfs.lfs_checkout(vault, ambient=os.environ)
    else:
        log.warning("git-lfs is not installed: attachments stay LFS pointers until it is")


def fast_forward_older_vault(vault: Path) -> bool:
    recorded = read_format(vault)
    if recorded is None or recorded >= VAULT_FORMAT or not git.is_repo(vault):
        return False
    try:
        upstream = git.upstream(vault, ambient=os.environ)
        if upstream is None:
            return False
        remote = upstream.partition("/")[0]
        git.fetch(vault, remote, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
        if parse_format(git.try_git(vault, "show", f"{upstream}:.a2kay/{FORMAT_FILE}", ambient=os.environ)) != VAULT_FORMAT:
            return False
        lfs = git_lfs.lfs_setup(vault, ambient=os.environ)
        if lfs:
            git_lfs.lfs_fetch(vault, remote, upstream, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
        git.merge_ff(vault, upstream, ambient=os.environ)
        if lfs:
            git_lfs.lfs_checkout(vault, ambient=os.environ)
    except git.GitError as exc:
        log.warning("the vault records format %s and was not fast-forwarded from its upstream: %s", recorded, type(exc).__name__)
        return False
    log.info("the vault recorded format %s; fast-forwarded it to its upstream, which is in format %s", recorded, VAULT_FORMAT)
    return True


def upstream_format(vault: Path) -> int | None:
    upstream = git.upstream(vault, ambient=os.environ)
    if upstream is None:
        return None
    git.fetch(vault, upstream.partition("/")[0], config=SERVER_COMMIT_CONFIG, ambient=os.environ)
    return parse_format(git.try_git(vault, "show", f"{upstream}:.a2kay/{FORMAT_FILE}", ambient=os.environ))


def _read_progress(stream: IO[bytes] | None, progress: Callable[[int, int], None] | None) -> str:
    if stream is None:
        return ""
    lines: list[str] = []
    buffer = b""
    while chunk := os.read(stream.fileno(), 4096):
        buffer += chunk
        *done, buffer = re.split(rb"[\r\n]", buffer)
        for raw in done:
            line = raw.decode("utf-8", "replace").strip()
            match = _RECEIVING.search(line)
            if match is not None:
                if progress is not None:
                    progress(int(match[1]), int(match[2]))
            elif line:
                lines = [*lines[-9:], line]
    return "\n".join([*lines, buffer.decode("utf-8", "replace").strip()])


__all__ = [
    "GITHUB_KNOWN_HOSTS",
    "REMOTE_ENV",
    "SSH_KEY_ENV",
    "SSH_KEY_FILE_ENV",
    "VaultSource",
    "clone_vault",
    "fast_forward_older_vault",
    "install_deploy_key",
    "is_empty",
    "refuse_empty",
    "upstream_format",
]
