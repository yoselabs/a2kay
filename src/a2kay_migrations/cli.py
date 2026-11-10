"""``a2kay migrate``: bring an older vault's own files up to the ontology this a2kay ships."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.layout import VaultLayout
from a2kay.core.vault_format import VAULT_FORMAT, format_problem, read_format
from a2kay_migrations.bibliography import extract_shared_sources
from a2kay_migrations.migrate import legacy_marker, migrate_vault, plan_migration, rename_legacy_marker

if TYPE_CHECKING:
    from collections.abc import Callable

DESCRIPTION = "Bring an older vault's a2kay files up to date with this version (idempotent)."


def run(argv: list[str]) -> None:
    """Parse the flags of ``a2kay migrate`` (``argv`` without the verb) and run it on the vault."""
    parser = argparse.ArgumentParser(prog="a2kay migrate", description=DESCRIPTION)
    parser.add_argument("--vault", type=Path, default=None, help="the vault to migrate (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    parser.add_argument("--dry-run", action="store_true", help="print what migrating would change; write nothing")
    parser.add_argument(
        "--refresh-ontology",
        nargs="*",
        default=None,
        metavar="KIND",
        help=(
            "replace the vault's copies of shipped kinds with the shipped ones, even where you edited them (no KIND: every one that "
            "differs). `prompt` names that seed file, which a bare use never replaces; `constitution.md` holds only your own "
            "rules and is never replaced. "
            "Without it, a copy you did not edit is refreshed and an edited one is reported and kept"
        ),
    )
    parser.add_argument(
        "--extract-sources",
        action="store_true",
        help=(
            "also promote the citations of hand-written bibliographies (sources.md, references.md) that two or more folders cite "
            "to `source` entities; only reports them unless --apply"
        ),
    )
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="migrate a version-controlled vault that has uncommitted changes (to finish an interrupted migration)",
    )
    parser.add_argument("--apply", action="store_true", help="with --extract-sources: create the entities (default: report only)")
    args = parser.parse_args(argv)
    if args.apply and not args.extract_sources:
        parser.error("--apply goes with --extract-sources")
    layout = VaultLayout.resolve(args.instance, args.vault, args.config)
    say = _say
    recorded = read_format(layout.vault_root)
    if recorded is not None and recorded > VAULT_FORMAT:
        # Migrating forward only: stamping an older number would hide that a newer a2kay wrote this vault.
        msg = f"a2kay: {format_problem(recorded)}"
        raise SystemExit(msg)
    if args.dry_run:
        if layout.is_vault() or legacy_marker(layout).is_file():
            plan_migration(layout, say, refresh_ontology=args.refresh_ontology)
            if args.extract_sources:
                extract_shared_sources(layout, say)
        else:
            say("dry run: this folder is not a vault; nothing to migrate")
        return
    if layout.is_vault() or legacy_marker(layout).is_file():
        _tag_before_format_change(layout.vault_root, recorded, allow_dirty=args.allow_dirty, say=say)
    rename_legacy_marker(layout)
    if not layout.is_vault():
        msg = f"a2kay: {layout.vault_root} is not an a2kay vault (run `a2kay init`)"
        raise SystemExit(msg)
    migrate_vault(layout, say, refresh_ontology=args.refresh_ontology)
    _clear_trust_of_an_empty_jobs_folder(layout)
    if args.extract_sources:
        extract_shared_sources(layout, say, apply=args.apply)
    print(f"a2kay: migrated the knowledge base at {layout.vault_root}")


def _clear_trust_of_an_empty_jobs_folder(layout: VaultLayout) -> None:
    """The copies are gone: when no job file of the owner's remains, the vault's trust record covers nothing, so drop it."""
    from a2kay.services.jobs.trust import TrustStore  # noqa: PLC0415 — only a real run, not a dry run, touches the machine's trust

    if not any(layout.jobs_dir.glob("*.py")):
        TrustStore(layout.trust_path).revoke(layout.vault_root)


def _tag_before_format_change(vault: Path, recorded: int | None, *, allow_dirty: bool, say: Callable[[str], None]) -> None:
    """Before a run that changes the vault's format (a step no older a2kay can undo): refuse a version-controlled vault
    with uncommitted changes, then tag its ``HEAD``, so a rollback has a named point (``git reset --hard <tag>``).

    The refusal also covers the rerun of an interrupted migration, whose half-edited files are uncommitted:
    ``--allow-dirty`` finishes it, and the tag it makes is the committed state from before the first attempt.
    A vault that is not under git, or already in this a2kay's format, is left alone."""
    if recorded == VAULT_FORMAT or not git.is_repo(vault):
        return
    try:
        dirty = git.dirty_rels(vault)
    except git.GitError as exc:
        msg = f"a2kay: the vault is under version control but its state cannot be read ({exc}); is git installed? nothing was changed"
        raise SystemExit(msg) from exc
    if dirty and not allow_dirty:
        shown = ", ".join(dirty[:5]) + (f" and {len(dirty) - 5} more" if len(dirty) > 5 else "")
        msg = (
            f"a2kay: the vault has {len(dirty)} uncommitted change(s) ({shown}); commit or sync them first, so the migration "
            "has a state to roll back to, or pass --allow-dirty (to finish a migration that was interrupted)"
        )
        raise SystemExit(msg)
    try:
        head = git.head(vault)
    except git.GitError:
        say("the vault has no commit yet, so there is no state to tag")
        return
    name = f"a2kay/pre-migrate-format-{'none' if recorded is None else recorded}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    try:
        _ = git.run_git(vault, "tag", name, "HEAD")
    except git.GitError as exc:
        # A retry within the same second finds its own tag: the same commit is the same rollback point.
        if _tag_commit(vault, name) == head:
            say(f"the vault's state is already tagged: {name}")
            return
        msg = f"a2kay: could not tag the vault before migrating ({exc}); nothing was changed"
        raise SystemExit(msg) from exc
    say(f"tagged the vault's state before migrating: {name} (to roll back: git reset --hard {name}, with the previous a2kay)")


def _tag_commit(vault: Path, name: str) -> str | None:
    """The commit the tag ``name`` names, or ``None`` when there is no such tag."""
    try:
        return git.run_git(vault, "rev-parse", "--verify", "-q", f"refs/tags/{name}^{{commit}}").strip() or None
    except git.GitError:
        return None


def _say(sentence: str) -> None:
    print(f"a2kay: {sentence}")
