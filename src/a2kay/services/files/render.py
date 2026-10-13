"""The server-owned keys, written into a file's frontmatter (entity-is-fields-and-meta D2).

The reverse of :mod:`a2kay.services.files.parse` for the keys the entity keeps outside its
fields. Writes in place, so a key the file (or its template) already holds keeps its
position and its comments, and a new one is appended — the layout files have always had.

A ``parent:`` key is removed on every write: it repeats the placement, and the placement
is the one answer (D2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.aspects import attached
from a2kay.core.coerce import str_seq
from a2kay.core.entity import format_timestamp

if TYPE_CHECKING:
    from collections.abc import Collection, MutableMapping
    from datetime import datetime

    from a2kay.core.entity import Projection
    from a2kay.core.schema import EntityType


def render_identity(fm: MutableMapping[str, Any], *, schema: EntityType, type_: str, id_: str) -> None:
    """``type`` always; ``id`` only for a kind whose file name has no ``{id}`` slot.

    The id is written once (ADR 0036): a kind whose name holds it carries none in
    frontmatter, or the two copies would be free to drift.
    """
    fm["type"] = type_
    if "id" in schema.placement.placeholders:
        fm.pop("id", None)
    else:
        fm["id"] = id_
    fm.pop("parent", None)


def render_stamps(fm: MutableMapping[str, Any], *, created: datetime | None, updated: datetime) -> None:
    """``created`` when given (a create, or a file that had none) and ``updated``."""
    if created is not None:
        fm["created"] = format_timestamp(created)
    fm["updated"] = format_timestamp(updated)
    fm.pop("parent", None)


def render_aspects(fm: MutableMapping[str, Any], *, schema: EntityType, installed: Collection[str] | None = None) -> None:
    """``aspects:`` as the fields attach them: written when any is attached, gone when none is.

    The server's key, recomputed on every write that changes fields (ADR 0042 item 11). The aspects
    of a plugin that is not in ``installed`` are kept as they are while its fields are.
    """
    names = attached(fm, schema, held=str_seq(fm.get("aspects")), installed=installed)
    if names:
        fm["aspects"] = names
    else:
        fm.pop("aspects", None)


def render_projection(fm: MutableMapping[str, Any], projection: Projection) -> None:
    """``projection_status`` plus the ``projection`` block, or no block when it is empty."""
    fm["projection_status"] = projection.status
    detail = projection.model_dump(exclude={"status"}, exclude_defaults=True)
    if detail:
        fm["projection"] = detail
    else:
        fm.pop("projection", None)


__all__ = ["render_aspects", "render_identity", "render_projection", "render_stamps"]
