from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from lean_wire import is_empty
from pydantic import BaseModel, ConfigDict

from a2kay.core.uri import EntityURI

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


class FileIdentity(BaseModel):
    """The entity a file is: its type, canonical id and address, and what its path filled."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    type: str
    id: str
    uri: EntityURI
    captures: dict[str, str]


def _match_type(rel: str, frontmatter: Mapping[str, object], schemas: Mapping[str, EntityType]) -> tuple[str, dict[str, str]] | None:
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


def type_of(rel: str, frontmatter: Mapping[str, object], schemas: Mapping[str, EntityType]) -> str | None:
    matched = _match_type(rel, frontmatter, schemas)
    return None if matched is None else matched[0]


def _id_for(rel: str, captures: Mapping[str, str], frontmatter: Mapping[str, object]) -> str:
    for source in (captures.get("id"), frontmatter.get("id"), captures.get("slug")):
        if not is_empty(source):
            return str(source)
    return PurePosixPath(rel).stem


def identify(rel: str, frontmatter: Mapping[str, object], schemas: Mapping[str, EntityType]) -> FileIdentity | None:
    matched = _match_type(rel, frontmatter, schemas)
    if matched is None:
        return None
    type_, captures = matched
    uri = EntityURI(type=type_, id=_id_for(rel, captures, frontmatter))
    return FileIdentity(type=type_, id=uri.id, uri=uri, captures=captures)


__all__ = ["FileIdentity", "identify", "type_of"]
