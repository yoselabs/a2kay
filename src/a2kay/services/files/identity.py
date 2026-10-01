"""Which entity a vault file is — the file storage's one parse rule (ADR 0036).

Every module that walks the vault used to answer this itself: the indexer with
``identify_type`` plus ``_id_for``, search by importing those two privately, sync by
taking the first type in dict order, the reconciler with a bare placement match. They
disagreed on registration order, on canonicalization and on how absence is spelled.
This is the answer they now share.

**Type.** A declared ``type:`` decides when that type's own pattern also matches the
path — that is what lets an author move a file between two kinds whose patterns overlap
by editing one key. Otherwise the most specific pattern wins (most literal characters),
ties broken by type name, so the answer never depends on the order schemas were
registered. Passing no frontmatter gives the path-only answer, which is what a check
comparing the two needs: it must not let a stale declaration identify onto itself.

**Id** (ADR 0032). The ``{id}`` capture, then frontmatter ``id``, then the ``{slug}``
capture, then the file stem, canonicalized by :class:`EntityURI`. A ``{n}`` capture is a
position among siblings and is never read as an id (ADR 0036).
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from lean_wire import is_empty
from pydantic import BaseModel, ConfigDict

from a2kay.core.uri import EntityURI

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.schema import EntityType


class FileIdentity(BaseModel):
    """The entity a file is: its type, canonical id and address, and what its path filled."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    type: str
    id: str
    uri: EntityURI
    #: The placeholders the path filled (``id``, ``slug``, ``n``, ``parent_path``, …).
    captures: dict[str, str]


def _match_type(rel: str, frontmatter: Mapping[str, Any], schemas: Mapping[str, EntityType]) -> tuple[str, dict[str, str]] | None:
    declared = frontmatter.get("type")
    if isinstance(declared, str) and declared in schemas:
        captures = schemas[declared].placement.match(rel)
        if captures is not None:
            return declared, captures
    candidates: list[tuple[int, str, dict[str, str]]] = []
    for name, schema in schemas.items():
        captures = schema.placement.match(rel)
        if captures is not None:
            candidates.append((schema.placement.specificity_of(rel), name, captures))
    if not candidates:
        return None
    _, name, captures = min(candidates, key=lambda c: (-c[0], c[1]))
    return name, captures


def type_of(rel: str, frontmatter: Mapping[str, Any], schemas: Mapping[str, EntityType]) -> str | None:
    """The kind that places a file at ``rel``, by the same rule as :func:`identify`.

    For a caller that needs only the type — the reconciler's orphan test, the
    declared-type checks — and must not fail on an id it never asked about.
    """
    matched = _match_type(rel, frontmatter, schemas)
    return None if matched is None else matched[0]


def _id_for(rel: str, captures: Mapping[str, str], frontmatter: Mapping[str, Any]) -> str:
    for source in (captures.get("id"), frontmatter.get("id"), captures.get("slug")):
        if not is_empty(source):
            return str(source)
    return PurePosixPath(rel).stem


def identify(rel: str, frontmatter: Mapping[str, Any], schemas: Mapping[str, EntityType]) -> FileIdentity | None:
    """The entity at vault-relative ``rel``, or ``None`` when no registered kind places it there."""
    matched = _match_type(rel, frontmatter, schemas)
    if matched is None:
        return None
    type_, captures = matched
    uri = EntityURI(type=type_, id=_id_for(rel, captures, frontmatter))
    return FileIdentity(type=type_, id=uri.id, uri=uri, captures=captures)


def position_clashes(located: Iterable[tuple[str, str]], schemas: Mapping[str, EntityType]) -> list[tuple[str, int, list[str]]]:
    """Files that share a ``{n}`` in one folder, as ``(type, position, paths)``.

    ``located`` is ``(type, vault-relative path)`` for every entity. A clash is a naming
    problem — both entities stay addressable by their ids — so it is reported, never
    refused (ADR 0036). Only a human renaming by hand can produce one: a2kay mints the
    highest position plus one.
    """
    groups: dict[tuple[str, str, int], list[str]] = {}
    for type_, rel in located:
        schema = schemas.get(type_)
        if schema is None or "n" not in schema.placement.placeholders:
            continue
        captured = (schema.placement.match(rel) or {}).get("n")
        if captured is None:
            continue
        folder = str(PurePosixPath(rel).parent)
        groups.setdefault((type_, folder, int(captured)), []).append(rel)
    return [(type_, position, sorted(paths)) for (type_, _, position), paths in sorted(groups.items()) if len(paths) > 1]


__all__ = ["FileIdentity", "identify", "position_clashes", "type_of"]
