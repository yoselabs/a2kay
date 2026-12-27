"""Migrate an older vault at serve start, when that loses nothing and nothing is in the way (epic a2kay-0fw0, design 3).

``a2kay serve`` calls :func:`migrate_older_vault` after the fast-forward and before the format guard. A vault recorded
in an older format is migrated, as ``a2kay migrate`` does (tag ``HEAD``, one commit naming the format, a push), only when
every condition holds: the vault is under git, no merge waits on a person, the tree is clean, no other a2kay serves the
vault, the upstream is reachable and not newer than this a2kay, and the plan is lossless with no open question. Any other
case raises :class:`~a2kay.core.typed_errors.VaultFormatError` naming what to do, and writes nothing.
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

import git_porcelain as git
import git_porcelain.lfs as git_lfs

from a2kay.core.typed_errors import VaultFormatError
from a2kay.core.vault.owner_lock import OwnerLock
from a2kay.core.vault.vault_format import VAULT_FORMAT, read_format
from a2kay.services.history.commits import SERVER_COMMIT_CONFIG
from a2kay.services.history.migration_notice import raise_notice, sentence
from a2kay.services.history.sync import MergeLock
from a2kay.services.history.vault_clone import upstream_format
from a2kay_migrations.cli import migrate_unattended
from a2kay_migrations.migrate import classify_migration, legacy_marker

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from a2kay.core.vault.layout import VaultLayout

log = logging.getLogger(__name__)

#: How many files a refusal names before it says "and N more".
SHOWN = 10


def migrate_older_vault(layout: VaultLayout, say: Callable[[str], None] = log.info) -> bool:
    """Migrate the vault when it records an older format and it is safe to; True when it did.

    False when there is nothing to do (current, newer or not a vault: the format guard decides). Raises
    ``VaultFormatError`` when a condition fails, ``OwnerConflictError`` when another a2kay serves the vault."""
    vault, recorded = layout.vault_root, read_format(layout.vault_root)
    if (recorded is not None and recorded >= VAULT_FORMAT) or not (layout.is_vault() or legacy_marker(layout).is_file()):
        return False
    layout.owner_lock.parent.mkdir(parents=True, exist_ok=True)
    owner = OwnerLock.acquire(layout.owner_lock, vault=vault)
    try:
        _require_safe(layout, recorded)
        plan = classify_migration(layout, lambda _sentence: None)
        if not plan.lossless:
            raise _refusal(layout, recorded, f"the plan is lossy: {_listed(plan.lossy)}")
        if plan.questions:
            raise _refusal(layout, recorded, f"the plan has {len(plan.questions)} question(s) only the owner can answer")
        before = git.head(vault, ambient=os.environ)
        try:
            asked = migrate_unattended(layout, recorded, say)
        except SystemExit as exc:  # a refusal before any change: the tag could not be made
            raise _refusal(layout, recorded, str(exc.code)) from exc
        if asked:
            raise _refusal(layout, recorded, "a step asked a question after the plan had none; the run is written but not committed")
        _raise_notice(layout, recorded, before)
        _push(layout, say)
    finally:
        owner.release()
    return True


def _require_safe(layout: VaultLayout, recorded: int | None) -> None:
    vault = layout.vault_root
    if not git.is_repo(vault):
        raise _refusal(layout, recorded, "the vault is not under git, so a migration would have no state to roll back to")
    lock = MergeLock(vault, layout.history_status_path)
    if lock.locked():
        files = ", ".join(lock.conflicted()) or "see `git status` in the vault"
        raise _refusal(layout, recorded, f"a merge waits on a person (conflict lock): {files}; resolve it, then run `a2kay sync`")
    try:
        dirty = git.dirty_rels(vault, ambient=os.environ)
    except git.GitError as exc:
        raise _refusal(layout, recorded, f"the vault's state cannot be read ({exc})") from exc
    if dirty:
        raise _refusal(layout, recorded, f"the vault has {len(dirty)} uncommitted change(s): {_listed(dirty)}; commit or sync them first")
    try:
        theirs = upstream_format(vault)
    except git.GitError as exc:
        raise _refusal(layout, recorded, f"the upstream cannot be fetched, so its format is unknown ({exc})") from exc
    if theirs == VAULT_FORMAT:
        # The fast-forward before this would have taken it: the vault has diverged, and a migration of its own would not converge.
        raise _refusal(
            layout, recorded, "the upstream is already in this format but the vault could not be fast-forwarded to it (diverged)"
        )
    if theirs is not None and theirs > VAULT_FORMAT:
        raise _refusal(layout, recorded, f"the upstream is in format {theirs}, written by a newer a2kay; update a2kay and restart")


def _raise_notice(layout: VaultLayout, recorded: int | None, before: str) -> None:
    """Leave the next agent session one sentence: the format change, the files it touched, the commit that holds it."""
    vault = layout.vault_root
    after = git.head(vault, ambient=os.environ)
    names = git.run_git(vault, "diff", "--name-only", before, after, ambient=os.environ) if after != before else ""
    raise_notice(layout.history_status_path, sentence(recorded, VAULT_FORMAT, len(names.split()), after))


def _push(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Push the migration commit, as history sync does; a failed push is said, and history sync retries it."""
    vault = layout.vault_root
    try:
        upstream = git.upstream(vault, ambient=os.environ)
        if upstream is None:
            return
        if git_lfs.lfs_setup(vault, ambient=os.environ):
            git_lfs.lfs_push(vault, upstream.partition("/")[0], "HEAD", config=SERVER_COMMIT_CONFIG, ambient=os.environ)
        git.push(vault, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
    except git.GitError as exc:
        say(f"the migration is committed but not pushed ({exc}); history sync pushes it later")
        return
    say("pushed the migration to the upstream")


def _listed(rows: Sequence[str]) -> str:
    shown = ", ".join(rows[:SHOWN])
    return shown + (f" and {len(rows) - SHOWN} more" if len(rows) > SHOWN else "")


def _refusal(layout: VaultLayout, recorded: int | None, why: str) -> VaultFormatError:
    msg = (
        f"the vault is in format {'none' if recorded is None else recorded} and this a2kay reads format {VAULT_FORMAT}, "
        f"but it needs a supervised migration: {why}. Run `a2kay migrate --dry-run --vault {layout.vault_root}`, read it, "
        f"then `a2kay migrate --vault {layout.vault_root}`"
    )
    return VaultFormatError(
        msg,
        hint="a lossless plan on a clean vault no other a2kay serves runs by itself at start; this one does not",
        details={"vault": str(layout.vault_root), "vault_format": recorded, "code_format": VAULT_FORMAT},
    )
