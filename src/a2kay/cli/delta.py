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
from a2kay.cli import migration_carry as carry
from a2kay.cli.migration_prep import _Links, prep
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

    from a2kay.app import Components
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
    state: delta.State = "unlinked",
) -> int:
    """Manifest skeletons for the files in ``state`` matching ``select`` (D5): ``unlinked``,
    or ``edited`` files no entity names — under a folder July read whole and never migrated.
    Writes no vault file."""
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        linked = delta.linked_sources(components.layout.vault_root, components.ontology.schemas)
        schemas = components.ontology.schemas
        source_links, taken, held = _vault_names(components.layout.vault_root, schemas)
    finally:
        components.close()
    scope = SourceScope.from_file(source, exclude)
    top = select.split("/", 1)[0]
    found = delta.classify(scope, (top,), linked=linked, baseline=delta.baseline_tree(source, baseline))
    chosen = [rel for rel in found.having(state) if rel not in held and (fnmatch(rel, select) or fnmatch(rel, f"{select.rstrip('/')}/*"))]
    result = prep(scope, chosen, schemas, Manifest(manifest), taken=taken, source_links=source_links, held=held)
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


def carry_edits_command(
    vault: Path, *, instance: str, config: Path | None, source: Path, exclude: Path | None, baseline: str, report: Path, apply: bool
) -> int:
    """Merge K edits into the entities made from the edited files (carry-k-edits)."""
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        schemas = components.ontology.schemas
        index = build_index(components.layout.vault_root, schemas)
        source_links, taken, _ = _vault_names(components.layout.vault_root, schemas)
        scope = SourceScope.from_file(source, exclude)
        tree = delta.baseline_tree(source, baseline)
        linked = delta.linked_sources(components.layout.vault_root, schemas)
        edited = set(delta.classify(scope, DEFAULT_TOPS, linked=linked, baseline=tree).having("edited"))

        # An edited readme no entity names, of a folder one entity holds: that entity may
        # have been made from it word for word (D5). A summary July wrote instead conflicts.
        readmes = {rel: rel.rsplit("/", 1)[0] for rel in edited - index.keys() if rel.rsplit("/", 1)[-1].lower() == "readme.md"}
        readmes = {rel: folder for rel, folder in readmes.items() if len(index.get(folder, ())) == 1}

        async def held() -> list[carry.Held]:
            out: list[carry.Held] = []
            pairs = [(src, uris[0], False) for src, uris in index.items() if len(uris) == 1]
            pairs += [(rel, index[folder][0], True) for rel, folder in readmes.items()]
            for src, entity_uri, readme in pairs:
                if ref := uri.parse(entity_uri):
                    current = await components.entity_router.read(type_=ref.type, id_=ref.id)
                    extra = current.frontmatter.get("extra")
                    out.append(carry.Held(src, entity_uri, current.body, _held_extra(extra, readme=readme), readme=readme))
            return out

        found = carry.plan(
            scope,
            asyncio.run(held()),
            baseline=tree,
            read_blob=carry.git_blob_reader(source),
            written=carry.git_written_finder(source),
            translate=_Links(source_links, taken).rewrite,
        )
        fanned = sorted(s for s, uris in index.items() if len(uris) > 1 and s in edited)
        unnamed = sorted(edited - index.keys() - readmes.keys())
        changed = [c for c in found.carries if c.changed]
        lines = ["# Carry edits", "", f"Mode: {'applied' if apply else 'dry run'}", "", f"## Carried ({len(changed)})", ""]
        lines += [f"- {c.source} → {c.uri}" for c in changed]
        lines += [
            "",
            f"## Conflicts, nothing written ({len(found.conflicts)})",
            "",
            *(f"- {s} ({n})" for s, n in sorted(found.conflicts.items())),
        ]
        lines += ["", f"## Fields changed in K, not applied ({len(found.fields_changed)})", "", *(f"- {s}" for s in found.fields_changed)]
        lines += ["", f"## No version to merge from: re-prep ({len(found.no_base)})", "", *(f"- {s}" for s in found.no_base)]
        lines += ["", f"## Held by several entities: merge by hand ({len(fanned)})", "", *(f"- {s}" for s in fanned)]
        lines += ["", f"## Edited, no entity names it ({len(unnamed)})", "", *(f"- {s}" for s in unnamed)]
        _write(report, lines)
        if apply and found.carries:
            asyncio.run(_apply_carries(components, found.carries))
    finally:
        components.close()
    n = len(found.conflicts)
    verb = "carried" if apply else "would carry"
    print(f"{verb} {len(changed)}, {n} conflict{'' if n == 1 else 's'}, {len(fanned)} by hand, {len(unnamed)} unnamed; report: {report}")
    return 0


def _held_extra(extra: object, *, readme: bool) -> dict[str, object]:
    """The stamps the merge reads. A folder's entity holding its readme: the readme's
    ``k_readme_blob`` stands as its ``k_blob``; its own ``source_hash`` is not the readme's."""
    stamps = extra if isinstance(extra, dict) else {}
    if not readme:
        return stamps
    return {"k_blob": stamps["k_readme_blob"]} if stamps.get("k_readme_blob") else {}


async def _apply_carries(components: Components, carries: list[carry.Carry]) -> None:
    """One commit: each merged body, and the stamps naming the K version it now holds (D3)."""
    async with components.write_scope.batch("migration: carry K edits", principal="cli"):
        for item in carries:
            ref = uri.parse(item.uri)
            assert ref is not None  # noqa: S101 — every uri came from the index
            current = await components.entity_router.read(type_=ref.type, id_=ref.id)
            extra = current.frontmatter.get("extra")
            ours = extra if isinstance(extra, dict) else {}
            stamps = {**ours, "k_readme_blob": item.blob} if item.readme else {**ours, "source_hash": item.source_hash, "k_blob": item.blob}
            frontmatter = {"extra": stamps}
            body = item.body if item.changed else None
            await components.entity_router.update(type_=ref.type, id_=ref.id, version=current.version, frontmatter=frontmatter, body=body)


def _vault_names(vault: Path, schemas: dict[str, EntityType]) -> tuple[dict[str, str], dict[str, set[str]], set[str]]:
    """``(k_source -> type/id, kind -> ids in use, every k_source)``: what prep links to,
    must not reuse, and must not draft again."""
    index = build_index(vault, schemas)
    source_links = {source: f"{ref.type}/{ref.id}" for source, uris in index.items() if len(uris) == 1 and (ref := uri.parse(uris[0]))}
    taken: dict[str, set[str]] = {}
    for entity in iter_entities(vault, schemas):
        taken.setdefault(entity.ref.type, set()).add(entity.ref.id)
    return source_links, taken, set(index)


__all__ = ["CORPORA", "DEFAULT_TOPS", "carry_edits_command", "delta_command", "link_sources_command", "prep_command", "prep_typed_command"]
