"""Link each vault container to the source folder it was migrated from (k-delta-migration D1-D3).

The July pass ran through agents calling the entity verbs, so most containers do not
record their source. This finds it by name, once, and stamps ``extra.k_source``; from then
on the delta classifier reads only ``k_source`` and never matches names.

A container is a project, research, person or company. Its name is its folder (when its
file is the folder's README) or its file stem; a source candidate is a folder or file
directly under the same top folder of the source corpus. Both names are compared with the
numeric prefix stripped (``012-alpha`` and ``alpha`` match), because the vault minted its
own numbers (migration-runbook I1). Exactly one candidate is stamped; when several match,
the one whose number equals the vault folder's wins; otherwise none or several are
reported and left alone.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from a2kay.core import uri as uri_mod
from a2kay.services.files.walk import iter_stored

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.migration.source_scope import SourceScope
    from a2kay.wire.models import EntityRead

CONTAINER_KINDS = frozenset({"project", "research", "person", "company"})
_PREFIX = re.compile(r"^\d+[a-z]?-")


class _Entities(Protocol):
    async def read(self, *, ref: str, section: str | None = None) -> EntityRead: ...
    async def update(self, *, ref: str, version: str, fields: dict[str, Any] | None = None) -> object: ...


@dataclass
class LinkPlan:
    stamps: dict[str, str] = field(default_factory=dict)  # entity uri -> source path
    ambiguous: dict[str, list[str]] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)


def _bare(name: str) -> str:
    return _PREFIX.sub("", name.removesuffix(".md")).lower()


def _container_name(rel: str) -> tuple[str, str, str] | None:
    """``(top folder, bare name, numeric prefix)`` of a container file; ``None`` at the vault root."""
    parts = rel.split("/")
    if len(parts) < 2:
        return None
    name = parts[-2] if parts[-1].lower() == "readme.md" and len(parts) >= 3 else parts[-1]
    prefix = _PREFIX.match(name)
    return parts[0], _bare(name), prefix.group(0) if prefix else ""


def _candidates(scope: SourceScope, top: str) -> dict[str, list[str]]:
    """Bare name -> source paths directly under ``top``. Lists names; opens nothing."""
    out: dict[str, list[str]] = {}
    folder = scope.root / top
    if not folder.is_dir():
        return out
    for child in sorted(folder.iterdir()):
        rel = f"{top}/{child.name}"
        if scope.excluded(rel) or (child.is_file() and child.suffix != ".md"):
            continue
        out.setdefault(_bare(child.name), []).append(rel)
    return out


def plan(vault: Path, schemas: Mapping[str, EntityType], scope: SourceScope) -> LinkPlan:
    """What ``apply`` would stamp, and what it cannot decide. Writes nothing."""
    result = LinkPlan()
    by_top: dict[str, dict[str, list[str]]] = {}
    for stored in iter_stored(vault, schemas):
        entity = stored.entity
        if entity.ref.type not in CONTAINER_KINDS:
            continue
        extra = entity.fields.get("extra")
        current = extra.get("k_source") if isinstance(extra, Mapping) else None
        if isinstance(current, str) and current.strip("/ ") and (scope.root / current).exists():
            continue
        located = _container_name(stored.rel)
        if located is None:
            continue
        top, name, number = located
        if top not in by_top:
            by_top[top] = _candidates(scope, top)
        found = by_top[top].get(name, [])
        if len(found) > 1 and number:
            # A tie goes to the folder that kept the vault folder's number (P079 vs P160).
            found = [f for f in found if f.split("/")[1].startswith(number)] or found
        uri = str(entity.ref)
        if len(found) == 1:
            result.stamps[uri] = found[0]
        elif found:
            result.ambiguous[uri] = found
        else:
            result.unmatched.append(uri)
    result.unmatched.sort()
    return result


async def apply(link_plan: LinkPlan, entities: _Entities) -> int:
    """Stamp every planned ``k_source``, keeping the other ``extra`` keys. Returns the count.

    Through ``update`` (D3): it bumps ``updated:``, which is true — the entity changed.
    The caller holds the write batch, so a run is one commit.
    """
    for uri, source in sorted(link_plan.stamps.items()):
        ref = uri_mod.parse(uri)
        current = await entities.read(ref=f"{ref.type}/{ref.id}", section="*")  # a plain read omits extra
        extra = dict(current.fields.get("extra") or {})
        extra["k_source"] = source
        await entities.update(ref=current.ref, version=current.meta.version, fields={"extra": extra})
    return len(link_plan.stamps)


__all__ = ["CONTAINER_KINDS", "LinkPlan", "apply", "plan"]
