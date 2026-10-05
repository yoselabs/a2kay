"""Migration CLI: validate a manifest, or write it into a vault.

A standalone operational entrypoint, kept off the
router surface — migration is a one-shot admin tool, not part of the daily
agent/MCP surface, and the top-level router count is capped.

Usage::

    python -m a2kay.cli.migrate validate --manifest <dir> [--vault <path>]
    python -m a2kay.cli.migrate write    --manifest <dir> [--vault <path>] [--dry-run]
    python -m a2kay.cli.migrate convert-v2 --report <file> [--vault <path>] [--apply]
    python -m a2kay.cli.migrate link-sources --source <K> --report <file> [--exclude <file>] [--apply]
    python -m a2kay.cli.migrate delta --source <K> --baseline <rev> --report <file> [--exclude <file>]
    python -m a2kay.cli.migrate carry-edits --source <K> --baseline <rev> --report <file> [--apply]
    python -m a2kay.cli.migrate fill-bodies --source <K> --report <file> [--apply]
    python -m a2kay.cli.migrate prep --source <K> --baseline <rev> --select <glob> --manifest <dir> --report <file>
    python -m a2kay.cli.migrate lift --source <K> --report <file> [--apply --step <step>]

Also installed as the ``a2kay-migrate`` console script.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.cli.convert_v2 import convert_v2
from a2kay.cli.delta import (
    CORPORA,
    DEFAULT_TOPS,
    carry_edits_command,
    delta_command,
    fill_bodies_command,
    link_sources_command,
    prep_command,
    prep_typed_command,
)
from a2kay.cli.migration_lift import lift_command
from a2kay.cli.migration_writer import WriteReport, write_manifest
from a2kay.core.typed_errors import NotAVaultError
from a2kay.services.migration.lift import STEPS as LIFT_STEPS
from a2kay.services.migration.manifest import Manifest, validate
from a2kay.services.migration.provenance import build_index

if TYPE_CHECKING:
    from collections.abc import Callable


def _add_common(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--manifest", required=True, type=Path, help="manifest directory")
    sub.add_argument("--vault", type=Path, default=None, help="target vault (default: cwd)")
    sub.add_argument("--instance", default="default", help="a2kay instance name")
    sub.add_argument("--config", type=Path, default=None, help="config root (default: standard)")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="a2kay-migrate", description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_common(subparsers.add_parser("validate", help="validate a manifest against the vault ontology"))
    writer = subparsers.add_parser("write", help="write (upsert) a manifest into the vault")
    _add_common(writer)
    writer.add_argument("--dry-run", action="store_true", help="report the plan; write nothing")
    convert = subparsers.add_parser("convert-v2", help="convert a v1 vault to ontology v2 (dry run unless --apply)")
    convert.add_argument("--vault", type=Path, default=None, help="target vault (default: cwd)")
    convert.add_argument("--instance", default="default", help="a2kay instance name")
    convert.add_argument("--config", type=Path, default=None, help="config root (default: standard)")
    convert.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    convert.add_argument("--apply", action="store_true", help="write the conversion and commit it")
    link = subparsers.add_parser("link-sources", help="stamp k_source on containers, matched by name (dry run unless --apply)")
    _add_vault(link)
    _add_source(link)
    link.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    link.add_argument("--apply", action="store_true", help="stamp them, as one commit")
    report = subparsers.add_parser("delta", help="sort every source file by whether the vault holds it")
    _add_vault(report)
    _add_source(report)
    report.add_argument("--baseline", required=True, help="the source repo's commit the first migration read")
    report.add_argument("--tops", nargs="+", default=list(DEFAULT_TOPS), help="source folders in scope")
    report.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    prep = subparsers.add_parser("prep", help="write manifest skeletons for unlinked source files")
    _add_vault(prep)
    _add_source(prep)
    prep.add_argument("--baseline", required=True, help="the source repo's commit the first migration read")
    prep.add_argument("--select", required=True, help="glob over source paths, e.g. 'Researches/19*'")
    prep.add_argument(
        "--state",
        choices=("unlinked", "edited", "added", "covered"),
        default="unlinked",
        help="which delta state to take (edited, added, covered: files no entity names)",
    )
    prep.add_argument("--manifest", type=Path, required=True, help="manifest directory to write entries into")
    prep.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    typed = subparsers.add_parser("prep-typed", help="write manifest entries for a corpus whose files declare their own kind")
    _add_vault(typed)
    _add_source(typed)
    typed.add_argument("--folder", required=True, help="the corpus folder, e.g. 'Projects/160-ai-factory'")
    typed.add_argument("--corpus", required=True, choices=sorted(CORPORA), help="which mapping table")
    typed.add_argument("--manifest", type=Path, required=True, help="manifest directory to write entries into")
    typed.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    carry = subparsers.add_parser("carry-edits", help="merge K edits into the entities made from the files (dry run unless --apply)")
    _add_vault(carry)
    _add_source(carry)
    carry.add_argument("--baseline", required=True, help="the source repo's commit the first migration read")
    carry.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    carry.add_argument("--apply", action="store_true", help="write the clean merges, as one commit")
    fill = subparsers.add_parser("fill-bodies", help="put the full K text into entities that hold a summary of it (dry run unless --apply)")
    _add_vault(fill)
    _add_source(fill)
    fill.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    fill.add_argument("--apply", action="store_true", help="write the filled bodies, as one commit")
    _add_lift(subparsers.add_parser("lift", help="lift K facts out of extra into declared fields (a report unless --apply --step)"))
    return parser


def _add_lift(lift: argparse.ArgumentParser) -> None:
    _add_vault(lift)
    lift.add_argument("--source", type=Path, required=True, help="the K archive root (its history is read, never written)")
    lift.add_argument("--report", type=Path, required=True, help="where to write the report (keep it out of a code repo)")
    lift.add_argument("--apply", action="store_true", help="write one step, as one commit (needs --step)")
    lift.add_argument("--step", choices=LIFT_STEPS, default=None, help="the one step --apply writes")


def _add_vault(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--vault", type=Path, default=None, help="target vault (default: cwd)")
    sub.add_argument("--instance", default="default", help="a2kay instance name")
    sub.add_argument("--config", type=Path, default=None, help="config root (default: standard)")


def _add_source(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--source", type=Path, required=True, help="the source corpus root (K)")
    sub.add_argument("--exclude", type=Path, default=None, help="exclusion patterns, one per line (keep it out of a code repo)")


def _convert_v2(args: argparse.Namespace) -> int:
    return convert_v2(args.vault or Path.cwd(), instance=args.instance, config=args.config, report=args.report, apply=args.apply)


def _link_sources(args: argparse.Namespace) -> int:
    return link_sources_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        report=args.report,
        apply=args.apply,
    )


def _delta(args: argparse.Namespace) -> int:
    return delta_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        baseline=args.baseline,
        tops=tuple(args.tops),
        report=args.report,
    )


def _prep(args: argparse.Namespace) -> int:
    return prep_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        baseline=args.baseline,
        select=args.select,
        manifest=args.manifest,
        report=args.report,
        state=args.state,
    )


def _prep_typed(args: argparse.Namespace) -> int:
    return prep_typed_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        folder=args.folder,
        corpus=args.corpus,
        manifest=args.manifest,
        report=args.report,
    )


def _carry_edits(args: argparse.Namespace) -> int:
    return carry_edits_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        baseline=args.baseline,
        report=args.report,
        apply=args.apply,
    )


def _fill_bodies(args: argparse.Namespace) -> int:
    return fill_bodies_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        exclude=args.exclude,
        report=args.report,
        apply=args.apply,
    )


def _lift(args: argparse.Namespace) -> int:
    return lift_command(
        args.vault or Path.cwd(),
        instance=args.instance,
        config=args.config,
        source=args.source,
        report=args.report,
        apply=args.apply,
        step=args.step,
    )


#: Commands that open the vault themselves, rather than through a manifest.
_STANDALONE: dict[str, Callable[[argparse.Namespace], int]] = {
    "convert-v2": _convert_v2,
    "link-sources": _link_sources,
    "delta": _delta,
    "prep": _prep,
    "prep-typed": _prep_typed,
    "carry-edits": _carry_edits,
    "fill-bodies": _fill_bodies,
    "lift": _lift,
}


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "lift" and args.apply and args.step is None:
        parser.error("lift --apply writes one step: name it with --step")
    standalone = _STANDALONE.get(args.command)
    if standalone is not None:
        return standalone(args)
    try:
        components = build_components(args.instance, vault_root=args.vault, config_root=args.config)
    except NotAVaultError as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    manifest = Manifest(args.manifest)
    known_sources = build_index(components.layout.vault_root, components.ontology.schemas).keys()

    if args.command == "validate":
        errors = validate(manifest.dir, known_kinds=set(components.ontology.names()), known_sources=known_sources)
        if errors:
            print(f"invalid manifest ({len(errors)} error(s)):", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            return 1
        print(f"manifest OK ({len(manifest.read_entries())} entries)")
        return 0

    # write
    errors = validate(manifest.dir, known_kinds=set(components.ontology.names()), known_sources=known_sources)
    if errors:
        print(f"refusing to write an invalid manifest ({len(errors)} error(s)); run `validate`", file=sys.stderr)
        return 1

    async def write() -> WriteReport:
        # One migration run is one commit (server-owned-history D3): every entry's write
        # joins this batch instead of committing on its own. A failure at entry N still
        # commits entries 0..N-1, which is what makes the run resumable.
        async with components.write_scope.batch(f"migration: {manifest.dir.name}", principal="cli"):
            return await write_manifest(
                manifest,
                components.entity_router,
                components.layout.vault_root,
                components.ontology.schemas,
                dry_run=args.dry_run,
            )

    report = asyncio.run(write())
    label = "DRY-RUN plan" if args.dry_run else "wrote"
    c = report.counts
    print(f"{label}: {c['created']} create, {c['updated']} update, {c['skipped']} skip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
