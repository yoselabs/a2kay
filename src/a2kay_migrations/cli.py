"""``a2kay migrate``: bring an older vault's own files up to the ontology this a2kay ships."""

from __future__ import annotations

import argparse
from pathlib import Path

from a2kay.core.layout import VaultLayout
from a2kay.core.vault_format import VAULT_FORMAT, format_problem, read_format
from a2kay_migrations.bibliography import extract_shared_sources
from a2kay_migrations.migrate import legacy_marker, migrate_vault, plan_migration, rename_legacy_marker

DESCRIPTION = "Bring an older vault's a2kay files up to date with this version (idempotent)."


def run(argv: list[str]) -> None:
    """Parse the flags of ``a2kay migrate`` (``argv`` without the verb) and run it on the vault."""
    parser = argparse.ArgumentParser(prog="a2kay migrate", description=DESCRIPTION)
    parser.add_argument("--vault", type=Path, default=None, help="the vault to migrate (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    parser.add_argument("--dry-run", action="store_true", help="print what migrating would change; write nothing")
    parser.add_argument(
        "--refresh-jobs",
        action="store_true",
        help="replace the vault's bundled job copies that differ from the shipped ones (default: report them)",
    )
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
            plan_migration(layout, say, refresh_jobs=args.refresh_jobs, refresh_ontology=args.refresh_ontology)
            if args.extract_sources:
                extract_shared_sources(layout, say)
        else:
            say("dry run: this folder is not a vault; nothing to migrate")
        return
    rename_legacy_marker(layout)
    if not layout.is_vault():
        msg = f"a2kay: {layout.vault_root} is not an a2kay vault (run `a2kay init`)"
        raise SystemExit(msg)
    migrate_vault(layout, say, refresh_jobs=args.refresh_jobs, refresh_ontology=args.refresh_ontology)
    if args.extract_sources:
        extract_shared_sources(layout, say, apply=args.apply)
    print(f"a2kay: migrated the knowledge base at {layout.vault_root}")


def _say(sentence: str) -> None:
    print(f"a2kay: {sentence}")
