"""A deployment's vault, fetched from its remote: clone an empty folder, or refuse (ADR 0066 decision 3).

A container starts with an empty vault volume. With ``A2KAY_VAULT_REMOTE`` set the server
clones it, LFS objects included, before it opens it; the clone keeps its upstream, so history
sync starts as on any vault. Without a remote an empty folder is refused: a server never
initialises a vault. ``A2KAY_VAULT_SSH_KEY`` is the deploy key the clone and every later
fetch and push go over; the deployment delivers it as an environment variable, or as a file
(``A2KAY_VAULT_SSH_KEY_FILE``, a compose secret) so it stays out of ``docker inspect``.

The shelf's git-porcelain has no clone: :func:`clone_vault` is the one place that runs it.
"""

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

#: The repository an empty vault folder is cloned from (any URL git takes).
REMOTE_ENV = "A2KAY_VAULT_REMOTE"
#: The private deploy key the clone, fetch and push go over: the key's text, not a path.
SSH_KEY_ENV = "A2KAY_VAULT_SSH_KEY"
#: The same key as a file's path (a compose secret, ``/run/secrets/...``), so it never sits in ``docker inspect``.
SSH_KEY_FILE_ENV = "A2KAY_VAULT_SSH_KEY_FILE"

#: github.com's ed25519 host key, as GitHub publishes it in "GitHub's SSH key fingerprints"
#: (docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints)
#: and in https://api.github.com/meta under ``ssh_keys``. Pinned, so the first connection is
#: never trust-on-first-use; when GitHub rotates it, this line changes with it.
GITHUB_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n"

#: ``git clone --progress`` counts the objects it receives: ``Receiving objects:  45% (450/1000)``.
_RECEIVING = re.compile(r"Receiving objects:\s+\d+% \((\d+)/(\d+)\)")
#: Set by git for a hook; inherited, they would point the clone at another repository.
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
        """Refuse an ssh remote with no deploy key: the clone and every sync would fail at the remote, late and obscurely.

        An https or local remote needs none. The message names the variables, never the remote or any value."""
        if self.remote is not None and self.ssh_key is None and _is_ssh(self.remote):
            msg = (
                f"{REMOTE_ENV} is an ssh remote and neither {SSH_KEY_ENV} nor {SSH_KEY_FILE_ENV} is set: "
                "the clone and every sync could not log in"
            )
            raise InvalidArgumentError(msg, hint=f"set {SSH_KEY_FILE_ENV} to the deploy key's file (a compose secret), or {SSH_KEY_ENV}")


def _is_ssh(remote: str) -> bool:
    """True for the forms the VCS reaches over ssh: ``ssh://``, ``user@host:path`` and scp-like ``host:path``."""
    if remote.startswith(("ssh://", "git+ssh://")):
        return True
    if "://" in remote or remote.startswith(("/", ".")):
        return False
    head, colon, _tail = remote.partition(":")
    return bool(colon) and "/" not in head


def _key_from(environ: Mapping[str, str]) -> str | None:
    """The deploy key: the variable's text, or the text of the file ``A2KAY_VAULT_SSH_KEY_FILE`` names; both is refused."""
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
    """True when ``vault`` is missing or an empty folder: nothing there to serve, so a clone may go in."""
    return not vault.exists() or (vault.is_dir() and not any(vault.iterdir()))


def install_deploy_key(key: str, folder: Path) -> str:
    """Write ``key`` (0600) and github.com's known host into ``folder``; the ``GIT_SSH_COMMAND`` that uses them.

    An env-only secret store often cannot hold newlines, so a key whose lines are joined by a
    literal ``\\n`` is taken as well. Only this key is offered (``IdentitiesOnly``), only the
    pinned host key is accepted, and nothing prompts (``BatchMode``)."""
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
    # Created 0600, and set again when it already existed: ssh refuses a key others can read.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        os.fchmod(out.fileno(), 0o600)
        _ = out.write(text)


def refuse_empty(vault: Path) -> NotAVaultError:
    """The refusal for an empty vault folder with no remote: a server never makes a vault."""
    msg = f"the vault folder {vault} is empty and {REMOTE_ENV} is not set: there is nothing to clone, and a server never makes a vault"
    return NotAVaultError(msg, hint=f"set {REMOTE_ENV} to the vault's repository, or run `a2kay init` there", details={"vault": str(vault)})


def clone_vault(remote: str, vault: Path, *, progress: Callable[[int, int], None] | None = None) -> None:
    """Clone ``remote`` into ``vault`` (missing or empty) with its LFS objects and its upstream.

    The LFS objects are fetched after the checkout, as history sync does: configured in the
    clone's own config, then downloaded and checked out, so no global ``git lfs install`` is
    needed. ``progress`` hears the objects received, as git counts them."""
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
    """Bring a vault recorded in an older format up to its upstream, when the upstream is in this a2kay's format.

    Another machine may have migrated the vault already (a2kay-sk1e): the format guard would refuse
    this copy, yet it only needs the commits. Fetches, then fast-forwards (``--ff-only``): never a merge,
    never a push, never a migration, and nothing at all unless the vault records an older number and its
    upstream records exactly this a2kay's. Any refusal (no upstream, offline, diverged, dirty tree) leaves the
    vault as it was, for the format guard to refuse. True when the vault moved."""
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
        log.warning("the vault records format %s and was not fast-forwarded from its upstream: %s", recorded, exc)
        return False
    log.info("the vault recorded format %s; fast-forwarded it to its upstream, which is in format %s", recorded, VAULT_FORMAT)
    return True


def upstream_format(vault: Path) -> int | None:
    """The format the vault's upstream records after a fetch; ``None`` when it has no upstream or records none.

    Raises ``git.GitError`` when the upstream cannot be fetched: its format is then unknown, not absent."""
    upstream = git.upstream(vault, ambient=os.environ)
    if upstream is None:
        return None
    git.fetch(vault, upstream.partition("/")[0], config=SERVER_COMMIT_CONFIG, ambient=os.environ)
    return parse_format(git.try_git(vault, "show", f"{upstream}:.a2kay/{FORMAT_FILE}", ambient=os.environ))


def _read_progress(stream: IO[bytes] | None, progress: Callable[[int, int], None] | None) -> str:
    """Read git's stderr to its end, reporting the objects received; the last lines, for an error."""
    if stream is None:
        return ""
    lines: list[str] = []
    buffer = b""
    # os.read returns what is there, so a progress line is heard as git redraws it.
    while chunk := os.read(stream.fileno(), 4096):
        buffer += chunk
        # git redraws a progress line with \r and ends it with \n.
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
