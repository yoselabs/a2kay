"""``a2kay-migrate`` commands for the delta migration (k-delta-migration).

Each report names real source files, so it goes where ``--report`` says — never into a
code repo.
"""

from __future__ import annotations

import asyncio
import sys
from fnmatch import fnmatch
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.cli.migration_prep import prep
from a2kay.cli.migration_typed import P126, P160, prep_typed
from a2kay.core import uri
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError
from a2kay.services.files.walk import iter_entities
from a2kay.services.migration import delta, link_sources
from a2kay.services.migration.manifest import Manifest
from a2kay.services.migration.provenance import build_index
from a2kay.services.migration.source_scope import SourceScope

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def link_sources_command(
    vault: Path, *, instance: str, config: Path | None, source: Path, exclude: Path | None, report: Path, apply: bool
) -> int:
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        scope = SourceScope.from_file(source, exclude)
        found = link_sources.plan(components.layout.vault_root, components.ontology.schemas, scope)
        lines = ["# Link sources", "", f"Mode: {'applied' if apply else 'dry run'}", ""]
        lines += [f"## Stamped ({len(found.stamps)})", "", *(f"- {u} ← {s}" for u, s in sorted(found.stamps.items()))]
        lines += ["", f"## Ambiguous ({len(found.ambiguous)})", ""]
        lines += [f"- {u}: {', '.join(c)}" for u, c in sorted(found.ambiguous.items())]
        lines += ["", f"## Unmatched ({len(found.unmatched)})", "", *(f"- {u}" for u in found.unmatched)]
        _write(report, lines)
        if apply and found.stamps:

            async def go() -> None:
                async with components.write_scope.batch("migration: link sources", principal="cli"):
                    await link_sources.apply(found, components.entity_router)

            asyncio.run(go())
        verb = "stamped" if apply else "would stamp"
        print(f"{verb} {len(found.stamps)}; {len(found.ambiguous)} ambiguous, {len(found.unmatched)} unmatched; report: {report}")
        return 0
    finally:
        components.close()


#: The source folders that hold knowledge; the rest (skills, agent memory, templates,
#: tooling) is not migrated (k-migration-readiness §2).
DEFAULT_TOPS = ("Projects", "Researches", "People", "Companies", "Calls", "Inbox", "Journals", "Notes", "Processes")


def delta_command(
    vault: Path,
    *,
    instance: str,
    config: Path | None,
    source: Path,
    exclude: Path | None,
    baseline: str,
    tops: tuple[str, ...],
    report: Path,
) -> int:
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        linked = delta.linked_sources(components.layout.vault_root, components.ontology.schemas)
    finally:
        components.close()
    found = delta.classify(SourceScope.from_file(source, exclude), tops, linked=linked, baseline=delta.baseline_tree(source, baseline))
    counts = found.counts()
    lines = ["# Delta", "", f"Baseline: {baseline}", "", "## Counts", ""]
    lines += [f"- {top}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts[top].items())) for top in tops if top in counts]
    for state in ("unlinked", "added", "edited", "excluded", "covered", "migrated"):
        files = found.having(state)
        lines += ["", f"## {state} ({len(files)})", "", *(f"- {f}" for f in files if state != "excluded")]
    _write(report, lines)
    totals = {s: len(found.having(s)) for s in ("unlinked", "added", "edited", "covered", "migrated", "excluded")}
    print(", ".join(f"{k} {v}" for k, v in totals.items()) + f"; report: {report}")
    return 0


def prep_command(
    vault: Path,
    *,
    instance: str,
    config: Path | None,
    source: Path,
    exclude: Path | None,
    baseline: str,
    select: str,
    manifest: Path,
    report: Path,
) -> int:
    """Manifest skeletons for the ``unlinked`` files matching ``select`` (D5). Writes no vault file."""
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        linked = delta.linked_sources(components.layout.vault_root, components.ontology.schemas)
        schemas = components.ontology.schemas
        source_links = {
            source: f"{ref.type}/{ref.id}"
            for source, uris in build_index(components.layout.vault_root, schemas).items()
            if len(uris) == 1 and (ref := uri.parse(uris[0]))
        }
        taken: dict[str, set[str]] = {}
        for entity in iter_entities(components.layout.vault_root, schemas):
            taken.setdefault(entity.ref.type, set()).add(entity.ref.id)
    finally:
        components.close()
    scope = SourceScope.from_file(source, exclude)
    top = select.split("/", 1)[0]
    found = delta.classify(scope, (top,), linked=linked, baseline=delta.baseline_tree(source, baseline))
    chosen = [rel for rel in found.having("unlinked") if fnmatch(rel, select) or fnmatch(rel, f"{select.rstrip('/')}/*")]
    result = prep(scope, chosen, schemas, Manifest(manifest), taken=taken, source_links=source_links)
    lines = ["# Prep", "", f"Select: {select}", "", f"## Entries ({len(result.written)})", "", *(f"- {r}" for r in result.written)]
    lines += ["", f"## Left in the source, no default kind ({len(result.unmapped)})", "", *(f"- {r}" for r in result.unmapped)]
    lines += ["", f"## Frontmatter did not parse, kept in the body ({len(result.unparsed)})", "", *(f"- {r}" for r in result.unparsed)]
    repaired = [f"- {r}" for r in result.repaired]
    lines += ["", f"## Frontmatter repaired by quoting a value holding ': ' ({len(result.repaired)})", "", *repaired]
    _write(report, lines)
    links = f"links: {result.links_rewritten} to the vault, {result.links_deferred} to this run, {result.links_as_text} made text"
    print(f"{len(result.written)} entries, {len(result.unmapped)} unmapped, {len(result.unparsed)} unparsed; {links}; report: {report}")
    return 0


#: Corpora a self-typed prep knows (p160-conversion D1).
CORPORA = {"p126": P126, "p160": P160}


def prep_typed_command(
    vault: Path,
    *,
    instance: str,
    config: Path | None,
    source: Path,
    exclude: Path | None,
    folder: str,
    corpus: str,
    manifest: Path,
    report: Path,
) -> int:
    """Manifest entries for a corpus whose files declare their own kind. Writes no vault file."""
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        schemas = components.ontology.schemas
        source_links, taken, existing = _vault_names(components.layout.vault_root, schemas)
    finally:
        components.close()
    result = prep_typed(
        SourceScope.from_file(source, exclude),
        folder,
        schemas,
        Manifest(manifest),
        mapping=CORPORA[corpus],
        taken=taken,
        source_links=source_links,
        existing=existing,
    )
    lines = ["# Prep (typed)", "", f"Folder: {folder}", "", f"## Entries ({len(result.written)})", "", *(f"- {r}" for r in result.written)]
    lines += ["", f"## Links naming no file ({len(result.dangling)})", "", *(f"- {d}" for d in result.dangling)]
    lines += ["", f"## Filed as artifacts, a required field missing ({len(result.fallback)})", "", *(f"- {r}" for r in result.fallback)]
    lines += ["", f"## Already in the vault ({len(result.existing)})", "", *(f"- {r}" for r in result.existing)]
    lines += ["", f"## Left in the source ({len(result.unmapped)})", "", *(f"- {r}" for r in result.unmapped)]
    lines += ["", f"## Frontmatter did not parse ({len(result.unparsed)})", "", *(f"- {r}" for r in result.unparsed)]
    lines += ["", f"## Frontmatter repaired ({len(result.repaired)})", "", *(f"- {r}" for r in result.repaired)]
    _write(report, lines)
    print(
        f"{len(result.written)} entries, {len(result.dangling)} dangling, {len(result.unmapped)} left, "
        f"{len(result.existing)} already in the vault, {len(result.unparsed)} unparsed, {len(result.repaired)} repaired; report: {report}"
    )
    return 0


def _vault_names(vault: Path, schemas: dict[str, EntityType]) -> tuple[dict[str, str], dict[str, set[str]], set[str]]:
    """``(k_source -> type/id, kind -> ids in use, every k_source)``: what prep links to,
    must not reuse, and must not draft again."""
    index = build_index(vault, schemas)
    source_links = {source: f"{ref.type}/{ref.id}" for source, uris in index.items() if len(uris) == 1 and (ref := uri.parse(uris[0]))}
    taken: dict[str, set[str]] = {}
    for entity in iter_entities(vault, schemas):
        taken.setdefault(entity.ref.type, set()).add(entity.ref.id)
    return source_links, taken, set(index)


__all__ = ["CORPORA", "DEFAULT_TOPS", "delta_command", "link_sources_command", "prep_command", "prep_typed_command"]
