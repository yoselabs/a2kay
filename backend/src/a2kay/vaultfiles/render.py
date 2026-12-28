from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.entity import format_timestamp
from a2kay.core.schema.aspects import attached
from a2kay.core.schema.coerce import str_seq

if TYPE_CHECKING:
    from collections.abc import Collection, MutableMapping
    from datetime import datetime

    from a2kay.core.schema import EntityType


def render_identity(fm: MutableMapping[str, object], *, schema: EntityType, type_: str, id_: str) -> None:
    fm["type"] = type_
    if "id" in schema.placement.placeholders:
        fm.pop("id", None)
    else:
        fm["id"] = id_
    fm.pop("parent", None)


def render_stamps(fm: MutableMapping[str, object], *, created: datetime | None, updated: datetime) -> None:
    if created is not None:
        fm["created"] = format_timestamp(created)
    fm["updated"] = format_timestamp(updated)
    fm.pop("parent", None)


def render_aspects(fm: MutableMapping[str, object], *, schema: EntityType, installed: Collection[str] | None = None) -> None:
    names = attached(fm, schema, held=str_seq(fm.get("aspects")), installed=installed)
    if names:
        fm["aspects"] = names
    else:
        fm.pop("aspects", None)


__all__ = ["render_aspects", "render_identity", "render_stamps"]
