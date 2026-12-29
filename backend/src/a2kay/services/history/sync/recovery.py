from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from a2kay.core.uri import resolution_key
from a2kay.core.vault.attachments import attachments_dir
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.history.sync import snapshots
from a2kay.services.history.sync.notices import Notice
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def groups(states: tuple[Mapping[str, bytes], ...], schemas: Mapping[str, EntityType]) -> list[set[str]]:
    inventory = set().union(*states)
    edges = _ownership_edges(inventory, *_index(states, schemas))
    grouped: list[set[str]] = []
    remaining = set(inventory)
    for path in sorted(inventory):
        if path not in remaining:
            continue
        joined = {path}
        pending = [path]
        remaining.remove(path)
        while pending:
            linked = edges[pending.pop()] & remaining
            remaining.difference_update(linked)
            joined.update(linked)
            pending.extend(linked)
        grouped.append(joined)
    return grouped


def _ownership_edges(
    inventory: set[str], owners: dict[str, set[str]], roots: dict[str, set[str]], referrers: dict[str, set[str]]
) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {path: set() for path in inventory}
    representatives = {root: next(iter(owned)) for root, owned in roots.items()}
    for root, owned in roots.items():
        owner = representatives[root]
        for path in owned - {owner}:
            edges[owner].add(path)
            edges[path].add(owner)
    for path in inventory:
        for parent in PurePosixPath(path).parents:
            owner = representatives.get(parent.as_posix())
            if owner is not None:
                edges[owner].add(path)
                edges[path].add(owner)
    aliases: dict[str, set[str]] = {}
    for key, owned in owners.items():
        for alias in {resolution_key(key), resolution_key(key.split("/", 1)[1])}:
            aliases.setdefault(alias, set()).update(owned)
    for alias, owned in aliases.items():
        joined = owned | referrers.get(alias, set())
        owner = next(iter(owned))
        for path in joined - {owner}:
            edges[owner].add(path)
            edges[path].add(owner)
    return edges


def _index(
    states: tuple[Mapping[str, bytes], ...], schemas: Mapping[str, EntityType]
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
    owners: dict[str, set[str]] = {}
    roots: dict[str, set[str]] = {}
    referrers: dict[str, set[str]] = {}
    seen: set[tuple[str, bytes]] = set()
    for state in states:
        for path, data in state.items():
            if (path, data) in seen:
                continue
            seen.add((path, data))
            content = snapshots.record(data)
            if content is None:
                continue
            held = identify(path, content.fields, schemas) if is_indexable(path) else None
            if held is not None:
                owners.setdefault(held.uri.anchor, set()).add(path)
                root = Path(path).parent.as_posix() if schemas[held.type].placement.is_container else attachments_dir(Path(path)).as_posix()
                if root != ".":
                    roots.setdefault(root, set()).add(path)
            for anchor in snapshots.references(path, data, schemas, content=content):
                referrers.setdefault(resolution_key(anchor), set()).add(path)
    return owners, roots, referrers


def notices(paths: set[str], late: Mapping[str, bytes], reason: str) -> list[Notice]:
    return [Notice(path=path, reason=reason, side="late", content=late.get(path), source_path=path) for path in sorted(paths)]


def duplicates(files: Mapping[str, bytes], published: Mapping[str, bytes], schemas: Mapping[str, EntityType]) -> set[str]:
    found: set[str] = set()
    repeated: set[str] = set()
    for path in sorted(files, key=lambda path: (files[path] != published.get(path), path)):
        held = snapshots.identity(path, files[path], schemas)
        if held is None:
            continue
        if held.uri.anchor in found:
            repeated.add(path)
        found.add(held.uri.anchor)
    return repeated
