"""Reading the vault's files as entities — the walk every indexer and gate shares.

Reads are total. Real vaults hold YAML a parser refuses (Obsidian field templates, legacy
headers, half-finished edits) and binary files wearing an ``.md`` name; one of those must
cost its own file, never the walk. Both land here as ``None``, logged at debug so "why is
my file not indexed?" stays answerable. Anything else is a bug and is left to surface.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core import frontmatter_io, vault_paths
from a2kay.core.entity import Entity  # noqa: TC001 — a dataclass field type
from a2kay.services.files.parse import parse

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping
    from pathlib import Path

    from a2kay.core.document import Document
    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI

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


#: A file's size and modified time (ns): what changes when its bytes do, read without
#: opening it. Taken BEFORE the read it vouches for, so an edit racing that read leaves a
#: stamp that no longer matches and the next scan parses the file again.
FileStamp = tuple[int, int]


def stamp_of(path: Path) -> FileStamp | None:
    """``path``'s size and modified time, or ``None`` when it is gone."""
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


def read_document(vault: Path, rel: str) -> Document | None:
    """The parsed file at ``rel``, or ``None`` when it is missing or cannot be parsed."""
    try:
        return frontmatter_io.read(vault / rel)
    except (ValueError, OSError):
        # FrontmatterError and UnicodeDecodeError are both ValueErrors; OSError is a
        # file that vanished between the walk and the read.
        log.debug("skipped unreadable %s", rel, exc_info=True)
        return None


def entity_of(
    vault: Path,
    rel: str,
    doc: Document,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
) -> Entity | None:
    """``doc`` as the entity its path and frontmatter make it, or ``None`` if it is none."""
    entity = parse(vault, rel, doc, schemas, containers)
    if entity is None:
        log.debug("skipped %s: no kind places it, or its address does not parse", rel)
    return entity


def read_entity(
    vault: Path,
    rel: str,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
) -> Entity | None:
    """The entity stored at ``rel``, or ``None`` when the file is unreadable or no entity."""
    doc = read_document(vault, rel)
    return None if doc is None else entity_of(vault, rel, doc, schemas, containers)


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


@dataclass(frozen=True)
class StoredEntity:
    """An entity together with what only its file can say: where it is and what it declared.

    For the walkers that are themselves part of the file storage's reach — the graph
    index records the path and the declared ``type``/``id`` beside the resolved ones,
    so ``validate_vault`` can report a disagreement without re-parsing the file.
    """

    rel: str
    entity: Entity
    declared_type: str | None
    declared_id: str | None
    #: The file's stamp, taken before it was read; what the graph records so the next
    #: start need not parse an unchanged file (unblock-the-loop).
    stamp: FileStamp | None = None


def _declared(value: object) -> str | None:
    return None if is_empty(value) else str(value)


def iter_stored(vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None) -> Iterator[StoredEntity]:
    """Every entity the vault holds (or only those at ``paths``), with its file facts."""
    containers: dict[str, EntityURI | None] = {}
    for path in iter_indexable(vault, paths):
        rel = path.relative_to(vault).as_posix()
        stamp = stamp_of(path)
        doc = read_document(vault, rel)
        if doc is None:
            continue
        entity = entity_of(vault, rel, doc, schemas, containers)
        if entity is not None:
            yield StoredEntity(
                rel=rel,
                entity=entity,
                declared_type=_declared(doc.frontmatter.get("type")),
                declared_id=_declared(doc.frontmatter.get("id")),
                stamp=stamp,
            )


def iter_entities(vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None) -> Iterator[Entity]:
    """Every entity the vault holds (or only those at ``paths``), skipping what is not one."""
    for stored in iter_stored(vault, schemas, paths):
        yield stored.entity


__all__ = [
    "FileStamp",
    "StoredEntity",
    "entity_of",
    "iter_entities",
    "iter_indexable",
    "iter_stored",
    "read_document",
    "read_entity",
    "stamp_of",
]
