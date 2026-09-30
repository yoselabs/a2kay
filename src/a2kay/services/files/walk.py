"""Reading the vault's files as entities — the walk every indexer and gate shares.

Reads are total. Real vaults hold YAML a parser refuses (Obsidian field templates, legacy
headers, half-finished edits) and binary files wearing an ``.md`` name; one of those must
cost its own file, never the walk. Both land here as ``None``, logged at debug so "why is
my file not indexed?" stays answerable. Anything else is a bug and is left to surface.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from a2kay.core import frontmatter_io, vault_paths, version
from a2kay.core.entity import Entity
from a2kay.core.uri import URIError
from a2kay.services.files.identity import identify

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping
    from pathlib import Path

    from a2kay.core.document import Document
    from a2kay.core.schema import EntityType

log = logging.getLogger(__name__)


def iter_indexable(vault: Path, paths: Collection[str] | None = None) -> Iterator[Path]:
    """Every indexable ``.md`` under ``vault`` — or only ``paths`` when the caller knows.

    ``paths`` are vault-relative. A caller that just wrote a file knows which one changed,
    and walking the whole vault to rediscover that is O(vault) reads per O(1) edit. The
    exclusions still apply, so naming an ``Archive/`` file or a derived overlay does not
    smuggle it in: one predicate, :func:`vault_paths.is_indexable`.
    """
    candidates = (vault / rel for rel in sorted(paths)) if paths is not None else vault.rglob("*.md")
    for path in candidates:
        if path.is_file() and vault_paths.is_indexable(path.relative_to(vault)):
            yield path


def read_document(vault: Path, rel: str) -> Document | None:
    """The parsed file at ``rel``, or ``None`` when it is missing or cannot be parsed."""
    try:
        return frontmatter_io.read(vault / rel)
    except (ValueError, OSError):
        # FrontmatterError and UnicodeDecodeError are both ValueErrors; OSError is a
        # file that vanished between the walk and the read.
        log.debug("skipped unreadable %s", rel, exc_info=True)
        return None


def entity_of(rel: str, doc: Document, schemas: Mapping[str, EntityType]) -> Entity | None:
    """``doc`` as the entity its path and frontmatter make it, or ``None`` if it is none."""
    try:
        found = identify(rel, doc.frontmatter, schemas)
    except URIError:
        log.debug("skipped unaddressable %s", rel, exc_info=True)
        return None
    if found is None:
        return None
    return Entity(
        type=found.type,
        id=found.id,
        uri=str(found.uri),
        path=rel,
        version=version.compute_version(doc),
        frontmatter=doc.frontmatter,
        body=doc.body,
    )


def read_entity(vault: Path, rel: str, schemas: Mapping[str, EntityType]) -> Entity | None:
    """The entity stored at ``rel``, or ``None`` when the file is unreadable or no entity."""
    doc = read_document(vault, rel)
    return None if doc is None else entity_of(rel, doc, schemas)


def unplaced(vault: Path, schemas: Mapping[str, EntityType], placed: Collection[str]) -> list[tuple[str, str, str]]:
    """Files that declare a file-stored kind but that no pattern of it places.

    As ``(path, type, pattern)``. ``placed`` holds the paths already known to be
    entities, so only the rest are opened. A file whose name fits no pattern of its
    declared kind is not an entity, and without this it would drop out silently
    (ADR 0036).
    """
    out: list[tuple[str, str, str]] = []
    for path in iter_indexable(vault):
        rel = path.relative_to(vault).as_posix()
        if rel in placed:
            continue
        doc = read_document(vault, rel)
        declared = doc.frontmatter.get("type") if doc is not None else None
        schema = schemas.get(declared) if isinstance(declared, str) else None
        if schema is not None and schema.file_pattern:
            out.append((rel, schema.name, schema.file_pattern))
    return out


def iter_entities(vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None) -> Iterator[Entity]:
    """Every entity the vault holds (or only those at ``paths``), skipping what is not one."""
    for path in iter_indexable(vault, paths):
        entity = read_entity(vault, str(path.relative_to(vault)), schemas)
        if entity is not None:
            yield entity


__all__ = ["entity_of", "iter_entities", "iter_indexable", "read_document", "read_entity"]
