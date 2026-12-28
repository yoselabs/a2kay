from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core.entity import Entity  # noqa: TC001
from a2kay.core.files import frontmatter_io
from a2kay.core.vault import vault_paths
from a2kay.vaultfiles.parse import parse

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterator, Mapping
    from pathlib import Path

    from a2kay.core.files.document import Document
    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI

log = logging.getLogger(__name__)


def indexable_rels(vault: Path, paths: Collection[str] | None = None) -> Iterator[str]:
    if paths is None:
        for path in sorted(vault.rglob("*.md")):
            rel = path.relative_to(vault)
            if path.is_file() and vault_paths.is_indexable(rel):
                yield rel.as_posix()
        return
    for rel in sorted(paths):
        if (vault / rel).is_file() and vault_paths.is_indexable(rel):
            yield rel


def iter_indexable(vault: Path, paths: Collection[str] | None = None) -> Iterator[Path]:
    for rel in indexable_rels(vault, paths):
        yield vault / rel


FileStamp = tuple[int, int]


def stamp_of(path: Path) -> FileStamp | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


class VaultReader:
    def __init__(self, vault: Path, containers: dict[str, EntityURI | None] | None = None) -> None:
        self.vault = vault
        self.containers: dict[str, EntityURI | None] = {} if containers is None else containers
        self._read: dict[str, tuple[Document | None, FileStamp | None]] = {}

    def read(self, rel: str) -> tuple[Document | None, FileStamp | None]:
        if rel not in self._read:
            stamp = stamp_of(self.vault / rel)
            self._read[rel] = (read_document(self.vault, rel), stamp)
        return self._read[rel]

    def document(self, rel: str) -> Document | None:
        return self.read(rel)[0]


def read_document(vault: Path, rel: str) -> Document | None:
    try:
        return frontmatter_io.read(vault / rel)
    except (ValueError, OSError):
        log.debug("skipped unreadable %s", rel, exc_info=True)
        return None


def entity_of(
    vault: Path,
    rel: str,
    doc: Document,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
    *,
    read: Callable[[str], Document | None] | None = None,
) -> Entity | None:
    entity = parse(vault, rel, doc, schemas, containers, read=read)
    if entity is None:
        log.debug("skipped %s: no kind places it, or its address does not parse", rel)
    return entity


def read_entity(
    vault: Path,
    rel: str,
    schemas: Mapping[str, EntityType],
    containers: dict[str, EntityURI | None] | None = None,
) -> Entity | None:
    doc = read_document(vault, rel)
    return None if doc is None else entity_of(vault, rel, doc, schemas, containers)


def unplaced(vault: Path, schemas: Mapping[str, EntityType], placed: Collection[str]) -> list[tuple[str, str, str]]:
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
    stamp: FileStamp | None = None


def _declared(value: object) -> str | None:
    return None if is_empty(value) else str(value)


def iter_stored(
    vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None, reader: VaultReader | None = None
) -> Iterator[StoredEntity]:
    reader = VaultReader(vault) if reader is None else reader
    for rel in indexable_rels(vault, paths):
        doc, stamp = reader.read(rel)
        if doc is None:
            continue
        entity = entity_of(vault, rel, doc, schemas, reader.containers, read=reader.document)
        if entity is not None:
            yield StoredEntity(
                rel=rel,
                entity=entity,
                declared_type=_declared(doc.frontmatter.get("type")),
                declared_id=_declared(doc.frontmatter.get("id")),
                stamp=stamp,
            )


def iter_entities(vault: Path, schemas: Mapping[str, EntityType], paths: Collection[str] | None = None) -> Iterator[Entity]:
    for stored in iter_stored(vault, schemas, paths):
        yield stored.entity


__all__ = [
    "FileStamp",
    "StoredEntity",
    "VaultReader",
    "entity_of",
    "indexable_rels",
    "iter_entities",
    "iter_indexable",
    "iter_stored",
    "read_document",
    "read_entity",
    "stamp_of",
]
