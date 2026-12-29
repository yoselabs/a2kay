from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core.uri import resolution_key
from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.history.sync import snapshots
from a2kay.services.history.sync.notices import Notice

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def groups(states: tuple[Mapping[str, bytes], ...], schemas: Mapping[str, EntityType]) -> list[set[str]]:
    inventory = set().union(*states)
    grouped = [{path} for path in sorted(inventory)]
    owners: dict[str, set[str]] = {}
    for state in states:
        for path, data in state.items():
            held = snapshots.identity(path, data, schemas)
            if held is None:
                continue
            root = Path(path).parent.as_posix() if schemas[held.type].placement.is_container else attachments_dir(Path(path)).as_posix()
            owned = {p for p in inventory if p == path or p.startswith(root + "/")}
            owners.setdefault(held.uri.anchor, set()).update(owned)
    for key, owned in owners.items():
        aliases = {resolution_key(key), resolution_key(key.split("/", 1)[1])}
        for state in states:
            for path, data in state.items():
                if aliases & {resolution_key(anchor) for anchor in snapshots.references(path, data, schemas)}:
                    owned.add(path)
        joined = set(owned)
        separate: list[set[str]] = []
        for group in grouped:
            if group & joined:
                joined.update(group)
            else:
                separate.append(group)
        grouped = [*separate, joined]
    return grouped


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
