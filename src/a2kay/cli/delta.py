"""``a2kay-migrate`` commands for the delta migration (k-delta-migration).

Each report names real source files, so it goes where ``--report`` says — never into a
code repo.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError
from a2kay.services.migration import delta, link_sources
from a2kay.services.migration.source_scope import SourceScope

if TYPE_CHECKING:
    from pathlib import Path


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


__all__ = ["DEFAULT_TOPS", "delta_command", "link_sources_command"]
